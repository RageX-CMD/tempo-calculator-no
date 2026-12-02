from __future__ import annotations

import time
from bisect import bisect_left
from collections.abc import Callable
from threading import Event

from tempo_calc.data import _get_relevant_item_types
from tempo_calc.feasibility import (
    _build_yield_cache,
    _check_feasible_fast,
    _feasibility_uses_heuristic,
    _greedy_pack_allocation,
    _usable_pack_inventory,
)
from tempo_calc.items import _item_display_name
from tempo_calc.models import (
    MarginalUpgrade,
    OptimizationMeta,
    OptimizerInput,
    PackOption,
    PowerSystem,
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
    beam_width: int | None,
) -> OptimizerInput:
    if optimizer_input is not None:
        if beam_width is not None and optimizer_input.beam_width != beam_width:
            return OptimizerInput(
                systems=optimizer_input.systems,
                current_levels=dict(optimizer_input.current_levels),
                roster=dict(optimizer_input.roster),
                pack_inventory=dict(optimizer_input.pack_inventory),
                pack_options=optimizer_input.pack_options,
                item_inventory=dict(optimizer_input.item_inventory),
                teamarbeit_costs=dict(optimizer_input.teamarbeit_costs),
                teamarbeit_level_config=optimizer_input.teamarbeit_level_config,
                beam_width=beam_width,
            )
        return optimizer_input
    raise TypeError("optimizer_input is required (module-level session globals were removed)")


def _items_component_leq(left: tuple[float, ...], right: tuple[float, ...]) -> bool:
    return all(a <= b + 1e-9 for a, b in zip(left, right, strict=True))


def _format_optimality_label(
    *,
    beam: int,
    proven: bool,
    beam_truncated: bool,
    feasibility_heuristic: bool,
) -> str:
    if proven:
        return "optimal (proven)"
    reasons: list[str] = []
    if beam_truncated:
        reasons.append(f"beam {beam}")
    if feasibility_heuristic:
        reasons.append("heuristic feasibility")
    if not reasons:
        return "best found"
    return "best found (" + ", ".join(reasons) + ")"


def _estimate_min_packs(
    items_tuple: tuple[float, ...],
    stock_by_index: list[float],
    max_yields: list[float],
) -> float:
    min_packs = 0.0
    for i, val in enumerate(items_tuple):
        remaining_val = val - stock_by_index[i]
        if remaining_val > 0 and max_yields[i] > 0:
            min_packs += remaining_val / max_yields[i]
    return min_packs


_DOMINANCE_BUCKETS = 64


def _dimension_filters(
    keys: list[tuple[float, ...]],
) -> list[tuple[list[float], list[int]] | None]:
    """Per item dimension: bucket upper bounds + bitmask of keys with value <= bound.

    Bit ``i`` stands for ``keys[i]``. Used as a superset filter for dominance queries;
    dimensions where every key has the same value are skipped (``None``).
    """
    n_dims = len(keys[0]) if keys else 0
    filters: list[tuple[list[float], list[int]] | None] = []
    for dim in range(n_dims):
        order = sorted(range(len(keys)), key=lambda i: keys[i][dim])
        lo = keys[order[0]][dim]
        hi = keys[order[-1]][dim]
        if hi - lo <= 1e-9:
            filters.append(None)
            continue
        distinct: list[float] = []
        for i in order:
            v = keys[i][dim]
            if not distinct or v - distinct[-1] > 1e-9:
                distinct.append(v)
        if len(distinct) <= _DOMINANCE_BUCKETS:
            bounds = distinct
        else:
            step = len(distinct) / _DOMINANCE_BUCKETS
            bounds = [distinct[min(len(distinct) - 1, int((b + 1) * step) - 1)] for b in range(_DOMINANCE_BUCKETS)]
            bounds[-1] = distinct[-1]
        masks: list[int] = []
        acc = 0
        pos = 0
        for bound in bounds:
            while pos < len(order) and keys[order[pos]][dim] <= bound + 1e-9:
                acc |= 1 << order[pos]
                pos += 1
            masks.append(acc)
        masks[-1] = (1 << len(keys)) - 1  # last bucket is "everything" (float-tolerance safe)
        filters.append((bounds, masks))
    return filters


