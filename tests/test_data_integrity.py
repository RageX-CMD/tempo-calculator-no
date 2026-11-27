"""Integrity checks on dbtempo.sql."""

from __future__ import annotations

import math
import re
import sqlite3
from pathlib import Path

import pytest

import power_pack_optimizer as opt

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def conn():
    script = (REPO_ROOT / "dbtempo.sql").read_text(encoding="utf-8")
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row
    connection.executescript(script)
    yield connection
    connection.close()


def test_systems_have_contiguous_levels(conn):
    """Levels must be gap-free from min..max.

    Many systems (Amulets, Refine, Secret Scrolls) start at 2 because level 1 is the
    unlock state with no upgrade row. That is intentional data, not a bug.
    """
    systems = conn.execute("SELECT id, name FROM tempo_system ORDER BY id").fetchall()
    assert systems
    for system in systems:
        levels = [
            int(row["level"])
            for row in conn.execute(
                "SELECT level FROM tempo_level WHERE system_id = ? ORDER BY level",
                (system["id"],),
            )
        ]
        if not levels:
            continue
        expected = list(range(levels[0], levels[-1] + 1))
        assert levels == expected, f"{system['name']} levels not contiguous: {levels}"
        assert levels[0] >= 1


def test_no_negative_or_zero_costs(conn):
    bad = conn.execute(
        "SELECT system_id, level, item_type, item_count FROM tempo_cost_option WHERE item_count <= 0"
    ).fetchall()
    assert bad == []


def test_cost_item_types_are_known_or_pack_produced(conn):
    pack_items = {
        row["item_type"]
        for row in conn.execute("SELECT DISTINCT item_type FROM pack_option")
    }
    known = set(opt.ITEM_DISPLAY_NAMES) | pack_items
    cost_items = {
        row["item_type"]
        for row in conn.execute("SELECT DISTINCT item_type FROM tempo_cost_option")
    }
    unknown = sorted(cost_items - known)
    assert unknown == [], f"cost item_types with no pack/display name: {unknown}"


def test_pack_item_counts_are_integral(conn):
    rows = conn.execute("SELECT id, description, item_count FROM pack_option").fetchall()
    non_integral = []
    for row in rows:
        value = float(row["item_count"])
        if not math.isclose(value, round(value), abs_tol=1e-9):
            non_integral.append((row["id"], row["description"], value))
    assert non_integral == []


def test_pack_label_vs_count_mismatches_are_flagged(conn):
    """Document known label/count mismatches without auto-fixing them.

    Entsiegelungspakete x25 currently stores item_count=250 (Phase 1 item 7).
    """
    mismatches = []
    for row in conn.execute("SELECT id, description, item_count FROM pack_option"):
        match = re.search(r"x(\d+)\s*$", str(row["description"]))
        if not match:
            continue
        label_n = int(match.group(1))
        count = float(row["item_count"])
        if not math.isclose(label_n, count, abs_tol=1e-9):
            mismatches.append(
                {
                    "id": row["id"],
                    "description": row["description"],
                    "label_n": label_n,
                    "item_count": count,
                }
            )
    # Known current data quirk — do not change until product owner confirms.
    assert mismatches == [
        {
            "id": 12,
            "description": "Entsiegelungspakete x25",
            "label_n": 25,
            "item_count": 250.0,
        },
        {
            "id": 26,
            "description": "Entsiegelungspakete x25",
            "label_n": 25,
            "item_count": 250.0,
        },
    ]
