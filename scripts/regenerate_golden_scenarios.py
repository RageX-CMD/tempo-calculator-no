#!/usr/bin/env python3
"""Regenerate tests/fixtures/golden_scenarios.json from CASE_INPUTS in test_golden."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))

import power_pack_optimizer as opt  # noqa: E402
from tempo_calc.teamarbeit import load_teamarbeit_costs_from_bundled_csv  # noqa: E402
from tests.test_golden import CASE_INPUTS, _levels_for, _serialize  # noqa: E402


def _build_eu():
    systems, packs, teamarbeit_level_config = opt._load_from_sqlite(REPO / "dbtempo.sql")
    systems = opt._expand_schriftstein_systems(systems)
    systems = opt._localize_power_systems(systems)
    packs = opt._localize_pack_options(packs)
    teamarbeit_costs = load_teamarbeit_costs_from_bundled_csv()
    return systems, packs, teamarbeit_level_config, teamarbeit_costs


def _run_case(case_id: str, systems, packs, teamarbeit_level_config, teamarbeit_costs):
    spec = CASE_INPUTS[case_id]
    levels = _levels_for(spec["levels"], systems)
    pack_opts = packs
    if spec.get("custom"):
        pack_opts = {
            **packs,
            "Custom Pack A": [
                opt.PackOption("Custom Pack A", "Training Potion x25", "training_potion", 25),
                opt.PackOption("Custom Pack A", "Cave Key x20", "cave_key", 20),
                opt.PackOption(
                    "Custom Pack A", "Secret Scroll Fragments x15", "secret_scroll_fragment", 15
                ),
            ],
        }
    inv = dict(spec["packs"])
    for ptype in pack_opts:
        inv.setdefault(ptype, 0)
    opt_in = opt.OptimizerInput(
        systems=tuple(systems),
        current_levels=dict(levels),
        roster=dict(spec.get("roster") or {}),
        pack_inventory=inv,
        pack_options=pack_opts,
        item_inventory=dict(spec.get("items") or {}),
        teamarbeit_costs=dict(teamarbeit_costs),
        teamarbeit_level_config=dict(teamarbeit_level_config),
    )
    alloc, tempo, summaries, inv_used, _meta = opt.optimize_pack_allocation(optimizer_input=opt_in)
    got = _serialize(alloc, tempo, summaries, inv_used)
    got["id"] = case_id
    return got


def main() -> None:
    systems, packs, teamarbeit_level_config, teamarbeit_costs = _build_eu()
    cases = []
    for case_id in CASE_INPUTS:
        print("running", case_id, flush=True)
        cases.append(_run_case(case_id, systems, packs, teamarbeit_level_config, teamarbeit_costs))
    out = REPO / "tests" / "fixtures" / "golden_scenarios.json"
    out.write_text(
        json.dumps({"version": 1, "cases": cases}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print("wrote", out)


if __name__ == "__main__":
    main()

