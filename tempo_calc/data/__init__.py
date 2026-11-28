from __future__ import annotations

from tempo_calc.data.catalog import (
    DEFAULT_SECRET_SCROLL_UNITS,
    GEIST_LEVEL_LABELS,
    GEIST_LEVEL_OPTIONS,
    RED_GEIST_SPIRITS,
    REDUCED_SECRET_SCROLL_GAINS,
    REDUCED_SECRET_SCROLL_SYSTEMS,
    SECRET_SCROLL_SYSTEMS,
    SECRET_SCROLL_UNITS,
    SCHRIFTSTEIN_SLOTS,
    SCHRIFTSTEIN_SYSTEM_NAMES,
    _format_geist_level,
    _parse_geist_level,
)
from tempo_calc.data.csv_loader import (
    _build_power_systems,
    _expand_geheimrolle_systems,
    _expand_geist_systems,
    _expand_schriftstein_systems,
    _load_amulette,
    _load_geheimrollen,
    _load_geister,
    _load_myoboku_system,
    _load_schriftsteine,
    _load_veredelung_systems,
    _migrate_schriftstein_levels,
    _read_csv,
    _resolve_amulette_percentages,
)
from tempo_calc.data.mysql_loader import _build_power_systems_from_mysql, _connect_mysql
from tempo_calc.data.sqlite_loader import _build_cost_options_for_level, _load_from_sqlite
from tempo_calc.models import PowerSystem

__all__ = [
    "DEFAULT_SECRET_SCROLL_UNITS",
    "GEIST_LEVEL_LABELS",
    "GEIST_LEVEL_OPTIONS",
    "REDUCED_SECRET_SCROLL_GAINS",
    "REDUCED_SECRET_SCROLL_SYSTEMS",
    "RED_GEIST_SPIRITS",
    "SCHRIFTSTEIN_SLOTS",
    "SCHRIFTSTEIN_SYSTEM_NAMES",
    "SECRET_SCROLL_SYSTEMS",
    "SECRET_SCROLL_UNITS",
    "_build_cost_options_for_level",
    "_build_power_systems",
    "_build_power_systems_from_mysql",
    "_connect_mysql",
    "_expand_geheimrolle_systems",
    "_expand_geist_systems",
    "_expand_schriftstein_systems",
    "_format_geist_level",
    "_get_relevant_item_types",
    "_load_amulette",
    "_load_from_sqlite",
    "_load_geheimrollen",
    "_load_geister",
    "_load_myoboku_system",
    "_load_schriftsteine",
    "_load_veredelung_systems",
    "_migrate_schriftstein_levels",
    "_parse_geist_level",
    "_read_csv",
    "_resolve_amulette_percentages",
]


def _get_relevant_item_types(systems: list[PowerSystem]) -> list[str]:
    """Collect every item type that appears in any level cost, sorted for stable order."""
    item_types: set[str] = set()
    for system in systems:
        for level in system.levels:
            for option in level.cost_options:
                item_types.update(option.keys())
    return sorted(item_types)