def _pareto_survivors(
    candidates: dict[tuple[float, ...], tuple[float, dict[str, UpgradeSummary]]],
) -> dict[tuple[float, ...], tuple[float, dict[str, UpgradeSummary]]]:
    """Drop states dominated by another state with >= tempo and component-wise <= items.

    The pack-cost estimate is monotone in the items, so component-wise <= already implies
    <= cost. Processing in (tempo desc, item-sum asc) order means a state can only be
    dominated by an earlier one, so survivors never have to be revisited. Per-dimension
    bitsets pre-filter the dominance query; every hit is re-checked exactly.
    """
    keys = sorted(candidates, key=lambda k: (-candidates[k][0], sum(k)))
    if len(keys) <= 1:
        return {k: candidates[k] for k in keys}
    filters = _dimension_filters(keys)
    active = [(dim, f) for dim, f in enumerate(filters) if f is not None]
    survivor_mask = 0
    survivors: dict[tuple[float, ...], tuple[float, dict[str, UpgradeSummary]]] = {}
    for idx, key in enumerate(keys):
        tempo = candidates[key][0]
        mask = survivor_mask
        for dim, (bounds, masks) in active:
            if not mask:
                break
            mask &= masks[min(bisect_left(bounds, key[dim]), len(masks) - 1)]
        dominated = False
        while mask:
            low = mask & -mask
            other = keys[low.bit_length() - 1]
            if candidates[other][0] + 1e-9 >= tempo and _items_component_leq(other, key):
                dominated = True
                break
            mask ^= low
        if dominated:
            continue
        survivor_mask |= 1 << idx
        survivors[key] = candidates[key]
    return survivors


def _beam_prune(
    new_states: dict[tuple[float, ...], tuple[float, dict[str, UpgradeSummary]]],
    beam_width: int,
    stock_by_index: list[float],
    max_yields: list[float],
) -> tuple[dict[tuple[float, ...], tuple[float, dict[str, UpgradeSummary]]], bool]:
    """Pareto-prune on (items, pack-cost); truncate by tempo with tempo/pack-equivalent tie-break."""
    pack_cost: dict[tuple[float, ...], float] = {
        key: _estimate_min_packs(key, stock_by_index, max_yields) for key in new_states
    }

    prefilter_truncated = len(new_states) > beam_width * 25
    if prefilter_truncated:
        prefilter = sorted(
            new_states.keys(),
            key=lambda k: (
                new_states[k][0] / max(pack_cost[k], 1e-9),
                new_states[k][0],
            ),
            reverse=True,
        )[: beam_width * 25]
        candidates = {k: new_states[k] for k in prefilter}
    else:
        candidates = new_states

    survivors = _pareto_survivors(candidates)

    ranked = sorted(
        survivors.keys(),
        key=lambda k: (
            survivors[k][0],
            survivors[k][0] / max(pack_cost[k], 1e-9),
        ),
        reverse=True,
    )
    truncated = prefilter_truncated or len(ranked) > beam_width
    keep = ranked[:beam_width]
    return {k: survivors[k] for k in keep}, truncated


def _systems_by_key(systems: tuple[PowerSystem, ...]) -> dict[str, PowerSystem]:
    return {s.name: s for s in systems}


def _approx_packs_for_cost(
    cost: dict[str, float],
    max_yields: dict[str, float],
) -> float:
    total = 0.0
    for item, need in cost.items():
        y = max_yields.get(item, 0.0)
        if y > 0 and need > 0:
            total += need / y
    return total


def _all_pack_yields(inp: OptimizerInput) -> dict[str, float]:
    """Best single-option yield per item over every known pack type (owned or not)."""
    out: dict[str, float] = {}
    for options in inp.pack_options.values():
        for opt in options:
            out[opt.item_type] = max(out.get(opt.item_type, 0.0), float(opt.item_count))
    return out


def _marginal_sort_key(hint: MarginalUpgrade) -> tuple[int, float, float]:
    ratio = hint.tempo_per_pack
    # Owned-pack estimates first, then other pack types, then upgrades no pack can pay for.
    tier = 2 if ratio is not None and hint.from_owned_packs else (1 if ratio is not None else 0)
    return (tier, ratio or 0.0, hint.next_gain)


def _compute_marginal_upgrades(
    inp: OptimizerInput,
    summaries: dict[str, UpgradeSummary],
    max_yields: dict[str, float],
) -> tuple[MarginalUpgrade, ...]:
    by_key = _systems_by_key(inp.systems)
    all_yields: dict[str, float] | None = None
    hints: list[MarginalUpgrade] = []
    for key, summary in summaries.items():
        system = by_key.get(key)
        if system is None or not system.levels:
            continue
        next_level = summary.end_level + 1
        req = next((lvl for lvl in system.levels if lvl.level == next_level), None)
        if req is None or req.speed_gain <= 0:
            continue
        best_cost: dict[str, float] | None = None
        for opt in req.cost_options:
            if not best_cost or sum(opt.values()) < sum(best_cost.values()):
                best_cost = opt
        if not best_cost:
            continue
        approx = _approx_packs_for_cost(best_cost, max_yields)
        owned = approx > 0
        if not owned:
            if all_yields is None:
                all_yields = _all_pack_yields(inp)
            approx = _approx_packs_for_cost(best_cost, all_yields)
        hints.append(
            MarginalUpgrade(
                system_key=key,
                display_name=system.display_name,
                next_gain=req.speed_gain,
                approx_packs=approx,
                from_owned_packs=owned,
            )
        )
    hints.sort(key=_marginal_sort_key, reverse=True)
    return tuple(hints)


