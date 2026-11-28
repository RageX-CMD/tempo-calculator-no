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

from scripts.regenerate_golden_scenarios import _build_eu  # noqa: E402
from tests.legacy_feasibility import FeasibilityCounter, run_optimizer  # noqa: E402

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--beam", type=int, default=500)
    parser.add_argument("--quick", action="store_true", help="small grid for a smoke run")
    args = parser.parse_args()

    import logging

    logging.disable(logging.INFO)
    env = _build_eu()
    grid_a = [5, 40, 60, 150, 400, 1000, 3000] if not args.quick else [5, 400]
    grid_b = [30, 100, 300, 400, 1500, 3000] if not args.quick else [40, 400]
    print(f"{'levels':6s} {'A':>5s} {'B':>5s} {'legacy':>10s} {'exact':>10s} {'delta':>8s} {'FN/queries':>14s}")
    total_fn = 0
    total_q = 0
    gains = 0
    started = time.perf_counter()
    for kind in ("zero", "mid"):
        for a in grid_a:
            for b in grid_b:
                counter = FeasibilityCounter()
                t_legacy = run_optimizer(env, kind, a, b, beam=args.beam, mode="legacy", counter=counter)
                t_exact = run_optimizer(env, kind, a, b, beam=args.beam, mode="exact", counter=counter)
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
