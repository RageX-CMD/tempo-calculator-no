# Open issues O1–O8 — Claude branch (`claude/open-issues`)

Work log for the items in [`OPEN_ISSUES.md`](OPEN_ISSUES.md). Every number below is reproducible
with the scripts named next to it (same machine for before/after).

## Summary

| Item | Outcome |
|------|---------|
| **O1** profile | Done. `scripts/profile_golden.py`; top hotspots below. |
| **O2** stage-3 cost | Done. `kraft_3000_1500`: **365.5 s → 2.7 s** (same tempo 16591). Full test suite >10 min → ~45 s. |
| **O3** 3+ pack types | Done. Exact (Hall + branch-and-bound) for any inventory size; greedy only as flagged fallback. `custom_third_pack` **+4 tempo**. |
| **O4** legacy vs exact | Done. Legacy is wrong at 12.7 % of exact boundaries; costs up to **+13 tempo** when pack 1 is scarce (new golden). |
| **O5** verifier | Done. New loader-independent raw-SQL verifier on every golden + mutation tests; `verify_solution` hardened. |
| **O6** GUI class | Done. `TempoOptimizerApp`; headless test harness (`tests/fake_tk.py`). Two GUI bugs fixed. |
| **O7** loader split | Done. `catalog` / `csv_loader` / `sqlite_loader` / `mysql_loader`; `--use-mysql` bug fixed. |
| **O8** build-exe | Done. Had never run (no `v*` tag since it was added). `workflow_dispatch` added; build + frozen smoke green on Windows. |

Bugs found along the way (all with regression tests):

1. **`_beam_prune` kept dominated states** — an `if/elif` short-circuit skipped the "candidate
   dominates survivor" check whenever the survivor had ≥ tempo and ≤ cost. Dominated states then
   occupied beam slots (22 of 300 random prune inputs). New prune returns the exact Pareto set.
2. **GUI profile switch overwrote the target profile** — the combobox sets `active_profile`
   *before* `<<ComboboxSelected>>`, so "save current fields" wrote the old profile's fields into
   the newly selected profile and then loaded them back. Saving now targets the profile whose
   values are in the fields.
3. **`--use-mysql` could not work with the project schema** — it read a non-existent
   `tempo_cost_option.level_id` column and treated combined Geister/Geheimrollen rows as
   alternatives. Both loaders now share `_assemble_power_systems`; a test runs the MySQL loader
   against the SQLite dump and requires identical systems.
4. Teamwork page loaded legacy rosters with the EU level config instead of the region's
   (profile switch already passed the region config).

## O1 / O2 — where the time went

`python scripts/profile_golden.py kraft_3000_1500` (cProfile, beam 500):

| | `main` (7f35b8d) | this branch |
|---|---:|---:|
| wall (no profiler, `--no-profile`) | 365.5 s | 2.66 s |
| wall (with cProfile) | 420.8 s | 7.6 s |
| `_check_feasible_fast` cumulative | 341.6 s | 1.1 s |
| `_two_pack_dual_dp` (stage 3) | 336.9 s, 5 891 runs | — |
| `_pareto_filter_ab` (inside stage 3) | 168.7 s | — |
| `_beam_prune` cumulative | 74.6 s | 1.6 s |
| joint Amulette+Schriftsteine targets | 2.6 s | 3.0 s (now the largest item; already a sorted single-pass Pareto filter) |

**Root cause of stage-3 cost.** In the EU data almost every dual-sourced item has the *same*
yield in both packs (cave key 20/20, amulet stones 2/2, Myoboku 25/25, refine marks …). For such
an item only the total `ceil(need / y)` matters, not which pack it comes from — but the old DP
treated it as a 2-D (a, b) choice with up to ~3 700 Pareto options (cave key), over an A budget
of ~3 000. Only secret scroll fragments (15/13) and bottles of truth (12/10) actually differ.

**New 2-pack solver** (`_allocate_two_pack_types`): single-source items are fixed, equal-yield
items are pooled (`P` packs from either side), and an exact min-plus DP `g(a)` runs only over
heterogeneous items. `g` is budget independent, so it is memoized across the whole beam search.
Feasible iff some `a ≤ budget_A` has `g(a) ≤ budget_B` and `a + g(a) + P ≤ budget_A + budget_B`.
The old water-fill and LP checks are kept only as shortcuts when the heterogeneous DP itself
would be large (custom packs with tiny yields).

**Beam prune.** States are processed by tempo (desc), so a state can only be dominated by an
earlier one — survivors never need revisiting. The pack-cost estimate is monotone in the items,
so component-wise ≤ already implies ≤ cost. Per-dimension Python-int bitsets pre-filter the
dominance query; every hit is re-checked exactly.

## O3 — exact 3+ pack types

`_allocate_many_pack_types_exact`: items whose sources all give the same yield need `n` packs
from a set of pack types — a bipartite b-matching, decided by Hall's condition over all `2^k`
pack-type subsets (subset-sum DP). Items with different yields per source are enumerated by
branch-and-bound; every node is pruned with Hall on a relaxation (remaining heterogeneous items
counted at their best yield). The concrete allocation comes from a small Edmonds–Karp max flow.
`_feasibility_uses_heuristic` is now always `False`; the runtime flag is set only if the search
exceeds `_MANY_PACK_NODE_LIMIT` (then brute force / greedy run as before).

Golden effect: `custom_third_pack` 3023 → **3027** (Myoboku Tai 4→5 instead of two scroll tracks).
All other goldens keep their tempo and end levels; 2-pack goldens only changed *which* pack pays
for pooled items (equal yield → equivalent).

