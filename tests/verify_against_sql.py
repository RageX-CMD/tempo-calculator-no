"""Second, loader-independent verifier (O5): recompute a result straight from the raw dbtempo.sql.

``verify_solution`` checks a result against the ``PowerSystem`` objects the optimizer itself
received, so a bug in ``tempo_calc.data`` (loading, Schriftstein expansion, cost-option
merging, localization) would be invisible to it. This module reads ``dbtempo.sql`` with plain
``sqlite3`` and re-derives level gains, per-level costs and pack yields on its own.

Domain rules encoded here independently (from the project notes, not imported):
* rows of one (system, level) are *alternatives* (one item suffices), except Geister /
  Geheimrollen tracks where all rows are needed *together*;
* the aggregate ``schriftsteine`` system is shared by the five ``schriftstein_N`` slots;
* Amulette ``speed_gain`` is a percentage applied to the total Schriftstein tempo.

Teamarbeit costs come from the bundled CSV, not from SQL; that part stays with
``verify_solution``.
"""

from __future__ import annotations

import itertools
import sqlite3
from collections.abc import Mapping
from functools import cache
from pathlib import Path

from tempo_calc.models import OptimizerInput, UpgradeSummary

_SCHRIFT_SLOTS = tuple(f"schriftstein_{i}" for i in range(1, 6))


@cache
def _raw_tables(db_path: str) -> tuple[dict, dict, dict]:
    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript(Path(db_path).read_text(encoding="utf-8"))
        systems = {sid: name for sid, name in conn.execute("SELECT id, name FROM tempo_system")}
        gains: dict[str, dict[int, float]] = {}
        for sid, level, gain in conn.execute("SELECT system_id, level, speed_gain FROM tempo_level"):
            gains.setdefault(systems[sid], {})[int(level)] = float(gain)
        costs: dict[str, dict[int, list[tuple[str, float]]]] = {}
        for sid, level, item, count in conn.execute(
            "SELECT system_id, level, item_type, item_count FROM tempo_cost_option ORDER BY id"
        ):
            costs.setdefault(systems[sid], {}).setdefault(int(level), []).append((item, float(count)))
        packs: dict[str, set[tuple[str, float]]] = {}
        for name, item, count in conn.execute(
            "SELECT t.name, o.item_type, o.item_count FROM pack_option o JOIN pack_type t ON t.id = o.pack_type_id"
        ):
            packs.setdefault(name, set()).add((item, float(count)))
    finally:
        conn.close()
    return gains, costs, packs


def _raw_name(key: str) -> str:
    return "schriftsteine" if key in _SCHRIFT_SLOTS else key


def _combined(name: str) -> bool:
    return name in ("geister", "geheimrollen") or name.startswith(("geist_", "geheimrolle_"))


def _gain(gains: dict[int, float], start: int, end: int) -> float:
    return sum(g for lvl, g in gains.items() if start < lvl <= end)


def _level_options(name: str, rows: list[tuple[str, float]]) -> list[dict[str, float]]:
    if _combined(name):
        merged: dict[str, float] = {}
        for item, count in rows:
            merged[item] = merged.get(item, 0.0) + count
        return [merged]
    return [{item: count} for item, count in rows]


def _matches_some_option_path(
    name: str, levels: list[int], costs: dict[int, list[tuple[str, float]]], used: dict[str, float]
) -> bool:
    per_level = [_level_options(name, costs.get(lvl, [])) or [{}] for lvl in levels]
    for combo in itertools.product(*per_level):
        total: dict[str, float] = {}
        for option in combo:
            for item, count in option.items():
                total[item] = total.get(item, 0.0) + count
        keys = set(total) | {k for k, v in used.items() if v}
        if all(abs(total.get(k, 0.0) - float(used.get(k, 0.0))) < 1e-3 for k in keys):
            return True
    return False


def verify_against_raw_sql(
    db_path: Path,
    inp: OptimizerInput,
    *,
    allocation: dict[tuple[str, str], int],
    total_tempo: float,
    summaries: Mapping[str, UpgradeSummary],
    inventory_used: dict[str, float] | None,
) -> None:
    gains, costs, raw_packs = _raw_tables(str(db_path))

    demand: dict[str, float] = {}
    tempo = 0.0
    schrift_base = sum(_gain(gains["schriftsteine"], 0, inp.current_levels.get(s, 0)) for s in _SCHRIFT_SLOTS)
    schrift_end = schrift_base
    for key, summary in summaries.items():
        if key in _SCHRIFT_SLOTS:
            schrift_end += _gain(gains["schriftsteine"], summary.start_level, summary.end_level)

    for key, summary in summaries.items():
        if key == "teamarbeit":
            tempo += summary.speed_gained  # checked by verify_solution (CSV-based costs)
            continue
        name = _raw_name(key)
        assert name in gains, f"summary key {key!r} has no system in dbtempo.sql"
        start, end = summary.start_level, summary.end_level
        assert start == inp.current_levels.get(key, 0), f"{key}: start {start} != input level"
        assert start <= end <= max(gains[name]), f"{key}: level range {start}->{end} invalid"
        levels = [lvl for lvl in sorted(gains[name]) if start < lvl <= end]

        if key == "amulette":
            pct_start = _gain(gains[name], 0, start)
            pct_end = _gain(gains[name], 0, end)
            expected = pct_end / 100.0 * schrift_end - pct_start / 100.0 * schrift_base
            assert abs(summary.speed_gained - expected) < 0.05, f"amulette: {summary.speed_gained} vs SQL {expected}"
        else:
            expected = _gain(gains[name], start, end)
            assert abs(summary.speed_gained - expected) < 1e-3, f"{key}: {summary.speed_gained} vs SQL {expected}"
        tempo += summary.speed_gained

        assert _matches_some_option_path(name, levels, costs.get(name, {}), summary.items_used), (
            f"{key}: items_used {summary.items_used} is not a sum of SQL cost rows for levels {levels}"
        )
        for item, count in summary.items_used.items():
            if count:
                demand[item] = demand.get(item, 0.0) + float(count)

    assert abs(tempo - total_tempo) < 1e-3, f"SQL tempo {tempo} != reported {total_tempo}"

    supply = {k: float(v) for k, v in (inventory_used or {}).items() if v > 0}
    for item, used in supply.items():
        assert used <= float(inp.item_inventory.get(item, 0)) + 1e-9
    used_per_pack: dict[str, int] = {}
    desc_to_item = {
        (ptype, o.description): (o.item_type, float(o.item_count))
        for ptype, opts in inp.pack_options.items()
        for o in opts
    }
    for (ptype, desc), count in allocation.items():
        item, per = desc_to_item[(ptype, desc)]
        if ptype in raw_packs:
            assert (item, per) in raw_packs[ptype], f"{ptype}/{desc}: ({item}, {per}) not in SQL pack_option"
        used_per_pack[ptype] = used_per_pack.get(ptype, 0) + count
        supply[item] = supply.get(item, 0.0) + count * per
    for ptype, used in used_per_pack.items():
        assert used <= int(inp.pack_inventory.get(ptype, 0)), f"{ptype}: {used} packs > inventory"
    for item, need in demand.items():
        assert supply.get(item, 0.0) + 1e-6 >= need, f"{item}: supply {supply.get(item, 0.0)} < demand {need}"
