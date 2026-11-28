"""Independent checks that an optimizer result is internally consistent (review P1#5)."""

from __future__ import annotations

from collections.abc import Mapping

from tempo_calc.data import SCHRIFTSTEIN_SYSTEM_NAMES
from tempo_calc.models import OptimizerInput, UpgradeSummary
from tempo_calc.settings import _apply_item_inventory, _pack_relevant_items_needed
from tempo_calc.targets import _cumulative_gain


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

    demand: dict[str, float] = {}
    for summary in summaries.values():
        for item, amount in summary.items_used.items():
            if amount:
                demand[item] = demand.get(item, 0.0) + float(amount)
    demand = _pack_relevant_items_needed(demand)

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
        if system is None:
            continue
        expected = _cumulative_gain(system, summary.end_level) - _cumulative_gain(
            system, summary.start_level
        )
        assert abs(summary.speed_gained - expected) < 1e-3, (
            f"{key}: speed_gained {summary.speed_gained} vs level gain {expected}"
        )
