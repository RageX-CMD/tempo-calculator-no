from __future__ import annotations

import csv
from pathlib import Path

from tempo_calc.data.catalog import (
    DEFAULT_SECRET_SCROLL_UNITS,
    RED_GEIST_SPIRITS,
    REDUCED_SECRET_SCROLL_GAINS,
    REDUCED_SECRET_SCROLL_SYSTEMS,
    SECRET_SCROLL_SYSTEMS,
    SECRET_SCROLL_UNITS,
    SCHRIFTSTEIN_SLOTS,
    SCHRIFTSTEIN_SYSTEM_NAMES,
)
from tempo_calc.models import LevelRequirement, PowerSystem
from tempo_calc.paths import _resource_dir
from tempo_calc.settings import _parse_float, _parse_int, _parse_target_level


def _read_csv(path: Path, delimiter: str = ",") -> list[dict[str, str]]:
    """Read a spreadsheet export into a list of column-name -> value rows."""
    try:
        with path.open(mode="r", encoding="utf-8-sig", errors="replace") as f:
            rows = list(csv.reader(f, delimiter=delimiter))
    except FileNotFoundError:
        return []

    start = 0
    while start < len(rows) and all(str(value).strip() == "" for value in rows[start]):
        start += 1
    if start >= len(rows):
        return []

    header = rows[start]
    data_rows = rows[start + 1 :]
    result: list[dict[str, str]] = []
    for row in data_rows:
        if not any(str(value).strip() for value in row):
            continue
        result.append({header[i]: row[i] if i < len(row) else "" for i in range(len(header))})
    return result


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
