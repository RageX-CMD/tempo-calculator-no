# Tempo Calculator (Naruto Online)

Local optimizer for Combat Power packs, other pack inventory, and loose items. No online connection, no telemetry.

![GUI](docs/screenshot.png)

## Regions

Each region has **different packs and tempo data**. Only **Europe** is filled in right now (`dbtempo.sql`). Americas and Asia are placeholders: you can switch to them, but the optimizer only runs there once data exists.

The region is stored per profile (combobox in the header). Registry: `regions.json`.

## Inventory

Under **Packs & Inventory**:

- every pack type for the selected region (not only Combat Power packs)
- loose items (fragments, bottles, contracts, …)

The optimizer spends loose item inventory first; packs cover the rest. The result lists both separately.

Custom pack types are stored in `custom_packs.json`. Original Combat Power packs and their rewards stay unchanged; new packs are only added as extra types. In the GUI: **Packs & Inventory** → *Add pack*. From the console:

```bat
python power_pack_optimizer.py --list-items
python power_pack_optimizer.py --add-pack
python power_pack_optimizer.py --define-pack "Kampfkraft Paket 3|training_potion:25|cave_key:20"
python power_pack_optimizer.py --list-packs
python power_pack_optimizer.py --no-gui --pack "Kampfkraft Paket=400" --pack "Kampfkraft Paket 3=10"
```

## For players (no Python)

