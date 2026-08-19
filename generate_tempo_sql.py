"""EN: Turn the CSV files under "Tempo Systeme" into the INSERT statements of dbtempo.sql.

DE: Wandelt die CSV-Dateien unter "Tempo Systeme" in die INSERT-Anweisungen von
dbtempo.sql um.
"""
import csv
from pathlib import Path

root = Path(__file__).resolve().parent


def parse_rows(path: Path, delimiter: str = ","):
    """EN: Read a CSV into a list of column-name -> value rows, skipping blank lines.

    DE: Liest eine CSV als Liste von Zeilen mit Spaltenname -> Wert; Leerzeilen entfallen.
    """
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as f:
        reader = csv.reader(f, delimiter=delimiter)
        rows = [row for row in reader]
    while rows and all(not cell.strip() for cell in rows[0]):
        rows.pop(0)
    if not rows:
        return []
    header = [h.strip() for h in rows[0]]
    data = []
    for row in rows[1:]:
        if not any(cell.strip() for cell in row):
            continue
        data.append({header[i]: row[i].strip() if i < len(row) else "" for i in range(len(header))})
    return data


def sql_quote(value: str) -> str:
    """EN: Quote a value as an SQL string literal, doubling single quotes.

    DE: Setzt einen Wert als SQL-Zeichenkette in Anführungszeichen und verdoppelt
    einfache Hochkommas.
    """
    return "'" + value.replace("'", "''") + "'"


def parse_target_level(level_field: str) -> int | None:
    """EN: Get the target level from a cell like "3->4" or "4"; None if unparsable.

    DE: Ermittelt das Ziel-Level aus einer Zelle wie "3->4" oder "4"; None, wenn es nicht
    lesbar ist.
    """
    field = level_field.strip()
    for separator in ("->", "→"):
        if separator in field:
            try:
                return int(field.split(separator)[-1].strip())
            except ValueError:
                return None
    try:
        return int(field)
    except ValueError:
        return None

files = [
    ("amulette", root / "Tempo Systeme" / "Amulette" / "Daten für Tempo - Amulette Werte Fertig.csv"),
    ("veredelung", root / "Tempo Systeme" / "Veredelung" / "Daten für Tempo - Veredelung Werte Fertig.csv"),
    ("schriftsteine", root / "Tempo Systeme" / "Schriftsteine" / "Daten für Tempo - Schriftsteine Werte Fertig.csv"),
    ("geheimrollen", root / "Tempo Systeme" / "Geheimrollen" / "Daten für Tempo - Geheimrollen Werte Fertig.csv"),
    ("geister", root / "Tempo Systeme" / "Geister" / "Daten für Tempo - Geister Werte Fertig.csv"),
    ("teamarbeit", root / "Tempo Systeme" / "Teamarbeit" / "Daten für Tempo - Teamarbeit Werte Fertig.csv"),
    ("myoboku_balance", root / "Tempo Systeme" / "Myobokuberg" / "Daten für Tempo - Gleichgewichtstraining Myoboku-Berg Fertig.csv"),
    ("myoboku_control", root / "Tempo Systeme" / "Myobokuberg" / "Daten für Tempo - Kontrolle Myoboku-Berg Fertig.csv"),
    ("myoboku_toad", root / "Tempo Systeme" / "Myobokuberg" / "Daten für Tempo - Krötenhandschlag Myoboku-Berg Fertig .csv"),
    ("myoboku_tai", root / "Tempo Systeme" / "Myobokuberg" / "Daten für Tempo - Tai Training Myoboku-Berg Fertig.csv"),
    ("myoboku_ninjutsu", root / "Tempo Systeme" / "Myobokuberg" / "Daten für Tempo - Nin-Jutsu-Spezialtraining Myoboku-Berg Fertig.csv"),
]

system_display = {
    "amulette": "Amulette",
    "veredelung": "Veredelung",
    "schriftsteine": "Schriftsteine",
    "geheimrollen": "Geheimrollen",
    "geister": "Geister",
    "teamarbeit": "Teamarbeit",
    "myoboku_balance": "Myoboku Gleichgewichtstraining",
    "myoboku_control": "Myoboku Kontrolle",
    "myoboku_toad": "Myoboku Krötenhandschlag",
    "myoboku_tai": "Myoboku Tai Training",
    "myoboku_ninjutsu": "Myoboku Nin-Jutsu-Spezialtraining",
}

system_values = []
level_values = []
cost_values = []
next_system_id = 1
next_level_id = 1

