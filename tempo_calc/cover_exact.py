"""Exact pack covers: pooled 2-pack DP, and Hall/branch-and-bound for 3+ types.

Equal yields in both packs only need a total pack count. Only items whose yields differ
run through a budget-independent min-B profile, which the beam search can memoize.
"""

from __future__ import annotations

import math

_Het = tuple[str, float, float, float, str, str]
_PROFILE_MEMO: dict[tuple[object, ...], list[int]] = {}
_PROFILE_HITS = 0
MANY_PACK_NODE_LIMIT = 20_000


def reset_profile_hits() -> None:
    global _PROFILE_HITS
    _PROFILE_HITS = 0
    _PROFILE_MEMO.clear()


def profile_hits() -> int:
    return _PROFILE_HITS


def _options(need: float, y_a: float, y_b: float) -> list[tuple[int, int]]:
    a_lim = math.ceil(need / y_a - 1e-12)
    points: list[tuple[int, int]] = []
    prev_b: int | None = None
    for a in range(a_lim + 1):
        rem = need - a * y_a
        b = 0 if rem <= 1e-9 else math.ceil(rem / y_b - 1e-12)
        if b != prev_b:
            points.append((a, b))
            prev_b = b
        if b == 0:
            break
    return points


def _profile(het: list[_Het]) -> list[int]:
    clip_a = sum(math.ceil(need / y_a - 1e-12) for _i, need, y_a, _yb, _da, _db in het)
    clip_b = sum(math.ceil(need / y_b - 1e-12) for _i, need, _ya, y_b, _da, _db in het)
    inf = clip_b + 1
    dp = [inf] * (clip_a + 1)
    dp[0] = 0
    reach = 0
    for _item, need, y_a, y_b, _da, _db in het:
        opts = _options(need, y_a, y_b)
        max_da = max(da for da, _db in opts)
        ndp = [inf] * (clip_a + 1)
        new_reach = min(clip_a, reach + max_da)
        for a_prev in range(reach + 1):
            b_prev = dp[a_prev]
            if b_prev >= inf:
                continue
            for da, db in opts:
                a_new = a_prev + da
                if a_new <= clip_a:
                    ndp[a_new] = min(ndp[a_new], b_prev + db)
        dp = ndp
        reach = new_reach
    return dp


def _profile_memo(het: list[_Het]) -> list[int]:
    global _PROFILE_HITS
    key = tuple((item, round(need, 6), y_a, y_b) for item, need, y_a, y_b, _da, _db in het)
    hit = _PROFILE_MEMO.get(key)
    if hit is not None:
        return hit
    _PROFILE_HITS += 1
    if len(_PROFILE_MEMO) > 50_000:
        _PROFILE_MEMO.clear()
    profile = _profile(het)
    _PROFILE_MEMO[key] = profile
    return profile


def _best_split(profile: list[int], budget_a: int, budget_b: int, pooled: int) -> tuple[int, int] | None:
    best: tuple[int, int] | None = None
    limit = min(budget_a, len(profile) - 1)
    for a in range(limit + 1):
        b = profile[a]
        if b > budget_b or a + b + pooled > budget_a + budget_b:
            continue
        if best is None or a + b < best[0] + best[1]:
            best = (a, b)
    return best


def _rebuild(het: list[_Het], target_a: int, target_b: int) -> list[tuple[str, int, int, str, str]] | None:
    inf = target_b + 1
    dp = [inf] * (target_a + 1)
    dp[0] = 0
    parents: list[list[tuple[int, tuple[str, int, int, str, str] | None]]] = []
    for item, need, y_a, y_b, desc_a, desc_b in het:
        ndp = [inf] * (target_a + 1)
        parent = [(0, None)] * (target_a + 1)
        opts = _options(need, y_a, y_b)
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
        parents.append(parent)
        dp = ndp
    if dp[target_a] > target_b:
        return None
    choices: list[tuple[str, int, int, str, str]] = []
    a_cur = target_a
    for parent in reversed(parents):
        a_prev, choice = parent[a_cur]
        if choice is not None:
            choices.append(choice)
        a_cur = a_prev
    choices.reverse()
    return choices


