"""Tempo data sources and the shared system catalog.

Layout:
* ``catalog``       - static names, slot/track expansion, cost-option rules (no I/O)
* ``csv_loader``    - ``--use-csv`` spreadsheet exports
* ``sqlite_loader`` - default ``dbtempo.sql`` dump
* ``mysql_loader``  - optional ``--use-mysql``

Everything is re-exported here so ``from tempo_calc.data import X`` keeps working.
"""

from __future__ import annotations

from tempo_calc.data.catalog import (
    SECRET_SCROLL_UNITS,
    DEFAULT_SECRET_SCROLL_UNITS,
    REDUCED_SECRET_SCROLL_GAINS,
    REDUCED_SECRET_SCROLL_SYSTEMS,
    SECRET_SCROLL_SYSTEMS,
    _expand_geheimrolle_systems,
    RED_GEIST_SPIRITS,
    GEIST_LEVEL_OPTIONS,
    GEIST_LEVEL_LABELS,
    _GEIST_LEVEL_BY_LABEL,
    _format_geist_level,
    _parse_geist_level,
    _expand_geist_systems,
    SCHRIFTSTEIN_SLOTS,
    SCHRIFTSTEIN_SYSTEM_NAMES,
    _expand_schriftstein_systems,
    _migrate_schriftstein_levels,
    _build_cost_options_for_level,
    _resolve_amulette_percentages,
    _get_relevant_item_types,
    _assemble_power_systems,
)
from tempo_calc.data.csv_loader import (
    _read_csv,
    _load_amulette,
    _load_myoboku_system,
    _load_geheimrollen,
    _load_geister,
    _load_veredelung_systems,
    _load_schriftsteine,
    _build_power_systems,
)
from tempo_calc.data.mysql_loader import _build_power_systems_from_mysql, _connect_mysql, mysql_connector
from tempo_calc.data.sqlite_loader import _load_from_sqlite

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
    "_GEIST_LEVEL_BY_LABEL",
    "_assemble_power_systems",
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
    "mysql_connector",
]
