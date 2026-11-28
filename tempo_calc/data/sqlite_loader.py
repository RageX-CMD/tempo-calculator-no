"""SQLite dump data source (default): ``dbtempo.sql`` executed into an in-memory database."""

from __future__ import annotations

import math
import sqlite3
from pathlib import Path

from tempo_calc.data.catalog import _assemble_power_systems
from tempo_calc.models import PackOption, PowerSystem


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

        system_rows = [
            (row["id"], row["name"], row["display_name"])
            for row in cur.execute("SELECT id, name, display_name FROM tempo_system ORDER BY id")
        ]
        level_rows = [
            (row["system_id"], row["level"], row["speed_gain"])
            for row in cur.execute("SELECT system_id, level, speed_gain FROM tempo_level ORDER BY system_id, level")
        ]
        cost_rows = [
            (row["system_id"], row["level"], row["item_type"], row["item_count"])
            for row in cur.execute(
                "SELECT system_id, level, item_type, item_count FROM tempo_cost_option ORDER BY system_id, level, id"
            )
        ]
        power_systems_result = _assemble_power_systems(system_rows, level_rows, cost_rows)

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
