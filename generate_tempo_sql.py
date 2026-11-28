"""Build dbtempo.sql (SQLite dump) from the CSV files under Tempo Systems.

Usage:
    python generate_tempo_sql.py --out dbtempo.sql

The dump is the EU source of truth used by the optimizer. Ids may differ between runs;
semantic content (systems, levels, gains, costs, packs) must match.
"""

from __future__ import annotations

import argparse
import csv
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# Scroll units consumed per level-up; 7 is the default for every scroll not listed here.
SCROLL_UNITS: dict[str, int] = {
    "geheimrolle_kampffahig": 6,
    "geheimrolle_wunderhande": 5,
}
DEFAULT_SCROLL_UNITS = 7

# Five scrolls use a lower tempo curve than the CSV aggregate (historical EU data).
REDUCED_SCROLL_GAINS: dict[int, float] = {
    2: 16.0,
    3: 18.0,
    4: 20.0,
    5: 22.0,
    6: 26.0,
    7: 28.0,
    8: 32.0,
    9: 34.0,
    10: 38.0,
    11: 40.0,
    12: 42.0,
    13: 46.0,
    14: 50.0,
    15: 52.0,
    16: 57.0,
    17: 60.0,
    18: 62.0,
    19: 65.0,
}
REDUCED_SCROLL_SYSTEMS = frozenset(
    {
        "geheimrolle_hart_im_nehmen",
        "geheimrolle_nin_jutsu_beherrschen",
        "geheimrolle_kampffahig",
        "geheimrolle_wunderhande",
        "geheimrolle_starker_korper",
    }
)

SECRET_SCROLLS: list[tuple[str, str]] = [
    ("geheimrolle_detonation", "Geheimrolle: Detonation"),
    ("geheimrolle_zerstorungsmacht", "Geheimrolle: Zerstörungsmacht"),
    ("geheimrolle_todlicher_angriff", "Geheimrolle: Tödlicher Angriff"),
    ("geheimrolle_kettenangriff", "Geheimrolle: Kettenangriff"),
    ("geheimrolle_todesschlag", "Geheimrolle: Todesschlag"),
    ("geheimrolle_kraft_der_raserei", "Geheimrolle: Kraft der Raserei"),
    ("geheimrolle_niederschmettern", "Geheimrolle: Niederschmettern"),
    ("geheimrolle_hart_im_nehmen", "Geheimrolle: Hart im Nehmen"),
    ("geheimrolle_ninja_kunst_durchdringen", "Geheimrolle: Ninja-Kunst-Durchdringen"),
    ("geheimrolle_raumreiender_blitz", "Geheimrolle: Raumreißender Blitz"),
    ("geheimrolle_heilungs_jutsu", "Geheimrolle: Heilungs-Jutsu"),
    ("geheimrolle_schutz_der_verteidigung", "Geheimrolle: Schutz der Verteidigung"),
    ("geheimrolle_zerbrecher", "Geheimrolle: Zerbrecher"),
    ("geheimrolle_stich", "Geheimrolle: Stich"),
    ("geheimrolle_jutsu_der_konfusion", "Geheimrolle: Jutsu der Konfusion"),
    ("geheimrolle_fatales_geheim_jutsu", "Geheimrolle: Fatales Geheim-Jutsu"),
    ("geheimrolle_immer_besser", "Geheimrolle: Immer besser"),
    ("geheimrolle_wiederbelebung", "Geheimrolle: Wiederbelebung"),
    ("geheimrolle_nin_jutsu_beherrschen", "Geheimrolle: Nin-Jutsu beherrschen"),
    ("geheimrolle_opak_kontrolle", "Geheimrolle: Opak-Kontrolle"),
    ("geheimrolle_tai_jutsu_razzien", "Geheimrolle: Tai-Jutsu-Razzien"),
    ("geheimrolle_um_jeden_preis_verteidigen", "Geheimrolle: Um jeden Preis verteidigen"),
    ("geheimrolle_verletzungsschutz", "Geheimrolle: Verletzungsschutz"),
    ("geheimrolle_schadensminderungszauber", "Geheimrolle: Schadensminderungszauber"),
    ("geheimrolle_kettenschloss_jutsu", "Geheimrolle: Kettenschloss-Jutsu"),
    ("geheimrolle_schattenflug_kombi", "Geheimrolle: Schattenflug-Kombi"),
    ("geheimrolle_steinhaut", "Geheimrolle: Steinhaut"),
    ("geheimrolle_nin_jutsu_ausbruch", "Geheimrolle: Nin-Jutsu-Ausbruch"),
    ("geheimrolle_brutaler_angriff", "Geheimrolle: Brutaler Angriff"),
    ("geheimrolle_schutz_der_ninjas", "Geheimrolle: Schutz der Ninjas"),
    ("geheimrolle_glanzende_lebenskraft", "Geheimrolle: Glänzende Lebenskraft"),
    ("geheimrolle_voller_tatkraft", "Geheimrolle: Voller Tatkraft"),
    ("geheimrolle_jutsu_der_manipulation", "Geheimrolle: Jutsu der Manipulation"),
    ("geheimrolle_unverletzlich", "Geheimrolle: Unverletzlich"),
    ("geheimrolle_sternenfeuer", "Geheimrolle: Sternenfeuer"),
    ("geheimrolle_standhafte_verteidigung", "Geheimrolle: Standhafte Verteidigung"),
    ("geheimrolle_nin_jutsu_schild", "Geheimrolle: Nin-Jutsu-Schild"),
    ("geheimrolle_kampffahig", "Geheimrolle: Kampffähig"),
    ("geheimrolle_wunderhande", "Geheimrolle: Wunderhände"),
    ("geheimrolle_starker_korper", "Geheimrolle: Starker Körper"),
]