def optimize_pack_allocation(
    pack_inventory: dict[str, int] | None = None,
    pack_type_options: dict[str, list[PackOption]] | None = None,
    progress_callback: Callable[[str], None] | None = None,
    item_inventory: dict[str, int] | None = None,
    *,
    optimizer_input: OptimizerInput | None = None,
    cancel_event: Event | None = None,
    beam_width: int | None = None,
) -> tuple[
    dict[tuple[str, str], int],
    float,
    dict[str, UpgradeSummary],
    dict[str, float],
    OptimizationMeta,
]:
    """Find the pack allocation that yields the most tempo, using a beam search."""
    inp = _resolve_inp(
        pack_inventory,
        pack_type_options,
        optimizer_input=optimizer_input,
        item_inventory=item_inventory,
        beam_width=beam_width,
    )
    beam = max(1, int(inp.beam_width))
    run_started = time.perf_counter()
    yield_cache = _build_yield_cache(inp.pack_options)
    pack_inventory_eff = _usable_pack_inventory(inp.pack_inventory, inp.pack_options)
    stock = {k: int(v) for k, v in inp.item_inventory.items() if int(v) > 0}
    systems = list(inp.systems)
    feasibility_heuristic_static = _feasibility_uses_heuristic(pack_inventory_eff, inp.pack_options)
    feasibility_heuristic_run: list[bool] = [False]

    logger.info("Starting optimization...")
    logger.debug("Pack inventory: %s", pack_inventory_eff)
    logger.debug("Item inventory: %s", stock)
    logger.debug(
        "Current levels: %s",
        {k: v for k, v in sorted(inp.current_levels.items()) if v},
    )
    logger.debug("Teamarbeit roster: %s", inp.roster)
    logger.debug("Beam width: %d", beam)

    item_types = _get_relevant_item_types(systems)
    empty_meta = OptimizationMeta(
        optimality_label="no solution",
        beam_width=beam,
        beam_truncated=False,
        feasibility_heuristic=feasibility_heuristic_static,
        elapsed_seconds=0.0,
    )
    if not item_types:
        logger.warning("No tempo-relevant item types found - nothing to optimize.")
        return {}, 0.0, {}, {}, empty_meta

    item_index = {item: i for i, item in enumerate(item_types)}
    initial_items = tuple(0.0 for _ in item_types)
    states: dict[tuple[float, ...], tuple[float, dict[str, UpgradeSummary]]] = {initial_items: (0.0, {})}
    memo_satisfiable: dict[tuple[float, ...], bool] = {}

    total_packs = sum(pack_inventory_eff.values())
    stock_by_index = [float(stock.get(item, 0) or 0) for item in item_types]
    max_yields: list[float] = []
    max_yields_by_name: dict[str, float] = {}
    for item in item_types:
        y = 0.0
        for ptype in pack_inventory_eff:
            for opt in inp.pack_options.get(ptype, []):
                if opt.item_type == item:
                    y = max(y, float(opt.item_count))
        max_yields.append(y)
        max_yields_by_name[item] = y

    processing_list = build_processing_steps(systems)
    logger.debug("Item types (%d): %s", len(item_types), item_types)
    logger.debug("Processing order (%d steps)", len(processing_list))

    level_config = inp.teamarbeit_level_config
    any_beam_truncation = False

    for step, proc_step in enumerate(processing_list, start=1):
        if cancel_event is not None and cancel_event.is_set():
            logger.info("Optimization cancelled by user")
            return (
                {},
                0.0,
                {},
                {},
                OptimizationMeta(
                    optimality_label="cancelled",
                    beam_width=beam,
                    beam_truncated=any_beam_truncation,
                    feasibility_heuristic=feasibility_heuristic_static or feasibility_heuristic_run[0],
                    elapsed_seconds=time.perf_counter() - run_started,
                ),
            )

        step_started = time.perf_counter()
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
        sparse_targets: list[tuple[float, tuple[tuple[int, float], ...], UpgradeSummary | dict | None]] = []
        for target_gain, target_cost, target_summary in targets:
            sparse_cost = tuple(
                (item_index[k], float(v)) for k, v in target_cost.items() if k in item_index and v
            )
            sparse_targets.append((target_gain, sparse_cost, target_summary))

        logger.info("  Targets generated: %d", len(sparse_targets))
        logger.debug("  Combinations to evaluate: %d", len(states) * len(sparse_targets))

        new_states: dict[tuple[float, ...], tuple[float, dict[str, UpgradeSummary]]] = {}
        is_teamarbeit = isinstance(proc_step, TeamarbeitRosterStep)
        combo_index = 0

        for items_tuple, (tempo, summaries) in states.items():
            for target_gain, sparse_cost, target_summary in sparse_targets:
                combo_index += 1
                if combo_index % 10_000 == 0 and cancel_event is not None and cancel_event.is_set():
                    logger.info("Optimization cancelled by user")
                    return (
                        {},
                        0.0,
                        {},
                        {},
                        OptimizationMeta(
                            optimality_label="cancelled",
                            beam_width=beam,
                            beam_truncated=any_beam_truncation,
                            feasibility_heuristic=feasibility_heuristic_static
                            or feasibility_heuristic_run[0],
                            elapsed_seconds=time.perf_counter() - run_started,
                        ),
                    )
                new_items = list(items_tuple)
                for idx, v in sparse_cost:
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
                        remaining_needed,
                        pack_inventory_eff,
                        inp.pack_options,
                        heuristic_used=feasibility_heuristic_run,
                        yield_cache=yield_cache,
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
        pruned_states, truncated = _beam_prune(new_states, beam, stock_by_index, max_yields)
        any_beam_truncation = any_beam_truncation or truncated
        states = pruned_states
        logger.info("  States after pruning: %d (%.2fs)", len(states), time.perf_counter() - step_started)

    elapsed = time.perf_counter() - run_started
    if not states:
        logger.warning("No feasible states left after processing all systems.")
        return {}, 0.0, {}, {}, OptimizationMeta(
            optimality_label="no solution",
            beam_width=beam,
            beam_truncated=any_beam_truncation,
            feasibility_heuristic=feasibility_heuristic_static or feasibility_heuristic_run[0],
            elapsed_seconds=elapsed,
        )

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

    feasibility_heuristic = feasibility_heuristic_static or feasibility_heuristic_run[0]
    proven = not any_beam_truncation and not feasibility_heuristic
    optimality = _format_optimality_label(
        beam=beam,
        proven=proven,
        beam_truncated=any_beam_truncation,
        feasibility_heuristic=feasibility_heuristic,
    )
    marginal = _compute_marginal_upgrades(inp, best_summaries, max_yields_by_name)
    meta = OptimizationMeta(
        optimality_label=optimality,
        beam_width=beam,
        beam_truncated=any_beam_truncation,
        feasibility_heuristic=feasibility_heuristic,
        elapsed_seconds=elapsed,
        marginal_upgrades=marginal,
    )
    logger.info("Optimization finished in %.2fs (%s)", elapsed, optimality)
    return best_alloc, best_tempo, best_summaries, inventory_used, meta


