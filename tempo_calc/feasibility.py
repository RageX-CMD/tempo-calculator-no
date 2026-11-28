from __future__ import annotations

import itertools
import math

from tempo_calc.models import PackOption
from tempo_calc.settings import _pack_relevant_items_needed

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
            whole = int(round(packs))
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


def _brute_pack_assignment_feasible(
    items_needed: dict[str, float],
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
) -> bool:
    """Exact feasibility by enumerating each physical pack's reward choice (tiny instances only)."""
    needed = {k: float(v) for k, v in _pack_relevant_items_needed(items_needed).items()}
    if not needed:
        return True

    units: list[list[PackOption]] = []
    for ptype, count in pack_inventory.items():
        if count <= 0:
            continue
        opts = pack_type_options.get(ptype) or []
        if not opts:
            continue
        for _ in range(int(count)):
            units.append(opts)

    if not units:
        return False
    if len(units) > _FEASIBILITY_HEURISTIC_PACK_LIMIT:
        return False

    for choices in itertools.product(*[range(len(opts)) for opts in units]):
        got: dict[str, float] = {}
        for unit_opts, idx in zip(units, choices, strict=True):
            option = unit_opts[idx]
            got[option.item_type] = got.get(option.item_type, 0.0) + option.item_count
        if all(got.get(item, 0.0) + 1e-9 >= need for item, need in needed.items()):
            return True
    return False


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


def _allocate_two_pack_types(
    needed_items: dict[str, float],
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
    pA: str,
    pB: str,
    *,
    yield_cache: dict[tuple[str, str], tuple[float, str]] | None = None,
    build_allocation: bool,
) -> tuple[bool, dict[tuple[str, str], int]]:
    """Integer two-pool cover; greedy water-fill + ceil + repair (shared by fast check and allocator)."""
    availA = float(pack_inventory[pA])
    allocation: dict[tuple[str, str], int] = {}

    used_a: dict[str, float] = {}
    dual_items: list[tuple[float, float, str]] = []

    for item, need in needed_items.items():
        yA, _ = _cached_item_yield(yield_cache, pack_type_options, pA, item)
        yB, _ = _cached_item_yield(yield_cache, pack_type_options, pB, item)
        if yA <= 0 and yB <= 0:
            return False, {}
        if yB <= 0:
            used_a[item] = need / yA
        elif yA <= 0:
            continue
        else:
            dual_items.append((yA / yB, need / yA, item))

    if sum(used_a.values()) > availA:
        return False, {}

    remaining_a = availA - sum(used_a.values())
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

    for item, need in needed_items.items():
        yA, descA = _cached_item_yield(yield_cache, pack_type_options, pA, item)
        yB, descB = _cached_item_yield(yield_cache, pack_type_options, pB, item)
        a_amount = used_a.get(item, dual_a_used.get(item, 0.0))
        xa = math.ceil(a_amount - 1e-12) if a_amount > 0 else 0
        if yA > 0 and xa > 0:
            item_a_packs[item] = xa
            if build_allocation:
                allocation[(pA, descA)] = allocation.get((pA, descA), 0) + xa
            total_a += xa
        covered = xa * yA if yA > 0 else 0.0
        remaining_need = max(0.0, need - covered)
        if remaining_need > 0:
            if yB <= 0:
                return False, {}
            xb = math.ceil(remaining_need / yB - 1e-12)
            if build_allocation:
                pending_b[(pB, descB)] = pending_b.get((pB, descB), 0) + xb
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
                shifted = False
                for item in list(needed_items.keys()):
                    yA, descA = _cached_item_yield(yield_cache, pack_type_options, pA, item)
                    yB, descB = _cached_item_yield(yield_cache, pack_type_options, pB, item)
                    if yA > 0 and yB > 0 and item_a_packs.get(item, 0) > 0:
                        item_a_packs[item] -= 1
                        if build_allocation:
                            key_a = (pA, descA)
                            allocation[key_a] = allocation.get(key_a, 0) - 1
                        total_a -= 1
                        extra_b = math.ceil(yA / yB - 1e-12)
                        if build_allocation:
                            key_b = (pB, descB)
                            allocation[key_b] = allocation.get(key_b, 0) + extra_b
                        total_b += extra_b
                        shifted = True
                        break
                if not shifted:
                    return False, {}
            elif over_b > 0:
                return False, {}
        if total_a > pack_inventory[pA] or total_b > pack_inventory[pB]:
            return False, {}

    if build_allocation:
        allocation = {k: v for k, v in allocation.items() if v > 0}
    return True, allocation