RED_GEIST_SPIRITS: list[tuple[str, str]] = [
    ("geist_kurama_jung", "Kurama [Jung]"),
    ("geist_shima", "Shima"),
    ("geist_grosse_spinne", "Große Spinne"),
    ("geist_hunderfussler", "Hunderfüßer"),
    ("geist_manda_ryuuchidou", "Manda [Ryuuchidou]"),
    ("geist_aoda", "Aoda"),
    ("geist_gamakichi_grosser_ninja_krieg", "Gamakichi [Großer Ninja Krieg]"),
    ("geist_gamahiro", "Gamahiro"),
    ("geist_manda", "Manda"),
    ("geist_fukasaku", "Fukasaku"),
    ("geist_katsuyu", "Katsuyu"),
    ("geist_fuenffaches_rashomon", "Fünffaches Rashomon"),
    ("geist_hai", "Hai"),
]

# Pack rewards mirror the current EU dump.
# "Entsiegelungspakete x25" means 25 unseal-mark packs (= 250 marks); item_count stores marks.
PACK_TYPES: list[tuple[str, list[tuple[str, str, float]]]] = [
    (
        "Kampfkraft Paket",
        [
            ("Trainingstrank x25", "training_potion", 25),
            ("Höhlenschlüssel x20", "cave_key", 20),
            ("Geheimrollen-Fragmente x15", "secret_scroll_fragment", 15),
            ("Flaschen der Wahrheit x12", "bottle_of_truth", 12),
            ("Gabe des Myoboku-Bergs x25", "myoboku_balance", 25),
            ("Weisheit des Myoboku-Bergs x25", "myoboku_control", 25),
            ("Erfahrung des Myoboku-Bergs x25", "myoboku_toad", 25),
            ("Niedrige Veredelungszeichen x20", "refine_mark_low", 20),
            ("Mittlere Veredelungszeichen x12", "refine_mark_mid", 12),
            ("Höhere Veredelungszeichen x6", "refine_mark_high", 6),
            ("Top Veredelungszeichen x4", "refine_mark_top", 4),
            ("Entsiegelungspakete x25", "unseal_mark", 250),
            ("Amulettpaket x2", "amulet_stone", 2),
        ],
    ),
    (
        "Kampfkraft Paket 2",
        [
            ("Trainingstrank x25", "training_potion", 25),
            ("Höhlenschlüssel x20", "cave_key", 20),
            ("Geheimrollen-Fragmente x13", "secret_scroll_fragment", 13),
            ("Flaschen der Wahrheit x10", "bottle_of_truth", 10),
            ("Gabe des Myoboku-Bergs x25", "myoboku_balance", 25),
            ("Weisheit des Myoboku-Bergs x25", "myoboku_control", 25),
            ("Erfahrung des Myoboku-Bergs x25", "myoboku_toad", 25),
            ("Ernte auf dem Myoboku-Berg x25", "myoboku_tai", 25),
            ("Niedrige Veredelungszeichen x20", "refine_mark_low", 20),
            ("Mittlere Veredelungszeichen x12", "refine_mark_mid", 12),
            ("Höhere Veredelungszeichen x6", "refine_mark_high", 6),
            ("Top Veredelungszeichen x4", "refine_mark_top", 4),
            ("Entsiegelungspakete x25", "unseal_mark", 250),
            ("Amulettpaket x2", "amulet_stone", 2),
            ("Kampftaktikfragment-Auswahlpaket x1", "combat_tactic_fragment_choice_pack", 1),
        ],
    ),
]


