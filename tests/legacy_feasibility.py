"""Optimizer run with legacy-only 2-pack feasibility (water-fill + repair, no LP/DP) vs exact.

Used by ``scripts/compare_legacy_feasibility.py`` and ``tests/test_legacy_gap.py`` (O4).
"""

from __future__ import annotations

import power_pack_optimizer as opt
from tempo_calc import feasibility
from tests.test_golden import _levels_for

PACK_A = "Kampfkraft Paket"
PACK_B = "Kampfkraft Paket 2"


class FeasibilityCounter:
    def __init__(self) -> None:
        self.queries = 0
        self.false_negatives = 0


def run_optimizer(
    env, levels_kind: str, a: int, b: int, *, beam: int, mode: str, counter: FeasibilityCounter
) -> float:
    systems, packs, level_config, ta_costs = env
    inv = {ptype: 0 for ptype in packs}
    inv[PACK_A] = a
    inv[PACK_B] = b
    inp = opt.OptimizerInput(
        systems=tuple(systems),
        current_levels=_levels_for(levels_kind, systems),
        roster={},
        pack_inventory=inv,
        pack_options=packs,
        item_inventory={},
        teamarbeit_costs=dict(ta_costs),
        teamarbeit_level_config=dict(level_config),
        beam_width=beam,
    )
    exact = feasibility._allocate_two_pack_types

    def legacy_only(needed, inventory, options, p_a, p_b, *, yield_cache=None, build_allocation, heuristic_used=None):
        del heuristic_used
        ok, alloc = feasibility._allocate_two_pack_waterfill_legacy(
            needed, inventory, options, p_a, p_b, yield_cache=yield_cache, build_allocation=build_allocation
        )
        if not build_allocation:
            counter.queries += 1
            if not ok and exact(
                needed, inventory, options, p_a, p_b, yield_cache=yield_cache, build_allocation=False
            )[0]:
                counter.false_negatives += 1
        return ok, alloc

    if mode == "legacy":
        feasibility._allocate_two_pack_types = legacy_only
    try:
        _alloc, tempo, _s, _inv, _meta = opt.optimize_pack_allocation(optimizer_input=inp)
    finally:
        feasibility._allocate_two_pack_types = exact
    return tempo
