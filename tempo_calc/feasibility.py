from __future__ import annotations

import itertools
import logging
import math

from tempo_calc.models import PackOption
from tempo_calc.settings import _pack_relevant_items_needed

_LOG = logging.getLogger(__name__)

_FEASIBILITY_HEURISTIC_PACK_LIMIT = 14


def _feasibility_uses_heuristic(
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
) -> bool:
    """Static pre-check: does feasibility *always* fall back to a heuristic for this inventory?

    Since the exact Hall + branch-and-bound solver, no inventory is heuristic up front; the
    greedy coverer is only used at runtime when the search exceeds its node limit, which is
    reported through ``heuristic_used``. Kept for API compatibility.
    """
    del pack_inventory, pack_type_options
    return False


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


_DualChoice = tuple[str, int, int, str, str]
_HetItem = tuple[str, float, float, float, str, str]

# Above this DP size (clip_a * het items) try the O(items) water-fill / LP shortcuts first.
_HET_DP_SHORTCUT_SIZE = 4096

# Memo for the heterogeneous-item DP: key -> min-B profile g(a) over A packs used.
_TWO_PACK_DP_HITS = 0
_TWO_PACK_PROFILE_MEMO: dict[tuple[object, ...], list[int]] = {}
_TWO_PACK_PROFILE_MEMO_MAX = 200_000

# Exact 3+ pack-type search: node budget before falling back to the greedy coverer.
_MANY_PACK_NODE_LIMIT = 50_000
_MANY_PACK_VECTOR_LIMIT = 20_000


def reset_two_pack_stage3_hit_count() -> None:
    """Reset the 2-pack DP counter and memo (name kept for API compatibility)."""
    global _TWO_PACK_DP_HITS
    _TWO_PACK_DP_HITS = 0
    _TWO_PACK_PROFILE_MEMO.clear()


def two_pack_stage3_hit_count() -> int:
    """Number of non-memoized heterogeneous-item DP runs since the last reset."""
    return _TWO_PACK_DP_HITS


