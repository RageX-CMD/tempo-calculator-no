# Changelog

All notable changes to the Naruto Online tempo optimizer. Version is defined in `tempo_calc/__init__.py` (`__version__`).

## Unreleased — launcher JSON interface (branch `claude/launcher-api`)

- `--describe` and `--json-in/--json-out` for launchers (`tempo_calc/json_api.py`); stdout stays pure JSON.
- Fixed: when the amulet keeps its level but Script Stones go up, its growing % bonus was counted in the
  total tempo but missing from every summary (result text and `verify_solution` disagreed).

## Unreleased — open issues O1–O8 (branch `claude/open-issues`)

### Optimizer / feasibility
- Exact 2-pack feasibility independent of pack counts: equal-yield items are pooled, the min-plus DP runs only over items whose yields differ (memoized, budget independent). `kraft_3000_1500` 365 s → 2.7 s, same tempo.
- Exact feasibility for 3+ pack types (Hall's condition + branch-and-bound, max-flow allocation); greedy coverer only as a flagged fallback past a node limit. `custom_third_pack` +4 tempo.
- `_beam_prune` returns the exact Pareto set (fixes dominated states kept by an `if/elif` short-circuit) and uses a bitset pre-filter.

### Data
- `tempo_calc.data` split into `catalog`, `csv_loader`, `sqlite_loader`, `mysql_loader` (imports unchanged).
- `--use-mysql` fixed: no longer reads a non-existent `level_id` column; combined Geister/Geheimrollen costs now applied.

### GUI
- `build_gui` → `TempoOptimizerApp` class; headless tests via `tests/fake_tk.py`.
- Fixed: switching profiles overwrote the newly selected profile with the previous profile's fields.
- Fixed: Teamwork page now uses the region's Teamarbeit level config for legacy rosters.

### Tests / tooling
- `tests/verify_against_sql.py`: loader-independent verification against raw `dbtempo.sql` on every golden.
- `scripts/profile_golden.py`, `scripts/compare_legacy_feasibility.py`.
- CI: `workflow_dispatch` runs `build-exe` + frozen smoke on any branch.

## Unreleased — review round 2

Session cleanup: removed module-level runtime mirrors (`models.current_levels`, `teamarbeit_roster`, `power_systems`, `raw_power_systems`, `TEAMARBEIT_*` mutable dicts). CLI/GUI use `Session`; optimizer uses `OptimizerInput` only. Still module-level: `DEFAULT_CURRENT_LEVELS`, `EU_TEAMARBEIT_LEVEL_CONFIG`, `power_pack_inventory`.

Also: three-stage 2-pack feasibility, independent `verify_solution`, `--self-test`, optimality label reasons, small goldens.

**Open follow-ups for reviewers:** see **`docs/OPEN_ISSUES.md`**.

## Merged — 2026-11-28

Merged branch `cursor/phase3-optimizer-quality-f2df` into `main` as **`c2ec820`** (merge commit).

Tip of the feature branch before merge: **`f101f4a`**. Version **1.2.0**.

| Commit | Message |
|--------|---------|
| `a1ad558` | refactor: split monolith into tempo_calc package with thin entry shim |
| `38829fa` | style: ruff autofix on tempo_calc package modules |
| `4640ece` | Phase 3: exact pack feasibility (1/2-pack integer, 3+ cover) |
| `c816cad` | Phase 3: beam search tuning, optimization meta, marginal report, CLI/GUI beam |
| `437a9c0` | Phase 3: regenerate goldens and add optimizer/beam tests |
| `89edd2c` | Phase 4: secure MySQL password handling and redact CLI debug args |
| `2771f6a` | Phase 4: GUI validation, clipboard, window geometry, empty region state |
| `4d7ddef` | Phase 4: region dump helpers and NA/Asia empty-data tests |
| `ac4f6e0` | Phase 4: packaging scripts, icon asset, PyInstaller pin 1.2.0 |
| `c7ddd60` | Phase 4: README optimizer/pipeline docs and CHANGELOG |
| `f101f4a` | fix: share CLI state via models mutations and green CI lint |
| `c2ec820` | Merge branch `cursor/phase3-optimizer-quality-f2df` |

See also `docs/phase3_optimizer_notes.md` for golden before/after tempos.

## 1.2.0 — Phase 4 (UX, security, packaging, docs)

### Security
- MySQL password from `TEMPO_MYSQL_PASSWORD` or interactive `getpass`; `--mysql-password` deprecated with warning.
- CLI debug logging redacts `mysql_password` / config `password` fields.

### GUI / results
- Invalid numeric fields get a red inline border; levels clamp to each system’s max.
- Copy to clipboard on the result page; window geometry saved in `user_settings.json`.
- Clear empty-state banner when a region has no SQL dump; sidebar shows configured dump name.
- About dialog and app icon (`assets/icon.png`).

### Packaging / CLI
- `python power_pack_optimizer.py --version`.
- `run_optimizer.bat` / `build_exe.bat` prefer `py -3.13`, fall back to `python` / `python3`.
- PyInstaller pinned in `[dependency-groups] dev`; build script adds icon and `assets` data.
- README documents `--pack "Name=N"` as primary CLI form; legacy `--kraft1` / `--kraft2` kept.

### Docs / regions
- README: how the optimizer works, data pipeline, one-file SmartScreen trade-off.
- `regions.json` per-region `db` paths; NA/Asia remain `null` until dumps exist.

## 1.1.x — Phases 0–3

### Phase 0–2
- Split monolith into `tempo_calc` package; CI (pytest, ruff, mypy); golden scenario tests; `generate_tempo_sql.py` pipeline and integrity tests; regions and profiles.

### Phase 3
- Exact pack feasibility for 1–2 pack types; greedy cover for larger mixes.
- Beam search tuning, optimality label, marginal tempo-per-pack report.
- Hot-loop micro-optimizations; regenerated golden fixtures (see `docs/phase3_optimizer_notes.md`).