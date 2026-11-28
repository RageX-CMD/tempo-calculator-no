from __future__ import annotations

import itertools
import logging
import math

from tempo_calc.models import PackOption
from tempo_calc.settings import _pack_relevant_items_needed

_LOG = logging.getLogger(__name__)

_TWO_PACK_STAGE3_HITS = 0
_TWO_PACK_DP_GAP_MEMO: dict[tuple[object, ...], tuple[bool, list]] = {}

_FEASIBILITY_HEURISTIC_PACK_LIMIT = 14


def _feasibility_uses_heuristic(
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
) -> bool:
    """True when 3+ pack types use the greedy coverer instead of brute force."""
    usable = _usable_pack_inventory(pack_inventory, pack_type_options)
    if len(usable) <= 2:
        return False
    return sum(usable.values()) > _FEASIBILITY_HEURISTIC_PACK_LIMIT


def _build_yield_cache(
    pack_type_options: dict[str, list[PackOption]],
) -> dict[tuple[str, str], tuple[float, str]]:
    cache: dict[tuple[str, str], tuple[float, str]] = {}
    for ptype, opts in pack_type_options.items():
        for opt in opts:
            cache[(ptype, opt.item_type)] = (float(opt.item_count), opt.description)
    return cache


def _cached_item_yield(
    yield_cache: dict[tuple[str, str], tuple[float, str]] | None,
    pack_type_options: dict[str, list[PackOption]],
    ptype: str,
    item: str,
) -> tuple[float, str]:
    if yield_cache is not None:
        return yield_cache.get((ptype, item), (0.0, ""))
    return _item_yield(pack_type_options, ptype, item)


def _usable_pack_inventory(
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
) -> dict[str, int]:
    """EN: Keep only pack types that have a positive count and known rewards.

    Zero-count extra packs must not change the optimizer (the 1-/2-pack solver is exact;
    the old >2-pack fallback was wrong).

    DE: Behält nur Paketarten mit Stückzahl > 0 und bekannten Belohnungen.

    Extra-Pakete mit 0 Stück dürfen den Optimizer nicht umschalten (1-/2-Paket-Lösung ist
    exakt; der alte Fallback für mehr als zwei Arten war falsch).
    """
    usable: dict[str, int] = {}
    for ptype, count in pack_inventory.items():
        try:
            n = int(count)
        except (TypeError, ValueError):
            continue
        if n <= 0 or not pack_type_options.get(ptype):
            continue
        usable[str(ptype)] = n
    return usable


def _cover_many_pack_types(
    items_needed: dict[str, float],
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
    integer: bool,
) -> tuple[bool, dict[tuple[str, str], int]]:
    """EN: Cover item demand with 3+ pack types by exclusive items first, then tightest source.

    DE: Deckt den Itembedarf mit 3+ Paketarten: zuerst exklusive Items, dann die knappste Quelle.
    """
    need = dict(_pack_relevant_items_needed(items_needed))
    stock = {ptype: float(count) for ptype, count in pack_inventory.items()}
    allocation: dict[tuple[str, str], int] = {}

    def sources_for(item: str) -> list[tuple[str, float, str, float]]:
        found: list[tuple[str, float, str, float]] = []
        for ptype, avail in stock.items():
            if avail <= 1e-12:
                continue
            y, desc = _item_yield(pack_type_options, ptype, item)
            if y > 0:
                found.append((ptype, float(y), desc, avail))
        return found

    def spend(ptype: str, desc: str, packs: float, item: str, y: float) -> None:
        if packs <= 0:
            return
        stock[ptype] = stock.get(ptype, 0.0) - packs
        remaining = need.get(item, 0.0) - packs * y
        if remaining <= 1e-9:
            need.pop(item, None)
        else:
            need[item] = remaining
        if integer:
            whole = round(packs)
            if whole > 0:
                allocation[(ptype, desc)] = allocation.get((ptype, desc), 0) + whole

    steps = 0
    while need:
        steps += 1
        if steps > 800:
            return False, {}
        exclusive: list[tuple[str, float, tuple[str, float, str, float]]] = []
        multi: list[tuple[str, float, list[tuple[str, float, str, float]]]] = []
        for item, amount in list(need.items()):
            srcs = sources_for(item)
            if not srcs:
                return False, {}
            if len(srcs) == 1:
                exclusive.append((item, amount, srcs[0]))
            else:
                multi.append((item, amount, srcs))
        if exclusive:
            for item, amount, (ptype, y, desc, avail) in exclusive:
                packs = math.ceil(amount / y - 1e-12) if integer else (amount / y)
                if packs > avail + 1e-9:
                    return False, {}
                spend(ptype, desc, packs, item, y)
            continue
        ranked = []
        for item, amount, srcs in multi:
            srcs_sorted = sorted(srcs, key=lambda entry: entry[1], reverse=True)
            ptype, y, desc, avail = srcs_sorted[0]
            slack = (avail * y) / amount if amount else 0.0
            ranked.append((len(srcs_sorted), slack, item, amount, srcs_sorted[0]))
        ranked.sort(key=lambda row: (row[0], row[1]))
        _n_src, _slack, item, amount, (ptype, y, desc, avail) = ranked[0]
        packs = math.ceil(amount / y - 1e-12) if integer else (amount / y)
        packs = min(packs, avail)
        if packs <= 1e-12:
            return False, {}
        spend(ptype, desc, packs, item, y)

    if integer and any(left < -1e-6 for left in stock.values()):
        return False, {}
    return True, {key: value for key, value in allocation.items() if value > 0}


