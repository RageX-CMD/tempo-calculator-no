"""Cross-check golden optimizer summaries against raw SQL tempo tables."""

from __future__ import annotations

import json
from pathlib import Path

from tests.test_golden import MID_LEVELS_BASE
from tests.verify_against_sql import SqlTempoCatalog, connect_sql_dump, verify_summaries_against_sql

FIXTURES = Path(__file__).resolve().parent / "fixtures"


def _midgame_summaries() -> dict[str, dict[str, object]]:
    cases = json.loads((FIXTURES / "golden_scenarios.json").read_text(encoding="utf-8"))["cases"]
    for case in cases:
        if case.get("id") == "midgame_levels_400_100":
            return case["summaries"]
    raise AssertionError("midgame_levels_400_100 not found in golden_scenarios.json")


def test_midgame_golden_summaries_match_sql():
    db_path = FIXTURES.parents[1] / "dbtempo.sql"
    conn = connect_sql_dump(db_path)
    try:
        catalog = SqlTempoCatalog(conn)
        summaries = _midgame_summaries()
        verify_summaries_against_sql(catalog, MID_LEVELS_BASE, summaries)
    finally:
        conn.close()
