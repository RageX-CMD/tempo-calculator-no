# Cursor battle branch vs `main` @ `7f35b8d`

Branch: `cursor/battle-vs-claude` (not merged).

Compare this file with whatever Claude lands on their branch. Golden tempos below are **beam 500** unless noted.

## What this branch changes

1. **Stage-3 2-pack cover** uses a sparse Pareto frontier (`_two_pack_dual_frontier`) instead of a dense array of size `budget_A`. Feasibility checks do not rebuild pack choices.
2. **`_pareto_filter_ab`** is a linear sweep after sorting (was O(n²)).
3. **`_beam_prune`** walks candidates cheapest-pack-cost first and only compares against already-kept states that are not more expensive.
4. **3+ pack warning** in the result text states plainly that the result is not proven optimal above 14 packs.
5. **Test** `test_large_budget_frontier_covers_scaled_counterexample` (1 copy and 100 copies of the asymmetric X/Y instance).

## Profile (`kraft_400_200`, beam 500, before the linear Pareto filter)

Wall **91.2s**, stage-3 hits **4566**, tempo **5047.5**. Top cumulative functions:

| cumtime | function |
|--------:|----------|
| 91.2s | `optimize_pack_allocation` |
| 49.0s | `_check_feasible_fast` |
| 47.3s | `_two_pack_dual_frontier` |
| 39.7s | `_beam_prune` |
| 38.2s | `_frontier_add` |
| 18.8s | `_pareto_filter_ab` |
| 16.3s | `_items_component_leq` |

After the linear filter, the same case is **32.0s** at the same tempo.

`main` previously reported ~189s for `kraft_3000_1500` with 5612 stage-3 hits. This branch’s full golden regen (all cases including `kraft_3000_1500`) finished in **~355s** wall.

## Golden tempo (beam 500): `main` → this branch

| Case | main | this branch | Δ |
|------|-----:|------------:|--:|
| zero_packs | 0.0 | 0.0 | 0 |
| kraft1_400 | 3975.0 | 3991.0 | +16.0 |
| kraft2_400 | 3983.0 | 3999.0 | +16.0 |
| kraft_400_200 | 5033.5 | 5047.5 | +14.0 |
| kraft_3000_1500 | 16578.0 | 16591.0 | +13.0 |
| kraft_60_40 | 1939.5 | 1958.75 | +19.25 |
| kraft_90_30 | 2108.0 | 2111.5 | +3.5 |
| kraft_60_40_loose | 1971.0 | 1971.0 | 0 |
| teamarbeit_roster | 2949.5 | 2986.0 | +36.5 |
| loose_items | 1666.25 | 1666.25 | 0 |
| custom_third_pack | 2978.0 | 3023.0 | +45.0 |
| midgame_levels_400_100 | 3682.5 | **3660.5** | **−22.0** |

`midgame` at beam 500 is lower. The allocation **passes `verify_solution`**. The same input at **beam 2000** scores **3875.5** (verified, ~267s). So the 500-beam dip is truncation after exact feasibility admits more states, not a broken plan.

## Still not done on this branch

- GUI class split (O6), data-loader file split (O7), Windows CI self-test confirmation (O8).
- 3+ pack types above 14 packs stay a greedy heuristic (warning text is louder).
- No production inventory was found where legacy water-fill returns False and the frontier returns True beyond the already-fixed small counterexample; the classic case (and 100 tight copies) is feasible on **both** paths after the repair.