def _item_yield(pack_type_options: dict[str, list[PackOption]], ptype: str, item: str) -> tuple[float, str]:
    """EN: Return best (yield_count, description) for pack type + item, or (0, '') if none.

    DE: Gibt die beste (Menge, Beschreibung) für Paketart und Item zurück, sonst (0, '').
    """
    best_y = 0.0
    best_desc = ""
    for opt in pack_type_options.get(ptype, []):
        if opt.item_type == item and opt.item_count > best_y:
            best_y = float(opt.item_count)
            best_desc = opt.description
    return best_y, best_desc


def _brute_pack_units(
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
) -> list[tuple[str, list[PackOption]]] | None:
    units: list[tuple[str, list[PackOption]]] = []
    for ptype, count in pack_inventory.items():
        if count <= 0:
            continue
        opts = pack_type_options.get(ptype) or []
        if not opts:
            continue
        for _ in range(int(count)):
            units.append((ptype, opts))
    if not units:
        return None
    if len(units) > _FEASIBILITY_HEURISTIC_PACK_LIMIT:
        return None
    return units


def _brute_pack_assignment(
    items_needed: dict[str, float],
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
    *,
    build_allocation: bool,
) -> tuple[bool, dict[tuple[str, str], int]]:
    """Exact feasibility by enumerating each physical pack's reward choice (tiny instances only)."""
    needed = {k: float(v) for k, v in _pack_relevant_items_needed(items_needed).items()}
    if not needed:
        return True, {}

    units = _brute_pack_units(pack_inventory, pack_type_options)
    if units is None:
        return False, {}

    opt_lists = [opts for _ptype, opts in units]
    for choices in itertools.product(*[range(len(opts)) for opts in opt_lists]):
        got: dict[str, float] = {}
        allocation: dict[tuple[str, str], int] = {}
        for (ptype, unit_opts), idx in zip(units, choices, strict=True):
            option = unit_opts[idx]
            got[option.item_type] = got.get(option.item_type, 0.0) + option.item_count
            if build_allocation:
                key = (ptype, option.description)
                allocation[key] = allocation.get(key, 0) + 1
        if all(got.get(item, 0.0) + 1e-9 >= need for item, need in needed.items()):
            if build_allocation:
                return True, allocation
            return True, {}
    return False, {}


def _brute_pack_assignment_feasible(
    items_needed: dict[str, float],
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
) -> bool:
    ok, _ = _brute_pack_assignment(items_needed, pack_inventory, pack_type_options, build_allocation=False)
    return ok


