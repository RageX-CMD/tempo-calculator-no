"""Optional MySQL-backed tempo system loading (--use-mysql)."""

from __future__ import annotations

try:
    import mysql.connector as mysql_connector
except ImportError:
    mysql_connector = None

from tempo_calc.models import LevelRequirement, PowerSystem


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
