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


def test_unseal_mark_pack_label_means_ten_marks_each(conn):
    """'Entsiegelungspakete x25' is 25 unseal-mark packs = 250 marks for the optimizer.

    The description counts packs; item_count stores the actual mark yield (25 * 10).
    """
    rows = conn.execute(
        "SELECT id, description, item_count FROM pack_option WHERE item_type = 'unseal_mark'"
    ).fetchall()
    assert rows
    for row in rows:
        assert "x25" in str(row["description"])
        assert float(row["item_count"]) == 250.0


def test_other_pack_labels_match_item_count(conn):
    """Every non-unseal pack reward's trailing xN matches item_count."""
    mismatches = []
    for row in conn.execute("SELECT id, description, item_type, item_count FROM pack_option"):
        if row["item_type"] == "unseal_mark":
            continue
        match = re.search(r"x(\d+)\s*$", str(row["description"]))
        if not match:
            continue
        label_n = int(match.group(1))
        count = float(row["item_count"])
        if not math.isclose(label_n, count, abs_tol=1e-9):
            mismatches.append((row["id"], row["description"], label_n, count))
    assert mismatches == []