def parse_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", errors="replace", newline="") as handle:
        reader = csv.reader(handle)
        rows = [row for row in reader]
    while rows and all(not cell.strip() for cell in rows[0]):
        rows.pop(0)
    if not rows:
        return []
    header = [h.strip() for h in rows[0]]
    data: list[dict[str, str]] = []
    for row in rows[1:]:
        if not any(cell.strip() for cell in row):
            continue
        data.append({header[i]: (row[i].strip() if i < len(row) else "") for i in range(len(header))})
    return data


def sql_quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def parse_target_level(level_field: str) -> int | None:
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


def _num(value: str) -> float:
    text = str(value or "").strip().replace("%", "")
    if text in {"", "-"}:
        return 0.0
    return float(text)


def build_dump() -> str:
    systems: list[tuple[int, str, str]] = []
    levels: list[tuple[int, int, int, float]] = []
    costs: list[tuple[int, int, int, str, float]] = []
    teamarbeit_steps: list[tuple[int, int, int, float]] = []
    next_system_id = 1
    next_level_id = 1
    next_cost_id = 1

    def add_system(name: str, display: str) -> int:
        nonlocal next_system_id
        sid = next_system_id
        systems.append((sid, name, display))
        next_system_id += 1
        return sid

    def add_level(system_id: int, level: int, gain: float, level_costs: list[tuple[str, float]]) -> None:
        nonlocal next_level_id, next_cost_id
        if gain <= 0 or not level_costs:
            return
        lid = next_level_id
        levels.append((lid, system_id, level, gain))
        next_level_id += 1
        for item_type, count in level_costs:
            if count <= 0:
                continue
            costs.append((next_cost_id, system_id, level, item_type, float(count)))
            next_cost_id += 1

    # --- Amulets ---
    amulette_id = add_system("amulette", "Amulette")
    for row in parse_rows(ROOT / "Tempo Systems" / "Amulets" / "amulets.csv"):
        lv = parse_target_level(row.get("LEVEL", ""))
        if lv is None:
            continue
        gain = _num(row.get("Tempo +"))
        cost = _num(row.get("COST"))
        if gain > 0 and cost > 0:
            add_level(amulette_id, lv, gain, [("amulet_stone", cost)])

    # --- Refine (5 slots share the curve) ---
    refine_slots = [
        ("veredelung_helm", "Veredelung Helm"),
        ("veredelung_klinge", "Veredelung Klinge"),
        ("veredelung_ruestung", "Veredelung Rüstung"),
        ("veredelung_schriftrolle", "Veredelung Schriftrolle"),
        ("veredelung_kette", "Veredelung Kette"),
    ]
    refine_map = {
        "Niedrige Veredelungszeichen": "refine_mark_low",
        "Mittlere Veredelungszeichen": "refine_mark_mid",
        "Höhere Veredelungszeichen": "refine_mark_high",
        "Top Veredelungszeichen": "refine_mark_top",
    }
    refine_levels: list[tuple[int, float, str, float]] = []
    for row in parse_rows(ROOT / "Tempo Systems" / "Refine" / "refine.csv"):
        lv = parse_target_level(row.get("Level", ""))
        if lv is None:
            continue
        gain = _num(row.get("Tempo +"))
        cost = _num(row.get("Base Cost") or row.get("Discounted Cost"))
        item = refine_map.get(row.get("Veredlungszeichen", "").strip())
        if gain > 0 and cost > 0 and item:
            refine_levels.append((lv, gain, item, cost))
    for name, display in refine_slots:
        sid = add_system(name, display)
        for lv, gain, item, cost in refine_levels:
            add_level(sid, lv, gain, [(item, cost)])

    # --- Script stones (aggregate; runtime expands to 5) ---
    stone_id = add_system("schriftsteine", "Schriftsteine")
    for row in parse_rows(ROOT / "Tempo Systems" / "Script Stones" / "script_stones.csv"):
        lv = parse_target_level(row.get("Level", ""))
        if lv is None:
            continue
        gain = _num(row.get("Tempo +"))
        cost = _num(row.get("Avg. Key Cost") or row.get("Key Cost") or row.get("Keys"))
        # Column names vary slightly across exports.
        if cost <= 0:
            for key, value in row.items():
                if "key" in key.lower() or "schlüssel" in key.lower() or "schlussel" in key.lower():
                    cost = _num(value)
                    if cost > 0:
                        break
        if gain > 0 and cost > 0:
            add_level(stone_id, lv, gain, [("cave_key", cost)])

    # --- Secret scrolls: CSV row N is leave-cost for level N; reach level N costs row N-1 ---
    scroll_rows = parse_rows(ROOT / "Tempo Systems" / "Secret Scrolls" / "secret_scrolls.csv")
    leave_cost: dict[int, tuple[float, float]] = {}
    gains: dict[int, float] = {}
    for row in scroll_rows:
        if not str(row.get("Level", "")).strip().isdigit():
            continue
        lv = int(row["Level"])
        gains[lv] = _num(row.get("Tempo +"))
        leave_cost[lv] = (_num(row.get("Geheimrollen-Fragment")), _num(row.get("Flasche der Wahrheit")))

    def scroll_costs_for(system_name: str, level: int) -> list[tuple[str, float]]:
        source = leave_cost.get(level - 1)
        if source is None:
            return []
        fragments, bottles = source
        units = SCROLL_UNITS.get(system_name, DEFAULT_SCROLL_UNITS)
        if fragments and fragments % 7:
            raise SystemExit(f"Fragment cost {fragments} for leave-level {level - 1} is not a multiple of 7")
        out: list[tuple[str, float]] = []
        if fragments > 0:
            out.append(("secret_scroll_fragment", fragments / 7 * units))
        if bottles > 0:
            out.append(("bottle_of_truth", bottles))
        return out

    scroll_systems = [("geheimrollen", "Geheimrollen"), *SECRET_SCROLLS]
    for name, display in scroll_systems:
        sid = add_system(name, display)
        for lv in sorted(gains):
            gain = REDUCED_SCROLL_GAINS.get(lv, gains[lv]) if name in REDUCED_SCROLL_SYSTEMS else gains[lv]
            level_costs = scroll_costs_for(name, lv)
            add_level(sid, lv, gain, level_costs)

    # --- Spirits: aggregate + each red spirit ---
    spirit_rows = parse_rows(ROOT / "Tempo Systems" / "Spirits" / "spirits.csv")
    spirit_levels: list[tuple[int, float, float, float]] = []
    for index, row in enumerate(spirit_rows, start=1):
        level_field = row.get("Level", "").strip()
        lv = int(level_field) if level_field.isdigit() else index
        gain = _num(row.get("Tempo +"))
        c1 = _num(row.get("Beschwörungsverträge"))
        c2 = _num(row.get("Entsiegelungszeichen"))
        if gain > 0 and (c1 > 0 or c2 > 0):
            spirit_levels.append((lv, gain, c1, c2))

    for name, display in [("geister", "Geister"), *RED_GEIST_SPIRITS]:
        sid = add_system(name, display)
        for lv, gain, c1, c2 in spirit_levels:
            level_costs = []
            if c1 > 0:
                level_costs.append(("summon_contract", c1))
            if c2 > 0:
                level_costs.append(("unseal_mark", c2))
            add_level(sid, lv, gain, level_costs)

    for row in parse_rows(ROOT / "Tempo Systems" / "Teamwork" / "teamwork_steps.csv"):
        lv = int(str(row.get("level", "")).strip() or "0")
        total_steps = int(str(row.get("total_steps", "")).strip() or "0")
        step = int(str(row.get("step", "")).strip() or "0")
        tempo = _num(row.get("tempo_gain"))
        if lv > 0 and total_steps > 0 and step > 0 and tempo > 0:
            teamarbeit_steps.append((lv, total_steps, step, tempo))

    # --- Teamwork ---
    team_id = add_system("teamarbeit", "Teamarbeit")
    for row in parse_rows(ROOT / "Tempo Systems" / "Teamwork" / "teamwork.csv"):
        if not str(row.get("Level", "")).strip().isdigit():
            continue
        lv = int(row["Level"])
        gain = _num(row.get("Tempo Anstieg"))
        cost = _num(row.get("Pots Req.") or row.get("Cost Per Node"))
        if gain > 0 and cost > 0:
            add_level(team_id, lv, gain, [("training_potion", cost)])

    # --- Myoboku ---
    myoboku_files = [
        ("myoboku_balance", "Myoboku Gleichgewichtstraining", "myoboku_balance.csv"),
        ("myoboku_control", "Myoboku Kontrolle", "myoboku_control.csv"),
        ("myoboku_toad", "Myoboku Krötenhandschlag", "myoboku_toad.csv"),
        ("myoboku_tai", "Myoboku Tai Training", "myoboku_tai.csv"),
        ("myoboku_ninjutsu", "Myoboku Nin-Jutsu-Spezialtraining", "myoboku_ninjutsu.csv"),
    ]
    for name, display, filename in myoboku_files:
        sid = add_system(name, display)
        for row in parse_rows(ROOT / "Tempo Systems" / "Mt Myoboku" / filename):
            page = row.get("Seite", "").strip()
            if not page.isdigit():
                continue
            lv = int(page)
            gain = _num(row.get("Tempo +"))
            etappen = _num(row.get("Etappen"))
            per = _num(row.get("pro Etappe"))
            cost = etappen * per
            if gain > 0 and cost > 0:
                add_level(sid, lv, gain, [(name, cost)])

    lines: list[str] = [
        "BEGIN TRANSACTION;",
        'CREATE TABLE IF NOT EXISTS "pack_option" (',
        '\t"id"\tINTEGER,',
        '\t"pack_type_id"\tINTEGER NOT NULL,',
        '\t"description"\tTEXT NOT NULL,',
        '\t"item_type"\tTEXT NOT NULL,',
        '\t"item_count"\tREAL NOT NULL,',
        '\tPRIMARY KEY("id" AUTOINCREMENT),',
        '\tFOREIGN KEY("pack_type_id") REFERENCES "pack_type"("id") ON DELETE CASCADE',
        ");",
        'CREATE TABLE IF NOT EXISTS "pack_type" (',
        '\t"id"\tINTEGER,',
        '\t"name"\tTEXT NOT NULL UNIQUE,',
        '\tPRIMARY KEY("id" AUTOINCREMENT)',
        ");",
        'CREATE TABLE IF NOT EXISTS "tempo_cost_option" (',
        '\t"id"\tINTEGER,',
        '\t"system_id"\tINTEGER NOT NULL,',
        '\t"level"\tINTEGER NOT NULL,',
        '\t"item_type"\tTEXT NOT NULL,',
        '\t"item_count"\tREAL NOT NULL,',
        '\tPRIMARY KEY("id" AUTOINCREMENT),',
        '\tUNIQUE("system_id","level","item_type"),',
        '\tFOREIGN KEY("system_id") REFERENCES "tempo_system"("id") ON DELETE CASCADE',
        ");",
        'CREATE TABLE IF NOT EXISTS "tempo_level" (',
        '\t"id"\tINTEGER,',
        '\t"system_id"\tINTEGER NOT NULL,',
        '\t"level"\tINTEGER NOT NULL,',
        '\t"speed_gain"\tREAL NOT NULL,',
        '\tPRIMARY KEY("id" AUTOINCREMENT),',
        '\tUNIQUE("system_id","level"),',
        '\tFOREIGN KEY("system_id") REFERENCES "tempo_system"("id") ON DELETE CASCADE',
        ");",
        'CREATE TABLE IF NOT EXISTS "tempo_system" (',
        '\t"id"\tINTEGER,',
        '\t"name"\tTEXT NOT NULL UNIQUE,',
        '\t"display_name"\tTEXT NOT NULL,',
        '\tPRIMARY KEY("id" AUTOINCREMENT)',
        ");",
        'CREATE TABLE IF NOT EXISTS "teamarbeit_step" (',
        '\t"id"\tINTEGER,',
        '\t"level"\tINTEGER NOT NULL,',
        '\t"total_steps"\tINTEGER NOT NULL,',
        '\t"step"\tINTEGER NOT NULL,',
        '\t"tempo_gain"\tREAL NOT NULL,',
        '\tPRIMARY KEY("id" AUTOINCREMENT),',
        '\tUNIQUE("level","step")',
        ");",
    ]

    pack_option_id = 1
    for pack_id, (pack_name, rewards) in enumerate(PACK_TYPES, start=1):
        lines.append(f'INSERT INTO "pack_type" VALUES ({pack_id},{sql_quote(pack_name)});')
        for description, item_type, count in rewards:
            lines.append(
                f'INSERT INTO "pack_option" VALUES ({pack_option_id},{pack_id},{sql_quote(description)},'
                f"{sql_quote(item_type)},{float(count)});"
            )
            pack_option_id += 1

    for sid, name, display in systems:
        lines.append(f'INSERT INTO "tempo_system" VALUES ({sid},{sql_quote(name)},{sql_quote(display)});')
    for lid, sid, lv, gain in levels:
        lines.append(f'INSERT INTO "tempo_level" VALUES ({lid},{sid},{lv},{gain});')
    for cid, sid, lv, item_type, count in costs:
        lines.append(
            f'INSERT INTO "tempo_cost_option" VALUES ({cid},{sid},{lv},{sql_quote(item_type)},{float(count)});'
        )
    for tid, (lv, total_steps, step, tempo) in enumerate(teamarbeit_steps, start=1):
        lines.append(
            f'INSERT INTO "teamarbeit_step" VALUES ({tid},{lv},{total_steps},{step},{float(tempo)});'
        )

    lines.append("COMMIT;")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Rebuild dbtempo.sql from Tempo Systems CSVs.")
    parser.add_argument("--out", type=Path, default=ROOT / "dbtempo.sql", help="Output SQLite dump path")
    args = parser.parse_args()
    text = build_dump()
    args.out.write_text(text, encoding="utf-8")
    print(f"Wrote {args.out} ({len(text.splitlines())} lines)")


if __name__ == "__main__":
    main()
