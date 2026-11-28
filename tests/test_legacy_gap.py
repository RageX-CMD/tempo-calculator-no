"""O4: a production inventory where the old legacy 2-pack check costs real tempo."""

from __future__ import annotations

from tests.legacy_feasibility import FeasibilityCounter, run_optimizer


def test_exact_feasibility_beats_legacy_when_pack1_is_scarce(loaded_eu):
    counter = FeasibilityCounter()
    legacy = run_optimizer(loaded_eu, "mid", 5, 400, beam=500, mode="legacy", counter=counter)
    exact = run_optimizer(loaded_eu, "mid", 5, 400, beam=500, mode="exact", counter=counter)
    assert counter.false_negatives > 0
    assert exact == 3337.0
    assert legacy == 3332.0
