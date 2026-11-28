"""Regression tests for the independent solution verifier (P1#5)."""

from __future__ import annotations

import pytest

from tempo_calc.models import LevelRequirement, OptimizerInput, PackOption, PowerSystem, UpgradeSummary

from tests.verify_solution import verify_solution


def test_verify_solution_catches_tempo_mismatch():
    system = PowerSystem("s", "S", [LevelRequirement(1, [{"ore": 1.0}], 10.0)])
    inp = OptimizerInput(
        systems=(system,),
        current_levels={"s": 0},
        roster={},
        pack_inventory={"P": 1},
        pack_options={"P": [PackOption("P", "Ore", "ore", 1)]},
    )
    summary = UpgradeSummary("S", 0, 1, {"ore": 1.0}, 10.0)
    with pytest.raises(AssertionError, match="total_tempo"):
        verify_solution(
            inp,
            allocation={("P", "Ore"): 1},
            total_tempo=99.0,
            summaries={"s": summary},
            inventory_used={},
        )


def test_verify_solution_accepts_consistent_tiny_result():
    system = PowerSystem("s", "S", [LevelRequirement(1, [{"ore": 2.0}], 5.0)])
    inp = OptimizerInput(
        systems=(system,),
        current_levels={"s": 0},
        roster={},
        pack_inventory={"P": 2},
        pack_options={"P": [PackOption("P", "Ore x2", "ore", 2)]},
    )
    summary = UpgradeSummary("S", 0, 1, {"ore": 2.0}, 5.0)
    verify_solution(
        inp,
        allocation={("P", "Ore x2"): 1},
        total_tempo=5.0,
        summaries={"s": summary},
        inventory_used={},
    )
