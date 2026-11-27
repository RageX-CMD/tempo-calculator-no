# Tempo Calculator (Naruto Online)

Lokaler Optimizer für Kampfkraft-Pakete, weiteres Paket-Inventar und lose Items. Keine Online-Anbindung, keine Telemetrie.

![GUI](docs/screenshot.png)

## Regionen

Jede Region hat **andere Pakete und Tempo-Daten**. Aktuell ist nur **Europa** befüllt (`dbtempo.sql`). Amerika und Asien sind Platzhalter: Umschalten geht, der Optimizer startet dort erst, wenn Daten liegen.

Die Region wird pro Profil gespeichert (Combobox in der Kopfzeile). Register: `regions.json`.

## Inventar

Unter **Pakete & Inventar**:

- alle Paketarten der gewählten Region (nicht nur Kampfkraft-Pakete)
- lose Items (Fragmente, Flaschen, Verträge, …)

Der Optimizer verbraucht zuerst das Item-Inventar, den Rest decken Pakete. Das Ergebnis listet beides getrennt.

Eigene Paketarten speichert `custom_packs.json`. Die Original-Kampfkraft-Pakete und ihre Belohnungen bleiben unverändert; neue Pakete kommen nur als zusätzliche Arten dazu. In der GUI: **Pakete & Inventar** → *Paket anlegen*. Per Konsole:

```bat
python power_pack_optimizer.py --list-items
python power_pack_optimizer.py --add-pack
python power_pack_optimizer.py --define-pack "Kampfkraft Paket 3|training_potion:25|cave_key:20"
python power_pack_optimizer.py --list-packs
python power_pack_optimizer.py --no-gui --pack "Kampfkraft Paket=400" --pack "Kampfkraft Paket 3=10"
```

## Für Spieler (ohne Python)

1. Den Ordner `dist\TempoCalculator\` als ZIP weitergeben (nicht nur die `.exe`).
2. `TempoCalculator.exe` starten.
3. Windows SmartScreen kann warnen, weil die Datei nicht digital signiert ist. Bei einer Datei von dir: *Weitere Informationen* → *Trotzdem ausführen*.

Profile werden als `user_settings.json` neben der `.exe` gespeichert, Logs im Ordner `logs`.

## Für Entwickler (mit Python)

Python 3.13+ von [python.org](https://www.python.org/downloads/) (Haken *Add python.exe to PATH*). Extra-Pakete sind für den Normalbetrieb nicht nötig. `mysql-connector-python` nur bei `--use-mysql`.

GUI:

```bat
run_optimizer.bat
```

oder:

```bat
python power_pack_optimizer.py --gui
```

CLI-Beispiel (Paketanzahl):

```bat
python power_pack_optimizer.py --kraft1 400 --kraft2 0
```

Region erzwingen: `--region eu` (oder `na` / `asia`).

Datenquelle ist standardmäßig der Dump der Region. Alternativen:

- `--use-csv` — CSVs unter `Tempo Systeme`
- `--use-mysql` — lokale MySQL-Datenbank (Passwort nicht in die Kommandozeile schreiben)
- `--db pfad.sql` — expliziter Dump

## Windows-EXE neu bauen

Auf einem Rechner mit Python:

```bat
build_exe.bat
```

Ergebnis: `dist\TempoCalculator\TempoCalculator.exe` plus `_internal` (Runtime und Spieldaten). Diesen kompletten Ordner verteilen.

## Projektinhalt

| Datei / Ordner | Rolle |
|---|---|
| `power_pack_optimizer.py` | Optimizer + GUI |
| `regions.json` | Regionen-Register |
| `dbtempo.sql` | Tempo- und Paketdaten (Europa) |
| `Tempo Systeme/` | CSV-Quellen |
| `generate_tempo_sql.py` | SQL-Dump aus CSVs erzeugen |
| `fix_geheimrollen_costs.py` | Einmalige Korrektur der Geheimrollen-Kosten |
| `user_settings.json` | Persönliche Profile (nicht im Git) |
| `custom_packs.json` | Selbst angelegte Paketarten (nicht im Git) |

Lizenz: MIT, siehe `LICENSE`.
