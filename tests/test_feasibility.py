"""Cross-check fast feasibility / greedy allocation (Phase 0 baseline behaviour)."""

from __future__ import annotations

import itertools
import random

import pytest

from power_pack_optimizer import (
    PackOption,
    _check_feasible_fast,
    _feasibility_uses_heuristic,
    _greedy_pack_allocation,
)


def _brute_feasible(
    items_needed: dict[str, float],
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
) -> bool:
    """Exact: try all ways to assign each pack to one of its reward options."""
    needed = {k: float(v) for k, v in items_needed.items() if v > 0}
    if not needed:
        return True

    units: list[list[PackOption]] = []
    for ptype, count in pack_inventory.items():
        if count <= 0:
            continue
        opts = pack_type_options.get(ptype) or []
        if not opts:
            continue
        for _ in range(count):
            units.append(opts)

    if not units:
        return False
    if len(units) > 8:
        pytest.skip("brute force too large")

    for choices in itertools.product(*[range(len(opts)) for opts in units]):
        got: dict[str, float] = {}
        for unit_opts, idx in zip(units, choices, strict=True):
            option = unit_opts[idx]
            got[option.item_type] = got.get(option.item_type, 0.0) + option.item_count
        if all(got.get(item, 0.0) + 1e-9 >= need for item, need in needed.items()):
            return True
    return False


def _make_opts(spec: dict[str, list[tuple[str, int]]]) -> dict[str, list[PackOption]]:
    out: dict[str, list[PackOption]] = {}
    for ptype, rewards in spec.items():
        out[ptype] = [PackOption(ptype, f"{item} x{count}", item, count) for item, count in rewards]
    return out


@pytest.mark.parametrize("n_types", [1, 2])
def test_feasible_implies_greedy_succeeds_for_exact_solvers(n_types: int):
    """1-/2-pack solvers: whenever fast says True, greedy must produce a covering."""
    rng = random.Random(42 + n_types)
    items = ["training_potion", "cave_key", "secret_scroll_fragment"][: max(1, n_types)]
    for _ in range(50):
        pack_spec = {
            f"P{i}": [(item, rng.choice([5, 10, 15, 20, 25])) for item in items] for i in range(n_types)
        }
        opts = _make_opts(pack_spec)
        inv = {f"P{i}": rng.randint(0, 5) for i in range(n_types)}
        need = {item: float(rng.randint(0, 50)) for item in items}
        need = {k: v for k, v in need.items() if v > 0}
        if not need:
            continue
        fast = _check_feasible_fast(need, inv, opts)
        ok, alloc = _greedy_pack_allocation(need, inv, opts)
        if fast:
            assert ok, f"fast said feasible but greedy failed: need={need} inv={inv}"
            used: dict[str, int] = {}
            for (ptype, _desc), count in alloc.items():
                used[ptype] = used.get(ptype, 0) + count
            for ptype, count in used.items():
                assert count <= inv.get(ptype, 0)


@pytest.mark.parametrize("n_types", [1, 2])
def test_fast_true_implies_brute_for_one_and_two_pack_types(n_types: int):
    """No false positives from the 1-/2-pack continuous check on small instances."""
    rng = random.Random(99 + n_types)
    items = ["a", "b"][:n_types]
    for _ in range(30):
        pack_spec = {
            f"P{i}": [(item, rng.choice([5, 10, 20])) for item in items] for i in range(n_types)
        }
        opts = _make_opts(pack_spec)
        inv = {f"P{i}": rng.randint(0, 3) for i in range(n_types)}
        if sum(inv.values()) == 0 or sum(inv.values()) > 8:
            continue
        need = {item: float(rng.randint(1, 25)) for item in items}
        if not _check_feasible_fast(need, inv, opts):
            continue
        assert _brute_feasible(need, inv, opts), f"false positive: need={need} inv={inv}"


def test_three_pack_infeasible_rejected():
    """3-pack demand that needs more packs than available must be infeasible."""
    opts = _make_opts(
        {
            "A": [("potion", 25), ("key", 20)],
            "B": [("potion", 25), ("key", 20)],
            "C": [("potion", 25), ("key", 20)],
        }
    )
    # Needs 4 potion packs + 5 key packs = 9, only 5 available.
    need = {"potion": 100.0, "key": 100.0}
    inv = {"A": 2, "B": 2, "C": 1}
    # Baseline after earlier fix should reject this; keep the assertion as documentation.
    assert _check_feasible_fast(need, inv, opts) is False
    ok, _alloc = _greedy_pack_allocation(need, inv, opts)
    assert ok is False