def format_allocation_summary(
    allocation: dict[tuple[str, str], int],
    summaries: dict[str, UpgradeSummary],
    total_speed_gain: float,
    title: str,
    total_packs: int,
    inventory_used: dict[str, float] | None = None,
    optimization_meta: OptimizationMeta | None = None,
) -> str:
    """Render the result as readable text: inventory, pack choices, upgrades."""
    lines: list[str] = []
    lines.append(title)
    lines.append("=" * len(title))
    lines.append(f"Total packs available: {total_packs}")
    lines.append(f"Total estimated speed gain: {total_speed_gain:.1f}")
    if optimization_meta is not None:
        lines.append(f"Optimizer: {optimization_meta.optimality_label}")
        if optimization_meta.feasibility_heuristic:
            lines.append(
                "Warning: the exact 3+ pack-type search hit its node limit for some states; "
                "a fast heuristic was used there."
            )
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
        if summary.system_name in ("Teamarbeit", "Teamwork", "Ninja Assists"):
            lines.append(f"- {summary.system_name} (step upgrades): speed gain {summary.speed_gained:.1f}")
        else:
            lines.append(
                f"- {summary.system_name}: Level {summary.start_level} -> {summary.end_level}, "
                f"speed gain {summary.speed_gained:.1f}"
            )
        for item_type, used in summary.items_used.items():
            lines.append(f"   used {used:g} x {item_type}")
    if optimization_meta and optimization_meta.marginal_upgrades:
        lines.append("")
        lines.append("Marginal value (approx. next upgrade tempo per pack-equivalent):")
        for hint in optimization_meta.marginal_upgrades[:12]:
            ratio = hint.tempo_per_pack
            if ratio is None:
                detail = "no pack contains the needed items"
            elif hint.from_owned_packs:
                detail = f"~{hint.approx_packs:.1f} pack-equiv., {ratio:.2f} tempo/pack"
            else:
                detail = (
                    f"not in your packs; ~{hint.approx_packs:.1f} pack-equiv. of other pack types, "
                    f"{ratio:.2f} tempo/pack"
                )
            lines.append(f"- {hint.display_name}: +{hint.next_gain:.1f} tempo ({detail})")
    return "\n".join(lines)
