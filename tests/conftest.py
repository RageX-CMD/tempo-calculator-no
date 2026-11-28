"""Shared fixtures for tempo-calculator tests."""

from __future__ import annotations

from pathlib import Path

import pytest

import power_pack_optimizer as opt

REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture(scope="session")
def db_path() -> Path:
    return REPO_ROOT / "dbtempo.sql"


@pytest.fixture(scope="session")
def loaded_eu(db_path: Path):
    systems, packs = opt._load_from_sqlite(db_path)
    systems = opt._expand_schriftstein_systems(systems)
    systems = opt._localize_power_systems(systems)
    packs = opt._localize_pack_options(packs)
    return systems, packs


@pytest.fixture
def eu_optimizer(loaded_eu, monkeypatch):
    """Bind EU systems and provide an OptimizerInput builder for golden tests."""
    systems, packs = loaded_eu
    monkeypatch.setattr(opt, "power_systems", systems)
    monkeypatch.setattr(opt, "raw_power_systems", systems)
    opt._ensure_teamarbeit_config()
    zero = {s.name: 0 for s in systems}
    monkeypatch.setattr(opt, "current_levels", zero)
    monkeypatch.setattr(opt, "teamarbeit_roster", {})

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
            teamarbeit_costs=dict(opt.TEAMARBEIT_COST_PER_NODE),
            teamarbeit_level_config=dict(opt.TEAMARBEIT_LEVEL_CONFIG),
        )

    return systems, packs, zero, make_input
