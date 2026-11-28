"""Exact feasibility solvers (pooled 2-pack DP, Hall + BnB for 3+) vs an independent ILP reference."""

from __future__ import annotations

import itertools
import math
import random

import pytest

from tempo_calc.feasibility import (
    _allocate_many_pack_types_exact,
    _build_yield_cache,
    _check_feasible_fast,
    _greedy_pack_allocation,
    _hall_feasible,
)
from tempo_calc.models import PackOption


def _make_opts(spec: dict[str, list[tuple[str, int]]]) -> dict[str, list[PackOption]]:
    return {p: [PackOption(p, f"{item} x{count}", item, count) for item, count in r] for p, r in spec.items()}


def _yield(opts: dict[str, list[PackOption]], ptype: str, item: str) -> int:
    return max([o.item_count for o in opts[ptype] if o.item_type == item] or [0])


def _reference_feasible(need: dict[str, float], inv: dict[str, int], opts: dict[str, list[PackOption]]) -> bool:
    """Enumerate per-item pack-count vectors, then search for a joint assignment (small sizes only)."""
    types = [t for t in inv if inv[t] > 0 and opts.get(t)]
    per_item: list[list[dict[str, int]]] = []
    for item, amount in need.items():
        srcs = [t for t in types if _yield(opts, t, item) > 0]
        if not srcs:
            return False
        ranges = [range(min(inv[t], math.ceil(amount / _yield(opts, t, item))) + 1) for t in srcs]
        vecs = [
            dict(zip(srcs, xs, strict=True))
            for xs in itertools.product(*ranges)
            if sum(x * _yield(opts, t, item) for x, t in zip(xs, srcs, strict=True)) >= amount - 1e-9
        ]
        if not vecs:
            return False
        per_item.append(vecs)

    def rec(k: int, left: dict[str, int]) -> bool:
        if k == len(per_item):
            return True
        for vec in per_item[k]:
            if all(left[t] >= x for t, x in vec.items()):
                nxt = dict(left)
                for t, x in vec.items():
                    nxt[t] -= x
                if rec(k + 1, nxt):
                    return True
        return False

    return rec(0, {t: inv[t] for t in types})


def _assert_valid_cover(need, inv, opts, alloc) -> None:
    got: dict[str, float] = {}
    used: dict[str, int] = {}
    for (ptype, desc), count in alloc.items():
        used[ptype] = used.get(ptype, 0) + count
        option = next(o for o in opts[ptype] if o.description == desc)
        got[option.item_type] = got.get(option.item_type, 0.0) + count * option.item_count
    for ptype, count in used.items():
        assert count <= inv[ptype], f"overdraw {ptype}: {count} > {inv[ptype]}"
    for item, amount in need.items():
        assert got.get(item, 0.0) + 1e-9 >= amount, f"under-cover {item}: {got.get(item)} < {amount}"


_YIELDS = [1, 2, 3, 5, 10, 12, 13, 15, 20, 25]


@pytest.mark.parametrize("n_types", [2, 3, 4])
@pytest.mark.parametrize("seed", [0, 1, 2])
def test_exact_matches_reference_ilp(n_types: int, seed: int) -> None:
    """No false positives and no false negatives, incl. mixed equal/unequal yields."""
    rng = random.Random(1000 * seed + n_types)
    for _ in range(150):
        items = [f"i{j}" for j in range(rng.randint(1, 4))]
        spec = {
            f"P{t}": [
                (item, rng.choice(_YIELDS) if rng.random() < 0.5 else 10) for item in items if rng.random() < 0.8
            ]
            for t in range(n_types)
        }
        opts = _make_opts(spec)
        inv = {f"P{t}": rng.randint(0, 6) for t in range(n_types)}
        need = {item: float(rng.randint(1, 45)) for item in items}
        flag: list[bool] = [False]
        fast = _check_feasible_fast(need, inv, opts, heuristic_used=flag)
        assert flag[0] is False
        assert fast == _reference_feasible(need, inv, opts), f"need={need} inv={inv} spec={spec}"
        ok, alloc = _greedy_pack_allocation(need, inv, opts)
        assert ok == fast
        if ok:
            _assert_valid_cover(need, inv, opts, alloc)


def test_two_pack_pooled_large_budget_exact_boundary() -> None:
    """Equal-yield items pool across both packs: feasible exactly at A+B, not one pack less."""
    opts = _make_opts(
        {
            "A": [("cave_key", 20), ("scroll", 15)],
            "B": [("cave_key", 20), ("scroll", 13)],
        }
    )
    need = {"cave_key": 20.0 * 3700, "scroll": 15.0 * 30}  # 3700 pooled + 30 scroll packs on A
    assert _check_feasible_fast(need, {"A": 2300, "B": 1430}, opts)
    assert not _check_feasible_fast(need, {"A": 2300, "B": 1429}, opts)
    ok, alloc = _greedy_pack_allocation(need, {"A": 2300, "B": 1430}, opts)
    assert ok
    _assert_valid_cover(need, {"A": 2300, "B": 1430}, opts, alloc)


def test_many_pack_large_inventory_allocation_valid() -> None:
    """3 pack types, thousands of packs: exact, flag-free and a valid concrete allocation."""
    opts = _make_opts(
        {
            "A": [("x", 20), ("s", 15), ("t", 12)],
            "B": [("x", 20), ("s", 13), ("t", 10)],
            "C": [("x", 20), ("s", 15), ("u", 5)],
        }
    )
    inv = {"A": 1000, "B": 800, "C": 300}
    need = {"x": 20.0 * 1900, "s": 15.0 * 80, "t": 12.0 * 40, "u": 5.0 * 50}
    flag: list[bool] = [False]
    feasible = _check_feasible_fast(need, inv, opts, heuristic_used=flag)
    assert flag[0] is False
    ok, alloc = _greedy_pack_allocation(need, inv, opts)
    assert ok == feasible
    if ok:
        _assert_valid_cover(need, inv, opts, alloc)
    status, _ = _allocate_many_pack_types_exact(
        need, inv, opts, yield_cache=_build_yield_cache(opts), build_allocation=False
    )
    assert status is feasible


def test_hall_condition_detects_subset_overload() -> None:
    # Items needing {A} 3 and {A,B} 4 with caps A=3, B=3: fine; A=2: {A} subset overloaded.
    assert _hall_feasible([3, 3], {0b01: 3, 0b11: 3}, 2)
    assert not _hall_feasible([2, 9], {0b01: 3, 0b11: 1}, 2)
    assert not _hall_feasible([3, 3], {0b01: 3, 0b11: 4}, 2)
