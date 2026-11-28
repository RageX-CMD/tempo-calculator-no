#!/usr/bin/env python3
"""Profile one golden scenario with cProfile (top N by cumulative time).

Usage:
    python scripts/profile_golden.py kraft_3000_1500 [--beam 500] [--top 15] [--no-profile]

``--no-profile`` only measures wall time (cProfile adds ~2x overhead on the hot loop).
"""

from __future__ import annotations

import argparse
import cProfile
import io
import pstats
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import power_pack_optimizer as opt  # noqa: E402
from scripts.regenerate_golden_scenarios import _build_eu  # noqa: E402
from tempo_calc import feasibility  # noqa: E402
from tests.test_golden import CASE_INPUTS, _levels_for  # noqa: E402


def build_input(case_id: str, beam: int) -> opt.OptimizerInput:
    systems, packs, level_config, ta_costs = _build_eu()
    spec = CASE_INPUTS[case_id]
    pack_opts = packs
    if spec.get("custom"):
        pack_opts = {
            **packs,
            "Custom Pack A": [
                opt.PackOption("Custom Pack A", "Training Potion x25", "training_potion", 25),
                opt.PackOption("Custom Pack A", "Cave Key x20", "cave_key", 20),
                opt.PackOption("Custom Pack A", "Secret Scroll Fragments x15", "secret_scroll_fragment", 15),
            ],
        }
    inv = dict(spec["packs"])
    for ptype in pack_opts:
        inv.setdefault(ptype, 0)
    return opt.OptimizerInput(
        systems=tuple(systems),
        current_levels=_levels_for(spec["levels"], systems),
        roster=dict(spec.get("roster") or {}),
        pack_inventory=inv,
        pack_options=pack_opts,
        item_inventory=dict(spec.get("items") or {}),
        teamarbeit_costs=dict(ta_costs),
        teamarbeit_level_config=dict(level_config),
        beam_width=beam,
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("case", choices=sorted(CASE_INPUTS))
    parser.add_argument("--beam", type=int, default=500)
    parser.add_argument("--top", type=int, default=15)
    parser.add_argument("--no-profile", action="store_true")
    args = parser.parse_args()

    inp = build_input(args.case, args.beam)
    feasibility.reset_two_pack_stage3_hit_count()
    started = time.perf_counter()
    if args.no_profile:
        _alloc, tempo, _s, _inv, meta = opt.optimize_pack_allocation(optimizer_input=inp)
    else:
        prof = cProfile.Profile()
        prof.enable()
        _alloc, tempo, _s, _inv, meta = opt.optimize_pack_allocation(optimizer_input=inp)
        prof.disable()
    wall = time.perf_counter() - started

    print(f"case={args.case} beam={args.beam} tempo={tempo} label={meta.optimality_label!r}")
    print(f"wall={wall:.2f}s stage3_hits={feasibility.two_pack_stage3_hit_count()}")
    if not args.no_profile:
        buf = io.StringIO()
        pstats.Stats(prof, stream=buf).sort_stats("cumulative").print_stats(args.top)
        print(buf.getvalue())


if __name__ == "__main__":
    main()