1. Share the whole `dist\TempoCalculator\` folder as a ZIP (not only the `.exe`).
2. Start `TempoCalculator.exe`.
3. Windows SmartScreen may warn because the file is not digitally signed. For a build from you: *More info* → *Run anyway*.

Profiles are saved as `user_settings.json` next to the `.exe`; logs go in the `logs` folder.

## For developers (with Python)

Python 3.13+ from [python.org](https://www.python.org/downloads/) (check *Add python.exe to PATH*). Extra packages are not needed for normal use. `mysql-connector-python` only for `--use-mysql`.

GUI:

```bat
run_optimizer.bat
```

or:

```bat
python power_pack_optimizer.py --gui
```

CLI example (preferred pack syntax):

```bat
python power_pack_optimizer.py --no-gui --pack "Kampfkraft Paket=400" --pack "Kampfkraft Paket 2=100"
```

Legacy shorthand (still supported):

```bat
python power_pack_optimizer.py --kraft1 400 --kraft2 0
```

Version: `python power_pack_optimizer.py --version`

Force a region: `--region eu` (or `na` / `asia`).

The default data source is the region’s dump. Alternatives:

- `--use-csv` — CSVs under `Tempo Systems`
- `--use-mysql` — local MySQL database; set `TEMPO_MYSQL_PASSWORD` or use an interactive prompt (`--mysql-password` is deprecated and visible in process listings)
- `--db path.sql` — explicit dump

Per-region dumps: edit `regions.json` and set each region’s `"db"` file (e.g. `dbtempo_na.sql`). When `"db"` is `null`, the GUI shows an empty state and CLI runs abort until data exists.

See `CHANGELOG.md` for recent upgrades. Phase 3 optimizer notes: `docs/phase3_optimizer_notes.md`.

## Rebuild the Windows EXE

On a machine with Python:

```bat
build_exe.bat
```

Output: `dist\TempoCalculator\TempoCalculator.exe` plus `_internal` (runtime and game data). Distribute that whole folder. `build_exe.bat` bundles `assets/icon.png` when present.

**One-file (`--onefile`)**: possible via PyInstaller, but cold start is slower and Windows SmartScreen is more likely to block unsigned single executables. The default `build_exe.bat` uses `--onedir` as the balanced choice.

## How the optimizer works

1. **Data load** — Tempo systems, level curves, costs, and regional pack rewards are loaded from the region SQL dump (or CSV / MySQL).
2. **Targets** — For each system, the engine builds upgrade targets from your current levels up to max level (tempo gain and item costs per step).
3. **Joint Amulets + Script Stones** — Amulet percentage and the five script stones are optimized **together** in one step so stone/amulet trade-offs are not missed.
4. **Teamarbeit roster** — Teamwork tempo is evaluated from your roster (`level:step:count` units), using the step rewards in `teamwork_steps.csv`.
5. **Feasibility** — Every beam state must be coverable by the packs. This is exact for any inventory size: 1 pack type is a ceil sum; 2 pack types pool items with equal yield in both packs and run a small memoized DP only over items whose yields differ; 3+ pack types use Hall's condition (bipartite b-matching) plus branch-and-bound. A greedy cover is only a flagged fallback if that search exceeds its node limit.
6. **Beam search + Pareto pruning** — Intermediate states keep the best `beam` partial plans ordered by tempo gained vs packs spent; dominated item-cost vectors are dropped. Result text shows **optimal (proven)** when no beam truncation occurred, otherwise **best found (beam N)**.
7. **Inventory** — Loose items are spent first; regional packs fill the remainder. The summary lists pack and item usage separately plus a marginal “tempo per pack” hint for each system’s next step.

Tune depth with `--beam` (GUI: *Advanced → Beam width*).

## Data pipeline

| Step | What |
|------|------|
| Edit CSVs | `Tempo Systems/**` (amulets, stones, refine, spirits, …) |
| Generate SQL | `python generate_tempo_sql.py --out dbtempo.sql` |
| Integrity tests | `tests/test_data_integrity.py`, `test_csv_sql_agreement.py`, `test_generate_tempo_sql.py` guard CSV ↔ SQL consistency |
| Regions | `regions.json` maps `eu` → `dbtempo.sql`; add `na` / `asia` dumps when available |

## Project layout

| File / folder | Role |
|---|---|
| `power_pack_optimizer.py` | Entry script / PyInstaller target |
| `tempo_calc/` | Optimizer, GUI, CLI package (`__version__` = release version) |
| `assets/icon.png` | App icon (optional `.ico` on Windows builds) |
| `CHANGELOG.md` | Release history |
| `docs/OPEN_ISSUES.md` | Known gaps / follow-ups for reviewers |
| `docs/REVIEW_ROUND2.md` | Round-2 review work log |
| `regions.json` | Region registry |
| `dbtempo.sql` | Tempo and pack data (Europe) |
| `Tempo Systems/` | CSV sources |
| `generate_tempo_sql.py` | Rebuild `dbtempo.sql` from CSVs (`--out`) |
| `archive/fix_geheimrollen_costs.py` | Archived one-off Secret Scroll cost fix |
| `user_settings.json` | Personal profiles (not in Git) |
| `custom_packs.json` | User-defined pack types (not in Git) |

License: MIT, see `LICENSE`.

## JSON interface (for launchers)

Other programs (e.g. the KH launcher) can call the optimizer without the GUI:

```bat
TempoCalculator.exe --describe --json-out describe.json
TempoCalculator.exe --json-in request.json --json-out result.json
```

`--describe` lists every system key (with category and max level), item type (with English and German
aliases) and pack type. A request looks like:

```json
{"schema": 1, "region": "eu",
 "levels": {"amulette": 3, "schriftstein_1": 10},
 "packs": {"Kampfkraft Paket": 400, "Kampfkraft Paket 2": 100},
 "items": {"cave_key": 80, "Trainingstrank": 200},
 "teamarbeit_roster": "1:0:2, 3:5:1",
 "beam": 500}
```

The result has `ok`, `tempo`, `label`, `allocation` (pack type, choice, item, count), `systems`
(start/end level, gain, items used), `inventory_used`, `summary_text` and `warnings`. Unknown systems,
packs or items are listed in `warnings` instead of being dropped silently. Exit code 0 = ok, 2 = error
(the JSON then has `ok: false` and `error`). Log lines go to stderr, so stdout is pure JSON.