def test_two_pack_large_budget_no_false_negative():
    """Large 2-pool inventories must not reject a known-feasible integer cover (stage 1/3)."""
    opts = _make_opts(
        {
            "A": [("X", 10), ("Y", 10)],
            "B": [("X", 10), ("Y", 1)],
        }
    )
    inv = {"A": 400, "B": 200}
    for need in ({"Y": 5.0, "X": 10.0}, {"X": 10.0, "Y": 5.0}):
        flag: list[bool] = [False]
        assert _check_feasible_fast(need, inv, opts, heuristic_used=flag), f"fast failed need={need}"
        assert flag[0] is False
        ok, alloc = _greedy_pack_allocation(need, inv, opts)
        assert ok, f"greedy failed need={need}"
        got: dict[str, float] = {}
        for (ptype, desc), count in alloc.items():
            for opt in opts[ptype]:
                if opt.description == desc:
                    got[opt.item_type] = got.get(opt.item_type, 0.0) + count * opt.item_count
        for item, amount in need.items():
            assert got.get(item, 0.0) + 1e-9 >= amount, f"cover failed {need} alloc={alloc}"


def test_two_pack_repair_dict_order_regression():
    """Regression: old water-fill+repair returned False when Y preceded X in dict order."""
    opts = _make_opts(
        {
            "A": [("X", 10), ("Y", 10)],
            "B": [("X", 10), ("Y", 1)],
        }
    )
    inv = {"A": 1, "B": 1}
    for need in ({"Y": 5.0, "X": 10.0}, {"X": 10.0, "Y": 5.0}):
        assert _check_feasible_fast(need, inv, opts), f"fast failed need={need}"
        ok, alloc = _greedy_pack_allocation(need, inv, opts)
        assert ok, f"greedy failed need={need}"
        got: dict[str, float] = {}
        for (ptype, desc), count in alloc.items():
            for opt in opts[ptype]:
                if opt.description == desc:
                    got[opt.item_type] = got.get(opt.item_type, 0.0) + count * opt.item_count
        for item, amount in need.items():
            assert got.get(item, 0.0) + 1e-9 >= amount, f"cover failed {need} alloc={alloc}"


def test_single_pack_type_exact_integer():
    """1-pack fast check uses sum(ceil(need/y)) <= avail (exact for integer packs)."""
    opts = _make_opts({"P0": [("a", 10)]})
    assert _check_feasible_fast({"a": 21}, {"P0": 3}, opts) is True
    assert _check_feasible_fast({"a": 21}, {"P0": 2}, opts) is False
    ok, alloc = _greedy_pack_allocation({"a": 21}, {"P0": 3}, opts)
    assert ok
    assert sum(alloc.values()) == 3


@pytest.mark.parametrize("n_types", [1, 2, 3])
def test_fast_feasible_iff_greedy_succeeds(n_types: int):
    """Invariant: _check_feasible_fast matches _greedy_pack_allocation on random small cases."""
    rng = random.Random(7 + n_types)
    items = ["training_potion", "cave_key", "secret_scroll_fragment"][: max(1, n_types)]
    for _ in range(40):
        pack_spec = {
            f"P{i}": [(item, rng.choice([5, 10, 15, 20, 25])) for item in items] for i in range(n_types)
        }
        opts = _make_opts(pack_spec)
        inv = {f"P{i}": rng.randint(0, 4) for i in range(n_types)}
        if sum(inv.values()) == 0:
            continue
        need = {item: float(rng.randint(0, 40)) for item in items}
        need = {k: v for k, v in need.items() if v > 0}
        if not need:
            continue
        fast = _check_feasible_fast(need, inv, opts)
        ok, _alloc = _greedy_pack_allocation(need, inv, opts)
        assert fast == ok, f"mismatch need={need} inv={inv} fast={fast} greedy={ok}"


def test_two_pack_fast_matches_greedy_on_small_instances():
    """Fast check and greedy share the same 2-pool integer allocator (must agree)."""
    rng = random.Random(123)
    items = ["a", "b", "c"]
    for _ in range(30):
        pack_spec = {f"P{i}": [(item, rng.choice([5, 10, 20])) for item in items] for i in range(2)}
        opts = _make_opts(pack_spec)
        inv = {f"P{i}": rng.randint(0, 3) for i in range(2)}
        if sum(inv.values()) == 0 or sum(inv.values()) > 8:
            continue
        need = {item: float(rng.randint(1, 30)) for item in items}
        fast = _check_feasible_fast(need, inv, opts)
        ok, _alloc = _greedy_pack_allocation(need, inv, opts)
        assert fast == ok, f"2-pack fast vs greedy need={need} inv={inv}"