def allocate_two_pack(
    needed_items: dict[str, float],
    avail_a: int,
    avail_b: int,
    yields: dict[str, tuple[float, str, float, str]],
    *,
    build_allocation: bool,
) -> tuple[bool, dict[tuple[str, str], int]]:
    """yields[item] = (y_a, desc_a, y_b, desc_b). Pack type names are filled by the caller."""
    fixed_a = 0
    fixed_b = 0
    pooled_total = 0
    pooled: list[tuple[int, str, str]] = []
    het: list[_Het] = []
    allocation: dict[tuple[str, str], int] = {}

    for item, need in needed_items.items():
        y_a, desc_a, y_b, desc_b = yields[item]
        if y_a <= 0 and y_b <= 0:
            return False, {}
        if y_b <= 0:
            packs = math.ceil(need / y_a - 1e-12)
            fixed_a += packs
            if build_allocation and packs:
                allocation[("A", desc_a)] = allocation.get(("A", desc_a), 0) + packs
        elif y_a <= 0:
            packs = math.ceil(need / y_b - 1e-12)
            fixed_b += packs
            if build_allocation and packs:
                allocation[("B", desc_b)] = allocation.get(("B", desc_b), 0) + packs
        elif abs(y_a - y_b) <= 1e-9:
            packs = math.ceil(need / y_a - 1e-12)
            pooled_total += packs
            if packs:
                pooled.append((packs, desc_a, desc_b))
        else:
            het.append((item, float(need), y_a, y_b, desc_a, desc_b))

    budget_a = avail_a - fixed_a
    budget_b = avail_b - fixed_b
    if budget_a < 0 or budget_b < 0 or pooled_total > budget_a + budget_b:
        return False, {}

    het_a = het_b = 0
    if het:
        split = _best_split(_profile_memo(het), budget_a, budget_b, pooled_total)
        if split is None:
            return False, {}
        het_a, het_b = split

    if not build_allocation:
        return True, {}

    if het:
        choices = _rebuild(het, het_a, het_b)
        if choices is None:
            return False, {}
        for _item, a_i, b_i, desc_a, desc_b in choices:
            if a_i:
                allocation[("A", desc_a)] = allocation.get(("A", desc_a), 0) + a_i
            if b_i:
                allocation[("B", desc_b)] = allocation.get(("B", desc_b), 0) + b_i

    free_a = budget_a - het_a
    for packs, desc_a, desc_b in pooled:
        take_a = min(packs, free_a)
        free_a -= take_a
        if take_a:
            allocation[("A", desc_a)] = allocation.get(("A", desc_a), 0) + take_a
        take_b = packs - take_a
        if take_b:
            allocation[("B", desc_b)] = allocation.get(("B", desc_b), 0) + take_b
    return True, {k: v for k, v in allocation.items() if v > 0}


def hall_feasible(caps: list[int], demand_by_mask: dict[int, int]) -> bool:
    k = len(caps)
    full = 1 << k
    sub = [0] * full
    for mask, n in demand_by_mask.items():
        sub[mask] += n
    for bit in range(k):
        step = 1 << bit
        for mask in range(full):
            if mask & step:
                sub[mask] += sub[mask ^ step]
    capsum = [0] * full
    for mask in range(1, full):
        low = mask & -mask
        capsum[mask] = capsum[mask ^ low] + caps[low.bit_length() - 1]
        if sub[mask] > capsum[mask]:
            return False
    return True


