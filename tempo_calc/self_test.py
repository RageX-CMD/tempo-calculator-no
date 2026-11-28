from __future__ import annotations

from pathlib import Path

from tempo_calc.beam import clamp_beam_width
from tempo_calc.data import _expand_schriftstein_systems, _load_from_sqlite
from tempo_calc.items import _localize_pack_options, _localize_power_systems
from tempo_calc.models import (
    DEFAULT_CURRENT_LEVELS,
    OptimizerInput,
    )
from tempo_calc.optimizer import format_allocation_summary, optimize_pack_allocation
from tempo_calc.paths import DEFAULT_SQLITE_DUMP_PATH, REGIONS_PATH
from tempo_calc.regions import _load_region_registry, _region_db_path
from tempo_calc.teamarbeit import load_teamarbeit_costs_from_bundled_csv


def run_self_test(out_path: Path) -> None:
    """Load bundled game data, run a tiny optimization, write the summary to *out_path*.

    Raises on missing data or optimization failure so callers can exit non-zero.
    """
    if not REGIONS_PATH.is_file():
        raise FileNotFoundError(f"Bundled regions.json not found: {REGIONS_PATH}")
    if REGIONS_PATH.stat().st_size <= 0:
        raise ValueError(f"Bundled regions.json is empty: {REGIONS_PATH}")

    registry = _load_region_registry()
    if not registry.get("regions"):
        raise ValueError("regions.json has no region entries")

    default_region = str(registry.get("default") or "eu")
    db_path = _region_db_path(default_region) or DEFAULT_SQLITE_DUMP_PATH
    if db_path is None or not db_path.is_file():
        raise FileNotFoundError(f"Bundled SQL dump not found for region {default_region!r}: {db_path}")
    if db_path.stat().st_size <= 0:
        raise ValueError(f"SQL dump is empty: {db_path}")

    loaded_systems, region_packs, teamarbeit_level_config = _load_from_sqlite(db_path)
    if not loaded_systems:
        raise RuntimeError(f"No tempo systems loaded from {db_path}")

    expanded = _expand_schriftstein_systems(loaded_systems)
    systems = _localize_power_systems(list(expanded))
    pack_options = _localize_pack_options(dict(region_packs))

    teamarbeit_costs = load_teamarbeit_costs_from_bundled_csv()
    levels = dict(DEFAULT_CURRENT_LEVELS)
    for system in systems:
        levels.setdefault(system.name, 0)

    pack_inventory = {
        "Kampfkraft Paket": 10,
        "Kampfkraft Paket 2": 10,
    }
    for ptype in pack_options:
        pack_inventory.setdefault(ptype, 0)

    opt_in = OptimizerInput(
        systems=tuple(systems),
        current_levels=levels,
        roster={},
        pack_inventory=pack_inventory,
        pack_options=pack_options,
        item_inventory={},
        teamarbeit_costs=dict(teamarbeit_costs),
        teamarbeit_level_config=dict(teamarbeit_level_config),
        beam_width=clamp_beam_width(64),
    )
    optimal_allocation, optimal_gain, optimal_summaries, inventory_used, opt_meta = optimize_pack_allocation(
        optimizer_input=opt_in,
    )
    body = format_allocation_summary(
        optimal_allocation,
        optimal_summaries,
        optimal_gain,
        "Self-test allocation",
        sum(pack_inventory.values()),
        inventory_used,
        optimization_meta=opt_meta,
    )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(body.strip() + "\n", encoding="utf-8")
    if out_path.stat().st_size <= 0:
        raise RuntimeError(f"Self-test wrote an empty file: {out_path}")
