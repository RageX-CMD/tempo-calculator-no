# Merge record — Phases 2–4 (2026-11-28)

## Merge

| Field | Value |
|-------|-------|
| Into | `main` |
| From | `cursor/phase3-optimizer-quality-f2df` |
| Merge commit | `c2ec820` |
| Strategy | `--no-ff` |
| Feature tip | `f101f4a` |
| Prior `main` tip | `620fa93` (unseal docs) |
| Version | `1.2.0` (`tempo_calc.__version__`) |

GitHub PR creation was not available from this environment (collaborator validation). Merge was done locally and pushed to `origin/main`.

## Commit list (oldest → newest)

1. `a1ad558` — Phase 2: split monolith into `tempo_calc` package with thin entry shim  
2. `38829fa` — Phase 2: ruff autofix on package modules  
3. `4640ece` — Phase 3: exact pack feasibility (1/2-pack integer, 3+ cover)  
4. `c816cad` — Phase 3: beam search tuning, optimization meta, marginal report, CLI/GUI beam  
5. `437a9c0` — Phase 3: regenerate goldens and add optimizer/beam tests  
6. `89edd2c` — Phase 4: secure MySQL password handling and redact CLI debug args  
7. `2771f6a` — Phase 4: GUI validation, clipboard, window geometry, empty region state  
8. `4d7ddef` — Phase 4: region dump helpers and NA/Asia empty-data tests  
9. `ac4f6e0` — Phase 4: packaging scripts, icon asset, PyInstaller pin 1.2.0  
10. `c7ddd60` — Phase 4: README optimizer/pipeline docs and CHANGELOG  
11. `f101f4a` — fix: share CLI state via models mutations and green CI lint  
12. `c2ec820` — merge commit on `main`

## Invariants

- Unseal mark pack rewards stay at **250** marks for “Entsiegelungspakete x25”.
- Phase 3 intentionally raised golden tempos (exact feasibility); see `docs/phase3_optimizer_notes.md`.

## Verification at merge

- `python3 -m pytest tests/ -q` — 47 passed (pre-merge on feature branch)
- `python3 -m ruff check .` — pass
- `python3 -m mypy` — pass
