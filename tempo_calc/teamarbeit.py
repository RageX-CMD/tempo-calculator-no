from __future__ import annotations

import sqlite3
from pathlib import Path

from tempo_calc.data.csv_loader import _read_csv
from tempo_calc.models import EU_TEAMARBEIT_LEVEL_CONFIG, LevelRequirement, PowerSystem
from tempo_calc.paths import _resource_dir
from tempo_calc.settings import _parse_float, _parse_int

_cached_teamarbeit_costs: dict[int, int] | None = None


def _merge_teamarbeit_costs_cache(costs: dict[int, int]) -> None:
    global _cached_teamarbeit_costs
    if _cached_teamarbeit_costs is None:
        _cached_teamarbeit_costs = dict(costs)
    else:
        _cached_teamarbeit_costs.update(costs)


def load_teamarbeit_costs_from_bundled_csv() -> dict[int, int]:
    global _cached_teamarbeit_costs
    if _cached_teamarbeit_costs is not None:
        return dict(_cached_teamarbeit_costs)
    csv_path = _resource_dir() / "Tempo Systems" / "Teamwork" / "teamwork.csv"
    _system, costs = _load_teamarbeit_costs(csv_path)
    _cached_teamarbeit_costs = dict(costs)
    return dict(costs)

def _load_teamarbeit_costs(path: Path) -> tuple[PowerSystem, dict[int, int]]:
    """EN: Load the Teamarbeit cost per node and fill TEAMARBEIT_COST_PER_NODE.

    The tempo itself is not stored per level here: it is awarded on individual steps and
    comes from EU_TEAMARBEIT_LEVEL_CONFIG, so every level requirement carries a gain of 0.

    DE: Lädt die Teamarbeit-Kosten pro Knoten und füllt TEAMARBEIT_COST_PER_NODE.

    Das Tempo steckt hier nicht in den Leveln: Es wird auf einzelnen Steps vergeben und
    stammt aus EU_TEAMARBEIT_LEVEL_CONFIG, deshalb hat jede Levelstufe den Gewinn 0.
    """
    rows = _read_csv(path)
    levels = []
    costs: dict[int, int] = {}
    for row in rows:
        level_field = str(row.get("Level", "")).strip()
        if not level_field.isdigit():
            continue
        target_level = int(level_field)
        cost_per_node = _parse_int(row.get("Cost Per Node"))
        if cost_per_node > 0:
            costs[target_level] = cost_per_node
        # Match dbtempo.sql: full potion cost for the level and the CSV tempo rise.
        # The roster optimizer still uses TEAMARBEIT_COST_PER_NODE + EU_TEAMARBEIT_LEVEL_CONFIG.
        pots_req = _parse_float(row.get("Pots Req."))
        speed_gain = _parse_float(row.get("Tempo Anstieg"))
        if pots_req <= 0 or speed_gain <= 0:
            continue
        levels.append(
            LevelRequirement(
                level=target_level,
                cost_options=[{"training_potion": float(pots_req)}],
                speed_gain=speed_gain,
            )
        )
    return PowerSystem(name="teamarbeit", display_name="Ninja Assists", levels=levels), costs


def _load_teamarbeit(path: Path) -> PowerSystem:
    """EN: Load the Teamarbeit system (thin wrapper around the cost loader).

    DE: Lädt das Teamarbeit-System (schlanke Hülle um den Kosten-Loader).
    """
    system, costs = _load_teamarbeit_costs(path)
    _merge_teamarbeit_costs_cache(costs)
    return system


def _teamarbeit_position_before(level: int, step: int, target_level: int, target_step: int) -> bool:
    """EN: True if position (level, step) comes before (target_level, target_step).

    Used to decide whether a unit still has to buy a given step.

    DE: True, wenn die Position (level, step) vor (target_level, target_step) liegt.

    Damit wird entschieden, ob eine Einheit einen bestimmten Step noch kaufen muss.
    """
    if level < target_level:
        return True
    if level > target_level:
        return False
    return step < target_step


def _teamarbeit_level_nodes(
    level_config: dict[int, tuple[int, dict[int, float]]],
) -> dict[int, int]:
    return {level: steps for level, (steps, _r) in level_config.items()}


def _legacy_teamarbeit_levels_to_roster(
    level_counts: dict[int, int],
    *,
    level_nodes: dict[int, int],
) -> dict[tuple[int, int], int]:
    """EN: Convert old profile format (completed level -> count) to a (level, step) roster.

    DE: Wandelt das alte Profilformat (abgeschlossenes Level -> Anzahl) in eine
    (Level, Step)-Aufstellung um.
    """
    roster: dict[tuple[int, int], int] = {}
    for completed_level, count in level_counts.items():
        if count <= 0:
            continue
        if completed_level <= 0:
            position = (1, 0)
        elif completed_level >= 10:
            position = (10, level_nodes.get(10, 13))
        else:
            position = (completed_level + 1, 0)
        roster[position] = roster.get(position, 0) + count
    return roster