def allocate_many(
    needed_items: dict[str, float],
    types: list[str],
    caps: list[int],
    yields: dict[str, list[tuple[int, float, str]]],
    *,
    build_allocation: bool,
    node_limit: int = MANY_PACK_NODE_LIMIT,
) -> tuple[bool | None, dict[tuple[str, str], int]]:
    """Return None when the search exceeds node_limit (caller may fall back)."""
    hom: list[tuple[str, int, int, dict[int, str]]] = []
    het: list[tuple[str, float, list[tuple[int, float]], dict[int, str], int]] = []
    demand: dict[int, int] = {}
    for item, need in needed_items.items():
        sources = yields[item]
        if not sources:
            return False, {}
        mask = 0
        descs: dict[int, str] = {}
        for t, _y, desc in sources:
            mask |= 1 << t
            descs[t] = desc
        distinct = {y for _t, y, _d in sources}
        if len(distinct) == 1:
            n = math.ceil(need / sources[0][1] - 1e-12)
            if n:
                hom.append((item, n, mask, descs))
                demand[mask] = demand.get(mask, 0) + n
        else:
            best = max(y for _t, y, _d in sources)
            relaxed = math.ceil(need / best - 1e-12)
            ordered = sorted(((t, y) for t, y, _d in sources), key=lambda s: s[1], reverse=True)
            het.append((item, float(need), ordered, descs, relaxed))

    relaxed = dict(demand)
    for _item, _need, _src, _descs, n in het:
        # Heterogeneous items can use any of their sources; relax with the best yield on the full mask.
        mask = 0
        for t, _y in _src:
            mask |= 1 << t
        relaxed[mask] = relaxed.get(mask, 0) + n
    if not hall_feasible(caps, relaxed):
        return False, {}
    if not het:
        if not build_allocation:
            return True, {}
        return True, _flow_assign(types, caps, hom)

    nodes = [0]
    chosen: list[tuple[int, ...]] = []

    def vectors(need: float, sources: list[tuple[int, float]], cur: list[int]) -> list[tuple[int, ...]]:
        out: list[tuple[int, ...]] = []

        def rec(pos: int, rem: float, acc: list[int]) -> None:
            if len(out) > 4000:
                return
            if rem <= 1e-9:
                out.append(tuple(acc + [0] * (len(sources) - pos)))
                return
            t, y = sources[pos]
            if pos == len(sources) - 1:
                x = math.ceil(rem / y - 1e-12)
                if x <= cur[t]:
                    out.append(tuple([*acc, x]))
                return
            top = min(cur[t], math.ceil(rem / y - 1e-12))
            for x in range(top + 1):
                rec(pos + 1, rem - x * y, [*acc, x])

        rec(0, need, [])
        out.sort(key=sum)
        return out

    def dfs(idx: int, cur: list[int]) -> bool | None:
        nodes[0] += 1
        if nodes[0] > node_limit:
            return None
        dem = dict(demand)
        for _item, _need, sources, _descs, relaxed_n in het[idx:]:
            mask = 0
            for t, _y in sources:
                mask |= 1 << t
            dem[mask] = dem.get(mask, 0) + relaxed_n
        if not hall_feasible(cur, dem):
            return False
        if idx == len(het):
            return True
        _item, need, sources, _descs, _relaxed = het[idx]
        vecs = vectors(need, sources, cur)
        if len(vecs) > 4000:
            return None
        for vec in vecs:
            nxt = list(cur)
            ok = True
            for (t, _y), x in zip(sources, vec, strict=True):
                if x > nxt[t]:
                    ok = False
                    break
                nxt[t] -= x
            if not ok:
                continue
            chosen.append(vec)
            res = dfs(idx + 1, nxt)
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
    left = list(caps)
    allocation: dict[tuple[str, str], int] = {}
    for (_item, _need, sources, descs, _r), vec in zip(het, chosen, strict=True):
        for (t, _y), x in zip(sources, vec, strict=True):
            if x:
                key = (types[t], descs[t])
                allocation[key] = allocation.get(key, 0) + x
                left[t] -= x
    hom_alloc = _flow_assign(types, left, hom)
    for key, count in hom_alloc.items():
        allocation[key] = allocation.get(key, 0) + count
    return True, allocation


def _flow_assign(
    types: list[str],
    caps: list[int],
    hom: list[tuple[str, int, int, dict[int, str]]],
) -> dict[tuple[str, str], int]:
    if not hom:
        return {}
    k = len(caps)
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
    sent = 0
    while True:
        parent = [-1] * size
        parent[src] = src
        queue = [src]
        for u in queue:
            for v in range(size):
                if parent[v] < 0 and cap[u][v] > 0:
                    parent[v] = u
                    if v == sink:
                        queue.clear()
                        break
                    queue.append(v)
        if parent[sink] < 0:
            break
        push = 10**18
        v = sink
        while v != src:
            u = parent[v]
            push = min(push, cap[u][v])
            v = u
        v = sink
        while v != src:
            u = parent[v]
            cap[u][v] -= push
            cap[v][u] += push
            v = u
        sent += push
    allocation: dict[tuple[str, str], int] = {}
    for i, (_item, _n, mask, descs) in enumerate(hom):
        for t in range(k):
            if mask >> t & 1:
                used = cap[n_items + t][i]
                if used:
                    key = (types[t], descs[t])
                    allocation[key] = allocation.get(key, 0) + used
    return allocation
