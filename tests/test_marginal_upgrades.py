"""Marginal-value hints: no division by zero when owned packs can't pay for an upgrade."""

from __future__ import annotations

from tempo_calc.models import (
    LevelRequirement,
    OptimizationMeta,
    OptimizerInput,
    PackOption,
    PowerSystem,
    UpgradeSummary,
)
from tempo_calc.optimizer import _compute_marginal_upgrades, format_allocation_summary


def _system(key: str, item: str) -> PowerSystem:
    return PowerSystem(
        key,
        key.title(),
        [
            LevelRequirement(1, [{item: 10.0}], 100.0),
            LevelRequirement(2, [{item: 20.0}], 50.0),
        ],
    )


def _input() -> OptimizerInput:
    systems = (_system("alpha", "ore"), _system("beta", "gem"), _system("gamma", "dust"))
    return OptimizerInput(
        systems=systems,
        current_levels={"alpha": 0, "beta": 0, "gamma": 0},
        roster={},
        pack_inventory={"P1": 3},
        pack_options={
            "P1": [PackOption("P1", "Ore x5", "ore", 5)],
            "P2": [PackOption("P2", "Gem x4", "gem", 4)],
        },
        item_inventory={},
        teamarbeit_costs={},
        teamarbeit_level_config={},
    )


def _summaries() -> dict[str, UpgradeSummary]:
    return {k: UpgradeSummary(k.title(), 0, 0, {}, 0.0) for k in ("alpha", "beta", "gamma")}


def test_marginal_hints_fall_back_and_never_explode():
    inp = _input()
    hints = _compute_marginal_upgrades(inp, _summaries(), {"ore": 5.0, "gem": 0.0, "dust": 0.0})
    by_key = {h.system_key: h for h in hints}

    assert by_key["alpha"].from_owned_packs
    assert by_key["alpha"].approx_packs == 2.0
    assert by_key["alpha"].tempo_per_pack == 50.0

    assert not by_key["beta"].from_owned_packs
    assert by_key["beta"].approx_packs == 2.5
    assert by_key["beta"].tempo_per_pack == 40.0

    assert by_key["gamma"].approx_packs == 0.0
    assert by_key["gamma"].tempo_per_pack is None

    # owned-pack hints first, unobtainable last
    assert [h.system_key for h in hints] == ["alpha", "beta", "gamma"]


def test_marginal_text_has_no_absurd_ratios():
    inp = _input()
    hints = _compute_marginal_upgrades(inp, _summaries(), {"ore": 5.0})
    meta = OptimizationMeta(
        optimality_label="test",
        beam_width=1,
        beam_truncated=False,
        feasibility_heuristic=False,
        elapsed_seconds=0.0,
        marginal_upgrades=hints,
    )
    done = {"alpha": UpgradeSummary("Alpha", 0, 1, {"ore": 10.0}, 100.0)}
    text = format_allocation_summary({("P1", "Ore x5"): 2}, done, 100.0, "T", 3, None, meta)
    assert "50.00 tempo/pack" in text
    assert "not in your packs" in text
    assert "no pack contains the needed items" in text
    assert "e+" not in text and "000000000" not in text
