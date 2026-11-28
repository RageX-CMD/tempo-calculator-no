"""Unseal pack yield regression (P3#14)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_unseal_mark_item_count_is_250():
    script = (REPO_ROOT / "dbtempo.sql").read_text(encoding="utf-8")
    conn = sqlite3.connect(":memory:")
    conn.executescript(script)
    rows = conn.execute(
        "SELECT item_count FROM pack_option WHERE item_type = 'unseal_mark'"
    ).fetchall()
    conn.close()
    assert rows
    assert all(float(row[0]) == 250.0 for row in rows)
