"""CSV dump builder must reproduce dbtempo.sql semantically."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import generate_tempo_sql as gen

REPO_ROOT = Path(__file__).resolve().parents[1]


def _fingerprint(sql_text: str):
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(sql_text)
    systems = {row["name"]: row["display_name"] for row in conn.execute("SELECT name, display_name FROM tempo_system")}
    levels: dict[str, dict[int, float]] = {}
    for row in conn.execute(
        "SELECT s.name, l.level, l.speed_gain FROM tempo_level l JOIN tempo_system s ON s.id = l.system_id"
    ):
        levels.setdefault(row["name"], {})[int(row["level"])] = float(row["speed_gain"])
    costs: dict[str, dict[int, dict[str, float]]] = {}
    for row in conn.execute(
        "SELECT s.name, c.level, c.item_type, c.item_count "
        "FROM tempo_cost_option c JOIN tempo_system s ON s.id = c.system_id"
    ):
        costs.setdefault(row["name"], {}).setdefault(int(row["level"]), {})[row["item_type"]] = float(row["item_count"])
    packs: dict[str, list[tuple[str, str, float]]] = {}
    for row in conn.execute(
        "SELECT pt.name, po.description, po.item_type, po.item_count "
        "FROM pack_option po JOIN pack_type pt ON pt.id = po.pack_type_id "
        "ORDER BY pt.id, po.id"
    ):
        packs.setdefault(row["name"], []).append(
            (row["description"], row["item_type"], float(row["item_count"]))
        )
    teamarbeit_steps: list[tuple[int, int, int, float]] = []
    if conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name='teamarbeit_step'"
    ).fetchone():
        for row in conn.execute(
            "SELECT level, total_steps, step, tempo_gain FROM teamarbeit_step ORDER BY level, step"
        ):
            teamarbeit_steps.append(
                (int(row["level"]), int(row["total_steps"]), int(row["step"]), float(row["tempo_gain"]))
            )
    conn.close()
    return systems, levels, costs, packs, teamarbeit_steps


def test_generate_tempo_sql_matches_dbtempo(tmp_path: Path):
    built = gen.build_dump()
    out = tmp_path / "dbtempo.sql"
    out.write_text(built, encoding="utf-8")
    expected = _fingerprint((REPO_ROOT / "dbtempo.sql").read_text(encoding="utf-8"))
    actual = _fingerprint(built)
    assert actual[0] == expected[0]
    assert actual[1] == expected[1]
    assert actual[2] == expected[2]
    assert actual[3] == expected[3]
    assert actual[4] == expected[4]
