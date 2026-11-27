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

CLI example (pack counts):

```bat
python power_pack_optimizer.py --kraft1 400 --kraft2 0
```

Force a region: `--region eu` (or `na` / `asia`).

The default data source is the region’s dump. Alternatives:

- `--use-csv` — CSVs under `Tempo Systems`
- `--use-mysql` — local MySQL database (do not put the password on the command line)
- `--db path.sql` — explicit dump

## Rebuild the Windows EXE

On a machine with Python:

```bat
build_exe.bat
```

Output: `dist\TempoCalculator\TempoCalculator.exe` plus `_internal` (runtime and game data). Distribute that whole folder.

## Project layout

| File / folder | Role |
|---|---|
| `power_pack_optimizer.py` | Optimizer + GUI |
| `regions.json` | Region registry |
| `dbtempo.sql` | Tempo and pack data (Europe) |
| `Tempo Systems/` | CSV sources |
| `generate_tempo_sql.py` | Rebuild `dbtempo.sql` from CSVs (`--out`) |
| `archive/fix_geheimrollen_costs.py` | Archived one-off Secret Scroll cost fix |
| `user_settings.json` | Personal profiles (not in Git) |
| `custom_packs.json` | User-defined pack types (not in Git) |

License: MIT, see `LICENSE`.
