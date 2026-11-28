"""Golden snapshots of optimize_pack_allocation against dbtempo.sql (Phase 0 baseline)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import power_pack_optimizer as opt
from tests.verify_against_sql import verify_against_raw_sql
from tests.verify_solution import verify_solution

FIXTURES = Path(__file__).resolve().parent / "fixtures"
GOLDEN = json.loads((FIXTURES / "golden_scenarios.json").read_text(encoding="utf-8"))

ZERO_LEVELS_BASE = {
    "amulette": 0,
    "schriftstein_1": 0,
    "schriftstein_2": 0,
    "schriftstein_3": 0,
    "schriftstein_4": 0,
    "schriftstein_5": 0,
    "teamarbeit": 0,
    "myoboku_balance": 0,
    "myoboku_control": 0,
    "myoboku_toad": 0,
    "myoboku_tai": 0,
    "myoboku_ninjutsu": 0,
    "veredelung_helm": 0,
    "veredelung_klinge": 0,
    "veredelung_ruestung": 0,
    "veredelung_schriftrolle": 0,
    "veredelung_kette": 0,
}

MID_LEVELS_BASE = {
    **ZERO_LEVELS_BASE,
    "amulette": 3,
    "schriftstein_1": 10,
    "schriftstein_2": 8,
    "schriftstein_3": 8,
    "schriftstein_4": 5,
    "schriftstein_5": 5,
    "veredelung_helm": 5,
    "veredelung_klinge": 5,
    "myoboku_balance": 2,
    "myoboku_control": 2,
}

CASE_INPUTS = {
    "zero_packs": {
        "packs": {"Kampfkraft Paket": 0, "Kampfkraft Paket 2": 0},
        "levels": "zero",
    },
    "kraft1_400": {
        "packs": {"Kampfkraft Paket": 400, "Kampfkraft Paket 2": 0},
        "levels": "zero",
    },
    "kraft2_400": {
        "packs": {"Kampfkraft Paket": 0, "Kampfkraft Paket 2": 400},
        "levels": "zero",
    },
    "kraft_400_200": {
        "packs": {"Kampfkraft Paket": 400, "Kampfkraft Paket 2": 200},
        "levels": "zero",
    },
    "kraft_60_40": {
        "packs": {"Kampfkraft Paket": 60, "Kampfkraft Paket 2": 40},
        "levels": "zero",
    },
    "kraft_90_30": {
        "packs": {"Kampfkraft Paket": 90, "Kampfkraft Paket 2": 30},
        "levels": "zero",
    },
    "kraft_60_40_loose": {
        "packs": {"Kampfkraft Paket": 60, "Kampfkraft Paket 2": 40},
        "levels": "zero",
        "items": {"training_potion": 200, "cave_key": 80},
    },
    "kraft_3000_1500": {
        "packs": {"Kampfkraft Paket": 3000, "Kampfkraft Paket 2": 1500},
        "levels": "zero",
    },
    "midgame_levels_400_100": {
        "packs": {"Kampfkraft Paket": 400, "Kampfkraft Paket 2": 100},
        "levels": "mid",
    },
    "mid_scarce_pack1_5_400": {
        # O4: legacy-only 2-pack feasibility loses 5 tempo here (3332 vs 3337).
        "packs": {"Kampfkraft Paket": 5, "Kampfkraft Paket 2": 400},
        "levels": "mid",
    },
    "teamarbeit_roster": {
        "packs": {"Kampfkraft Paket": 200, "Kampfkraft Paket 2": 0},
        "levels": "zero",
        "roster": {(1, 0): 3, (2, 0): 2, (3, 0): 1},
    },
    "loose_items": {
        "packs": {"Kampfkraft Paket": 50, "Kampfkraft Paket 2": 0},
        "levels": "zero",
        "items": {"training_potion": 500, "cave_key": 200, "amulet_stone": 20},
    },
    "custom_third_pack": {
        "packs": {"Kampfkraft Paket": 100, "Kampfkraft Paket 2": 50, "Custom Pack A": 80},
        "levels": "zero",
        "custom": True,
    },
}


def _levels_for(kind: str, systems) -> dict[str, int]:
    base = dict(MID_LEVELS_BASE if kind == "mid" else ZERO_LEVELS_BASE)
    for system in systems:
        base.setdefault(system.name, 0)
    return base


def _serialize(alloc, tempo, summaries, inv_used):
    allocation = [
        {"pack_type": pt, "description": desc, "count": count}
        for (pt, desc), count in sorted(alloc.items())
    ]
    ends = {
        name: {
            "start": summary.start_level,
            "end": summary.end_level,
            "speed_gained": summary.speed_gained,
            "system_name": summary.system_name,
        }
        for name, summary in sorted(summaries.items())
    }
    return {
        "total_tempo": tempo,
        "allocation": allocation,
        "summaries": ends,
        "inventory_used": {k: v for k, v in sorted((inv_used or {}).items())},
        "packs_used": sum(alloc.values()),
    }


@pytest.mark.parametrize("case", GOLDEN["cases"], ids=[c["id"] for c in GOLDEN["cases"]])
def test_golden_scenario(case, eu_optimizer, db_path):
    systems, packs, _zero, make_input = eu_optimizer
    spec = CASE_INPUTS[case["id"]]
    levels = _levels_for(spec["levels"], systems)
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

    opt_in = make_input(
        pack_inventory=inv,
        pack_options=pack_opts,
        levels=levels,
        roster=dict(spec.get("roster") or {}),
        item_inventory=spec.get("items") or {},
    )
    alloc, tempo, summaries, inv_used, _meta = opt.optimize_pack_allocation(optimizer_input=opt_in)
    got = _serialize(alloc, tempo, summaries, inv_used)

    assert got["total_tempo"] == pytest.approx(case["total_tempo"], abs=1e-6)
    assert got["packs_used"] == case["packs_used"]
    assert got["allocation"] == case["allocation"]
    assert got["inventory_used"] == case["inventory_used"]
    # Compare end levels / gains without requiring identical key order beyond JSON load
    assert got["summaries"] == case["summaries"]
    verify_solution(
        opt_in,
        allocation=alloc,
        total_tempo=tempo,
        summaries=summaries,
        inventory_used=inv_used,
    )
    verify_against_raw_sql(
        db_path,
        opt_in,
        allocation=alloc,
        total_tempo=tempo,
        summaries=summaries,
        inventory_used=inv_used,
    )
