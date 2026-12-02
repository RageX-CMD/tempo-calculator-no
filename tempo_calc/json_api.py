"""Machine interface for launchers: describe the data and run one optimization as JSON.

``python power_pack_optimizer.py --describe``                 -> systems, items, packs (stdout)
``python power_pack_optimizer.py --json-in req.json --json-out res.json``

Request (all keys optional except ``packs``/``items`` being useful)::

    {
      "schema": 1,
      "region": "eu",                       # registry id; default = registry default
      "levels": {"amulette": 3, ...},       # current level per system key (see --describe)
      "packs": {"Kampfkraft Paket": 400},   # pack type name -> count
      "items": {"cave_key": 80},            # loose items; keys may be ids or display/German names
      "teamarbeit_roster": "1:0:2, 3:5:1",  # same text format as the GUI field
      "beam": 500
    }

Response: ``{"schema": 1, "ok": true, "tempo": ..., "allocation": [...], "systems": [...], ...}``
or ``{"schema": 1, "ok": false, "error": "..."}``. Unknown names are reported in ``warnings``,
never silently dropped.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from tempo_calc import __version__
from tempo_calc.beam import clamp_beam_width
from tempo_calc.data import _expand_schriftstein_systems, _load_from_sqlite, _migrate_schriftstein_levels
from tempo_calc.items import (
    ITEM_DISPLAY_NAMES,
    ITEM_NAME_ALIASES,
    _item_display_name,
    _localize_pack_options,
    _localize_power_systems,
    _resolve_item_type,
)
from tempo_calc.models import OptimizerInput, PackOption, PowerSystem
from tempo_calc.optimizer import format_allocation_summary, optimize_pack_allocation
from tempo_calc.paths import DEFAULT_SQLITE_DUMP_PATH
from tempo_calc.regions import _load_region_registry, _region_db_path
from tempo_calc.settings import _load_custom_pack_definitions, _merge_pack_type_options
from tempo_calc.targets import EXCLUDED_SYSTEMS
from tempo_calc.teamarbeit import _parse_teamarbeit_roster, load_teamarbeit_costs_from_bundled_csv

SCHEMA = 1


def _category(system_name: str) -> str:
    if system_name == "amulette":
        return "Charms"
    if system_name.startswith("schriftstein_"):
        return "Rune Stones"
    if system_name.startswith("veredelung_"):
        return "Refines"
    if system_name.startswith("myoboku_"):
        return "Mt. Myoboku"
    if system_name.startswith("geist_"):
        return "Summons"
    if system_name.startswith("geheimrolle_"):
        return "Secret Scrolls"
    if system_name == "teamarbeit":
        return "Ninja Assists"
    return ""


def load_region(region: str | None = None):
    """Bundled data for one region: (systems, pack_options, teamarbeit_config, teamarbeit_costs)."""
    registry = _load_region_registry()
    region_id = str(region or registry.get("default") or "eu")
    db_path = _region_db_path(region_id) or (DEFAULT_SQLITE_DUMP_PATH if region_id == "eu" else None)
    if db_path is None or not Path(db_path).is_file():
        raise ValueError(f"no tempo data for region {region_id!r}")
    systems, packs, ta_config = _load_from_sqlite(Path(db_path))
    systems = _localize_power_systems(list(_expand_schriftstein_systems(systems)))
    packs = _localize_pack_options(_merge_pack_type_options(dict(packs), _load_custom_pack_definitions()))
    return systems, packs, ta_config, load_teamarbeit_costs_from_bundled_csv()


def _max_level(system: PowerSystem) -> int:
    if system.name.startswith("geist_"):
        return 8
    return max((req.level for req in system.levels), default=0)


def describe(region: str | None = None) -> dict[str, Any]:
    systems, packs, _ta_config, _ta_costs = load_region(region)
    aliases: dict[str, list[str]] = {key: [name] for key, name in ITEM_DISPLAY_NAMES.items()}
    for alias, key in ITEM_NAME_ALIASES.items():
        aliases.setdefault(key, []).append(alias)
    return {
        "schema": SCHEMA,
        "version": __version__,
        "systems": [
            {
                "key": s.name,
                "name": s.display_name,
                "category": _category(s.name),
                "max_level": _max_level(s),
            }
            for s in systems
            if s.name not in EXCLUDED_SYSTEMS
        ],
        "items": [
            {"key": key, "name": _item_display_name(key), "aliases": sorted(set(aliases.get(key, [])))}
            for key in sorted(ITEM_DISPLAY_NAMES)
        ],
        "packs": [
            {
                "name": name,
                "options": [
                    {"description": o.description, "item_type": o.item_type, "count": o.item_count}
                    for o in options
                ],
            }
            for name, options in packs.items()
        ],
    }


def _int(value: Any, what: str, warnings: list[str]) -> int:
    try:
        number = int(value)
    except (TypeError, ValueError):
        warnings.append(f"{what}: {value!r} is not a whole number; using 0")
        return 0
    if number < 0:
        warnings.append(f"{what}: negative value {number}; using 0")
        return 0
    return number


def _build_input(request: dict[str, Any], warnings: list[str]) -> OptimizerInput:
    systems, packs, ta_config, ta_costs = load_region(request.get("region"))
    by_name = {s.name: s for s in systems}

    levels = {s.name: 0 for s in systems}
    raw_levels = _migrate_schriftstein_levels(
        {str(k): _int(v, f"level {k}", warnings) for k, v in dict(request.get("levels") or {}).items()}
    )
    for key, level in raw_levels.items():
        system = by_name.get(key)
        if system is None:
            warnings.append(f"unknown system {key!r} ignored")
            continue
        top = _max_level(system)
        if top and level > top:
            warnings.append(f"{key}: level {level} above max {top}; clamped")
            level = top
        levels[key] = level

    inventory = {name: 0 for name in packs}
    for name, count in dict(request.get("packs") or {}).items():
        if name not in packs:
            warnings.append(f"unknown pack type {name!r} ignored")
            continue
        inventory[name] = _int(count, f"pack {name}", warnings)

    items: dict[str, int] = {}
    for name, count in dict(request.get("items") or {}).items():
        item_type: str | None = name if name in ITEM_DISPLAY_NAMES else _resolve_item_type(str(name))
        if item_type is None:
            warnings.append(f"unknown item {name!r} ignored")
            continue
        items[item_type] = items.get(item_type, 0) + _int(count, f"item {name}", warnings)

    roster_spec = request.get("teamarbeit_roster") or ""
    level_nodes = {level: steps for level, (steps, _r) in ta_config.items()}
    try:
        roster = _parse_teamarbeit_roster(str(roster_spec), level_nodes=level_nodes) if roster_spec else {}
    except ValueError as exc:
        warnings.append(f"teamarbeit_roster: {exc}; ignored")
        roster = {}

    return OptimizerInput(
        systems=tuple(systems),
        current_levels=levels,
        roster=roster,
        pack_inventory=inventory,
        pack_options=packs,
        item_inventory=items,
        teamarbeit_costs=dict(ta_costs),
        teamarbeit_level_config=dict(ta_config),
        beam_width=clamp_beam_width(_int(request.get("beam", 500), "beam", warnings) or 500),
    )


def run_request(request: dict[str, Any]) -> dict[str, Any]:
    warnings: list[str] = []
    try:
        if int(request.get("schema", SCHEMA)) != SCHEMA:
            raise ValueError(f"unsupported schema {request.get('schema')!r} (expected {SCHEMA})")
        inp = _build_input(request, warnings)
        alloc, tempo, summaries, inv_used, meta = optimize_pack_allocation(optimizer_input=inp)
    except Exception as exc:
        return {"schema": SCHEMA, "ok": False, "error": str(exc), "warnings": warnings}

    options: dict[tuple[str, str], PackOption] = {
        (ptype, o.description): o for ptype, opts in inp.pack_options.items() for o in opts
    }
    allocation = []
    for (ptype, desc), count in sorted(alloc.items()):
        option = options.get((ptype, desc))
        allocation.append(
            {
                "pack_type": ptype,
                "description": desc,
                "item_type": option.item_type if option else "",
                "count": count,
            }
        )
    systems_by_key = {s.name: s for s in inp.systems}
    result_systems = []
    for key, summary in summaries.items():
        system = systems_by_key.get(key)
        result_systems.append(
            {
                "key": key,
                "name": summary.system_name if system is None else system.display_name,
                "start": summary.start_level,
                "end": summary.end_level,
                "gain": summary.speed_gained,
                "items_used": {k: v for k, v in summary.items_used.items() if v},
            }
        )
    return {
        "schema": SCHEMA,
        "ok": True,
        "tempo": tempo,
        "label": meta.optimality_label,
        "elapsed_seconds": meta.elapsed_seconds,
        "packs_available": sum(inp.pack_inventory.values()),
        "packs_used": sum(alloc.values()),
        "allocation": allocation,
        "systems": result_systems,
        "inventory_used": {k: v for k, v in (inv_used or {}).items() if v},
        "summary_text": format_allocation_summary(
            alloc,
            summaries,
            tempo,
            "Optimal Pack Allocation",
            sum(inp.pack_inventory.values()),
            inv_used,
            optimization_meta=meta,
        ),
        "warnings": warnings,
    }


def _read_json(path: str) -> dict[str, Any]:
    text = sys.stdin.read() if path == "-" else Path(path).read_text(encoding="utf-8-sig")
    data = json.loads(text)
    if not isinstance(data, dict):
        raise ValueError("request must be a JSON object")
    return data


def _write_json(path: str | None, payload: dict[str, Any]) -> None:
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if path is None or path == "-":
        sys.stdout.write(text + "\n")
        sys.stdout.flush()
    else:
        Path(path).write_text(text + "\n", encoding="utf-8")


def main_json(json_in: str | None, json_out: str | None, describe_only: bool, region: str | None) -> int:
    """CLI entry for --describe / --json-in. Returns the process exit code.

    The caller routes console logging to stderr, so stdout carries only the JSON.
    """
    try:
        if describe_only:
            payload = describe(region)
        else:
            request = _read_json(json_in or "-")
            if region and "region" not in request:
                request["region"] = region
            payload = run_request(request)
    except Exception as exc:
        payload = {"schema": SCHEMA, "ok": False, "error": str(exc), "warnings": []}
    _write_json(json_out, payload)
    return 0 if payload.get("ok", True) else 2
