"""Load tempo systems and pack options from the bundled dbtempo.sql SQLite text dump."""

from __future__ import annotations

import math
import sqlite3
from pathlib import Path

from tempo_calc.models import LevelRequirement, PackOption, PowerSystem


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
