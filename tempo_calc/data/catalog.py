"""Static system catalog: names, slot/track expansion, cost-option rules and helpers.

Shared by every data source (CSV, SQLite dump, MySQL). No I/O happens here.
"""

from __future__ import annotations

from tempo_calc.models import LevelRequirement, PowerSystem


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

def _get_relevant_item_types(systems: list[PowerSystem]) -> list[str]:
    """Collect every item type that appears in any level cost, sorted for stable order."""
    item_types: set[str] = set()
    for system in systems:
        for level in system.levels:
            for option in level.cost_options:
                item_types.update(option.keys())
    return sorted(item_types)


def _assemble_power_systems(
    system_rows: list[tuple[int, str, str]],
    level_rows: list[tuple[int, int, float]],
    cost_rows: list[tuple[int, int, str, float]],
) -> list[PowerSystem]:
    """EN: Build PowerSystems from the shared SQL schema rows (SQLite dump and MySQL).

    ``system_rows`` = (id, name, display_name); ``level_rows`` = (system_id, level, speed_gain);
    ``cost_rows`` = (system_id, level, item_type, item_count) in id order. Levels without
    any cost row are dropped (they cannot be bought), as are systems without levels.

    DE: Baut PowerSystems aus den Zeilen des gemeinsamen SQL-Schemas (SQLite-Dump und MySQL).
    """
    system_by_id = {sid: (name, display) for sid, name, display in system_rows}
    raw_costs: dict[tuple[int, int], list[tuple[str, float]]] = {}
    for sid, level, item_type, count in cost_rows:
        raw_costs.setdefault((int(sid), int(level)), []).append((str(item_type), float(count)))

    levels_by_system: dict[int, list[LevelRequirement]] = {}
    for sid, level, gain in level_rows:
        info = system_by_id.get(sid)
        if info is None:
            continue
        cost_options = _build_cost_options_for_level(info[0], raw_costs.get((int(sid), int(level)), []))
        if not cost_options:
            continue
        levels_by_system.setdefault(sid, []).append(
            LevelRequirement(level=int(level), cost_options=cost_options, speed_gain=float(gain))
        )

    result: list[PowerSystem] = []
    for sid, (name, display) in system_by_id.items():
        lvls = levels_by_system.get(sid, [])
        if not lvls:
            continue
        lvls.sort(key=lambda requirement: requirement.level)
        result.append(PowerSystem(name=name, display_name=display, levels=lvls))
    return result
