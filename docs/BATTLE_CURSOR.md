# Cursor battle branch — O1–O8

Branch: `cursor/battle-vs-claude`. Not merged. Baseline: `main` @ `7f35b8d`.

## Item checklist

| Item | Status on this branch |
|------|------------------------|
| O1 | cProfile of `kraft_3000_1500` (beam 500) saved below. Hotspot is `_beam_prune`, not target building. Feasibility is no longer the hotspot. |
| O2 | 2-pack cover pools equal yields and runs a memoized DP only for unequal yields (`tempo_calc/cover_exact.py`). Unprofiled `kraft_3000_1500` **~29 s** (was ~189 s in the round-2 notes, ~366 s in Claude's `main` timing). Tempo unchanged at **16591**. |
| O3 | 3+ packs use Hall's condition plus branch-and-bound. Greedy remains only if the node limit trips. `custom_third_pack` **3023 → 3027**. |
| O4 | On 546 exact minimum pack-2 boundaries (real system costs, pack 1 in {5, 40, 150}), legacy water-fill was infeasible on **40** (7.3%). Example: Secret Scroll "starker Körper" level 14, 5× pack 1, 122× pack 2. A full optimizer run at 5× pack 1 and 400× pack 2 did **not** change tempo (4003 both ways). Random inventories (798) showed no gap. |
| O5 | `tests/verify_against_sql.py` reads `dbtempo.sql` with sqlite3 only and checks the midgame golden, including the Amulette % of Script Stones. `verify_solution` rejects unknown keys and `end < start`. |
| O6 | `build_gui` delegates to `TempoOptimizerApp` (`build_header`, `build_level_pages`, `build_packs_page`, `build_result_page`, `build_footer`, `_optimizer_worker`). |
| O7 | Loaders live in `catalog.py`, `csv_loader.py`, `sqlite_loader.py`, `mysql_loader.py`. `data/__init__.py` re-exports the old names. |
| O8 | `workflow_dispatch` added so `build-exe` can run off a tag. `gh workflow run` returned 403 in this environment, so the Windows smoke test was **not** executed here. |

## O1 profile (`kraft_3000_1500`, beam 500, cProfile)

Wall **68.7 s** with the profiler (about **29 s** without it). Top cumulative functions:

| cumtime | function |
|--------:|----------|
| 68.7 s | `optimize_pack_allocation` |
| 65.3 s | `_beam_prune` |
| 26.2 s | `_items_component_leq` |
| 1.3 s | joint Amulette + Script Stone targets |
| 0.86 s | `_check_feasible_fast` |
| 0.44 s | `allocate_two_pack` |

Feasibility is under 1 s. The remaining cost is the beam dominance scan, which was left as on `main` so 2-pack goldens would not drop.

## Golden tempo vs `main` (beam 500)

Every case is unchanged except:

| Case | main | this branch |
|------|-----:|------------:|
| custom_third_pack | 3023.0 | **3027.0** |

That is the 3+ exact cover (same direction as a correct exact solver: Myoboku/scroll trade).
