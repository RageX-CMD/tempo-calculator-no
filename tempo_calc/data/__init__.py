from __future__ import annotations

import math
import sqlite3
from pathlib import Path

try:
    import mysql.connector as mysql_connector
except ImportError:
    mysql_connector = None

from tempo_calc.data.csv_loader import _read_csv

__all__ = ["_read_csv"]
from tempo_calc.models import LevelRequirement, PackOption, PowerSystem
from tempo_calc.paths import _resource_dir
from tempo_calc.settings import _parse_float, _parse_int, _parse_target_level

def _load_amulette(path: Path) -> PowerSystem:
    """EN: Load the amulet level curve; its "Tempo +" is a raw percentage, not a flat value.

    DE: Lädt die Amulett-Levelkurve; "Tempo +" ist hier ein Prozentwert, kein fester Wert.
    """
    rows = _read_csv(path)
    levels = []
    for row in rows:
        level_field = str(row.get("LEVEL", "")).strip()
        try:
            target_level = _parse_target_level(level_field)
        except ValueError:
            continue
        cost = _parse_int(row.get("COST"))
        speed_gain = _parse_float(row.get("Tempo +"))
        if speed_gain <= 0 or cost <= 0:
            continue
        levels.append(LevelRequirement(level=target_level, cost_options=[{"amulet_stone": float(cost)}], speed_gain=speed_gain))
    return PowerSystem(name="amulette", display_name="Amulets", levels=levels)


def _load_myoboku_system(path: Path, system_name: str, display_name: str, item_type: str) -> PowerSystem:
    """EN: Load one Myoboku training track; a level ("Seite") costs Etappen x pro Etappe.

    DE: Lädt eine Myoboku-Trainingsart; ein Level ("Seite") kostet Etappen x pro Etappe.
    """
    rows = _read_csv(path)
    levels = []
    for row in rows:
        page = row.get("Seite")
        etappen = _parse_int(row.get("Etappen"))
        per_etappe = _parse_int(row.get("pro Etappe"))
        speed_gain = _parse_float(row.get("Tempo +"))
        if page is None or speed_gain <= 0 or etappen <= 0 or per_etappe <= 0:
            continue
        target_level = _parse_int(page)
        cost = etappen * per_etappe
        levels.append(LevelRequirement(level=target_level, cost_options=[{item_type: cost}], speed_gain=speed_gain))
    return PowerSystem(name=system_name, display_name=display_name, levels=levels)