@pytest.mark.parametrize("n_types", [2])
def test_two_pack_fast_implies_brute_when_one_reward_per_item(n_types: int):
    """When each pack type offers one option per item, fast must not beat brute (no false positives)."""
    rng = random.Random(88)
    items = ["a", "b"][:n_types]
    for _ in range(25):
        pack_spec = {
            f"P{i}": [(item, rng.choice([5, 10, 20])) for item in items] for i in range(n_types)
        }
        opts = _make_opts(pack_spec)
        inv = {f"P{i}": rng.randint(0, 3) for i in range(n_types)}
        if sum(inv.values()) == 0 or sum(inv.values()) > 8:
            continue
        need = {item: float(rng.randint(1, 25)) for item in items}
        if not _check_feasible_fast(need, inv, opts):
            continue
        assert _brute_feasible(need, inv, opts), f"false positive need={need} inv={inv}"


_ASYMMETRIC_YIELDS = [1, 3, 5, 10, 13, 15, 25]


@pytest.mark.parametrize("n_types", [1, 2, 3])
@pytest.mark.parametrize("seed", [0, 1, 7, 42, 99, 1337])
def test_brute_true_implies_fast(n_types: int, seed: int):
    """Whenever brute assignment succeeds, fast feasibility must agree (no false negatives)."""
    rng = random.Random(seed * 17 + n_types)
    items = ["training_potion", "cave_key", "secret_scroll_fragment"][: max(1, n_types)]
    checked = 0
    for _ in range(80):
        pack_spec = {
            f"P{i}": [(item, rng.choice(_ASYMMETRIC_YIELDS)) for item in items] for i in range(n_types)
        }
        opts = _make_opts(pack_spec)
        inv = {f"P{i}": rng.randint(0, 3) for i in range(n_types)}
        if sum(inv.values()) == 0 or sum(inv.values()) > 8:
            continue
        need = {item: float(rng.randint(1, 40)) for item in items}
        if not _brute_feasible(need, inv, opts):
            continue
        checked += 1
        assert _check_feasible_fast(need, inv, opts), (
            f"false negative n_types={n_types} seed={seed} need={need} inv={inv}"
        )
    assert checked > 0, f"no brute-feasible instances sampled for n_types={n_types} seed={seed}"


def _three_pack_opts() -> dict[str, list[PackOption]]:
    return {
        "PA": [PackOption("PA", "A x10", "a", 10)],
        "PB": [PackOption("PB", "B x10", "b", 10)],
        "PC": [PackOption("PC", "C x10", "c", 10)],
    }


def test_three_pack_brute_feasibility_does_not_set_heuristic_flag():
    opts = _three_pack_opts()
    inv = {"PA": 5, "PB": 5, "PC": 4}
    flag: list[bool] = [False]
    assert _check_feasible_fast({"a": 20.0}, inv, opts, heuristic_used=flag) is True
    assert flag[0] is False
    assert _feasibility_uses_heuristic(inv, opts) is False


def test_three_pack_exact_does_not_set_heuristic_flag():
    """3+ covers are exact (Hall / branch-and-bound), including inventories above 14 packs."""
    opts = _three_pack_opts()
    inv = {"PA": 5, "PB": 5, "PC": 5}
    flag: list[bool] = [False]
    assert _check_feasible_fast({"a": 30.0, "b": 30.0, "c": 30.0}, inv, opts, heuristic_used=flag) is True
    assert flag[0] is False
    assert _feasibility_uses_heuristic(inv, opts) is False


def test_large_budget_frontier_covers_scaled_counterexample():
    """Budgets above the old 96-cap still cover the asymmetric Y/X instance (and 100 copies)."""
    opts = _make_opts({"A": [("X", 10), ("Y", 10)], "B": [("X", 10), ("Y", 1)]})
    for copies in (1, 100):
        need = {"Y": 5.0 * copies, "X": 10.0 * copies}
        inv = {"A": copies, "B": copies}
        assert _check_feasible_fast(need, inv, opts) is True
        ok, alloc = _greedy_pack_allocation(need, inv, opts)
        assert ok
        got = {"X": 0, "Y": 0}
        for (ptype, _desc), count in alloc.items():
            for opt in opts[ptype]:
                if opt.description == _desc or opt.item_type in need:
                    # description is "X x10" style from _make_opts
                    got[opt.item_type] = got.get(opt.item_type, 0) + opt.item_count * count
        # Recount properly
        got = {}
        for (ptype, desc), count in alloc.items():
            for opt in opts[ptype]:
                if opt.description == desc:
                    got[opt.item_type] = got.get(opt.item_type, 0) + opt.item_count * count
        assert got.get("X", 0) + 1e-6 >= need["X"]
        assert got.get("Y", 0) + 1e-6 >= need["Y"]