Verification: `tests/test_feasibility_exact.py` compares 2/3/4 pack types with mixed equal and
unequal yields against an independent enumeration ILP (1 350 random instances in CI; 4 500 +
400 large-budget instances during development, 0 mismatches vs. reference and vs. `main`).

## O4 — does exactness change tempo in practice?

Yes, but only when Kampfkraft Paket (pack 1) is scarce.

**Feasibility level.** For random *real* level targets, binary-search the exact minimum pack-2
count for a given pack-1 count and ask legacy at that boundary: legacy says "infeasible" at
**318 of 2 500 boundaries (12.7 %)**. Smallest example: 155 × pack 1 + 8 233 × pack 2 for
Refine Blade 12, Script Stone 1/3 at 16/17 and ten Geheimrollen tracks — the exact solver finds
a cover, legacy needs one more pack.

**Optimizer level.** `python scripts/compare_legacy_feasibility.py` runs the full optimizer
(beam 500) twice per inventory — legacy-only feasibility vs exact — over 84 inventories
(0/mid levels × pack 1 ∈ {5,40,60,150,400,1000,3000} × pack 2 ∈ {30,100,300,400,1500,3000}):
1 223 legacy false negatives in 2.28 M feasibility queries; tempo differs in 6 runs:

| Levels | Pack 1 | Pack 2 | Legacy | Exact | Δ |
|--------|------:|------:|-------:|------:|---:|
| mid | 40 | 3000 | 12151 | 12164 | **+13** |
| mid | 5 | 400 | 3332 | 3337 | **+5** (new golden `mid_scarce_pack1_5_400`, `tests/test_legacy_gap.py`) |
| zero | 5 | 3000 | 12841 | 12844 | +3 |
| mid | 5 | 3000 | 11926 | 11928 | +2 |
| mid | 5 | 300 | 2698 | 2699 | +1 |
| zero | 5 | 1500 | 8437 | 8427 | −10 (beam effect, see below) |

The −10 is not a feasibility error: exact accepts strictly more states, which then compete for
the same 500 beam slots. Same inventory at other beam widths:

| Beam | Legacy | Exact |
|-----:|-------:|------:|
| 500 | 8437 | 8427 |
| 1000 | 8598 | 8602 |
| 2000 | 8638 | 8638 |
| 4000 | 8658 | 8671 |

**Takeaway / recommendation.** Exact feasibility gives small gains (+1…+13) in scarce-pack-1
inventories. The much larger lever is the beam: here beam 4000 is **+244** over beam 500. With
the ~137× speed-up a higher default beam (e.g. 2000) is now affordable — left as a product
decision, defaults and goldens are unchanged on this branch.

## O5 — verifier coverage

* `tests/verify_against_sql.py` reads `dbtempo.sql` with plain `sqlite3` and re-derives level
  gains, the Amulette %-of-Schriftsteine bonus, per-level cost decomposition (alternatives vs
  combined) and pack yields — it imports nothing from `tempo_calc.data`, so loader bugs can no
  longer hide behind a verifier that uses the same objects. Runs on every golden.
* `tests/test_verify_against_sql.py`: real midgame result passes; inflated gain, underpaid cost,
  missing pack and out-of-range level are each rejected.
* `verify_solution`: unknown summary keys and `start > end` / `end > max level` now fail instead
  of being skipped; removed unused `_uses_combined_requirements`.
* Data check for the "multi-option non-geist systems" concern: in `dbtempo.sql` **no** system other
  than Geister / Geheimrollen has more than one cost row per level, so the alternative-cost path is
  currently unused by real data (still covered by the decomposition check).

## O6 — GUI

`build_gui()` is now a thin wrapper around `TempoOptimizerApp` (`_build_header`, `_build_body`,
`_build_level_pages`, `_build_packs_page`, `_build_result_page`, `_build_footer`, callbacks as
methods, worker as `_optimizer_worker`). `tests/test_gui_app_headless.py` drives the real class
against `tests/fake_tk.py`: build all pages, full optimize → result → copy round trip, invalid
input, empty inventory, profile switch (incl. regression for bug 2), close/persist. Needs a real
smoke test on Windows (`run_optimizer.bat`) since Tk itself is stubbed.

## O7 — data loaders

| Module | Contents |
|--------|----------|
| `data/catalog.py` | names, slot/track expansion, cost-option rule, `_assemble_power_systems`, Amulette helper |
| `data/csv_loader.py` | `_read_csv`, all CSV system loaders, `_build_power_systems` |
| `data/sqlite_loader.py` | `_load_from_sqlite` |
| `data/mysql_loader.py` | `_connect_mysql`, `_build_power_systems_from_mysql` |
| `data/__init__.py` | re-exports (all existing imports unchanged) |

`_load_from_sqlite` output is byte-for-byte identical to `main` (checked).

## O8 — build-exe

The job only runs on `v*` tags and no tag has been pushed since it was added, so it had never run.
This branch adds `workflow_dispatch` so the build + frozen `--self-test` smoke can run on any branch
without cutting a release: `gh workflow run CI --ref <branch>`.

Result on this branch (run 46154102495): **test ✓ (1 m 36 s on windows-latest; `main`'s last run
took 15 m 51 s), build-exe ✓** — PyInstaller build, frozen `--self-test` loaded the bundled dump
and ran an optimization, artifact `TempoCalculator-windows-x64` uploaded. Remaining note: GitHub
warns that `actions/checkout@v4`, `setup-python@v5`, `upload-artifact@v4` run on deprecated
Node 20.

## How to re-check

```bat
python -m pytest tests/ -q
python -m ruff check .
python -m mypy
python scripts/profile_golden.py kraft_3000_1500 --no-profile
python scripts/compare_legacy_feasibility.py
```
