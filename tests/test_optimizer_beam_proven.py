"""Optimizer beam pruning and optimality labelling (review P1#3)."""

from __future__ import annotations

import pytest

from tempo_calc.models import LevelRequirement, OptimizerInput, PackOption, PowerSystem, UpgradeSummary
from tempo_calc.optimizer import _beam_prune, _format_optimality_label, optimize_pack_allocation


def _synthetic_states(count: int) -> dict[tuple[float, ...], tuple[float, dict[str, UpgradeSummary]]]:
    states: dict[tuple[float, ...], tuple[float, dict[str, UpgradeSummary]]] = {}
    for i in range(count):
        key = (float(i), float(i + 1))
        states[key] = (float(i), {})
    return states


@pytest.mark.parametrize(
    ("beam_truncated", "feasibility_heuristic", "expected"),
    [
        (True, False, "best found (beam 500)"),
        (False, True, "best found (heuristic feasibility)"),
        (True, True, "best found (beam 500, heuristic feasibility)"),
        (False, False, "best found"),
    ],
)
def test_optimality_label_reasons(beam_truncated: bool, feasibility_heuristic: bool, expected: str) -> None:
    label = _format_optimality_label(
        beam=500,
        proven=False,
        beam_truncated=beam_truncated,
        feasibility_heuristic=feasibility_heuristic,
    )
    assert label == expected


def test_beam_prune_prefilter_sets_truncated():
    """Dropping states before Pareto prune must count as beam truncation."""
    beam = 4
    n_states = beam * 25 + 10
    states = _synthetic_states(n_states)
    stock = [0.0, 0.0]
    yields = [10.0, 10.0]
    _, truncated = _beam_prune(states, beam, stock, yields)
    assert truncated is True


def test_prefilter_prevents_optimal_proven_label():
    """Pre-filter alone must not allow 'optimal (proven)' even if the final cut fits in beam."""
    levels = [
        LevelRequirement(i, [{"ore": float(i)}], float(i))
        for i in range(1, 121)
    ]
    system = PowerSystem("wide", "Wide", levels)
    packs = {"P1": [PackOption("P1", "Ore x1", "ore", 1)]}
    inp = OptimizerInput(
        systems=(system,),
        current_levels={"wide": 0},
        roster={},
        pack_inventory={"P1": 500},
        pack_options=packs,
        beam_width=4,
    )
    _, _tempo, _summaries, _inv, meta = optimize_pack_allocation(optimizer_input=inp)
    assert meta.beam_truncated is True
    assert meta.optimality_label != "optimal (proven)"


def test_pareto_survivors_is_exact_pareto_set():
    """Regression: the old prune kept dominated states when an ``if/elif`` short-circuited."""
    import random

    from tempo_calc.optimizer import _pareto_survivors

    rng = random.Random(5)
    for _ in range(200):
        dims = rng.randint(1, 6)
        states = {}
        for _ in range(rng.randint(1, 200)):
            key = tuple(float(rng.choice([0, 5, 10, 12.5, 20, rng.randint(0, 60)])) for _ in range(dims))
            states[key] = (float(rng.randint(0, 30)) + rng.choice([0.0, 0.5]), {})

        def dominates(a, b, states=states):
            return (
                a != b
                and states[a][0] + 1e-9 >= states[b][0]
                and all(x <= y + 1e-9 for x, y in zip(a, b, strict=True))
            )

        kept = _pareto_survivors(states)
        for k in kept:
            assert not any(dominates(o, k) for o in kept)
        for k in states:
            if k not in kept:
                assert any(dominates(o, k) for o in kept)
