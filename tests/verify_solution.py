"""Independent checks that an optimizer result is internally consistent (review P1#5)."""

from __future__ import annotations

from collections.abc import Mapping

from tempo_calc.data import SCHRIFTSTEIN_SYSTEM_NAMES
from tempo_calc.models import OptimizerInput, PowerSystem, UpgradeSummary


def _cumulative_gain(system: PowerSystem, level: int) -> float:
    return sum(req.speed_gain for req in system.levels if req.level <= level)


def _pack_relevant_items_needed(items_needed: dict[str, float]) -> dict[str, float]:
    return {item: need for item, need in items_needed.items() if need > 0}


def _apply_item_inventory(
    items_needed: dict[str, float],
    item_inventory: dict[str, int],
) -> tuple[dict[str, float], dict[str, float]]:
    remaining: dict[str, float] = {}
    consumed: dict[str, float] = {}
    for item, need in _pack_relevant_items_needed(items_needed).items():
        have = float(item_inventory.get(item, 0) or 0)
        used = min(need, have) if have > 0 else 0.0
        if used > 0:
            consumed[item] = used
        rest = need - used
        if rest > 0:
            remaining[item] = rest
    return remaining, consumed


def _uses_combined_requirements(system_name: str) -> bool:
    """Match tempo_calc.data._build_cost_options_for_level combined-system rule."""
    return (
        system_name == "geister"
        or system_name.startswith("geist_")
        or system_name == "geheimrollen"
        or system_name.startswith("geheimrolle_")
    )


def _levels_upgraded(system: PowerSystem, start_level: int, end_level: int) -> list:
    return [req for req in system.levels if start_level < req.level <= end_level]


def _demand_single_option_path(system: PowerSystem, start_level: int, end_level: int) -> dict[str, float]:
    """Sum per-level costs when each level has exactly one cost option."""
    demand: dict[str, float] = {}
    for req in _levels_upgraded(system, start_level, end_level):
        if len(req.cost_options) != 1:
            raise ValueError("multiple cost options")
        opt = req.cost_options[0]
        for item_type, count in opt.items():
            demand[item_type] = demand.get(item_type, 0.0) + float(count)
    return demand


def _decompose_alternative_costs(
    system: PowerSystem,
    start_level: int,
    end_level: int,
    items_used: dict[str, float],
) -> dict[str, float]:
    """Verify items_used is a sum of one cost_option per upgraded level."""
    remaining = {k: float(v) for k, v in items_used.items() if v > 0}
    levels = _levels_upgraded(system, start_level, end_level)
    if not levels:
        assert not remaining
        return {}

    def recurse(level_idx: int, left: dict[str, float]) -> bool:
        if level_idx >= len(levels):
            return all(v <= 1e-6 for v in left.values())

        req = levels[level_idx]
        for opt in req.cost_options:
            opt_f = {k: float(v) for k, v in opt.items() if v}
            next_left = dict(left)
            ok = True
            for item, need in opt_f.items():
                if next_left.get(item, 0.0) + 1e-6 < need:
                    ok = False
                    break
                rest = next_left.get(item, 0.0) - need
                if rest <= 1e-6:
                    next_left.pop(item, None)
                else:
                    next_left[item] = rest
            if ok and recurse(level_idx + 1, next_left):
                return True
        return False

    assert recurse(0, remaining), (
        f"{system.name}: items_used {items_used} does not match any per-level cost_options "
        f"from {start_level} -> {end_level}"
    )
    return {k: float(v) for k, v in items_used.items() if v > 0}


def _demand_for_summary(
    system: PowerSystem,
    start_level: int,
    end_level: int,
    items_used: dict[str, float],
) -> dict[str, float]:
    levels = _levels_upgraded(system, start_level, end_level)
    if not levels:
        assert not any(v for v in items_used.values())
        return {}

    if all(len(req.cost_options) == 1 for req in levels):
        demand = _demand_single_option_path(system, start_level, end_level)
    else:
        demand = _decompose_alternative_costs(system, start_level, end_level, items_used)

    reported = _pack_relevant_items_needed({k: float(v) for k, v in items_used.items()})
    for item, amount in reported.items():
        assert abs(amount - demand.get(item, 0.0)) < 1e-3, (
            f"{system.name}: reported items_used[{item}]={amount} != level demand {demand.get(item)}"
        )
    for item, amount in demand.items():
        assert abs(amount - reported.get(item, 0.0)) < 1e-3
    return demand


