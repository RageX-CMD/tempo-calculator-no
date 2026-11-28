"""Regression tests for the independent solution verifier (P1#5)."""

from __future__ import annotations

import pytest

from tempo_calc.models import (
    EU_TEAMARBEIT_LEVEL_CONFIG,
    LevelRequirement,
    OptimizerInput,
    PackOption,
    PowerSystem,
    UpgradeSummary,
)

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


def test_verify_solution_rejects_wrong_start_level():
    system = PowerSystem("s", "S", [LevelRequirement(1, [{"ore": 1.0}], 10.0)])
    inp = OptimizerInput(
        systems=(system,),
        current_levels={"s": 0},
        roster={},
        pack_inventory={"P": 1},
        pack_options={"P": [PackOption("P", "Ore", "ore", 1)]},
    )
    summary = UpgradeSummary("S", 1, 1, {}, 0.0)
    with pytest.raises(AssertionError, match="start_level"):
        verify_solution(
            inp,
            allocation={},
            total_tempo=0.0,
            summaries={"s": summary},
            inventory_used={},
        )


def test_verify_solution_accepts_alternative_cost_path():
    system = PowerSystem(
        "gems",
        "Gems",
        [
            LevelRequirement(1, [{"ruby": 3.0}, {"sapphire": 2.0}], 1.0),
            LevelRequirement(2, [{"ruby": 1.0}, {"sapphire": 4.0}], 1.0),
        ],
    )
    inp = OptimizerInput(
        systems=(system,),
        current_levels={"gems": 0},
        roster={},
        pack_inventory={"P": 10},
        pack_options={"P": [PackOption("P", "ruby", "ruby", 1), PackOption("P", "sapph", "sapphire", 1)]},
    )
    # Path: level 1 via sapphire (2), level 2 via ruby (1).
    summary = UpgradeSummary("Gems", 0, 2, {"ruby": 1.0, "sapphire": 2.0}, 2.0)
    verify_solution(
        inp,
        allocation={("P", "ruby"): 1, ("P", "sapph"): 2},
        total_tempo=2.0,
        summaries={"gems": summary},
        inventory_used={},
    )


def test_verify_solution_rejects_unknown_summary_key():
    system = PowerSystem("s", "S", [LevelRequirement(1, [{"ore": 1.0}], 10.0)])
    inp = OptimizerInput(
        systems=(system,),
        current_levels={"s": 0},
        roster={},
        pack_inventory={},
        pack_options={},
    )
    summary = UpgradeSummary("Ghost", 0, 1, {}, 1.0)
    with pytest.raises(AssertionError, match="unknown system"):
        verify_solution(
            inp,
            allocation={},
            total_tempo=1.0,
            summaries={"missing_system": summary},
            inventory_used={},
        )


def test_verify_solution_rejects_end_before_start():
    system = PowerSystem("s", "S", [LevelRequirement(1, [{"ore": 1.0}], 10.0)])
    inp = OptimizerInput(
        systems=(system,),
        current_levels={"s": 2},
        roster={},
        pack_inventory={},
        pack_options={},
    )
    summary = UpgradeSummary("S", 2, 1, {}, 0.0)
    with pytest.raises(AssertionError, match="end_level"):
        verify_solution(
            inp,
            allocation={},
            total_tempo=0.0,
            summaries={"s": summary},
            inventory_used={},
        )


def test_verify_solution_checks_teamarbeit_from_roster_steps():
    ta = PowerSystem("teamarbeit", "Teamwork", [])
    inp = OptimizerInput(
        systems=(ta,),
        current_levels={"teamarbeit": 0},
        roster={(1, 0): 1},
        pack_inventory={"P": 5},
        pack_options={"P": [PackOption("P", "Training", "training_potion", 10)]},
        teamarbeit_costs={1: 5, 2: 8},
        teamarbeit_level_config=dict(EU_TEAMARBEIT_LEVEL_CONFIG),
    )
    # One unit buys steps through level 1 step 4 -> gain 22, cost 4*5=20 potions.
    summary = UpgradeSummary("Teamwork", 0, 0, {"training_potion": 20.0}, 22.0)
    verify_solution(
        inp,
        allocation={("P", "Training"): 2},
        total_tempo=22.0,
        summaries={"teamarbeit": summary},
        inventory_used={},
    )