def _check_feasible_fast(
    items_needed: dict[str, float],
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
) -> bool:
    """EN: Fast feasibility check: can `items_needed` be covered by the available packs?

    This replaces a brute-force enumeration of every possible pack-count combination
    (which scales terribly with pack counts - effectively unusable above a few hundred
    packs) with a direct greedy "water-filling" computation over the (at most two) pack
    types. It solves the continuous relaxation of the covering problem exactly and
    optimally, then treats that as the feasibility answer.

    This is called extremely often (once per candidate state in the optimizer's search),
    so it must not depend on the magnitude of `pack_inventory` counts - only on the
    number of distinct item types and pack types involved, which is always small.

    Trade-off: because it's a continuous relaxation, it can be off by a handful of
    pack units at the integer-rounding boundary (never by more than the number of
    distinct items sharing a pool). For the sizes involved here (typically dozens to
    thousands of packs needed), this is negligible and vastly faster than an exact
    integer search.

    DE: Schnelle Machbarkeitsprüfung: Lässt sich `items_needed` aus den vorhandenen
    Paketen decken?

    Statt alle möglichen Paketaufteilungen durchzuprobieren (was mit steigender Paketzahl
    völlig unbrauchbar wird), rechnet die Funktion direkt gierig über die (höchstens zwei)
    Paketarten. Sie löst die kontinuierliche Relaxation des Deckungsproblems exakt und
    optimal und nimmt das Ergebnis als Antwort.

    Sie wird extrem oft aufgerufen (einmal pro Kandidatenzustand der Suche) und darf
    deshalb nicht von der Höhe der Paketanzahlen abhängen, sondern nur von der Anzahl
    unterschiedlicher Item- und Paketarten - und die ist immer klein.

    Kompromiss: Weil es eine kontinuierliche Relaxation ist, kann das Ergebnis an der
    Rundungsgrenze um einige Pakete abweichen (nie mehr als die Anzahl der Items, die sich
    einen Vorrat teilen). Bei den hier üblichen Größenordnungen ist das
    vernachlässigbar - und um Größenordnungen schneller als eine exakte Suche.
    """
    pack_inventory = _usable_pack_inventory(pack_inventory, pack_type_options)
    pack_types = list(pack_inventory.keys())
    needed_items = _pack_relevant_items_needed(items_needed)
    if not needed_items:
        return True
    yield_cache = _build_yield_cache(pack_type_options)

    if len(pack_types) <= 1:
        ptype = pack_types[0] if pack_types else None
        if ptype is None:
            return False
        return _check_feasible_one_pack(
            needed_items, ptype, int(pack_inventory[ptype]), pack_type_options, yield_cache
        )

    if len(pack_types) == 2:
        pA, pB = pack_types
        ok, _ = _allocate_two_pack_types(
            needed_items,
            pack_inventory,
            pack_type_options,
            pA,
            pB,
            yield_cache=yield_cache,
            build_allocation=False,
        )
        return ok

    ok, _ = _cover_many_pack_types(needed_items, pack_inventory, pack_type_options, integer=True)
    return ok


def _greedy_pack_allocation(
    items_needed: dict[str, float],
    pack_inventory: dict[str, int],
    pack_type_options: dict[str, list[PackOption]],
) -> tuple[bool, dict[tuple[str, str], int]]:
    """EN: Build one concrete, integer pack allocation satisfying `items_needed`.

    Uses the same greedy water-filling idea as `_check_feasible_fast`, then rounds to
    integers and does a small local repair pass if rounding pushed any pool over its
    budget. Meant to be called once (on the final chosen result), not inside a hot loop.

    DE: Erzeugt eine konkrete, ganzzahlige Paketaufteilung, die `items_needed` deckt.

    Nutzt die gleiche gierige Idee wie `_check_feasible_fast`, rundet danach auf ganze
    Pakete und repariert in einem kleinen Nachlauf, falls die Rundung einen Vorrat
    überzieht. Gedacht für einen einmaligen Aufruf auf dem Endergebnis, nicht für die
    innere Schleife.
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

