"""ARCHIVED: logic folded into generate_tempo_sql.py. Kept for history.

EN: One-off migration: fix the Geheimrollen cost rows inside dbtempo.sql.

Two problems are corrected:

1. Off-by-one. In the source CSV a row means "Tempo + is what you gain when you reach
   this level, the cost columns are what it takes to leave this level for the next one"
   (the level 19 row has cost 0 because nothing follows it). The dump attached each cost
   to the row's own level instead, which made the last level free and charged the wrong
   price for every step. Reaching level N must cost the CSV row N-1.

2. Per-scroll fragment factors. Fragment costs are always a multiple of 7 because a
   level-up consumes a set of 7 scroll units. A few scrolls need fewer units, so their
   fragment cost is base / 7 * units. Bottles of truth are not affected.

DE: Einmalige Migration: korrigiert die Geheimrollen-Kostenzeilen in dbtempo.sql.

Zwei Fehler werden behoben:

1. Zeilenversatz. In der Quell-CSV bedeutet eine Zeile: "Tempo +" ist der Gewinn beim
   Erreichen dieses Levels, die Kostenspalten sind der Preis, um es zu verlassen (die
   Zeile für Level 19 hat Kosten 0, weil danach nichts mehr kommt). Der Dump hatte die
   Kosten stattdessen dem eigenen Level der Zeile zugeordnet - damit war die letzte Stufe
   gratis und jede andere falsch bepreist. Der Aufstieg auf Level N muss die CSV-Zeile N-1
   kosten.

2. Fragment-Faktoren pro Rolle. Fragmentkosten sind immer durch 7 teilbar, weil eine Stufe
   einen Satz von 7 Rollen-Einheiten verbraucht. Einzelne Rollen brauchen weniger
   Einheiten, ihre Fragmentkosten sind daher Basis / 7 * Einheiten. Flaschen der Wahrheit
   sind davon nicht betroffen.

Run once / einmalig ausführen:  python fix_geheimrollen_costs.py
"""
from __future__ import annotations

import re
import shutil
from pathlib import Path
from typing import Dict, Tuple

ROOT = Path(__file__).resolve().parents[1]
SQL_PATH = ROOT / "dbtempo.sql"
CSV_PATH = ROOT / "Tempo Systems" / "Secret Scrolls" / "secret_scrolls.csv"

# Scroll units consumed per level-up; 7 is the default for every scroll not listed here.
SCROLL_UNITS: Dict[str, int] = {
    "geheimrolle_kampffahig": 6,
    "geheimrolle_wunderhande": 5,
}
DEFAULT_SCROLL_UNITS = 7

COST_LINE = re.compile(
    r'^INSERT INTO "tempo_cost_option" VALUES \((\d+),(\d+),(\d+),\'([^\']+)\',([0-9.]+)\);$'
)
SYSTEM_LINE = re.compile(r'^INSERT INTO "tempo_system" VALUES \((\d+),\'([^\']+)\',\'([^\']*)\'\);$')


def _read_csv_costs() -> Dict[int, Tuple[int, int]]:
    """EN: Return {level: (fragments, bottles)} exactly as listed in the CSV row for that level.

    DE: Gibt {Level: (Fragmente, Flaschen)} genau so zurück, wie es in der CSV-Zeile dieses
    Levels steht.
    """
    costs: Dict[int, Tuple[int, int]] = {}
    with CSV_PATH.open(encoding="utf-8-sig") as handle:
        header = handle.readline().rstrip("\n").split(",")
        level_idx = header.index("Level")
        frag_idx = header.index("Geheimrollen-Fragment")
        bottle_idx = header.index("Flasche der Wahrheit")
        for line in handle:
            fields = line.rstrip("\n").split(",")
            if len(fields) <= bottle_idx or not fields[level_idx].strip().isdigit():
                continue
            costs[int(fields[level_idx])] = (
                int(float(fields[frag_idx] or 0)),
                int(float(fields[bottle_idx] or 0)),
            )
    return costs


def main() -> None:
    """EN: Rewrite every Geheimrollen cost row in dbtempo.sql, after writing a .bak backup.

    Idempotent: the values are always recomputed from the CSV, so running it twice is safe.

    DE: Schreibt alle Geheimrollen-Kostenzeilen in dbtempo.sql neu, nach einer .bak-Sicherung.

    Wiederholbar: Die Werte werden immer neu aus der CSV berechnet, ein zweiter Lauf ist
    also unschädlich.
    """
    csv_costs = _read_csv_costs()
    lines = SQL_PATH.read_text(encoding="utf-8").split("\n")

    scroll_systems: Dict[int, str] = {}
    for line in lines:
        match = SYSTEM_LINE.match(line)
        if match and match.group(2).startswith(("geheimrolle_", "geheimrollen")):
            scroll_systems[int(match.group(1))] = match.group(2)

    changed = 0
    untouched_zero = 0
    for index, line in enumerate(lines):
        match = COST_LINE.match(line)
        if not match:
            continue
        row_id, system_id, level, item_type, _count = match.groups()
        system_id = int(system_id)
        level = int(level)
        if system_id not in scroll_systems:
            continue

        source = csv_costs.get(level - 1)
        if source is None:
            untouched_zero += 1
            continue
        fragments, bottles = source
        if item_type == "secret_scroll_fragment":
            units = SCROLL_UNITS.get(scroll_systems[system_id], DEFAULT_SCROLL_UNITS)
            if fragments % 7:
                raise SystemExit(f"Fragment cost {fragments} for level {level - 1} is not a multiple of 7")
            new_count = fragments // 7 * units
        elif item_type == "bottle_of_truth":
            new_count = bottles
        else:
            continue

        lines[index] = (
            f'INSERT INTO "tempo_cost_option" VALUES ({row_id},{system_id},{level},\'{item_type}\',{float(new_count)});'
        )
        changed += 1

    shutil.copy2(SQL_PATH, SQL_PATH.with_suffix(".sql.bak"))
    SQL_PATH.write_text("\n".join(lines), encoding="utf-8")
    print(f"Scroll systems found: {len(scroll_systems)}")
    print(f"Cost rows rewritten: {changed}")
    if untouched_zero:
        print(f"Cost rows without a preceding CSV level (left as-is): {untouched_zero}")
    print(f"Backup written to {SQL_PATH.with_suffix('.sql.bak').name}")


if __name__ == "__main__":
    main()