for sys_key, path in files:
    data = parse_rows(path)
    if not data:
        print(f"WARN missing data for {sys_key} at {path}")
        continue

    if sys_key == "veredelung":
        slots = [
            ("veredelung_helm", "Veredelung Helm"),
            ("veredelung_klinge", "Veredelung Klinge"),
            ("veredelung_ruestung", "Veredelung Rüstung"),
            ("veredelung_schriftrolle", "Veredelung Schriftrolle"),
            ("veredelung_kette", "Veredelung Kette"),
        ]
        system_ids = []
        for name, display in slots:
            system_values.append((next_system_id, name, display))
            system_ids.append(next_system_id)
            next_system_id += 1

        levels = []
        for row in data:
            level_field = row.get("Level", "").strip()
            if not level_field:
                continue
            if "->" in level_field:
                target = level_field.split("->")[-1].strip()
            elif "→" in level_field:
                target = level_field.split("→")[-1].strip()
            else:
                target = level_field
            try:
                lv = int(target)
            except ValueError:
                continue
            gain = row.get("Tempo +", "").strip()
            if not gain or gain == "-":
                continue
            try:
                gainf = float(gain)
            except ValueError:
                continue
            cost = row.get("Base Cost", "").strip() or row.get("Discounted Cost", "").strip()
            if not cost or cost == "-":
                continue
            try:
                costf = float(cost)
            except ValueError:
                continue
            item_label = row.get("Veredlungszeichen", "").strip()
            item_type = None
            if item_label == "Niedrige Veredelungszeichen":
                item_type = "refine_mark_low"
            elif item_label == "Mittlere Veredelungszeichen":
                item_type = "refine_mark_mid"
            elif item_label == "Höhere Veredelungszeichen":
                item_type = "refine_mark_high"
            elif item_label == "Top Veredelungszeichen":
                item_type = "refine_mark_top"
            else:
                continue
            levels.append((lv, gainf, item_type, costf))

        for sysid in system_ids:
            for lv, gainf, item_type, costf in levels:
                level_values.append((next_level_id, sysid, lv, gainf))
                cost_values.append((next_level_id, item_type, costf))
                next_level_id += 1

    else:
        system_values.append((next_system_id, sys_key, system_display[sys_key]))
        for row_index, row in enumerate(data, start=1):
            if sys_key == "amulette":
                level_field = row.get("LEVEL", "").strip()
                if not level_field:
                    continue
                if "->" in level_field:
                    target = level_field.split("->")[-1].strip()
                elif "→" in level_field:
                    target = level_field.split("→")[-1].strip()
                else:
                    target = level_field
                try:
                    lv = int(target)
                except ValueError:
                    continue
                gain = row.get("Tempo +", "").strip()
                cost = row.get("COST", "").strip()
                if not gain or not cost:
                    continue
                try:
                    gainf = float(gain)
                    costf = float(cost)
                except ValueError:
                    continue
                if gainf <= 0 or costf <= 0:
                    continue
                level_values.append((next_level_id, next_system_id, lv, gainf))
                cost_values.append((next_level_id, "amulet_stone", costf))
                next_level_id += 1
            elif sys_key == "schriftsteine":
                level_field = row.get("Level", "").strip()
                if not level_field:
                    continue
                lv = parse_target_level(level_field)
                if lv is None:
                    continue
                gain = row.get("Tempo +", "").strip()
                cost = row.get("Avg. Keys", "").strip()
                if not gain or not cost:
                    continue
                try:
                    gainf = float(gain)
                    costf = float(cost)
                except ValueError:
                    continue
                if gainf <= 0 or costf <= 0:
                    continue
                level_values.append((next_level_id, next_system_id, lv, gainf))
                cost_values.append((next_level_id, "cave_key", costf))
                next_level_id += 1
            elif sys_key == "geheimrollen":
                # A CSV row lists the tempo gained when *reaching* that level, but the
                # costs needed to *leave* it for the next one (the last row has cost 0
                # because nothing follows it). So reaching level N costs row N-1.
                level_field = row.get("Level", "").strip()
                if not level_field:
                    continue
                try:
                    lv = int(level_field)
                except ValueError:
                    continue
                gain = row.get("Tempo +", "").strip()
                if not gain:
                    continue
                try:
                    gainf = float(gain)
                except ValueError:
                    continue
                previous = data[row_index - 2] if row_index >= 2 else None
                opt = []
                if previous is not None:
                    cost_a = previous.get("Geheimrollen-Fragment", "").strip()
                    cost_b = previous.get("Flasche der Wahrheit", "").strip()
                    if cost_a and cost_a != "-":
                        try:
                            opt.append(("secret_scroll_fragment", float(cost_a)))
                        except ValueError:
                            pass
                    if cost_b and cost_b != "-":
                        try:
                            opt.append(("bottle_of_truth", float(cost_b)))
                        except ValueError:
                            pass
                if not opt or gainf <= 0:
                    continue
                level_values.append((next_level_id, next_system_id, lv, gainf))
                for item_type, costf in opt:
                    cost_values.append((next_level_id, item_type, costf))
                next_level_id += 1
            elif sys_key == "geister":
                level_field = row.get("Level", "").strip()
                if level_field.isdigit():
                    lv = int(level_field)
                else:
                    lv = row_index
                gain = row.get("Tempo +", "").strip()
                if not gain:
                    continue
                try:
                    gainf = float(gain)
                except ValueError:
                    continue
                cost1 = row.get("Beschwörungsverträge", "").strip()
                cost2 = row.get("Entsiegelungszeichen", "").strip()
                c1 = float(cost1) if cost1 and cost1 != "-" else 0.0
                c2 = float(cost2) if cost2 and cost2 != "-" else 0.0
                if gainf <= 0 or (c1 <= 0 and c2 <= 0):
                    continue
                level_values.append((next_level_id, next_system_id, lv, gainf))
                if c1 > 0:
                    cost_values.append((next_level_id, "summon_contract", c1))
                if c2 > 0:
                    cost_values.append((next_level_id, "unseal_mark", c2))
                next_level_id += 1
            elif sys_key == "teamarbeit":
                level_field = row.get("Level", "").strip()
                if not level_field:
                    continue
                try:
                    lv = int(level_field)
                except ValueError:
                    continue
                gain = row.get("Tempo Anstieg", "").strip()
                cost = row.get("Pots Req.", "").strip()
                if not gain or not cost:
                    continue
                try:
                    gainf = float(gain)
                    costf = float(cost)
                except ValueError:
                    continue
                if gainf <= 0 or costf <= 0:
                    continue
                level_values.append((next_level_id, next_system_id, lv, gainf))
                cost_values.append((next_level_id, "training_potion", costf))
                next_level_id += 1
            elif sys_key.startswith("myoboku_"):
                page = row.get("Seite", "").strip()
                if not page:
                    continue
                try:
                    lv = int(page)
                except ValueError:
                    continue
                gain = row.get("Tempo +", "").strip()
                etappen = row.get("Etappen", "").strip()
                per = row.get("pro Etappe", "").strip()
                if not gain or not etappen or not per:
                    continue
                try:
                    gainf = float(gain)
                    costf = float(etappen) * float(per)
                except ValueError:
                    continue
                if gainf <= 0 or costf <= 0:
                    continue
                level_values.append((next_level_id, next_system_id, lv, gainf))
                cost_values.append((next_level_id, sys_key, costf))
                next_level_id += 1
        next_system_id += 1

