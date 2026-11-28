# Changelog

All notable changes to the Naruto Online tempo optimizer. Version is defined in `tempo_calc/__init__.py` (`__version__`).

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