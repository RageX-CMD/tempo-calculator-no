from __future__ import annotations

import time
from collections.abc import Callable
from threading import Event

from tempo_calc.data import _get_relevant_item_types
from tempo_calc.feasibility import _check_feasible_fast, _greedy_pack_allocation, _usable_pack_inventory
from tempo_calc.items import _item_display_name
from tempo_calc.models import (
    OptimizerInput,
    PackOption,
    SystemStep,
    TeamarbeitRosterStep,
    UpgradeSummary,
    build_processing_steps,
)
from tempo_calc.paths import logger
from tempo_calc.settings import _apply_item_inventory, _pack_relevant_items_needed


def _resolve_inp(
    pack_inventory: dict[str, int] | None,
    pack_type_options: dict[str, list[PackOption]] | None,
    *,
    optimizer_input: OptimizerInput | None,
    item_inventory: dict[str, int] | None,
) -> OptimizerInput:
    if optimizer_input is not None:
        return optimizer_input
    from tempo_calc.models import (
        TEAMARBEIT_COST_PER_NODE,
        TEAMARBEIT_LEVEL_CONFIG,
        current_levels,
        power_systems,
        teamarbeit_roster,
    )
    if pack_inventory is None or pack_type_options is None:
        raise TypeError("pack_inventory and pack_type_options required when optimizer_input is omitted")
    return OptimizerInput(
        systems=tuple(power_systems),
        current_levels=dict(current_levels),
        roster=dict(teamarbeit_roster),
        pack_inventory=dict(pack_inventory),
        pack_options=pack_type_options,
        item_inventory=dict(item_inventory or {}),
        teamarbeit_costs=dict(TEAMARBEIT_COST_PER_NODE),
        teamarbeit_level_config=dict(TEAMARBEIT_LEVEL_CONFIG),
    )


def optimize_pack_allocation(
    pack_inventory: dict[str, int] | None = None,
    pack_type_options: dict[str, list[PackOption]] | None = None,
    progress_callback: Callable[[str], None] | None = None,
    item_inventory: dict[str, int] | None = None,
    *,
    optimizer_input: OptimizerInput | None = None,
    cancel_event: Event | None = None,
) -> tuple[dict[tuple[str, str], int], float, dict[str, UpgradeSummary], dict[str, float]]:
    """Find the pack allocation that yields the most tempo, using a beam search."""
    inp = _resolve_inp(pack_inventory, pack_type_options, optimizer_input=optimizer_input, item_inventory=item_inventory)
    run_started = time.monotonic()
    pack_inventory_eff = _usable_pack_inventory(inp.pack_inventory, inp.pack_options)
    stock = {k: int(v) for k, v in inp.item_inventory.items() if int(v) > 0}
    systems = list(inp.systems)

    logger.info("Starting optimization...")
    logger.debug("Pack inventory: %s", pack_inventory_eff)
    logger.debug("Item inventory: %s", stock)
    logger.debug(
        "Current levels: %s",
        {k: v for k, v in sorted(inp.current_levels.items()) if v},
    )
    logger.debug("Teamarbeit roster: %s", inp.roster)

    item_types = _get_relevant_item_types(systems)
    if not item_types:
        logger.warning("No tempo-relevant item types found - nothing to optimize.")
        return {}, 0.0, {}, {}

    initial_items = tuple(0.0 for _ in item_types)
    states: dict[tuple[float, ...], tuple[float, dict[str, UpgradeSummary]]] = {initial_items: (0.0, {})}
    memo_satisfiable: dict[tuple[float, ...], bool] = {}

    total_packs = sum(pack_inventory_eff.values())
    stock_by_index = [float(stock.get(item, 0) or 0) for item in item_types]
    max_yields: list[float] = []
    for item in item_types:
        y = 0.0
        for ptype in pack_inventory_eff:
            for opt in inp.pack_options.get(ptype, []):
                if opt.item_type == item:
                    y = max(y, float(opt.item_count))
        max_yields.append(y)

    processing_list = build_processing_steps(systems)
    logger.debug("Item types (%d): %s", len(item_types), item_types)
    logger.debug("Processing order (%d steps)", len(processing_list))

    level_config = inp.teamarbeit_level_config

    for step, proc_step in enumerate(processing_list, start=1):
        if cancel_event is not None and cancel_event.is_set():
            logger.info("Optimization cancelled by user")
            return {}, 0.0, {}, {}

        step_started = time.monotonic()
        display_name = proc_step.display_name

        if progress_callback:
            progress_callback(f"Processing {display_name}... current states: {len(states)}")
        logger.info(
            "[%d/%d] Processing %s... current states: %d",
            step,
            len(processing_list),
            display_name,
            len(states),
        )

        targets = proc_step.build_targets(
            inp.current_levels,
            inp.roster,
            teamarbeit_costs=inp.teamarbeit_costs,
            teamarbeit_level_config=level_config,
        )

        logger.info("  Targets generated: %d", len(targets))
        logger.debug("  Combinations to evaluate: %d", len(states) * len(targets))

        new_states: dict[tuple[float, ...], tuple[float, dict[str, UpgradeSummary]]] = {}
        is_teamarbeit = isinstance(proc_step, TeamarbeitRosterStep)

        for items_tuple, (tempo, summaries) in states.items():
            for target_gain, target_cost, target_summary in targets:
                new_items = list(items_tuple)
                for k, v in target_cost.items():
                    idx = item_types.index(k)
                    new_items[idx] += v
                new_items_tuple = tuple(new_items)

                min_packs = 0.0
                impossible = False
                for i, val in enumerate(new_items_tuple):
                    remaining_val = val - stock_by_index[i]
                    if remaining_val > 0:
                        if max_yields[i] == 0:
                            impossible = True
                            break
                        min_packs += remaining_val / max_yields[i]
                if impossible or min_packs > total_packs:
                    continue

                if new_items_tuple not in memo_satisfiable:
                    items_needed_dict = _pack_relevant_items_needed(
                        {item_types[i]: val for i, val in enumerate(new_items_tuple) if val > 0}
                    )
                    remaining_needed, _ = _apply_item_inventory(items_needed_dict, stock)
                    memo_satisfiable[new_items_tuple] = _check_feasible_fast(
                        remaining_needed, pack_inventory_eff, inp.pack_options
                    )

                if memo_satisfiable[new_items_tuple]:
                    new_tempo = tempo + target_gain
                    if new_items_tuple not in new_states or new_tempo > new_states[new_items_tuple][0]:
                        new_summaries = dict(summaries)
                        if target_summary:
                            if isinstance(target_summary, dict):
                                new_summaries.update(target_summary)
                            elif is_teamarbeit:
                                new_summaries["teamarbeit"] = target_summary
                            elif isinstance(proc_step, SystemStep):
                                new_summaries[proc_step.system.name] = target_summary
                        new_states[new_items_tuple] = (new_tempo, new_summaries)

        logger.info("  New states after combinations: %d", len(new_states))
        pruned_states: dict[tuple[float, ...], tuple[float, dict[str, UpgradeSummary]]] = {}
        sorted_items = sorted(new_states.keys(), key=lambda k: new_states[k][0], reverse=True)
        for items_tuple in sorted_items:
            tempo = new_states[items_tuple][0]
            is_dominated = False
            for p_items in pruned_states.keys():
                p_tempo = pruned_states[p_items][0]
                if p_tempo >= tempo:
                    if all(p <= i for p, i in zip(p_items, items_tuple, strict=True)):
                        is_dominated = True
                        break
            if not is_dominated:
                pruned_states[items_tuple] = new_states[items_tuple]
            if len(pruned_states) > 500:
                break

        states = pruned_states
        logger.info("  States after pruning: %d (%.2fs)", len(states), time.monotonic() - step_started)

    if not states:
        logger.warning("No feasible states left after processing all systems.")
        return {}, 0.0, {}, {}

    best_items = max(states.keys(), key=lambda k: states[k][0])
    best_tempo, best_summaries = states[best_items]
    logger.info("Best tempo found: %.1f over %d systems", best_tempo, len(best_summaries))

    best_items_needed = _pack_relevant_items_needed(
        {item_types[i]: val for i, val in enumerate(best_items) if val > 0}
    )
    remaining_needed, inventory_used = _apply_item_inventory(best_items_needed, stock)
    is_sat, best_alloc = _greedy_pack_allocation(remaining_needed, pack_inventory_eff, inp.pack_options)
    if not is_sat:
        logger.error(
            "Greedy allocation failed for a state that passed the feasibility check: %s",
            remaining_needed,
        )
        best_alloc = {}

    logger.info("Optimization finished in %.2fs", time.monotonic() - run_started)
    return best_alloc, best_tempo, best_summaries, inventory_used


