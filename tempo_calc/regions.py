from __future__ import annotations

import json
from pathlib import Path

from tempo_calc.paths import DEFAULT_REGION_ID, REGIONS_PATH, _resource_dir, logger


def _region_has_data(region_id: str) -> bool:
    """True when regions.json points at an existing SQL dump for this region."""
    return _region_db_path(region_id) is not None

def _load_region_registry() -> Dict:
    """EN: Read regions.json (id, display name, optional SQL dump path).

    DE: Liest regions.json (id, Anzeigename, optionaler SQL-Dump).
    """
    fallback = {
        "default": DEFAULT_REGION_ID,
        "regions": [{"id": DEFAULT_REGION_ID, "name": "Europe", "db": "dbtempo.sql"}],
    }
    if not REGIONS_PATH.exists():
        return fallback
    try:
        with REGIONS_PATH.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if not isinstance(data, dict) or not data.get("regions"):
            return fallback
        return data
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        logger.exception("Could not read %s - using Europe as the only region", REGIONS_PATH)
        return fallback


def _region_by_id(region_id: str) -> Optional[Dict]:
    """EN: Look up one region entry, or None.

    DE: Findet einen Regionseintrag oder None.
    """
    wanted = (region_id or DEFAULT_REGION_ID).strip()
    for entry in _load_region_registry().get("regions", []):
        if str(entry.get("id")) == wanted:
            return entry
    return None


def _region_display_name(region_id: str) -> str:
    """EN: Display name for a region id.

    DE: Anzeigename einer Regions-Id.
    """
    entry = _region_by_id(region_id)
    if entry:
        return str(entry.get("name") or region_id)
    return region_id or DEFAULT_REGION_ID


def _region_db_path(region_id: str) -> Optional[Path]:
    """EN: Path to the region's SQL dump, or None if that region has no data yet.

    DE: Pfad zum SQL-Dump der Region, oder None wenn noch keine Daten da sind.
    """
    entry = _region_by_id(region_id)
    if not entry:
        return None
    db_name = entry.get("db")
    if not db_name:
        return None
    return _resource_dir() / str(db_name)


def _profile_region_id(profile_data: Dict) -> str:
    """EN: Region stored on a profile, defaulting to Europe."""
    region_id = str(profile_data.get("region") or DEFAULT_REGION_ID).strip()
    if _region_by_id(region_id) is None:
        return DEFAULT_REGION_ID
    return region_id

