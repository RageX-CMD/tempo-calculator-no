#!/usr/bin/env python3
"""O4 evidence: optimizer tempo with legacy-only 2-pack feasibility vs the exact solver.

"Legacy" is the old water-fill + ceil + repair path on its own (no LP / DP stages). It never
reports a false positive (it builds a concrete cover), but it can reject feasible states.

Usage:
    python scripts/compare_legacy_feasibility.py [--beam 500] [--quick]

Prints one row per (levels, pack A, pack B) plus how many feasibility queries legacy got wrong.
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import power_pack_optimizer as opt  # noqa: E402
from scripts.regenerate_golden_scenarios import _build_eu  # noqa: E402
from tempo_calc import feasibility  # noqa: E402
from tests.test_golden import _levels_for  # noqa: E402

PACK_A = "Kampfkraft Paket"
PACK_B = "Kampfkraft Paket 2"


class _Counter:
    def __init__(self) -> None:
        self.queries = 0
        self.false_negatives = 0


def _run(env, levels_kind: str, a: int, b: int, beam: int, mode: str, counter: _Counter) -> float:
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
        feasibility._allocate_two_pack_types = legacy_only  # type: ignore[assignment]
    try:
        _alloc, tempo, _s, _inv, _meta = opt.optimize_pack_allocation(optimizer_input=inp)
    finally:
        feasibility._allocate_two_pack_types = exact  # type: ignore[assignment]
    return tempo


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--beam", type=int, default=500)
    parser.add_argument("--quick", action="store_true", help="small grid for a smoke run")
    args = parser.parse_args()

    import logging

    logging.disable(logging.INFO)
    env = _build_eu()
    grid_a = [60, 150, 400, 1000, 3000] if not args.quick else [60, 400]
    grid_b = [30, 100, 300, 1500] if not args.quick else [40, 200]
    print(f"{'levels':6s} {'A':>5s} {'B':>5s} {'legacy':>10s} {'exact':>10s} {'delta':>8s} {'FN/queries':>14s}")
    total_fn = 0
    total_q = 0
    gains = 0
    started = time.perf_counter()
    for kind in ("zero", "mid"):
        for a in grid_a:
            for b in grid_b:
                counter = _Counter()
                t_legacy = _run(env, kind, a, b, args.beam, "legacy", counter)
                t_exact = _run(env, kind, a, b, args.beam, "exact", counter)
                total_fn += counter.false_negatives
                total_q += counter.queries
                gains += t_exact > t_legacy + 1e-9
                print(
                    f"{kind:6s} {a:5d} {b:5d} {t_legacy:10.2f} {t_exact:10.2f} {t_exact - t_legacy:+8.2f} "
                    f"{counter.false_negatives:6d}/{counter.queries:<7d}",
                    flush=True,
                )
    print(
        f"\nlegacy false negatives: {total_fn} of {total_q} feasibility queries; "
        f"runs with higher exact tempo: {gains}; {time.perf_counter() - started:.0f}s"
    )


if __name__ == "__main__":
    main()
