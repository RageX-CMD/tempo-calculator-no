"""Data package layout: loaders return systems after the module split."""

from __future__ import annotations

from pathlib import Path

import pytest

from tempo_calc.data.sqlite_loader import _load_from_sqlite


@pytest.fixture(scope="module")
def db_path() -> Path:
    return Path(__file__).resolve().parents[1] / "dbtempo.sql"


def test_sqlite_load_returns_systems(db_path: Path):
    systems, _packs, _teamarbeit_cfg = _load_from_sqlite(db_path)
    assert systems
    names = {s.name for s in systems}
    assert "amulette" in names
    assert "schriftstein_1" in names or "schriftsteine" in names
