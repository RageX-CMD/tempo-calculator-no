# Phase 3 optimizer notes

## Golden tempo before → after (beam 500, default)

| Case | Before | After |
|------|--------|-------|
| zero_packs | 0.0 | 0.0 |
| kraft1_400 | 3894.5 | 3975.0 |
| kraft2_400 | 3904.5 | 3983.0 |
| kraft_400_200 | 4926.5 | 5033.5 |
| kraft_3000_1500 | 16519.0 | 16578.0 |
| midgame_levels_400_100 | 3614.0 | 3682.5 |
| teamarbeit_roster | 2903.0 | 2949.5 |
| loose_items | 1617.5 | 1666.2 |
| custom_third_pack | 3023.5 (packs_used=0) | 2978.0 (packs_used=230) |

Regenerated in `tests/fixtures/golden_scenarios.json`.

## Golden tempo review round 2 #2 (after three-stage 2-pack fix)

Re-run all goldens with beam 500; existing cases **unchanged** (no tempo drops). Added small
inventories where the 2-pool DP budget stays under the legacy cutoff (≤96 per dual pool).

| Case | Before (#1 pre-fix) | After (#1) | Δ |
|------|--------------------:|-----------:|--:|
| zero_packs | 0.0 | 0.0 | 0 |
| kraft1_400 | 3975.0 | 3975.0 | 0 |
| kraft2_400 | 3983.0 | 3983.0 | 0 |
| kraft_400_200 | 5033.5 | 5033.5 | 0 |
| kraft_3000_1500 | 16578.0 | 16578.0 | 0 |
| midgame_levels_400_100 | 3682.5 | 3682.5 | 0 |
| teamarbeit_roster | 2949.5 | 2949.5 | 0 |
| loose_items | 1666.25 | 1666.25 | 0 |
| custom_third_pack | 2978.0 | 2978.0 | 0 |
| kraft_60_40 | — | 1939.5 | (new) |
| kraft_90_30 | — | 2108.0 | (new) |
| kraft_60_40_loose | — | 1971.0 | (new) |

### Legacy-only vs exact (simulated pre-gap path, same inventories)

| Case | Legacy tempo | Exact (after #1) | Δ |
|------|-------------:|-----------------:|--:|
| kraft_60_40 | 1939.5 | 1939.5 | 0 |
| kraft_90_30 | 2108.0 | 2108.0 | 0 |
| kraft_60_40_loose | 1971.0 | 1971.0 | 0 |
| kraft_400_200 | 5033.5 | 5033.5 | 0 |

Small-pack cases already use the exact DP solver most of the time; the bug’s effect is pruning
infeasible branches on large inventories (hence unchanged beam-500 goldens on 400+ packs).

## Timing (`time.perf_counter`)

`kraft_3000_1500` (3000/1500 packs, beam 500):

| Stage | Wall time (this agent env) |
|-------|----------------------------|
| Before yield-cache reuse (post Phase 3 feasibility) | ~24.5s |
| After P3#13 shared yield cache per optimize run | ~24.35s (agent env, 2026-11-28) |
| After round-2 three-stage feasibility (incl. stage-3 DP) | ~189 s (same case; stage-3 hits dominate) |
| After round-2 beam-prune simplification (review #4) | see prune change; profile incomplete when agents stopped |

## Optimality labels (review round 2 #5)

Unproven runs name the cause: `best found (beam N)`, `best found (heuristic feasibility)`, or both.

## Two-pack feasibility (review round 2, item #1)

Large budgets use a three-stage check in `_allocate_two_pack_types`:

1. Legacy water-fill + repair; a concrete allocation means **True** (no false positive).
2. If legacy is **False**, continuous LP relaxation (water-fill without ceil); LP infeasible ⇒ definite **False**.
3. Gap only (LP feasible, legacy **False**): exact dual-item DP with A budget clipped to
   `sum(ceil(need_i / yA_i))` over dual items (memoized). Counted via `two_pack_stage3_hit_count()`.

`heuristic_used` for 2-pack paths is no longer set from the legacy shortcut.

### Stage-3 hit count (`kraft_3000_1500`, beam 500)

| Metric | Value (this env, 2026-11-28) |
|--------|------------------------------|
| Stage-3 DP invocations | 5612 |
| Result tempo | 16578.0 |
| `feasibility_heuristic` | False |
| Wall time | ~189 s |

## Battle branch (`cursor/battle-vs-claude`) — do not treat as `main`

Sparse Pareto frontier replaced the dense stage-3 DP. `kraft_400_200` wall time on this machine: **91s → 32s** after the linear Pareto filter. cProfile (91s run, cumulative) was dominated by `_two_pack_dual_frontier` / `_pareto_filter_ab` and `_beam_prune`, not target building.

Beam 500 tempos moved (see `docs/BATTLE_CURSOR.md`). `midgame_levels_400_100` is **lower at beam 500** (3660.5 vs 3682.5) but the plan verifies, and beam 2000 on the same case reaches **3875.5**. The drop is beam truncation in a larger feasible set, not an infeasible result.

## Gaps

- 3+ pack types with large inventories still use the greedy `_cover_many_pack_types` coverer for feasibility (brute force up to 14 total packs). GUI warns when that heuristic path applies.
- Beam width above ~5000 on large EU cases is very slow (prefilter cap `beam_width * 25` on pareto candidates).