def format_allocation_summary(
    allocation: dict[tuple[str, str], int],
    summaries: dict[str, UpgradeSummary],
    total_speed_gain: float,
    title: str,
    total_packs: int,
    inventory_used: dict[str, float] | None = None,
) -> str:
    """Render the result as readable text: inventory, pack choices, upgrades."""
    lines: list[str] = []
    lines.append(title)
    lines.append("=" * len(title))
    lines.append(f"Total packs available: {total_packs}")
    lines.append(f"Total estimated speed gain: {total_speed_gain:.1f}")
    lines.append("")
    used_inv = {k: v for k, v in (inventory_used or {}).items() if v > 0}
    if not allocation and not used_inv:
        lines.append("No positive tempo allocation was found for the available pack/item configuration.")
        return "\n".join(lines)

    if used_inv:
        lines.append("Inventory used (loose items):")
        for item_type, count in sorted(used_inv.items(), key=lambda kv: _item_display_name(kv[0])):
            lines.append(f"- {count:g} x {_item_display_name(item_type)}")
        lines.append("")
    if allocation:
        lines.append("Packs redeemed:")
        for (pack_type, description), count in sorted(allocation.items()):
            lines.append(f"- {count} x {description} ({pack_type})")
        lines.append("")
    lines.append("Selected system upgrades:")
    for summary in summaries.values():
        if summary.system_name in ("Teamarbeit", "Teamwork"):
            lines.append(f"- {summary.system_name} (step upgrades): speed gain {summary.speed_gained:.1f}")
        else:
            lines.append(
                f"- {summary.system_name}: Level {summary.start_level} -> {summary.end_level}, "
                f"speed gain {summary.speed_gained:.1f}"
            )
        for item_type, used in summary.items_used.items():
            lines.append(f"   used {used:g} x {item_type}")
    return "\n".join(lines)