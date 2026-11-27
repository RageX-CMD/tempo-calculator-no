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
    """Bind EU systems into the module globals the optimizer still reads."""
    systems, packs = loaded_eu
    monkeypatch.setattr(opt, "power_systems", systems)
    monkeypatch.setattr(opt, "raw_power_systems", systems)
    opt._ensure_teamarbeit_config()
    zero = {s.name: 0 for s in systems}
    monkeypatch.setattr(opt, "current_levels", zero)
    monkeypatch.setattr(opt, "teamarbeit_roster", {})
    return systems, packs, zero


@pytest.fixture
def golden_cases():
    import json

    data = json.loads((FIXTURES / "golden_scenarios.json").read_text(encoding="utf-8"))
    return data["cases"]
