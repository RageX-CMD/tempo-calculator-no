"""Thin entry point: re-exports public API for tests, batch files, and PyInstaller."""

from __future__ import annotations

from tempo_calc import __version__
from tempo_calc.cli import main, parse_args
from tempo_calc.data import (
    DEFAULT_SECRET_SCROLL_UNITS,
    REDUCED_SECRET_SCROLL_SYSTEMS,
    SCHRIFTSTEIN_SLOTS,
    SCHRIFTSTEIN_SYSTEM_NAMES,
    _build_cost_options_for_level,
    _build_power_systems,
    _build_power_systems_from_mysql,
    _connect_mysql,
    _expand_geheimrolle_systems,
    _expand_geist_systems,
    _expand_schriftstein_systems,
    _format_geist_level,
    _get_relevant_item_types,
    _load_from_sqlite,
    _parse_geist_level,
    _read_csv,
    _resolve_amulette_percentages,
)
from tempo_calc.feasibility import (
    _check_feasible_fast,
    _cover_many_pack_types,
    _feasibility_uses_heuristic,
    _greedy_pack_allocation,
    _item_yield,
    _usable_pack_inventory,
)
from tempo_calc.items import (
    ITEM_DISPLAY_NAMES,
    ITEM_NAME_ALIASES,
    _item_aliases,
    _item_display_name,
    _localize_pack_options,
    _localize_power_systems,
    _pack_option_description,
    _resolve_item_type,
    _system_display_name,
    power_pack_type_options,
)
from tempo_calc.models import (
    ItemVector,
    JointAmuletteSchriftsteineStep,
    LevelRequirement,
    MarginalUpgrade,
    OptimizationMeta,
    OptimizerInput,
    PackOption,
    PowerSystem,
    SystemStep,
    Target,
    TeamarbeitRosterStep,
    UpgradeSummary,
    TEAMARBEIT_COST_PER_NODE,
    TEAMARBEIT_LEVEL_CONFIG,
    TEAMARBEIT_LEVEL_NODES,
    TEAMARBEIT_STEP_TEMPO,
    build_processing_steps,
    current_levels,
    power_pack_inventory,
    power_systems,
    raw_power_systems,
    teamarbeit_roster,
)
from tempo_calc.optimizer import format_allocation_summary, optimize_pack_allocation
from tempo_calc import paths
from tempo_calc.paths import (
    CUSTOM_PACKS_PATH,
    DEFAULT_REGION_ID,
    DEFAULT_SQLITE_DUMP_PATH,
    LOG_DIR,
    LOG_KEEP_RUNS,
    REGIONS_PATH,
    USER_SETTINGS_PATH,
    _close_faulthandler_stream,
    _prune_old_logs,
    _resource_dir,
    _setup_logging,
    _writable_dir,
    logger,
)
from tempo_calc.regions import (
    _load_region_registry,
    _profile_region_id,
    _region_by_id,
    _region_db_path,
    _region_display_name,
)
from tempo_calc.settings import (
    _apply_item_inventory,
    _atomic_write_json,
    _load_custom_pack_definitions,
    _load_user_settings,
    _merge_pack_type_options,
    _migrate_schriftstein_levels,
    _pack_relevant_items_needed,
    _parse_define_pack_spec,
    _parse_float,
    _parse_int,
    _parse_named_count,
    _parse_target_level,
    _run_add_pack_wizard,
    _save_custom_pack_definitions,
    _save_user_settings,
    _show_error,
    _upsert_custom_pack,
)
from tempo_calc.targets import (
    EXCLUDED_SYSTEMS,
    _build_joint_amulette_schriftsteine_targets,
    _build_system_targets,
    _build_teamarbeit_targets,
    _cumulative_cost,
    _cumulative_gain,
    _pareto_prune,
)
from tempo_calc.teamarbeit import (
    _ensure_teamarbeit_config,
    _format_teamarbeit_roster,
    _legacy_teamarbeit_levels_to_roster,
    _load_teamarbeit_roster_from_profile,
    _parse_teamarbeit_roster,
    _serialize_teamarbeit_roster,
    _teamarbeit_level_nodes,
    _teamarbeit_position_before,
)

# GUI helpers tests may import
from tempo_calc.gui.theme import _get_system_gui_category


def _print_known_items() -> None:
    from tempo_calc.settings import _print_known_items as _fn

    _fn()


def _print_known_packs(pack_type_options):
    from tempo_calc.settings import _print_known_packs as _fn

    _fn(pack_type_options)


def _build_gui(initial_pack_inventory, pack_type_options):
    from tempo_calc.gui import build_gui as _fn

    return _fn(initial_pack_inventory, pack_type_options)


__all__ = [
    "__version__",
    "main",
    "parse_args",
    "optimize_pack_allocation",
    "format_allocation_summary",
    "MarginalUpgrade",
    "OptimizationMeta",
    "OptimizerInput",
    "PackOption",
    "PowerSystem",
    "UpgradeSummary",
]

if __name__ == "__main__":
    main()