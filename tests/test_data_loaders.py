"""Data-loader split (O7): SQLite and MySQL share one schema and must build identical systems."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from tempo_calc.data import _build_power_systems_from_mysql, _load_from_sqlite, mysql_loader


class _FakeMySQLConnection:
    """Runs the MySQL loader's queries against the SQLite dump (same schema)."""

    def __init__(self, db_path: Path) -> None:
        self._conn = sqlite3.connect(":memory:")
        self._conn.executescript(db_path.read_text(encoding="utf-8"))

    def cursor(self):
        return self._conn.cursor()

    def close(self) -> None:
        self._conn.close()


def _normalize(systems):
    return [
        (s.name, s.display_name, [(lvl.level, lvl.cost_options, lvl.speed_gain) for lvl in s.levels])
        for s in systems
    ]


def test_mysql_loader_matches_sqlite_dump(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(mysql_loader, "_connect_mysql", lambda _config: _FakeMySQLConnection(db_path))
    from_mysql = _build_power_systems_from_mysql({})
    from_sqlite, _packs, _ta = _load_from_sqlite(db_path)
    assert _normalize(from_mysql) == _normalize(from_sqlite)


def test_combined_costs_survive_mysql_path(db_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Geheimrollen levels need fragments AND bottles together (one merged option)."""
    monkeypatch.setattr(mysql_loader, "_connect_mysql", lambda _config: _FakeMySQLConnection(db_path))
    systems = {s.name: s for s in _build_power_systems_from_mysql({})}
    scroll = next(s for name, s in systems.items() if name.startswith("geheimrolle_"))
    multi = [lvl for lvl in scroll.levels if len(lvl.cost_options[0]) > 1]
    assert multi, "expected at least one combined-cost level"
    assert all(len(lvl.cost_options) == 1 for lvl in scroll.levels)