with open(root / 'tempo_data_inserts.sql', 'w', encoding='utf-8') as out:
    out.write('SET NAMES utf8mb4;\n')
    out.write('SET FOREIGN_KEY_CHECKS=0;\n')
    out.write('DELETE FROM tempo_cost_option;\nDELETE FROM tempo_level;\nDELETE FROM tempo_system;\n')
    out.write('INSERT INTO tempo_system (id, name, display_name) VALUES\n')
    out.write(',\n'.join(f'({sid},{sql_quote(name)},{sql_quote(display)})' for sid, name, display in system_values) + ';\n')
    out.write('INSERT INTO tempo_level (id, system_id, level, speed_gain) VALUES\n')
    out.write(',\n'.join(f'({lid},{sid},{lv},{gain})' for lid, sid, lv, gain in level_values) + ';\n')
    out.write('INSERT INTO tempo_cost_option (id, level_id, item_type, item_count) VALUES\n')
    out.write(',\n'.join(f'({cid},{lid},{sql_quote(item_type)},{count})' for cid, lid, item_type, count in ((i+1,lid,item_type,count) for i,(lid,item_type,count) in enumerate(cost_values))) + ';\n')
    out.write('SET FOREIGN_KEY_CHECKS=1;\n')

print('WROTE tempo_data_inserts.sql with', len(system_values), 'systems,', len(level_values), 'levels,', len(cost_values), 'costs')
