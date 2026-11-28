# Cursor battle branch vs `main` @ `7f35b8d`

Branch: **`cursor/battle-vs-claude`** (`1a362bc` and follow-up doc fix). **Not merged.**

## What changed

1. Stage-3 2-pack cover uses a **sparse Pareto frontier** instead of a dense `budget_A` array. Feasibility checks skip choice reconstruction.
2. `_pareto_filter_ab` is a linear sweep after sorting (was O(n²)).
3. `_beam_prune` walks candidates cheapest-pack-cost first and only compares against kept states that are not more expensive.
4. Result text for 3+ pack types says the answer is **not proven optimal** above 14 packs.
5. Test: `test_large_budget_frontier_covers_scaled_counterexample`.

## Speed (`kraft_400_200`, beam 500, this machine)

| Step | Wall | Tempo | Stage-3 hits |
|------|-----:|------:|-------------:|
| Frontier, old O(n²) Pareto filter | 91.2s | 5047.5 | 4566 |
| After linear Pareto filter | **32.0s** | 5047.5 | 4566 |

cProfile on the 91s run (cumulative), top of the hot path:

| cumtime | function |
|--------:|----------|
| 91.2s | `optimize_pack_allocation` |
| 49.0s | `_check_feasible_fast` |
| 47.3s | `_two_pack_dual_frontier` |
| 39.7s | `_beam_prune` |
| 38.2s | `_frontier_add` |
| 18.8s | `_pareto_filter_ab` |

`main` notes still cite ~189s for `kraft_3000_1500`. Regenerating every golden on this branch (including that case) took **~355s** total.

## Golden tempos

**Unchanged versus `main`’s `tests/fixtures/golden_scenarios.json`.**  
The older table in `docs/phase3_optimizer_notes.md` (3975 / 5033.5 / 16578 / …) is behind that fixture. Do not treat those older numbers as the `main` baseline for this comparison.

| Case | beam 500 (main and this branch) |
|------|--------------------------------:|
| kraft1_400 | 3991.0 |
| kraft2_400 | 3999.0 |
| kraft_400_200 | 5047.5 |
| kraft_3000_1500 | 16591.0 |
| midgame_levels_400_100 | 3660.5 |
| teamarbeit_roster | 2986.0 |
| custom_third_pack | 3023.0 |
| kraft_60_40 | 1958.75 |
| kraft_90_30 | 2111.5 |

Extra (not a golden): `midgame_levels_400_100` at **beam 2000** scores **3875.5** (~267s) and passes `verify_solution`. Default beam stays 500.

## Not in this branch

GUI class split, data-loader file split, a live Windows `build-exe` self-test run, and an exact 3+ pack solver above 14 packs.
