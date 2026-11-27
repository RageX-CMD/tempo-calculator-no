"""Cross-check fast feasibility / greedy allocation (Phase 0 baseline behaviour)."""

from __future__ import annotations

import itertools
import random

import pytest

from power_pack_optimizer import PackOption, _check_feasible_fast, _greedy_pack_allocation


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


def test_three_pack_heuristic_documents_false_positives():
    """Current >2-pack coverer can accept infeasible demand (Phase 3 will replace it)."""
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


def test_single_pack_type_current_conservative_margin():
    """1-pack fast check currently subtracts len(items) headroom (Phase 3 makes this exact)."""
    opts = _make_opts({"P0": [("a", 10)]})
    # Exact need is 3 packs; conservative margin with 1 item requires more headroom.
    # Implementation: total_packs_needed <= avail - len(needed_items) => 2.1 <= avail - 1 => avail >= 3.1
    # so avail=4 is needed for fast to say True for need=21.
    assert _check_feasible_fast({"a": 21}, {"P0": 3}, opts) is False
    assert _check_feasible_fast({"a": 21}, {"P0": 4}, opts) is True
    ok, alloc = _greedy_pack_allocation({"a": 21}, {"P0": 3}, opts)
    assert ok
    assert sum(alloc.values()) == 3