def _teamarbeit_unit_before(
    unit_level: int, unit_step: int, target_level: int, target_step: int
) -> bool:
    if unit_level < target_level:
        return True
    if unit_level > target_level:
        return False
    return unit_step < target_step


def _expected_teamarbeit_totals(
    inp: OptimizerInput,
) -> list[tuple[float, dict[str, float]]]:
    """Cumulative (gain, items) for every Teamarbeit stopping point (mirrors targets._build_teamarbeit_targets)."""
    config = inp.teamarbeit_level_config
    costs = inp.teamarbeit_costs
    if config is None or not costs:
        return [(0.0, {})]

    roster = inp.roster
    total_units = sum(roster.values())
    if total_units <= 0:
        return [(0.0, {})]

    out: list[tuple[float, dict[str, float]]] = [(0.0, {})]
    cumulative_gain = 0.0
    cumulative_cost: dict[str, float] = {}
    for level in sorted(config):
        max_step, step_rewards = config[level]
        node_cost = costs.get(level, 0)
        if node_cost <= 0:
            continue
        for step in range(1, max_step + 1):
            units_needing = sum(
                count
                for (unit_level, unit_step), count in roster.items()
                if _teamarbeit_unit_before(unit_level, unit_step, level, step)
            )
            if units_needing <= 0:
                continue
            tempo_gain = float(step_rewards.get(step, 0.0))
            for _ in range(units_needing):
                cumulative_gain += tempo_gain
                cumulative_cost["training_potion"] = cumulative_cost.get("training_potion", 0.0) + float(
                    node_cost
                )
                out.append((cumulative_gain, dict(cumulative_cost)))
    return out


def _demand_for_teamarbeit(inp: OptimizerInput, summary: UpgradeSummary) -> dict[str, float]:
    candidates = _expected_teamarbeit_totals(inp)
    match = [
        (gain, cost)
        for gain, cost in candidates
        if abs(gain - summary.speed_gained) < 1e-3
        and all(abs(cost.get(k, 0.0) - float(v)) < 1e-3 for k, v in summary.items_used.items() if v)
        and all(abs(summary.items_used.get(k, 0.0) - v) < 1e-3 for k, v in cost.items())
    ]
    assert len(match) == 1, (
        f"teamarbeit: speed/items {summary.speed_gained}/{summary.items_used} "
        f"do not match any roster step target ({len(match)} matches)"
    )
    return dict(match[0][1])


def _aggregate_demand(inp: OptimizerInput, summaries: Mapping[str, UpgradeSummary]) -> dict[str, float]:
    systems_by_name = {s.name: s for s in inp.systems}
    demand: dict[str, float] = {}

    for key, summary in summaries.items():
        expected_start = inp.current_levels.get(key, 0)
        assert summary.start_level == expected_start, (
            f"{key}: summary.start_level={summary.start_level} != input current_levels {expected_start}"
        )
        assert summary.end_level >= summary.start_level, (
            f"{key}: end_level {summary.end_level} < start_level {summary.start_level}"
        )

        if key == "teamarbeit":
            chunk = _demand_for_teamarbeit(inp, summary)
        else:
            system = systems_by_name.get(key)
            assert system is not None, f"{key}: unknown system in summaries"
            chunk = _demand_for_summary(
                system, summary.start_level, summary.end_level, summary.items_used
            )

        for item, amount in chunk.items():
            if amount:
                demand[item] = demand.get(item, 0.0) + float(amount)
    return _pack_relevant_items_needed(demand)