SECRET_SCROLL_UNITS: dict[str, int] = {
    "geheimrolle_kampffahig": 6,
    "geheimrolle_wunderhande": 5,
}
DEFAULT_SECRET_SCROLL_UNITS = 7
REDUCED_SECRET_SCROLL_GAINS: dict[int, float] = {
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
REDUCED_SECRET_SCROLL_SYSTEMS = frozenset(
    {
        "geheimrolle_hart_im_nehmen",
        "geheimrolle_nin_jutsu_beherrschen",
        "geheimrolle_kampffahig",
        "geheimrolle_wunderhande",
        "geheimrolle_starker_korper",
    }
)
SECRET_SCROLL_SYSTEMS: tuple[tuple[str, str], ...] = (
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
)


def _load_geheimrollen(path: Path) -> PowerSystem:
    """EN: Load the Geheimrollen level curve.

    A CSV row lists the tempo gained when *reaching* that level, but the costs required
    to *leave* it for the next one - the last row therefore has cost 0. So reaching
    level N costs what row N-1 lists. Fragments and bottles are both required together,
    not alternatives.
    """
    rows = _read_csv(path)
    levels = []
    previous_costs: dict[str, float] = {}
    for row in rows:
        level_field = str(row.get("Level", "")).strip()
        if not level_field.isdigit():
            continue
        target_level = int(level_field)
        speed_gain = _parse_float(row.get("Tempo +"))
        if previous_costs and speed_gain > 0:
            levels.append(
                LevelRequirement(level=target_level, cost_options=[dict(previous_costs)], speed_gain=speed_gain)
            )
        previous_costs = {}
        cost_a = _parse_int(row.get("Geheimrollen-Fragment"))
        cost_b = _parse_int(row.get("Flasche der Wahrheit"))
        if cost_a > 0:
            previous_costs["secret_scroll_fragment"] = cost_a
        if cost_b > 0:
            previous_costs["bottle_of_truth"] = cost_b
    return PowerSystem(name="geheimrollen", display_name="Secret Scrolls", levels=levels)


def _expand_geheimrolle_systems(template: PowerSystem) -> list[PowerSystem]:
    """EN: Copy the shared scroll curve onto every individual secret scroll.

    Fragment costs are scaled by scroll units (default 7). A few scrolls also use a
    reduced tempo curve from historical EU data.
    """
    if not template.levels:
        return []
    expanded: list[PowerSystem] = []
    for name, display_name in SECRET_SCROLL_SYSTEMS:
        units = SECRET_SCROLL_UNITS.get(name, DEFAULT_SECRET_SCROLL_UNITS)
        levels: list[LevelRequirement] = []
        for req in template.levels:
            gain = REDUCED_SECRET_SCROLL_GAINS.get(req.level, req.speed_gain) if name in REDUCED_SECRET_SCROLL_SYSTEMS else req.speed_gain
            cost_options: list[dict[str, float]] = []
            for option in req.cost_options:
                scaled = dict(option)
                if "secret_scroll_fragment" in scaled:
                    base = float(scaled["secret_scroll_fragment"])
                    scaled["secret_scroll_fragment"] = base / DEFAULT_SECRET_SCROLL_UNITS * units
                cost_options.append(scaled)
            levels.append(LevelRequirement(level=req.level, cost_options=cost_options, speed_gain=gain))
        expanded.append(PowerSystem(name=name, display_name=display_name, levels=levels))
    return expanded


# Red spirit tracks share the same level curve as the legacy aggregate `geister` system.
RED_GEIST_SPIRITS: tuple[tuple[str, str], ...] = (
    ("geist_kurama_jung", "Kurama [Young]"),
    ("geist_shima", "Shima"),
    ("geist_grosse_spinne", "Giant Spider"),
    ("geist_hunderfussler", "Centipede"),
    ("geist_manda_ryuuchidou", "Manda [Ryuuchidou]"),
    ("geist_aoda", "Aoda"),
    ("geist_gamakichi_grosser_ninja_krieg", "Gamakichi [Great Ninja War]"),
    ("geist_gamahiro", "Gamahiro"),
    ("geist_manda", "Manda"),
    ("geist_fukasaku", "Fukasaku"),
    ("geist_katsuyu", "Katsuyu"),
    ("geist_fuenffaches_rashomon", "Fivefold Rashomon"),
    ("geist_hai", "Hai"),
)

GEIST_LEVEL_OPTIONS: tuple[tuple[int, str], ...] = (
    (0, "0 - Not unlocked"),
    (1, "1 - Wind"),
    (2, "2 - Lightning"),
    (3, "3 - Fire"),
    (4, "4 - Water"),
    (5, "5 - Mountain"),
    (6, "6 - Lake"),
    (7, "7 - Earth"),
    (8, "8 - Explosive"),
)
GEIST_LEVEL_LABELS: tuple[str, ...] = tuple(label for _level, label in GEIST_LEVEL_OPTIONS)
_GEIST_LEVEL_BY_LABEL: dict[str, int] = {label: level for level, label in GEIST_LEVEL_OPTIONS}
# Older German profile labels still map to the same levels.
_GEIST_LEVEL_BY_LABEL.update(
    {
        "0 - Nicht freigeschaltet": 0,
        "1 - Wind": 1,
        "2 - Lightning": 2,
        "3 - Fire": 3,
        "4 - Water": 4,
        "5 - Mountain": 5,
        "6 - Lake": 6,
        "7 - Earth": 7,
        "8 - Explosive": 8,
    }
)


def _format_geist_level(level: int) -> str:
    """EN: Turn a numeric spirit level into its GUI label (e.g. 3 -> "3 - Fire").

    DE: Wandelt ein Geist-Level in die Beschriftung der Oberfläche um (z.B. 3 -> "3 - Fire").
    """
    for value, label in GEIST_LEVEL_OPTIONS:
        if value == level:
            return label
    return GEIST_LEVEL_OPTIONS[0][1]


def _parse_geist_level(value: str, field_name: str) -> int:
    """EN: Read a spirit level back from its GUI label or a plain number 0-8.

    DE: Liest ein Geist-Level aus der Beschriftung der Oberfläche oder einer Zahl 0-8.
    """
    text = str(value).strip()
    if text == "":
        return 0
    if text in _GEIST_LEVEL_BY_LABEL:
        return _GEIST_LEVEL_BY_LABEL[text]
    try:
        parsed = int(text)
        if 0 <= parsed <= 8:
            return parsed
    except ValueError:
        pass
    raise ValueError(f"Please select a valid level for {field_name}.")


def _expand_geist_systems(template: PowerSystem) -> list[PowerSystem]:
    """EN: Copy the shared spirit level curve onto every individual red spirit.

    DE: Überträgt die gemeinsame Geist-Levelkurve auf jeden einzelnen roten Geist.
    """
    if not template.levels:
        return []
    return [
        PowerSystem(name=name, display_name=display_name, levels=list(template.levels))
        for name, display_name in RED_GEIST_SPIRITS
    ]


def _load_geister(path: Path) -> PowerSystem:
    """EN: Load the shared spirit curve; each level needs contracts and unseal marks together.

    DE: Lädt die gemeinsame Geist-Kurve; jedes Level braucht Verträge und
    Entsiegelungszeichen gleichzeitig.
    """
    rows = _read_csv(path)
    levels = []
    for index, row in enumerate(rows):
        target_level = index + 1
        cost_contracts = _parse_int(row.get("Beschwörungsverträge"))
        cost_signs = _parse_int(row.get("Entsiegelungszeichen"))
        speed_gain = _parse_float(row.get("Tempo +"))
        if cost_contracts == 0 and cost_signs == 0:
            continue
        levels.append(LevelRequirement(
            level=target_level,
            cost_options=[{"summon_contract": cost_contracts, "unseal_mark": cost_signs}],
            speed_gain=speed_gain,
        ))
    return PowerSystem(name="geister", display_name="Spirits", levels=levels)


def _load_veredelung_systems(path: Path) -> list[PowerSystem]:
    """EN: Load the refinement curve and copy it onto the five equipment slots.

    Which mark type a level consumes (low/mid/high/top) comes from the CSV column.

    DE: Lädt die Veredelungskurve und überträgt sie auf die fünf Ausrüstungsslots.

    Welche Zeichenart ein Level verbraucht (niedrig/mittel/höher/top), steht in der
    CSV-Spalte.
    """
    rows = _read_csv(path)
    type_map = {
        "Niedrige Veredelungszeichen": "refine_mark_low",
        "Mittlere Veredelungszeichen": "refine_mark_mid",
        "Höhere Veredelungszeichen": "refine_mark_high",
        "Top Veredelungszeichen": "refine_mark_top",
    }
    levels = []
    for row in rows:
        level_field = str(row.get("Level", "")).strip()
        try:
            target_level = _parse_target_level(level_field)
        except ValueError:
            continue
        cost = _parse_int(row.get("Base Cost") or row.get("Discounted Cost"))
        item_label = str(row.get("Veredlungszeichen", "")).strip()
        item_type = type_map.get(item_label)
        if not item_type or cost == 0:
            continue
        speed_gain = _parse_float(row.get("Tempo +"))
        levels.append(LevelRequirement(level=target_level, cost_options=[{item_type: cost}], speed_gain=speed_gain))

    if not levels:
        return []

    system_templates = [
        ("veredelung_helm", "Refine Helm"),
        ("veredelung_klinge", "Refine Blade"),
        ("veredelung_ruestung", "Refine Armor"),
        ("veredelung_schriftrolle", "Refine Scroll"),
        ("veredelung_kette", "Refine Necklace"),
    ]
    return [PowerSystem(name=name, display_name=display_name, levels=list(levels)) for name, display_name in system_templates]


def _load_schriftsteine(path: Path) -> PowerSystem:
    """EN: Load the scripture stone curve; cost is the average number of cave keys per level.

    DE: Lädt die Schriftstein-Kurve; die Kosten sind die durchschnittlichen
    Höhlenschlüssel pro Level.
    """
    rows = _read_csv(path)
    levels = []
    for row in rows:
        level_field = str(row.get("Level", "")).strip()
        try:
            target_level = _parse_target_level(level_field)
        except ValueError:
            continue
        cost = _parse_float(row.get("Avg. Keys"))
        speed_gain = _parse_float(row.get("Tempo +"))
        if cost <= 0.0:
            continue
        levels.append(LevelRequirement(level=target_level, cost_options=[{"cave_key": cost}], speed_gain=speed_gain))
    return PowerSystem(name="schriftsteine", display_name="Script Stones", levels=levels)


# A player owns five Schriftsteine, each levelled independently but all sharing the
# same cost/tempo table, so the loaded aggregate system is expanded into five slots
# (same approach as Veredelung).
SCHRIFTSTEIN_SLOTS: tuple[tuple[str, str], ...] = tuple(
    (f"schriftstein_{index}", f"Script Stone {index}") for index in range(1, 6)
)
SCHRIFTSTEIN_SYSTEM_NAMES: tuple[str, ...] = tuple(name for name, _display in SCHRIFTSTEIN_SLOTS)


def _expand_schriftstein_systems(systems: list[PowerSystem]) -> list[PowerSystem]:
    """EN: Replace the aggregate "schriftsteine" system with the five individual stones.

    Applied to every data source (SQLite dump, CSV, MySQL) so all of them yield the
    same per-stone systems.

    DE: Ersetzt das Sammel-System "schriftsteine" durch die fünf einzelnen Steine.

    Wird auf jede Datenquelle angewendet (SQLite-Dump, CSV, MySQL), damit alle die
    gleichen Einzelsysteme liefern.
    """
    if any(system.name in SCHRIFTSTEIN_SYSTEM_NAMES for system in systems):
        return systems

    expanded: list[PowerSystem] = []
    for system in systems:
        if system.name != "schriftsteine":
            expanded.append(system)
            continue
        expanded.extend(
            PowerSystem(name=name, display_name=display_name, levels=list(system.levels))
            for name, display_name in SCHRIFTSTEIN_SLOTS
        )
    return expanded


def _migrate_schriftstein_levels(levels: dict[str, int]) -> dict[str, int]:
    """EN: Map a legacy single "schriftsteine" level onto the five per-stone levels.

    DE: Überträgt ein altes einzelnes "schriftsteine"-Level auf die fünf Einzelsteine.
    """
    if "schriftsteine" not in levels:
        return levels
    migrated = dict(levels)
    legacy_level = int(migrated.pop("schriftsteine", 0) or 0)
    for name in SCHRIFTSTEIN_SYSTEM_NAMES:
        migrated.setdefault(name, legacy_level)
    return migrated


def _connect_mysql(config: dict[str, str]):
    """EN: Open a MySQL connection for the optional --use-mysql data source.

    DE: Öffnet eine MySQL-Verbindung für die optionale Datenquelle --use-mysql.
    """
    if mysql_connector is None:
        raise RuntimeError("MySQL connector is not installed. Install mysql-connector-python to use MySQL input.")
    return mysql_connector.connect(
        host=config["host"],
        user=config["user"],
        password=config["password"],
        database=config["database"],
        port=int(config.get("port", 3306)),
    )


def _build_power_systems_from_mysql(config: dict[str, str]) -> list[PowerSystem]:
    """EN: Load systems, levels and costs from MySQL; systems without levels are dropped.

    DE: Lädt Systeme, Level und Kosten aus MySQL; Systeme ohne Level werden verworfen.
    """
    connection = _connect_mysql(config)
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("SELECT id, name, display_name FROM tempo_system ORDER BY id")
        systems = []
        system_map = {}
        for row in cursor.fetchall():
            system = PowerSystem(name=row["name"], display_name=row["display_name"], levels=[])
            systems.append(system)
            system_map[row["id"]] = system

        cursor.execute("SELECT id, system_id, level, speed_gain FROM tempo_level ORDER BY system_id, level")
        level_map = {}
        for row in cursor.fetchall():
            mapped_system = system_map.get(row["system_id"])
            if mapped_system is None:
                continue
            requirement = LevelRequirement(
                level=int(row["level"]),
                cost_options=[],
                speed_gain=float(row["speed_gain"]),
            )
            mapped_system.levels.append(requirement)
            level_map[row["id"]] = requirement

        cursor.execute("SELECT level_id, item_type, item_count FROM tempo_cost_option ORDER BY id")
        for row in cursor.fetchall():
            mapped_requirement = level_map.get(row["level_id"])
            if mapped_requirement is None:
                continue
            mapped_requirement.cost_options.append({row["item_type"]: float(row["item_count"])})

        return [system for system in systems if system.levels]
    finally:
        connection.close()


def _build_cost_options_for_level(system_name: str, entries: list[tuple[str, float]]) -> list[dict[str, float]]:
    """EN: Turn the raw (item_type, count) rows for one (system, level) into cost_options.

    Most systems have only one cost item per level, so this is trivial. Some systems
    need MULTIPLE items spent together (combined) to reach a level: "geister" needs
    summon contracts AND unseal marks at once, and "geheimrollen" (including each of
    the individual "geheimrolle_*" scroll tracks) needs scroll fragments AND bottles
    of truth at once (confirmed - these are not alternatives, both are required
    simultaneously for every level).

    DE: Wandelt die rohen (Item, Anzahl)-Zeilen eines (System, Level) in cost_options um.

    Die meisten Systeme haben nur ein Kostenitem pro Level, das ist also trivial. Manche
    brauchen MEHRERE Items gleichzeitig: "geister" verlangt Beschwörungsverträge UND
    Entsiegelungszeichen zusammen, "geheimrollen" (samt aller einzelnen
    "geheimrolle_*"-Rollen) Fragmente UND Flaschen der Wahrheit zusammen (bestätigt - das
    sind keine Alternativen, beides ist auf jeder Stufe gleichzeitig fällig).
    """
    if not entries:
        return []
    if system_name == "geister" or system_name.startswith("geist_") or system_name == "geheimrollen" or system_name.startswith("geheimrolle_"):
        merged: dict[str, float] = {}
        for item_type, count in entries:
            merged[item_type] = merged.get(item_type, 0.0) + count
        return [merged] if merged else []
    return [{item_type: count} for item_type, count in entries]


def _load_from_sqlite(sql_dump_path: Path) -> tuple[list[PowerSystem], dict[str, list[PackOption]], dict[int, tuple[int, dict[int, float]]]]:
    """EN: Load tempo systems and pack options directly from the dbtempo.sql dump.

    dbtempo.sql is a SQLite text dump (BEGIN TRANSACTION / CREATE TABLE / INSERT / COMMIT),
    so it is executed against an in-memory SQLite database and then queried normally.

    DE: Lädt Tempo-Systeme und Paketinhalte direkt aus dem Dump dbtempo.sql.

    dbtempo.sql ist ein SQLite-Textdump (BEGIN TRANSACTION / CREATE TABLE / INSERT /
    COMMIT); er wird in einer Datenbank im Arbeitsspeicher ausgeführt und dann normal
    abgefragt. Es entsteht keine Datei auf der Platte.
    """
    if not sql_dump_path.exists():
        raise RuntimeError(f"SQLite dump not found at {sql_dump_path}")

    script = sql_dump_path.read_text(encoding="utf-8")
    conn = sqlite3.connect(":memory:")
    try:
        conn.row_factory = sqlite3.Row
        conn.executescript(script)
        cur = conn.cursor()

        # --- tempo systems -------------------------------------------------
        cur.execute("SELECT id, name, display_name FROM tempo_system ORDER BY id")
        system_by_id = {row["id"]: {"name": row["name"], "display_name": row["display_name"]} for row in cur.fetchall()}

        cur.execute("SELECT system_id, level, item_type, item_count FROM tempo_cost_option ORDER BY system_id, level, id")
        raw_costs: dict[tuple[int, int], list[tuple[str, float]]] = {}
        for row in cur.fetchall():
            key = (row["system_id"], row["level"])
            raw_costs.setdefault(key, []).append((row["item_type"], float(row["item_count"])))

        cur.execute("SELECT system_id, level, speed_gain FROM tempo_level ORDER BY system_id, level")
        levels_by_system: dict[int, list[LevelRequirement]] = {}
        for row in cur.fetchall():
            sid = row["system_id"]
            info = system_by_id.get(sid)
            if info is None:
                continue
            entries = raw_costs.get((sid, row["level"]), [])
            cost_options = _build_cost_options_for_level(info["name"], entries)
            if not cost_options:
                # No known cost for this level -> can't be used in the optimizer.
                continue
            requirement = LevelRequirement(level=int(row["level"]), cost_options=cost_options, speed_gain=float(row["speed_gain"]))
            levels_by_system.setdefault(sid, []).append(requirement)

        power_systems_result: list[PowerSystem] = []
        for sid, info in system_by_id.items():
            lvls = levels_by_system.get(sid, [])
            if not lvls:
                continue
            lvls.sort(key=lambda requirement: requirement.level)
            power_systems_result.append(PowerSystem(name=info["name"], display_name=info["display_name"], levels=lvls))

        # --- pack options ----------------------------------------------------
        cur.execute(
            """
            SELECT pt.name AS pack_type, po.description AS description,
                   po.item_type AS item_type, po.item_count AS item_count
            FROM pack_option po
            JOIN pack_type pt ON po.pack_type_id = pt.id
            ORDER BY pt.id, po.id
            """
        )
        pack_type_options: dict[str, list[PackOption]] = {}
        for row in cur.fetchall():
            raw_count = float(row["item_count"])
            if not math.isclose(raw_count, round(raw_count), abs_tol=1e-9):
                raise RuntimeError(
                    f"Non-integral pack_option count for {row['pack_type']!r} "
                    f"({row['description']!r}): {raw_count}"
                )
            pack_type_options.setdefault(row["pack_type"], []).append(
                PackOption(row["pack_type"], row["description"], row["item_type"], round(raw_count))
            )

        from tempo_calc.teamarbeit import load_teamarbeit_step_config_from_sqlite

        teamarbeit_level_config = load_teamarbeit_step_config_from_sqlite(conn)
        return power_systems_result, pack_type_options, teamarbeit_level_config
    finally:
        conn.close()


def _resolve_amulette_percentages(systems: list[PowerSystem], levels: dict[str, int]) -> list[PowerSystem]:
    """EN: Amulette's "speed_gain" is stored as a raw percentage (e.g. 15.0 == 15%) that
    buffs the player's current Schriftsteine tempo total, not a flat tempo value.

    This converts each Amulette level's stored percentage into an equivalent flat
    tempo number based on the tempo already earned from all five Schriftsteine at
    their given current levels, so the rest of the optimizer (which assumes flat,
    additive speed_gain values) can treat it like any other system.

    Note: this is an approximation. If Schriftsteine is *also* leveled up within
    the same optimization run, Amulette's real bonus would grow accordingly, but
    the optimizer treats systems independently, so that extra coupling is not
    modeled here.

    DE: Der "speed_gain" des Amuletts ist ein reiner Prozentwert (z.B. 15.0 == 15%), der
    das aktuelle Gesamttempo der Schriftsteine erhöht - kein fester Tempo-Wert.

    Diese Funktion rechnet den Prozentwert jeder Amulett-Stufe in einen gleichwertigen
    festen Tempo-Wert um, basierend auf dem Tempo, das die fünf Schriftsteine auf ihren
    aktuellen Leveln schon liefern. Damit kann der restliche Optimierer das Amulett wie
    jedes andere System behandeln, das feste, addierbare Werte hat.

    Hinweis: Das ist eine Näherung. Werden im selben Lauf auch die Schriftsteine
    hochgezogen, würde der echte Amulett-Bonus mitwachsen. Diese Kopplung modelliert die
    Funktion nicht - dafür gibt es _build_joint_amulette_schriftsteine_targets().
    """
    schriftsteine_base = 0.0
    for system in systems:
        if system.name not in SCHRIFTSTEIN_SYSTEM_NAMES:
            continue
        stone_level = levels.get(system.name, 0)
        schriftsteine_base += sum(req.speed_gain for req in system.levels if req.level <= stone_level)

    resolved = []
    for system in systems:
        if system.name != "amulette":
            resolved.append(system)
            continue
        new_levels = [
            LevelRequirement(
                level=req.level,
                cost_options=req.cost_options,
                speed_gain=req.speed_gain / 100.0 * schriftsteine_base,
            )
            for req in system.levels
        ]
        resolved.append(PowerSystem(name=system.name, display_name=system.display_name, levels=new_levels))
    return resolved


def _build_power_systems() -> list[PowerSystem]:
    """EN: Build all tempo systems from the CSV files under "Tempo Systems" (--use-csv)."""
    from tempo_calc.teamarbeit import _load_teamarbeit

    root = _resource_dir()
    systems = []
    systems.append(_load_amulette(root / "Tempo Systems" / "Amulets" / "amulets.csv"))
    systems.extend(
        _expand_schriftstein_systems(
            [_load_schriftsteine(root / "Tempo Systems" / "Script Stones" / "script_stones.csv")]
        )
    )
    geheim_template = _load_geheimrollen(root / "Tempo Systems" / "Secret Scrolls" / "secret_scrolls.csv")
    systems.append(geheim_template)
    systems.extend(_expand_geheimrolle_systems(geheim_template))
    geister_template = _load_geister(root / "Tempo Systems" / "Spirits" / "spirits.csv")
    systems.append(geister_template)
    systems.extend(_expand_geist_systems(geister_template))
    systems.append(_load_teamarbeit(root / "Tempo Systems" / "Teamwork" / "teamwork.csv"))
    systems.extend(_load_veredelung_systems(root / "Tempo Systems" / "Refine" / "refine.csv"))
    systems.append(_load_myoboku_system(root / "Tempo Systems" / "Mt Myoboku" / "myoboku_balance.csv", "myoboku_balance", "Myoboku Balance Training", "myoboku_balance"))
    systems.append(_load_myoboku_system(root / "Tempo Systems" / "Mt Myoboku" / "myoboku_control.csv", "myoboku_control", "Myoboku Control", "myoboku_control"))
    systems.append(_load_myoboku_system(root / "Tempo Systems" / "Mt Myoboku" / "myoboku_toad.csv", "myoboku_toad", "Myoboku Toad Handshake", "myoboku_toad"))
    systems.append(_load_myoboku_system(root / "Tempo Systems" / "Mt Myoboku" / "myoboku_tai.csv", "myoboku_tai", "Myoboku Tai Training", "myoboku_tai"))
    systems.append(_load_myoboku_system(root / "Tempo Systems" / "Mt Myoboku" / "myoboku_ninjutsu.csv", "myoboku_ninjutsu", "Myoboku Ninjutsu Training", "myoboku_ninjutsu"))
    return [system for system in systems if system.levels]
def _get_relevant_item_types(systems: list[PowerSystem]) -> list[str]:
    """Collect every item type that appears in any level cost, sorted for stable order."""
    item_types: set[str] = set()
    for system in systems:
        for level in system.levels:
            for option in level.cost_options:
                item_types.update(option.keys())
    return sorted(item_types)

