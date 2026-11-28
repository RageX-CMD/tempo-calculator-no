# Changelog

All notable changes to the Naruto Online tempo optimizer. Version is defined in `tempo_calc/__init__.py` (`__version__`).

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