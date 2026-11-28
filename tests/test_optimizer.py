"""Beam search and optimality checks (Phase 3)."""

from __future__ import annotations

from dataclasses import replace

import pytest

from tempo_calc.models import LevelRequirement, OptimizerInput, PackOption, PowerSystem
from tempo_calc.optimizer import optimize_pack_allocation
from tests.verify_solution import verify_solution

# Goldens regenerated with default beam_width=500 (see golden_scenarios.json).
_GOLDEN_BEAM500_TEMPO = {
    "kraft_3000_1500": 16578.0,
    "kraft_400_200": 5033.5,
}


def _tiny_system() -> tuple[PowerSystem, dict[str, list[PackOption]]]:
    system = PowerSystem(
        "alpha",
        "Alpha",
        [
            LevelRequirement(1, [{"ore": 10.0}], 100.0),
            LevelRequirement(2, [{"ore": 20.0}], 50.0),
            LevelRequirement(3, [{"ore": 40.0}], 25.0),
        ],
    )
    packs = {
        "P1": [PackOption("P1", "Ore x5", "ore", 5)],
    }
    return system, packs


def _exhaustive_tempo(inp: OptimizerInput) -> float:
    """Brute-force each level target (tiny synthetic)."""
    system = inp.systems[0]
    targets: list[tuple[float, dict[str, float]]] = [(0.0, {})]
    for lvl in system.levels:
        cost = dict(lvl.cost_options[0])
        gain = lvl.speed_gain
        new: list[tuple[float, dict[str, float]]] = []
        for tempo, acc in targets:
            new.append((tempo, acc))
            merged = {k: acc.get(k, 0.0) + v for k, v in cost.items()}
            new.append((tempo + gain, merged))
        targets = new
    best = 0.0
    for tempo, need in targets:
        if tempo <= best:
            continue
        ok = True
        for item, amount in need.items():
            avail = 0
            for ptype, count in inp.pack_inventory.items():
                for po in inp.pack_options[ptype]:
                    if po.item_type == item:
                        avail += count * po.item_count
            if amount > avail + 1e-9:
                ok = False
                break
        if ok:
            best = max(best, tempo)
    return best


def test_tiny_system_matches_exhaustive():
    system, packs = _tiny_system()
    inp = OptimizerInput(
        systems=(system,),
        current_levels={"alpha": 0},
        roster={},
        pack_inventory={"P1": 10},
        pack_options=packs,
        beam_width=5000,
    )
    exhaustive = _exhaustive_tempo(inp)
    _alloc, tempo, _summaries, _inv, meta = optimize_pack_allocation(optimizer_input=inp)
    assert tempo == pytest.approx(exhaustive)
    assert meta.optimality_label == "optimal (proven)"
    verify_solution(
        inp,
        allocation=_alloc,
        total_tempo=tempo,
        summaries=_summaries,
        inventory_used=_inv,
    )


def test_wider_beam_does_not_drop_below_default_golden_kraft_mixed(eu_optimizer):
    """Raising beam slightly (501 vs 500) must not reduce tempo on a real mixed-pack case."""
    systems, packs, _zero, make_input = eu_optimizer
    levels = {s.name: 0 for s in systems}
    inv = {"Kampfkraft Paket": 400, "Kampfkraft Paket 2": 200}
    for ptype in packs:
        inv.setdefault(ptype, 0)
    base_inp = make_input(pack_inventory=inv, pack_options=packs, levels=levels)
    _, tempo_hi, *_ = optimize_pack_allocation(optimizer_input=replace(base_inp, beam_width=501))
    golden = _GOLDEN_BEAM500_TEMPO["kraft_400_200"]
    assert tempo_hi >= golden - 1e-6
