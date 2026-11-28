"""CSV loader and SQLite dump must expose the same tempo systems."""

from __future__ import annotations

import power_pack_optimizer as opt


def _normalize(systems):
    return {
        system.name: [
            (
                req.level,
                float(req.speed_gain),
                tuple(sorted((item, float(count)) for option in req.cost_options for item, count in option.items())),
            )
            for req in system.levels
        ]
        for system in systems
    }


def test_csv_and_sql_systems_agree():
    sql_systems, _packs, _ = opt._load_from_sqlite(opt.DEFAULT_SQLITE_DUMP_PATH)
    sql_systems = opt._expand_schriftstein_systems(sql_systems)
    csv_systems = opt._build_power_systems()
    assert _normalize(sql_systems) == _normalize(csv_systems)