def _pareto_filter_ab(points: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """Keep non-dominated (A packs used, B packs needed) pairs."""
    if not points:
        return []
    best_b: dict[int, int] = {}
    for a, b in points:
        if a not in best_b or b < best_b[a]:
            best_b[a] = b
    result: list[tuple[int, int]] = []
    min_b: int | None = None
    for a in sorted(best_b):
        b = best_b[a]
        if min_b is None or b < min_b:
            result.append((a, b))
            min_b = b
    return result


def _dual_item_ab_options(
    need: float, y_a: float, y_b: float, cap_a: int, cap_b: int
) -> list[tuple[int, int]]:
    """Pareto (a on A, b on B) options covering ``need`` for one dual-sourced item."""
    raw: list[tuple[int, int]] = []
    a_lim = min(math.ceil(need / y_a - 1e-12), cap_a)
    for a in range(a_lim + 1):
        remaining = need - a * y_a
        b = 0 if remaining <= 1e-9 else math.ceil(remaining / y_b - 1e-12)
        if b <= cap_b:
            raw.append((a, b))
    return _pareto_filter_ab(raw)


def _het_profile(het: list[_HetItem]) -> list[int]:
    """Min B packs for every A-pack total (0..sum ceil(need/yA)); exact min-plus DP.

    Independent of the caller's budgets so it can be memoized across the beam search.
    """
    clip_a = sum(math.ceil(need / y_a - 1e-12) for _i, need, y_a, _y_b, _da, _db in het)
    clip_b = sum(math.ceil(need / y_b - 1e-12) for _i, need, _y_a, y_b, _da, _db in het)
    inf = clip_b + 1
    dp = [inf] * (clip_a + 1)
    dp[0] = 0
    reach = 0
    for _item, need, y_a, y_b, _da, _db in het:
        opts = _dual_item_ab_options(need, y_a, y_b, clip_a, clip_b)
        max_da = max(da for da, _db in opts)
        new_reach = min(clip_a, reach + max_da)
        ndp = [inf] * (clip_a + 1)
        for a_prev in range(reach + 1):
            b_prev = dp[a_prev]
            if b_prev >= inf:
                continue
            for da, db in opts:
                a_new = a_prev + da
                b_new = b_prev + db
                if b_new < ndp[a_new]:
                    ndp[a_new] = b_new
        dp = ndp
        reach = new_reach
    return dp


def _het_profile_memoized(het: list[_HetItem]) -> list[int]:
    global _TWO_PACK_DP_HITS
    key = tuple((item, round(need, 9), y_a, y_b) for item, need, y_a, y_b, _da, _db in het)
    hit = _TWO_PACK_PROFILE_MEMO.get(key)
    if hit is not None:
        return hit
    _TWO_PACK_DP_HITS += 1
    if len(_TWO_PACK_PROFILE_MEMO) >= _TWO_PACK_PROFILE_MEMO_MAX:
        _TWO_PACK_PROFILE_MEMO.clear()
    profile = _het_profile(het)
    _TWO_PACK_PROFILE_MEMO[key] = profile
    return profile


def _best_het_split(profile: list[int], budget_a: int, budget_b: int) -> tuple[int, int] | None:
    """Pick (a, g(a)) with a <= budget_a, g(a) <= budget_b minimizing a + g(a)."""
    best: tuple[int, int] | None = None
    for a in range(min(budget_a, len(profile) - 1) + 1):
        b = profile[a]
        if b > budget_b:
            continue
        if best is None or a + b < best[0] + best[1]:
            best = (a, b)
    return best


def _het_choices_for_target(het: list[_HetItem], target_a: int, target_b: int) -> list[_DualChoice] | None:
    """Reconstruct per-item (a, b) choices reaching A=target_a with B<=target_b (allocation only)."""
    clip_b = sum(math.ceil(need / y_b - 1e-12) for _i, need, _y_a, y_b, _da, _db in het)
    inf = clip_b + 1
    dp = [inf] * (target_a + 1)
    dp[0] = 0
    layers: list[list[tuple[int, _DualChoice | None]]] = []
    for item, need, y_a, y_b, desc_a, desc_b in het:
        opts = _dual_item_ab_options(need, y_a, y_b, target_a, clip_b)
        ndp = [inf] * (target_a + 1)
        parent: list[tuple[int, _DualChoice | None]] = [(0, None)] * (target_a + 1)
        for a_prev in range(target_a + 1):
            b_prev = dp[a_prev]
            if b_prev >= inf:
                continue
            for da, db in opts:
                a_new = a_prev + da
                if a_new > target_a:
                    continue
                b_new = b_prev + db
                if b_new < ndp[a_new]:
                    ndp[a_new] = b_new
                    parent[a_new] = (a_prev, (item, da, db, desc_a, desc_b))
        layers.append(parent)
        dp = ndp
    if dp[target_a] > target_b:
        return None
    choices: list[_DualChoice] = []
    a_cur = target_a
    for parent in reversed(layers):
        a_prev, choice = parent[a_cur]
        if choice is not None:
            choices.append(choice)
        a_cur = a_prev
    choices.reverse()
    return choices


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
    """EN: Exact integer two-pack cover, independent of pack-count magnitude.

    Items are split into three classes:

    * single-source items: fixed ``ceil(need / y)`` packs from that pool;
    * pooled items (same yield in A and B): only the total ``ceil(need / y)`` matters,
      the packs can come from either pool;
    * heterogeneous items (different yields): exact min-plus DP ``g(a)`` = min B packs
      when these items use ``a`` A packs (memoized, budget independent).

    Feasible iff some ``a <= budget_a`` has ``g(a) <= budget_b`` and
    ``a + g(a) + pooled <= budget_a + budget_b``.

    DE: Exakte ganzzahlige Deckung mit zwei Paketarten, unabhängig von der Paketanzahl.
    Items mit gleicher Ausbeute in beiden Paketen werden gepoolt; nur Items mit
    unterschiedlicher Ausbeute laufen durch die (memoisierte) DP.
    """
    del heuristic_used  # exact path never uses a heuristic
    avail_a = int(pack_inventory[pA])
    avail_b = int(pack_inventory[pB])
    allocation: dict[tuple[str, str], int] = {}

    fixed_a = 0
    fixed_b = 0
    pooled: list[tuple[int, str, str]] = []
    pooled_total = 0
    het: list[_HetItem] = []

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
        elif y_a == y_b:
            packs = math.ceil(need / y_a - 1e-12)
            pooled_total += packs
            if packs > 0:
                pooled.append((packs, desc_a, desc_b))
        else:
            het.append((item, float(need), y_a, y_b, desc_a, desc_b))

    budget_a = avail_a - fixed_a
    budget_b = avail_b - fixed_b
    if budget_a < 0 or budget_b < 0 or pooled_total > budget_a + budget_b:
        return False, {}

    het_a = 0
    het_b = 0
    if het:
        clip_a = sum(math.ceil(need / y_a - 1e-12) for _i, need, y_a, _y_b, _da, _db in het)
        if clip_a * len(het) > _HET_DP_SHORTCUT_SIZE:
            # Large heterogeneous DP: cheap sufficient check (concrete water-fill cover) and
            # cheap necessary check (LP relaxation) before paying for the exact DP.
            ok_fill, alloc_fill = _allocate_two_pack_waterfill_legacy(
                needed_items,
                pack_inventory,
                pack_type_options,
                pA,
                pB,
                yield_cache=yield_cache,
                build_allocation=build_allocation,
            )
            if ok_fill:
                return True, alloc_fill
            if not _two_pack_lp_feasible(
                needed_items, pack_inventory, pack_type_options, pA, pB, yield_cache=yield_cache
            ):
                return False, {}
        profile = _het_profile_memoized(het)
        split = _best_het_split(profile, budget_a, budget_b)
        if split is None:
            return False, {}
        het_a, het_b = split
        if het_a + het_b + pooled_total > budget_a + budget_b:
            return False, {}

    if not build_allocation:
        return True, allocation

    if het:
        choices = _het_choices_for_target(het, het_a, het_b)
        if choices is None:  # pragma: no cover - profile and reconstruction share the DP
            return False, {}
        for _item, a_i, b_i, desc_a, desc_b in choices:
            if a_i > 0:
                allocation[(pA, desc_a)] = allocation.get((pA, desc_a), 0) + a_i
            if b_i > 0:
                allocation[(pB, desc_b)] = allocation.get((pB, desc_b), 0) + b_i

    free_a = budget_a - het_a
    for packs, desc_a, desc_b in pooled:
        take_a = min(packs, free_a)
        free_a -= take_a
        if take_a > 0:
            allocation[(pA, desc_a)] = allocation.get((pA, desc_a), 0) + take_a
        if packs - take_a > 0:
            allocation[(pB, desc_b)] = allocation.get((pB, desc_b), 0) + (packs - take_a)

    return True, {k: v for k, v in allocation.items() if v > 0}


# ---------------------------------------------------------------------------
# Exact cover for 3+ pack types (Hall's theorem + branch-and-bound)
# ---------------------------------------------------------------------------


def _hall_feasible(caps: list[int], demand_by_mask: dict[int, int], k: int) -> bool:
    """Bipartite b-matching feasibility via Hall: demand(S ⊆ T) <= cap(T) for all T."""
    full = 1 << k
    sub = [0] * full
    for mask, n in demand_by_mask.items():
        sub[mask] += n
    for bit in range(k):
        step = 1 << bit
        for t in range(full):
            if t & step:
                sub[t] += sub[t ^ step]
    capsum = [0] * full
    for t in range(1, full):
        low = t & -t
        capsum[t] = capsum[t ^ low] + caps[low.bit_length() - 1]
        if sub[t] > capsum[t]:
            return False
    return True


def _het_vectors(
    need: float, sources: list[tuple[int, float]], caps: list[int], limit: int
) -> list[tuple[int, ...]] | None:
    """Candidate per-source pack counts (over ``sources``) covering ``need``; None if too many."""
    out: list[tuple[int, ...]] = []
    m = len(sources)

    def rec(pos: int, remaining: float, acc: list[int]) -> bool:
        if remaining <= 1e-9:
            out.append(tuple(acc + [0] * (m - pos)))
            return len(out) <= limit
        t, y = sources[pos]
        if pos == m - 1:
            x = math.ceil(remaining / y - 1e-12)
            if x <= caps[t]:
                out.append(tuple([*acc, x]))
            return len(out) <= limit
        top = min(caps[t], math.ceil(remaining / y - 1e-12))
        for x in range(top + 1):
            if not rec(pos + 1, remaining - x * y, [*acc, x]):
                return False
        return True

    if not rec(0, need, []):
        return None
    out.sort(key=sum)
    return out


def _max_flow_assign(
    hom: list[tuple[str, int, int, dict[int, str]]],
    caps: list[int],
    k: int,
) -> list[dict[int, int]] | None:
    """Assign homogeneous item demand to pack types (Edmonds-Karp on a tiny graph)."""
    n_items = len(hom)
    src = n_items + k
    sink = src + 1
    size = sink + 1
    cap = [[0] * size for _ in range(size)]
    for i, (_item, n, mask, _descs) in enumerate(hom):
        cap[src][i] = n
        for t in range(k):
            if mask >> t & 1:
                cap[i][n_items + t] = n
    for t in range(k):
        cap[n_items + t][sink] = caps[t]
    flow_total = 0
    while True:
        parent = [-1] * size
        parent[src] = src
        queue = [src]
        for u in queue:
            for v in range(size):
                if parent[v] < 0 and cap[u][v] > 0:
                    parent[v] = u
                    queue.append(v)
        if parent[sink] < 0:
            break
        push = None
        v = sink
        while v != src:
            u = parent[v]
            push = cap[u][v] if push is None else min(push, cap[u][v])
            v = u
        assert push is not None
        v = sink
        while v != src:
            u = parent[v]
            cap[u][v] -= push
            cap[v][u] += push
            v = u
        flow_total += push
    if flow_total < sum(n for _i, n, _m, _d in hom):
        return None
    result: list[dict[int, int]] = []
    for i, (_item, _n, mask, _descs) in enumerate(hom):
        per: dict[int, int] = {}
        for t in range(k):
            if mask >> t & 1:
                used = cap[n_items + t][i]  # reverse residual = flow on i -> t
                if used > 0:
                    per[t] = used
        result.append(per)
    return result


def _allocate_many_pack_types_exact(
    needed_items: dict[str, float],
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
    *,
    yield_cache: dict[tuple[str, str], tuple[float, str]] | None,
    build_allocation: bool,
    node_limit: int | None = None,
) -> tuple[bool | None, dict[tuple[str, str], int]]:
    """EN: Exact integer cover for any number of pack types.

    Items whose sources all give the same yield need a fixed number of packs from a set of
    pack types — a bipartite b-matching, decided exactly by Hall's condition over all
    ``2^k`` pack-type subsets. Items with differing yields per source are enumerated by
    branch-and-bound; each node is pruned with Hall on a relaxation (remaining
    heterogeneous items counted at their best yield).

    Returns ``(None, {})`` when the search exceeds ``node_limit`` (caller falls back to
    the greedy heuristic and flags it).

    DE: Exakte ganzzahlige Deckung für beliebig viele Paketarten (Hall-Bedingung +
    Branch-and-Bound). ``None`` = Knotenlimit überschritten, Aufrufer nutzt die Heuristik.
    """
    limit = _MANY_PACK_NODE_LIMIT if node_limit is None else node_limit
    types = list(pack_inventory.keys())
    k = len(types)
    caps = [int(pack_inventory[t]) for t in types]

    hom: list[tuple[str, int, int, dict[int, str]]] = []
    het: list[tuple[str, float, list[tuple[int, float]], dict[int, str], int, int]] = []
    demand_by_mask: dict[int, int] = {}
    for item, need in needed_items.items():
        sources: list[tuple[int, float]] = []
        descs: dict[int, str] = {}
        for t, ptype in enumerate(types):
            y, desc = _cached_item_yield(yield_cache, pack_type_options, ptype, item)
            if y > 0:
                sources.append((t, y))
                descs[t] = desc
        if not sources:
            return False, {}
        mask = 0
        for t, _y in sources:
            mask |= 1 << t
        yields = {y for _t, y in sources}
        if len(yields) == 1:
            n = math.ceil(need / sources[0][1] - 1e-12)
            if n > 0:
                hom.append((item, n, mask, descs))
                demand_by_mask[mask] = demand_by_mask.get(mask, 0) + n
        else:
            sources.sort(key=lambda s: s[1], reverse=True)
            relaxed = math.ceil(need / sources[0][1] - 1e-12)
            het.append((item, float(need), sources, descs, mask, relaxed))

    relaxed_dem = dict(demand_by_mask)
    for *_rest, mask, relaxed in het:
        relaxed_dem[mask] = relaxed_dem.get(mask, 0) + relaxed
    if not _hall_feasible(caps, relaxed_dem, k):
        return False, {}
    if not het:
        if not build_allocation:
            return True, {}
        return True, _many_pack_allocation(types, caps, hom, [], [])

    # Fewest candidate vectors first keeps the tree narrow.
    het.sort(key=lambda h: math.prod(min(caps[t], math.ceil(h[1] / y)) + 1 for t, y in h[2][:-1]))
    nodes = [0]
    chosen: list[tuple[int, ...]] = []

    def dfs(idx: int, cur_caps: list[int]) -> bool | None:
        nodes[0] += 1
        if nodes[0] > limit:
            return None
        dem = dict(demand_by_mask)
        for _item, _need, _src, _descs, mask, relaxed in het[idx:]:
            dem[mask] = dem.get(mask, 0) + relaxed
        if not _hall_feasible(cur_caps, dem, k):
            return False
        if idx == len(het):
            return True
        _item, need, sources, _descs, _mask, _relaxed = het[idx]
        vectors = _het_vectors(need, sources, cur_caps, _MANY_PACK_VECTOR_LIMIT)
        if vectors is None:
            return None
        for vec in vectors:
            next_caps = list(cur_caps)
            for (t, _y), x in zip(sources, vec, strict=True):
                next_caps[t] -= x
            chosen.append(vec)
            res = dfs(idx + 1, next_caps)
            if res is None:
                return None
            if res:
                return True
            chosen.pop()
        return False

    status = dfs(0, list(caps))
    if status is None:
        return None, {}
    if not status:
        return False, {}
    if not build_allocation:
        return True, {}
    return True, _many_pack_allocation(types, caps, hom, het, chosen)


def _many_pack_allocation(
    types: list[str],
    caps: list[int],
    hom: list[tuple[str, int, int, dict[int, str]]],
    het: list[tuple[str, float, list[tuple[int, float]], dict[int, str], int, int]],
    chosen: list[tuple[int, ...]],
) -> dict[tuple[str, str], int]:
    allocation: dict[tuple[str, str], int] = {}
    left = list(caps)
    for (_item, _need, sources, descs, _mask, _relaxed), vec in zip(het, chosen, strict=True):
        for (t, _y), x in zip(sources, vec, strict=True):
            if x > 0:
                key = (types[t], descs[t])
                allocation[key] = allocation.get(key, 0) + x
                left[t] -= x
    flows = _max_flow_assign(hom, left, len(types))
    if flows is None:  # pragma: no cover - guarded by the Hall check
        return {}
    for (_item, _n, _mask, descs), per in zip(hom, flows, strict=True):
        for t, x in per.items():
            key = (types[t], descs[t])
            allocation[key] = allocation.get(key, 0) + x
    return {k: v for k, v in allocation.items() if v > 0}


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

    Exact for any number of pack types: 1 type is a ceil sum, 2 types use the pooled
    min-plus DP (`_allocate_two_pack_types`), 3+ types use Hall + branch-and-bound
    (`_allocate_many_pack_types_exact`). Only if that search exceeds its node limit does it
    fall back to brute force (tiny inventories) or the greedy `_cover_many_pack_types`, and
    then ``heuristic_used[0]`` is set.

    This is called extremely often (once per candidate state in the optimizer's search),
    so it must not depend on the magnitude of `pack_inventory` counts - only on the
    number of distinct item types and pack types involved, which is always small.

    DE: Schnelle Machbarkeitsprüfung: Lässt sich `items_needed` aus den vorhandenen
    Paketen decken?

    Exakt für beliebig viele Paketarten; die gierige Heuristik greift nur, wenn die
    exakte Suche ihr Knotenlimit überschreitet (dann wird ``heuristic_used[0]`` gesetzt).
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

    status, _ = _allocate_many_pack_types_exact(
        needed_items, pack_inventory, pack_type_options, yield_cache=cache, build_allocation=False
    )
    if status is not None:
        return status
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

    Uses the same exact solvers as `_check_feasible_fast` (same fallback order for 3+
    pack types when the node limit is hit). Meant to be called once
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
        status, exact_alloc = _allocate_many_pack_types_exact(
            needed_items, pack_inventory, pack_type_options, yield_cache=yield_cache, build_allocation=True
        )
        if status is not None:
            return status, exact_alloc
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
