"""Recompute tempo level costs and gains from dbtempo.sql using sqlite3 only."""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping
from pathlib import Path

SCHRIFTSTEIN_SYSTEM_NAMES: tuple[str, ...] = tuple(f"schriftstein_{index}" for index in range(1, 6))


def _uses_combined_costs(system_name: str) -> bool:
    return (
        system_name == "geister"
        or system_name.startswith("geist_")
        or system_name == "geheimrollen"
        or system_name.startswith("geheimrolle_")
    )


def _merge_cost_rows(system_name: str, rows: list[tuple[str, float]]) -> dict[str, float]:
    if not rows:
        return {}
    if _uses_combined_costs(system_name):
        merged: dict[str, float] = {}
        for item_type, count in rows:
            merged[item_type] = merged.get(item_type, 0.0) + count
        return merged
    return {item_type: count for item_type, count in rows}


def connect_sql_dump(path: Path) -> sqlite3.Connection:
    """Load dbtempo.sql into an in-memory database and return the connection."""
    if not path.exists():
        raise FileNotFoundError(path)
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(path.read_text(encoding="utf-8"))
    return conn


class SqlTempoCatalog:
    """In-memory view of tempo_level and tempo_cost_option from a loaded SQL dump."""

    def __init__(self, conn: sqlite3.Connection) -> None:
        cur = conn.cursor()
        cur.execute(
            """
            SELECT ts.name AS system_name, tl.level AS level, tl.speed_gain AS speed_gain,
                   tco.item_type AS item_type, tco.item_count AS item_count
            FROM tempo_system ts
            JOIN tempo_level tl ON tl.system_id = ts.id
            LEFT JOIN tempo_cost_option tco
              ON tco.system_id = ts.id AND tco.level = tl.level
            ORDER BY ts.name, tl.level, tco.id
            """
        )
        self._levels: dict[str, list[tuple[int, float, dict[str, float]]]] = {}
        pending_costs: dict[str, dict[int, list[tuple[str, float]]]] = {}
        pending_gain: dict[str, dict[int, float]] = {}
        for row in cur.fetchall():
            name = row["system_name"]
            level = int(row["level"])
            gain = float(row["speed_gain"])
            pending_gain.setdefault(name, {})[level] = gain
            if row["item_type"] is not None:
                pending_costs.setdefault(name, {}).setdefault(level, []).append(
                    (row["item_type"], float(row["item_count"]))
                )

        for name, gains in pending_gain.items():
            level_rows: list[tuple[int, float, dict[str, float]]] = []
            costs_by_level = pending_costs.get(name, {})
            for level in sorted(gains):
                raw = costs_by_level.get(level, [])
                cost = _merge_cost_rows(name, raw)
                if not cost:
                    continue
                level_rows.append((level, gains[level], cost))
            if level_rows:
                self._levels[name] = level_rows

        aggregate = self._levels.pop("schriftsteine", None)
        if aggregate is not None and not any(n in self._levels for n in SCHRIFTSTEIN_SYSTEM_NAMES):
            for name in SCHRIFTSTEIN_SYSTEM_NAMES:
                self._levels[name] = list(aggregate)

    def known_systems(self) -> set[str]:
        return set(self._levels)

    def cumulative_raw_gain(self, system_name: str, level: int) -> float:
        """Sum speed_gain column for all levels <= level (percent for amulette)."""
        rows = self._levels.get(system_name, [])
        return sum(gain for lvl, gain, _cost in rows if lvl <= level)

    def schriftstein_total(self, levels: Mapping[str, int]) -> float:
        total = 0.0
        for name in SCHRIFTSTEIN_SYSTEM_NAMES:
            stone_level = int(levels.get(name, 0) or 0)
            total += self.cumulative_raw_gain(name, stone_level)
        return total

    def level_item_demand(self, system_name: str, start_level: int, end_level: int) -> dict[str, float]:
        """Item costs for upgrades with start_level < level <= end_level."""
        assert end_level >= start_level, f"{system_name}: end {end_level} < start {start_level}"
        demand: dict[str, float] = {}
        for level, _gain, cost in self._levels.get(system_name, []):
            if start_level < level <= end_level:
                for item_type, count in cost.items():
                    demand[item_type] = demand.get(item_type, 0.0) + float(count)
        return demand

    def flat_speed_gain(self, system_name: str, start_level: int, end_level: int) -> float:
        """Tempo gain for non-amulette systems (additive speed_gain rows)."""
        assert end_level >= start_level
        end_total = self.cumulative_raw_gain(system_name, end_level)
        start_total = self.cumulative_raw_gain(system_name, start_level)
        return end_total - start_total

    def amulette_percent_gain(
        self,
        start_level: int,
        end_level: int,
        *,
        base_schrift_total: float,
        schrift_stone_gain: float,
    ) -> float:
        """Flat tempo from amulette percent tiers buffing Schriftsteine total."""
        start_pct = self.cumulative_raw_gain("amulette", start_level)
        end_pct = self.cumulative_raw_gain("amulette", end_level)
        base_bonus = start_pct / 100.0 * base_schrift_total
        end_schrift = base_schrift_total + schrift_stone_gain
        end_bonus = end_pct / 100.0 * end_schrift
        return end_bonus - base_bonus

    def summary_speed_gain(
        self,
        system_name: str,
        start_level: int,
        end_level: int,
        *,
        base_schrift_total: float,
        schrift_stone_gain: float,
    ) -> float:
        if system_name == "amulette":
            return self.amulette_percent_gain(
                start_level,
                end_level,
                base_schrift_total=base_schrift_total,
                schrift_stone_gain=schrift_stone_gain,
            )
        return self.flat_speed_gain(system_name, start_level, end_level)


def verify_summaries_against_sql(
    catalog: SqlTempoCatalog,
    current_levels: Mapping[str, int],
    summaries: Mapping[str, Mapping[str, object]],
    *,
    tempo_tolerance: float = 1e-3,
    amulette_tolerance: float = 0.05,
) -> None:
    """Assert each summary's speed gain and per-level SQL costs are consistent."""
    unknown = set(summaries) - catalog.known_systems() - {"teamarbeit"}
    assert not unknown, f"summaries reference unknown SQL systems: {sorted(unknown)}"

    base_schrift = catalog.schriftstein_total(current_levels)
    schrift_stone_gain = sum(
        float(s.get("speed_gained", 0.0))
        for key, s in summaries.items()
        if key in SCHRIFTSTEIN_SYSTEM_NAMES
    )

    for key, raw in summaries.items():
        if key == "teamarbeit":
            continue
        start = int(raw["start"])
        end = int(raw["end"])
        reported = float(raw["speed_gained"])
        assert end >= start, f"{key}: end {end} < start {start}"
        expected = catalog.summary_speed_gain(
            key,
            start,
            end,
            base_schrift_total=base_schrift,
            schrift_stone_gain=schrift_stone_gain,
        )
        tol = amulette_tolerance if key == "amulette" else tempo_tolerance
        assert abs(reported - expected) <= tol, (
            f"{key}: golden speed_gained={reported} != SQL recompute {expected}"
        )

        if start < end:
            demand = catalog.level_item_demand(key, start, end)
            assert demand, f"{key}: SQL returned no item costs for {start} -> {end}"
