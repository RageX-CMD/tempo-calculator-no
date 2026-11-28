"""Shared fixtures for tempo-calculator tests."""

from __future__ import annotations

from pathlib import Path

import pytest

import power_pack_optimizer as opt
from tempo_calc.teamarbeit import load_teamarbeit_costs_from_bundled_csv

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(scope="session")
def db_path() -> Path:
    return REPO_ROOT / "dbtempo.sql"


@pytest.fixture(scope="session")
def loaded_eu(db_path: Path):
    systems, packs, teamarbeit_level_config = opt._load_from_sqlite(db_path)
    systems = opt._expand_schriftstein_systems(systems)
    systems = opt._localize_power_systems(systems)
    packs = opt._localize_pack_options(packs)
    teamarbeit_costs = load_teamarbeit_costs_from_bundled_csv()
    return systems, packs, teamarbeit_level_config, teamarbeit_costs


@pytest.fixture
def eu_optimizer(loaded_eu):
    """Bind EU systems and provide an OptimizerInput builder for golden tests."""
    systems, packs, teamarbeit_level_config, teamarbeit_costs = loaded_eu
    zero = {s.name: 0 for s in systems}

    def make_input(
        *,
        pack_inventory: dict[str, int],
        pack_options: dict[str, list[opt.PackOption]],
        levels: dict[str, int] | None = None,
        roster: dict[tuple[int, int], int] | None = None,
        item_inventory: dict[str, int] | None = None,
    ) -> opt.OptimizerInput:
        return opt.OptimizerInput(
            systems=tuple(systems),
            current_levels=dict(levels if levels is not None else zero),
            roster=dict(roster or {}),
            pack_inventory=dict(pack_inventory),
            pack_options=pack_options,
            item_inventory=dict(item_inventory or {}),
            teamarbeit_costs=dict(teamarbeit_costs),
            teamarbeit_level_config=dict(teamarbeit_level_config),
        )

    return systems, packs, zero, make_input