def _parse_teamarbeit_roster(text: str, *, level_nodes: dict[int, int]) -> dict[tuple[int, int], int]:
    """EN: Parse 'level:step:count' entries (e.g. '3:5:2, 1:0:1').

    Legacy 'level:count' (without step) is still accepted and mapped to the start
    of the next incomplete level.

    DE: Liest Einträge der Form 'level:step:anzahl' (z.B. '3:5:2, 1:0:1').

    Das alte Format 'level:anzahl' (ohne Step) wird weiterhin akzeptiert und auf den
    Anfang des nächsten unfertigen Levels abgebildet.
    """
    result: dict[tuple[int, int], int] = {}
    if not text:
        return result
    for chunk in text.split(","):
        chunk = chunk.strip()
        if not chunk:
            continue
        parts = chunk.split(":")
        if len(parts) == 3:
            level = int(parts[0].strip())
            step = int(parts[1].strip())
            count = int(parts[2].strip())
        elif len(parts) == 2:
            completed_level = int(parts[0].strip())
            count = int(parts[1].strip())
            if count <= 0:
                continue
            converted = _legacy_teamarbeit_levels_to_roster(
                {completed_level: count}, level_nodes=level_nodes
            )
            for position, unit_count in converted.items():
                result[position] = result.get(position, 0) + unit_count
            continue
        else:
            raise ValueError(
                f"Invalid format: '{chunk}' (expected e.g. '3:5:2' for 2 units at level 3, step 5)"
            )
        if count < 0:
            raise ValueError(f"Negative values are not allowed: '{chunk}'")
        if level < 1 or level > 10:
            raise ValueError(f"Level must be 1-10: '{chunk}'")
        max_step = level_nodes.get(level, 0)
        if max_step <= 0:
            raise ValueError(f"Unknown Ninja Assists level {level}")
        if step < 0 or step > max_step:
            raise ValueError(f"Step must be 0-{max_step} for level {level}: '{chunk}'")
        if count > 0:
            result[(level, step)] = result.get((level, step), 0) + count
    return result


def _format_teamarbeit_roster(roster: dict[tuple[int, int], int]) -> str:
    """EN: Render a roster back into the 'level:step:count' text shown in the GUI.

    DE: Wandelt eine Aufstellung zurück in den Text 'level:step:anzahl' für die Oberfläche.
    """
    return ", ".join(
        f"{level}:{step}:{count}"
        for (level, step), count in sorted(roster.items())
        if count > 0
    )


def _load_teamarbeit_roster_from_profile(
    profile_data: dict,
    *,
    level_config: dict[int, tuple[int, dict[int, float]]] | None = None,
) -> dict[tuple[int, int], int]:
    """EN: Read the Teamarbeit roster from a saved profile, converting the legacy format.

    DE: Liest die Teamarbeit-Aufstellung aus einem gespeicherten Profil und wandelt dabei
    das alte Format um.
    """
    if profile_data.get("teamarbeit_roster"):
        roster: dict[tuple[int, int], int] = {}
        for key, value in profile_data["teamarbeit_roster"].items():
            level_str, step_str = str(key).split(":", 1)
            roster[(int(level_str), int(step_str))] = int(value)
        return roster
    if profile_data.get("teamarbeit_levels"):
        cfg = level_config if level_config is not None else EU_TEAMARBEIT_LEVEL_CONFIG
        nodes = _teamarbeit_level_nodes(cfg)
        return _legacy_teamarbeit_levels_to_roster(
            {int(level): int(count) for level, count in profile_data["teamarbeit_levels"].items()},
            level_nodes=nodes,
        )
    return {}


def _serialize_teamarbeit_roster(roster: dict[tuple[int, int], int]) -> dict[str, int]:
    """EN: Turn a roster into JSON-friendly keys ("level:step") for user_settings.json.

    DE: Wandelt eine Aufstellung in JSON-taugliche Schlüssel ("level:step") für
    user_settings.json um.
    """
    return {f"{level}:{step}": count for (level, step), count in roster.items() if count > 0}


def load_teamarbeit_step_config_from_rows(rows: list[dict[str, str]]) -> dict[int, tuple[int, dict[int, float]]]:
    """Build TEAMARBEIT level config from teamwork_steps-style rows."""
    config: dict[int, tuple[int, dict[int, float]]] = {}
    for row in rows:
        level_field = str(row.get("level", "")).strip()
        if not level_field.isdigit():
            continue
        level = int(level_field)
        total_steps = int(str(row.get("total_steps", "")).strip() or "0")
        step = int(str(row.get("step", "")).strip() or "0")
        tempo = float(str(row.get("tempo_gain", "")).strip() or "0")
        if total_steps <= 0 or step <= 0 or tempo <= 0:
            continue
        existing_steps, rewards = config.get(level, (total_steps, {}))
        rewards = dict(rewards)
        rewards[step] = tempo
        config[level] = (max(existing_steps, total_steps), rewards)
    return config


def load_teamarbeit_step_config_from_csv(path: Path | None = None) -> dict[int, tuple[int, dict[int, float]]]:
    path = path or (_resource_dir() / "Tempo Systems" / "Teamwork" / "teamwork_steps.csv")
    return load_teamarbeit_step_config_from_rows(_read_csv(path))


def load_teamarbeit_step_config_from_sqlite(
    conn: sqlite3.Connection,
) -> dict[int, tuple[int, dict[int, float]]]:
    """Load teamarbeit_step rows when the table exists in the dump."""
    cur = conn.cursor()
    try:
        cur.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='teamarbeit_step'"
        )
        if not cur.fetchone():
            return dict(EU_TEAMARBEIT_LEVEL_CONFIG)
        cur.execute(
            "SELECT level, total_steps, step, tempo_gain FROM teamarbeit_step ORDER BY level, step"
        )
        config: dict[int, tuple[int, dict[int, float]]] = {}
        for row in cur.fetchall():
            level = int(row[0])
            total_steps = int(row[1])
            step = int(row[2])
            tempo = float(row[3])
            steps, rewards = config.get(level, (total_steps, {}))
            rewards = dict(rewards)
            rewards[step] = tempo
            config[level] = (max(steps, total_steps), rewards)
        return config
    except sqlite3.Error:
        return dict(EU_TEAMARBEIT_LEVEL_CONFIG)


