"""Optional MySQL data source (``--use-mysql``)."""

from __future__ import annotations

try:
    import mysql.connector as mysql_connector
except ImportError:
    mysql_connector = None

from tempo_calc.data.catalog import _assemble_power_systems
from tempo_calc.models import PowerSystem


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
    """EN: Load systems, levels and costs from MySQL (same schema as dbtempo.sql).

    Uses the shared ``_assemble_power_systems`` so combined Geister / Geheimrollen costs and
    level filtering behave exactly like the SQLite dump. Previously this read a non-existent
    ``tempo_cost_option.level_id`` column and treated every cost row as an alternative.

    DE: Lädt Systeme, Level und Kosten aus MySQL (gleiches Schema wie dbtempo.sql).
    """
    connection = _connect_mysql(config)
    try:
        cursor = connection.cursor()
        cursor.execute("SELECT id, name, display_name FROM tempo_system ORDER BY id")
        system_rows = [(int(r[0]), str(r[1]), str(r[2])) for r in cursor.fetchall()]
        cursor.execute("SELECT system_id, level, speed_gain FROM tempo_level ORDER BY system_id, level")
        level_rows = [(int(r[0]), int(r[1]), float(r[2])) for r in cursor.fetchall()]
        cursor.execute(
            "SELECT system_id, level, item_type, item_count FROM tempo_cost_option ORDER BY system_id, level, id"
        )
        cost_rows = [(int(r[0]), int(r[1]), str(r[2]), float(r[3])) for r in cursor.fetchall()]
        return _assemble_power_systems(system_rows, level_rows, cost_rows)
    finally:
        connection.close()