def _check_feasible_one_pack(
    needed_items: dict[str, float],
    ptype: str,
    avail: int,
    pack_type_options: dict[str, list[PackOption]],
    yield_cache: dict[tuple[str, str], tuple[float, str]] | None = None,
) -> bool:
    used = 0
    for item, need in needed_items.items():
        y, _ = _cached_item_yield(yield_cache, pack_type_options, ptype, item)
        if y <= 0:
            return False
        used += math.ceil(need / y - 1e-12)
    return used <= avail


def _pareto_filter_ab(points: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Keep non-dominated (A packs used, B packs needed) pairs.

    Sort by A ascending; a point survives only when its B is strictly below every earlier B.
    """
    if not points:
        return []
    uniq = sorted(set(points))
    result: list[tuple[int, int]] = []
    best_b = 10**18
    for a, b in uniq:
        if b < best_b:
            result.append((a, b))
            best_b = b
    return result


_TWO_PACK_EXACT_MAX_BUDGET = 96


def _dual_item_ab_options(
    need: float, y_a: float, y_b: float, cap_a: int, cap_b: int
) -> list[tuple[int, int]]:
    """Pareto (a on A, b on B) options covering ``need`` for one dual-sourced item."""
    raw: list[tuple[int, int]] = []
    b_lim = min(math.ceil(need / y_b - 1e-12), cap_b) if y_b > 0 else 0
    for b in range(b_lim + 1):
        remaining = need - b * y_b
        a = 0 if remaining <= 1e-09 else math.ceil(remaining / y_a - 1e-12)
        if a <= cap_a:
            raw.append((a, b))
    a_only = math.ceil(need / y_a - 1e-12) if y_a > 0 else 0
    if a_only <= cap_a:
        raw.append((a_only, 0))
    return _pareto_filter_ab(raw)


_DualChoice = tuple[str, int, int, str, str]


def reset_two_pack_stage3_hit_count() -> None:
    global _TWO_PACK_STAGE3_HITS
    _TWO_PACK_STAGE3_HITS = 0
    _TWO_PACK_DP_GAP_MEMO.clear()


def two_pack_stage3_hit_count() -> int:
    return _TWO_PACK_STAGE3_HITS


def _dual_gap_memo_key(
    dual: list[tuple[str, float, float, float, str, str]], budget_a: int, budget_b: int
) -> tuple[object, ...]:
    items_key = tuple((item, round(need, 9), y_a, y_b) for item, need, y_a, y_b, _da, _db in dual)
    return (items_key, budget_a, budget_b)


def _two_pack_dual_dp_memoized(
    dual: list[tuple[str, float, float, float, str, str]],
    budget_a: int,
    budget_b: int,
) -> tuple[bool, list[_DualChoice]]:
    key = _dual_gap_memo_key(dual, budget_a, budget_b)
    hit = _TWO_PACK_DP_GAP_MEMO.get(key)
    if hit is not None:
        return hit
    result = _two_pack_dual_dp(dual, budget_a, budget_b)
    _TWO_PACK_DP_GAP_MEMO[key] = result
    return result


def _dual_item_ab_options_sparse(need: float, y_a: float, y_b: float, cap_a: int, cap_b: int) -> list[tuple[int, int]]:
    """Pareto (a, b) cover points, stepping only when B drops (exact, fewer points than a dense b-loop)."""
    if y_a <= 0 or y_b <= 0 or need <= 1e-12:
        return [(0, 0)]
    a_max = min(cap_a, math.ceil(need / y_a - 1e-12))
    opts: list[tuple[int, int]] = []
    a = 0
    while a <= a_max:
        remaining = need - a * y_a
        b = 0 if remaining <= 1e-9 else math.ceil(remaining / y_b - 1e-12)
        if b <= cap_b:
            opts.append((a, b))
        if b <= 0:
            break
        # Smallest a' > a that reduces b by at least 1.
        a_next = math.ceil((need - (b - 1) * y_b) / y_a - 1e-12)
        a = max(a + 1, a_next)
    if not opts:
        return []
    return _pareto_filter_ab(opts)


def _frontier_add(
    frontier: list[tuple[int, int]],
    points: list[tuple[int, int]],
    budget_a: int,
    budget_b: int,
) -> list[tuple[int, int]]:
    """Merge a Pareto frontier with one item's (da, db) options. Costs only increase."""
    if not frontier or not points:
        return []
    merged: list[tuple[int, int]] = []
    for a0, b0 in frontier:
        for da, db in points:
            a_new = a0 + da
            b_new = b0 + db
            if a_new <= budget_a and b_new <= budget_b:
                merged.append((a_new, b_new))
    return _pareto_filter_ab(merged)


def _two_pack_dual_frontier(
    dual: list[tuple[str, float, float, float, str, str]],
    budget_a: int,
    budget_b: int,
    *,
    reconstruct: bool,
) -> tuple[bool, list[_DualChoice]]:
    """Exact 2-pool cover via a 2D Pareto frontier (sparse; no dense A-index array)."""
    frontier: list[tuple[int, int]] = [(0, 0)]
    # Choice layers only when an allocation must be rebuilt (rare vs feasibility checks).
    layers: list[list[tuple[int, int]]] = []
    option_layers: list[list[tuple[int, int]]] = []
    names: list[tuple[str, str, str]] = []
    for item, need, y_a, y_b, desc_a, desc_b in dual:
        opts = _dual_item_ab_options_sparse(need, y_a, y_b, budget_a, budget_b)
        if reconstruct:
            layers.append(frontier)
            option_layers.append(opts)
            names.append((item, desc_a, desc_b))
        frontier = _frontier_add(frontier, opts, budget_a, budget_b)
        if not frontier:
            return False, []
    if not reconstruct:
        return True, []

    # Walk back from the cheapest frontier point (fewest packs, then fewer A).
    frontier.sort(key=lambda ab: (ab[0] + ab[1], ab[0]))
    target_a, target_b = frontier[0]
    choices_rev: list[_DualChoice] = []
    for (item, desc_a, desc_b), prev, opts in zip(
        reversed(names), reversed(layers), reversed(option_layers), strict=True
    ):
        found = False
        for a0, b0 in prev:
            for da, db in opts:
                if a0 + da == target_a and b0 + db == target_b:
                    choices_rev.append((item, da, db, desc_a, desc_b))
                    target_a, target_b = a0, b0
                    found = True
                    break
            if found:
                break
        if not found:
            return True, []
    choices_rev.reverse()
    return True, choices_rev


def _two_pack_dual_dp(
    dual: list[tuple[str, float, float, float, str, str]],
    budget_a: int,
    budget_b: int,
) -> tuple[bool, list[_DualChoice]]:
    """Exact dual-item cover. Dense DP only for tiny budgets; otherwise a Pareto frontier."""
    if budget_a <= 96 and budget_b <= 96:
        return _two_pack_dual_dp_dense(dual, budget_a, budget_b)
    # Feasibility is the hot path. Rebuild choices only when the caller needs an allocation
    # and the frontier says yes — still exact.
    ok, _choices = _two_pack_dual_frontier(dual, budget_a, budget_b, reconstruct=True)
    return ok, _choices


def _two_pack_dual_dp_dense(
    dual: list[tuple[str, float, float, float, str, str]],
    budget_a: int,
    budget_b: int,
) -> tuple[bool, list[_DualChoice]]:
    """Min-B DP over dual items; exact for modest A/B budgets."""
    inf = budget_b + 1
    dp = [inf] * (budget_a + 1)
    dp[0] = 0
    layers: list[tuple[list[int], list[tuple[int, _DualChoice | None]]]] = []

    for item, need, y_a, y_b, desc_a, desc_b in dual:
        opts = _dual_item_ab_options(need, y_a, y_b, budget_a, budget_b)
        ndp = [inf] * (budget_a + 1)
        parent: list[tuple[int, _DualChoice | None]] = [(0, None)] * (budget_a + 1)
        for a_prev in range(budget_a + 1):
            b_prev = dp[a_prev]
            if b_prev > budget_b:
                continue
            for da, db in opts:
                a_new = a_prev + da
                if a_new > budget_a:
                    continue
                b_new = b_prev + db
                if b_new < ndp[a_new]:
                    ndp[a_new] = b_new
                    parent[a_new] = (a_prev, (item, da, db, desc_a, desc_b))
        layers.append((ndp, parent))
        dp = ndp

    best_a = -1
    best_b = inf
    for a in range(budget_a + 1):
        if dp[a] <= budget_b and (best_a < 0 or a + dp[a] < best_a + best_b):
            best_a = a
            best_b = dp[a]
    if best_a < 0:
        return False, []

    choices: list[_DualChoice] = []
    a_cur = best_a
    for _ndp, parent in reversed(layers):
        a_prev, choice = parent[a_cur]
        if choice is not None:
            choices.append(choice)
        a_cur = a_prev
    choices.reverse()
    return True, choices


def _two_pack_lp_feasible(
    needed_items: dict[str, float],
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
    pA: str,
    pB: str,
    *,
    yield_cache: dict[tuple[str, str], tuple[float, str]] | None,
) -> bool:
    """Continuous water-fill relaxation (no ceil): infeasible LP => definite infeasible integer cover."""
    avail_a = float(pack_inventory[pA])
    avail_b = float(pack_inventory[pB])
    used_a: dict[str, float] = {}
    dual_items: list[tuple[float, float, str]] = []

    for item, need in needed_items.items():
        y_a, _ = _cached_item_yield(yield_cache, pack_type_options, pA, item)
        y_b, _ = _cached_item_yield(yield_cache, pack_type_options, pB, item)
        if y_a <= 0 and y_b <= 0:
            return False
        if y_b <= 0:
            used_a[item] = need / y_a
        elif y_a <= 0:
            continue
        else:
            dual_items.append((y_a / y_b, need / y_a, item))

    if sum(used_a.values()) > avail_a + 1e-9:
        return False

    remaining_a = avail_a - sum(used_a.values())
    dual_items.sort(key=lambda entry: entry[0], reverse=True)
    dual_a_used: dict[str, float] = {}
    for _rate, max_useful_a, item in dual_items:
        use_a = min(remaining_a, max_useful_a) if remaining_a > 0 else 0.0
        dual_a_used[item] = use_a
        remaining_a -= use_a

    total_a = 0.0
    total_b = 0.0
    for item, need in needed_items.items():
        y_a, _ = _cached_item_yield(yield_cache, pack_type_options, pA, item)
        y_b, _ = _cached_item_yield(yield_cache, pack_type_options, pB, item)
        a_amount = used_a.get(item, dual_a_used.get(item, 0.0))
        xa = a_amount if a_amount > 0 else 0.0
        if y_a > 0:
            total_a += xa
        covered = xa * y_a if y_a > 0 else 0.0
        remaining_need = max(0.0, need - covered)
        if remaining_need > 1e-9:
            if y_b <= 0:
                return False
            total_b += remaining_need / y_b

    return total_a <= avail_a + 1e-9 and total_b <= avail_b + 1e-9


def _allocate_two_pack_waterfill_legacy(
    needed_items: dict[str, float],
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
    pA: str,
    pB: str,
    *,
    yield_cache: dict[tuple[str, str], tuple[float, str]] | None,
    build_allocation: bool,
) -> tuple[bool, dict[tuple[str, str], int]]:
    """Large-budget 2-pack cover: legacy water-fill + ceil + dict-order repair (hot-path performance)."""
    avail_a = float(pack_inventory[pA])
    allocation: dict[tuple[str, str], int] = {}

    used_a: dict[str, float] = {}
    dual_items: list[tuple[float, float, str]] = []

    for item, need in needed_items.items():
        y_a, _ = _cached_item_yield(yield_cache, pack_type_options, pA, item)
        y_b, _ = _cached_item_yield(yield_cache, pack_type_options, pB, item)
        if y_a <= 0 and y_b <= 0:
            return False, {}
        if y_b <= 0:
            used_a[item] = need / y_a
        elif y_a <= 0:
            continue
        else:
            dual_items.append((y_a / y_b, need / y_a, item))

    if sum(used_a.values()) > avail_a:
        return False, {}

    remaining_a = avail_a - sum(used_a.values())
    dual_items.sort(key=lambda entry: entry[0], reverse=True)
    dual_a_used: dict[str, float] = {}
    for _rate, max_useful_a, item in dual_items:
        use_a = min(remaining_a, max_useful_a) if remaining_a > 0 else 0.0
        dual_a_used[item] = use_a
        remaining_a -= use_a

    total_a = 0
    total_b = 0
    pending_b: dict[tuple[str, str], int] = {}
    item_a_packs: dict[str, int] = {}
    item_b_packs: dict[str, int] = {}
    item_need: dict[str, float] = {k: float(v) for k, v in needed_items.items()}

    for item, need in needed_items.items():
        y_a, desc_a = _cached_item_yield(yield_cache, pack_type_options, pA, item)
        y_b, desc_b = _cached_item_yield(yield_cache, pack_type_options, pB, item)
        a_amount = used_a.get(item, dual_a_used.get(item, 0.0))
        xa = math.ceil(a_amount - 1e-12) if a_amount > 0 else 0
        if y_a > 0 and xa > 0:
            item_a_packs[item] = xa
            if build_allocation:
                allocation[(pA, desc_a)] = allocation.get((pA, desc_a), 0) + xa
            total_a += xa
        covered = xa * y_a if y_a > 0 else 0.0
        remaining_need = max(0.0, need - covered)
        if remaining_need > 0:
            if y_b <= 0:
                return False, {}
            xb = math.ceil(remaining_need / y_b - 1e-12)
            item_b_packs[item] = xb
            if build_allocation:
                pending_b[(pB, desc_b)] = pending_b.get((pB, desc_b), 0) + xb
            total_b += xb

    if build_allocation:
        for key, count in pending_b.items():
            allocation[key] = allocation.get(key, 0) + count

    if total_a > pack_inventory[pA] or total_b > pack_inventory[pB]:
        for _ in range(len(needed_items) + 2):
            over_a = total_a - pack_inventory[pA]
            over_b = total_b - pack_inventory[pB]
            if over_a <= 0 and over_b <= 0:
                break
            if over_a > 0:
                best_item: str | None = None
                best_delta: int | None = None
                for item, need in item_need.items():
                    y_a, _desc_a = _cached_item_yield(yield_cache, pack_type_options, pA, item)
                    y_b, _desc_b = _cached_item_yield(yield_cache, pack_type_options, pB, item)
                    xa = item_a_packs.get(item, 0)
                    if y_a <= 0 or y_b <= 0 or xa <= 0:
                        continue
                    covered_old = xa * y_a
                    rem_old = max(0.0, need - covered_old)
                    b_old = item_b_packs.get(
                        item, math.ceil(rem_old / y_b - 1e-12) if rem_old > 1e-9 else 0
                    )
                    covered_new = (xa - 1) * y_a
                    rem_new = max(0.0, need - covered_new)
                    b_new = math.ceil(rem_new / y_b - 1e-12) if rem_new > 1e-9 else 0
                    delta = b_new - b_old
                    if best_delta is None or delta < best_delta:
                        best_delta = delta
                        best_item = item
                if best_item is None or best_delta is None:
                    return False, {}
                item = best_item
                need = item_need[item]
                y_a, desc_a = _cached_item_yield(yield_cache, pack_type_options, pA, item)
                y_b, desc_b = _cached_item_yield(yield_cache, pack_type_options, pB, item)
                item_a_packs[item] -= 1
                if build_allocation:
                    key_a = (pA, desc_a)
                    allocation[key_a] = allocation.get(key_a, 0) - 1
                total_a -= 1
                old_b = item_b_packs.get(item, 0)
                covered = item_a_packs[item] * y_a
                rem = max(0.0, need - covered)
                new_b = math.ceil(rem / y_b - 1e-12) if rem > 1e-9 else 0
                item_b_packs[item] = new_b
                total_b += new_b - old_b
                if build_allocation:
                    key_b = (pB, desc_b)
                    allocation[key_b] = allocation.get(key_b, 0) - old_b + new_b
            elif over_b > 0:
                return False, {}
        if total_a > pack_inventory[pA] or total_b > pack_inventory[pB]:
            return False, {}

    if build_allocation:
        allocation = {k: v for k, v in allocation.items() if v > 0}
    return True, allocation


def _allocate_two_pack_types(
    needed_items: dict[str, float],
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
    pA: str,
    pB: str,
    *,
    yield_cache: dict[tuple[str, str], tuple[float, str]] | None = None,
    build_allocation: bool,
    heuristic_used: list[bool] | None = None,
) -> tuple[bool, dict[tuple[str, str], int]]:
    """Exact integer two-pack cover via item-by-item Pareto DP on (A used, B needed).

    Shared by `_check_feasible_fast` and `_greedy_pack_allocation` for the 2-pack case.
    """
    avail_a = int(pack_inventory[pA])
    avail_b = int(pack_inventory[pB])
    allocation: dict[tuple[str, str], int] = {}

    fixed_a = 0
    fixed_b = 0
    dual: list[tuple[str, float, float, float, str, str]] = []

    for item, need in needed_items.items():
        y_a, desc_a = _cached_item_yield(yield_cache, pack_type_options, pA, item)
        y_b, desc_b = _cached_item_yield(yield_cache, pack_type_options, pB, item)
        if y_a <= 0 and y_b <= 0:
            return False, {}
        if y_b <= 0:
            packs = math.ceil(need / y_a - 1e-12)
            fixed_a += packs
            if build_allocation and packs > 0:
                allocation[(pA, desc_a)] = allocation.get((pA, desc_a), 0) + packs
        elif y_a <= 0:
            packs = math.ceil(need / y_b - 1e-12)
            fixed_b += packs
            if build_allocation and packs > 0:
                allocation[(pB, desc_b)] = allocation.get((pB, desc_b), 0) + packs
        else:
            dual.append((item, float(need), y_a, y_b, desc_a, desc_b))

    if fixed_a > avail_a or fixed_b > avail_b:
        return False, {}

    budget_a = avail_a - fixed_a
    budget_b = avail_b - fixed_b

    if not dual:
        return True, {k: v for k, v in allocation.items() if v > 0} if build_allocation else allocation

    if max(budget_a, budget_b) > _TWO_PACK_EXACT_MAX_BUDGET:
        ok_legacy, alloc_legacy = _allocate_two_pack_waterfill_legacy(
            needed_items,
            pack_inventory,
            pack_type_options,
            pA,
            pB,
            yield_cache=yield_cache,
            build_allocation=build_allocation,
        )
        if ok_legacy:
            return ok_legacy, alloc_legacy

        if not _two_pack_lp_feasible(
            needed_items, pack_inventory, pack_type_options, pA, pB, yield_cache=yield_cache
        ):
            return False, {}

        global _TWO_PACK_STAGE3_HITS
        _TWO_PACK_STAGE3_HITS += 1
        _LOG.debug("two-pack feasibility stage 3 (gap DP), hits=%s", _TWO_PACK_STAGE3_HITS)

        clip_a = sum(math.ceil(need / y_a - 1e-12) for _item, need, y_a, _y_b, _da, _db in dual)
        dp_budget_a = min(budget_a, clip_a)
        # Checks dominate runtime: skip choice reconstruction until an allocation is required.
        ok, choices = _two_pack_dual_frontier(
            dual, dp_budget_a, budget_b, reconstruct=build_allocation
        )
        if not ok:
            return False, {}
    else:
        ok, choices = _two_pack_dual_dp(dual, budget_a, budget_b)
    if not ok:
        return False, {}

    if build_allocation:
        for _item, a_i, b_i, desc_a, desc_b in choices:
            if a_i > 0:
                allocation[(pA, desc_a)] = allocation.get((pA, desc_a), 0) + a_i
            if b_i > 0:
                allocation[(pB, desc_b)] = allocation.get((pB, desc_b), 0) + b_i
        allocation = {k: v for k, v in allocation.items() if v > 0}

    return True, allocation


def _set_feasibility_heuristic_flag(heuristic_used: list[bool] | None) -> None:
    if heuristic_used is not None:
        heuristic_used[0] = True


def _check_feasible_fast(
    items_needed: dict[str, float],
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
    *,
    heuristic_used: list[bool] | None = None,
    yield_cache: dict[tuple[str, str], tuple[float, str]] | None = None,
) -> bool:
    """EN: Fast feasibility check: can `items_needed` be covered by the available packs?

    For at most two pack types, uses an exact integer cover (ceil per pool). For three or
    more pack types, uses a greedy heuristic (`_cover_many_pack_types`).

    This is called extremely often (once per candidate state in the optimizer's search),
    so it must not depend on the magnitude of `pack_inventory` counts - only on the
    number of distinct item types and pack types involved, which is always small.

    DE: Schnelle Machbarkeitsprüfung: Lässt sich `items_needed` aus den vorhandenen
    Paketen decken?

    Bei höchstens zwei Paketarten: exakte ganzzahlige Deckung. Bei drei oder mehr:
    gierige Heuristik (`_cover_many_pack_types`).
    """
    pack_inventory = _usable_pack_inventory(pack_inventory, pack_type_options)
    pack_types = list(pack_inventory.keys())
    needed_items = _pack_relevant_items_needed(items_needed)
    if not needed_items:
        return True
    cache = yield_cache if yield_cache is not None else _build_yield_cache(pack_type_options)

    if len(pack_types) <= 1:
        ptype = pack_types[0] if pack_types else None
        if ptype is None:
            return False
        return _check_feasible_one_pack(
            needed_items, ptype, int(pack_inventory[ptype]), pack_type_options, cache
        )

    if len(pack_types) == 2:
        pA, pB = pack_types
        ok, _ = _allocate_two_pack_types(
            needed_items,
            pack_inventory,
            pack_type_options,
            pA,
            pB,
            yield_cache=cache,
            build_allocation=False,
            heuristic_used=heuristic_used,
        )
        return ok

    if sum(pack_inventory.values()) <= _FEASIBILITY_HEURISTIC_PACK_LIMIT:
        return _brute_pack_assignment_feasible(items_needed, pack_inventory, pack_type_options)
    _set_feasibility_heuristic_flag(heuristic_used)
    ok, _ = _cover_many_pack_types(needed_items, pack_inventory, pack_type_options, integer=True)
    return ok


def _greedy_pack_allocation(
    items_needed: dict[str, float],
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
) -> tuple[bool, dict[tuple[str, str], int]]:
    """EN: Build one concrete, integer pack allocation satisfying `items_needed`.

    For 1-2 pack types uses the same exact integer solvers as `_check_feasible_fast`.
    For 3+ pack types uses the greedy `_cover_many_pack_types`. Meant to be called once
    on the final chosen result, not inside a hot loop.

    DE: Erzeugt eine konkrete, ganzzahlige Paketaufteilung, die `items_needed` deckt.
    """
    pack_inventory = _usable_pack_inventory(pack_inventory, pack_type_options)
    pack_types = list(pack_inventory.keys())
    needed_items = _pack_relevant_items_needed(items_needed)
    allocation: dict[tuple[str, str], int] = {}
    if not needed_items:
        return True, allocation
    yield_cache = _build_yield_cache(pack_type_options)

    if len(pack_types) <= 1:
        ptype = pack_types[0] if pack_types else None
        if ptype is None:
            return False, {}
        used_total = 0
        for item, need in needed_items.items():
            y, desc = _cached_item_yield(yield_cache, pack_type_options, ptype, item)
            if y <= 0:
                return False, {}
            use = math.ceil(need / y - 1e-12)
            used_total += use
            if use > 0:
                allocation[(ptype, desc)] = allocation.get((ptype, desc), 0) + use
        if used_total > pack_inventory[ptype]:
            return False, {}
        return True, allocation

    if len(pack_types) != 2:
        if sum(pack_inventory.values()) <= _FEASIBILITY_HEURISTIC_PACK_LIMIT:
            return _brute_pack_assignment(
                items_needed, pack_inventory, pack_type_options, build_allocation=True
            )
        return _cover_many_pack_types(needed_items, pack_inventory, pack_type_options, integer=True)

    pA, pB = pack_types
    return _allocate_two_pack_types(
        needed_items,
        pack_inventory,
        pack_type_options,
        pA,
        pB,
        yield_cache=yield_cache,
        build_allocation=True,
    )