def verify_solution(
    inp: OptimizerInput,
    *,
    allocation: dict[tuple[str, str], int],
    total_tempo: float,
    summaries: Mapping[str, UpgradeSummary],
    inventory_used: dict[str, float] | None,
) -> None:
    """Raise AssertionError when tempo, inventory, pack counts, or yields do not line up."""
    used_inv = {k: float(v) for k, v in (inventory_used or {}).items() if v > 0}

    tempo_sum = sum(summary.speed_gained for summary in summaries.values())
    if summaries:
        assert abs(tempo_sum - total_tempo) < 1e-3, (
            f"sum(speed_gained)={tempo_sum} != total_tempo={total_tempo}"
        )
    else:
        assert abs(total_tempo) < 1e-9

    for item, used in used_inv.items():
        cap = float(inp.item_inventory.get(item, 0))
        assert used <= cap + 1e-9, f"inventory_used {item}={used} > stock {cap}"

    demand = _aggregate_demand(inp, summaries)

    stock_int = {k: int(v) for k, v in inp.item_inventory.items() if int(v) > 0}
    remaining, consumed_from_demand = _apply_item_inventory(demand, stock_int)

    for item, used in used_inv.items():
        assert abs(consumed_from_demand.get(item, 0.0) - used) < 1e-3, (
            f"inventory_used[{item}]={used} != demand consume {consumed_from_demand.get(item)}"
        )
    for item, consumed in consumed_from_demand.items():
        assert abs(consumed - used_inv.get(item, 0.0)) < 1e-3

    pack_counts: dict[str, int] = {}
    yields: dict[str, float] = {}
    for (ptype, desc), count in allocation.items():
        if count <= 0:
            continue
        pack_counts[ptype] = pack_counts.get(ptype, 0) + count
        opts = inp.pack_options.get(ptype) or []
        option = next((o for o in opts if o.description == desc), None)
        assert option is not None, f"unknown pack choice ({ptype!r}, {desc!r})"
        yields[option.item_type] = yields.get(option.item_type, 0.0) + count * float(option.item_count)

    for ptype, used in pack_counts.items():
        cap = int(inp.pack_inventory.get(ptype, 0))
        assert used <= cap, f"pack type {ptype} used {used} > inventory {cap}"

    remaining = _pack_relevant_items_needed(remaining)
    for item, need in remaining.items():
        got = yields.get(item, 0.0)
        assert got + 1e-5 >= need, f"pack yields for {item}: have {got}, still need {need}"

    _verify_speed_summaries(inp, summaries)


def _verify_speed_summaries(inp: OptimizerInput, summaries: Mapping[str, UpgradeSummary]) -> None:
    systems_by_name = {s.name: s for s in inp.systems}
    amulette = systems_by_name.get("amulette")

    schrift_stone_gain = sum(
        summary.speed_gained
        for key, summary in summaries.items()
        if key in SCHRIFTSTEIN_SYSTEM_NAMES
    )
    base_schrift_total = sum(
        _cumulative_gain(systems_by_name[name], inp.current_levels.get(name, 0))
        for name in SCHRIFTSTEIN_SYSTEM_NAMES
        if name in systems_by_name
    )
    base_amulet_pct = (
        _cumulative_gain(amulette, inp.current_levels.get("amulette", 0)) if amulette is not None else 0.0
    )
    base_amulet_bonus = base_amulet_pct / 100.0 * base_schrift_total

    for key, summary in summaries.items():
        if key == "teamarbeit":
            candidates = _expected_teamarbeit_totals(inp)
            if summary.items_used:
                matches = [
                    gain
                    for gain, cost in candidates
                    if all(abs(cost.get(k, 0) - float(v)) < 1e-3 for k, v in summary.items_used.items() if v)
                    and all(abs(summary.items_used.get(k, 0) - v) < 1e-3 for k, v in cost.items())
                ]
            else:
                matches = [gain for gain, _ in candidates if abs(gain - summary.speed_gained) < 1e-3]
            assert len(matches) == 1, f"teamarbeit tempo: expected one match, got {matches}"
            expected_gain = matches[0]
            assert abs(summary.speed_gained - expected_gain) < 1e-3, (
                f"teamarbeit speed {summary.speed_gained} vs step config {expected_gain}"
            )
            continue

        if key == "amulette":
            if amulette is None:
                continue
            end_schrift_total = base_schrift_total + schrift_stone_gain
            expected = (
                _cumulative_gain(amulette, summary.end_level) / 100.0 * end_schrift_total - base_amulet_bonus
            )
            assert abs(summary.speed_gained - expected) < 0.05, (
                f"amulette speed {summary.speed_gained} vs recomputed {expected}"
            )
            continue

        system = systems_by_name.get(key)
        assert system is not None, f"{key}: unknown system in summaries"
        expected = _cumulative_gain(system, summary.end_level) - _cumulative_gain(
            system, summary.start_level
        )
        assert abs(summary.speed_gained - expected) < 1e-3, (
            f"{key}: speed_gained {summary.speed_gained} vs level gain {expected}"
        )
