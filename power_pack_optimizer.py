from __future__ import annotations

import argparse
import atexit
import csv
import faulthandler
import json
import logging
import math
import os
import platform
import sqlite3
import sys
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, IO, List, Optional, Sequence, Tuple


def _writable_dir() -> Path:
    """Folder next to the .py file, or next to the .exe when frozen with PyInstaller."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def _resource_dir() -> Path:
    """Folder that contains bundled data (dbtempo.sql, CSV files)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).resolve().parent))
    return Path(__file__).resolve().parent


USER_SETTINGS_PATH = _writable_dir() / "user_settings.json"
CUSTOM_PACKS_PATH = _writable_dir() / "custom_packs.json"
REGIONS_PATH = _resource_dir() / "regions.json"
DEFAULT_SQLITE_DUMP_PATH = _resource_dir() / "dbtempo.sql"
LOG_DIR = _writable_dir() / "logs"
LOG_KEEP_RUNS = 20
DEFAULT_REGION_ID = "eu"

ITEM_DISPLAY_NAMES: Dict[str, str] = {
    "training_potion": "Training Potion",
    "cave_key": "Cave Key",
    "secret_scroll_fragment": "Secret Scroll Fragments",
    "bottle_of_truth": "Bottles of Truth",
    "myoboku_balance": "Gift of Mt. Myoboku",
    "myoboku_control": "Wisdom of Mt. Myoboku",
    "myoboku_toad": "Experience of Mt. Myoboku",
    "myoboku_tai": "Harvest of Mt. Myoboku",
    "myoboku_ninjutsu": "Ninjutsu of Mt. Myoboku",
    "refine_mark_low": "Low Refine Marks",
    "refine_mark_mid": "Mid Refine Marks",
    "refine_mark_high": "High Refine Marks",
    "refine_mark_top": "Top Refine Marks",
    "unseal_mark": "Unseal Marks",
    "amulet_stone": "Amulet Stones",
    "summon_contract": "Summon Contracts",
    "combat_tactic_fragment_choice_pack": "Combat Tactic Fragment Choice Pack",
}

# German in-game names still accepted when typing items on the CLI.
ITEM_NAME_ALIASES: Dict[str, str] = {
    "trainingstrank": "training_potion",
    "höhlenschlüssel": "cave_key",
    "hohlenschlussel": "cave_key",
    "geheimrollen-fragmente": "secret_scroll_fragment",
    "geheimrollenfragmente": "secret_scroll_fragment",
    "flaschen der wahrheit": "bottle_of_truth",
    "gabe des myoboku-bergs": "myoboku_balance",
    "weisheit des myoboku-bergs": "myoboku_control",
    "erfahrung des myoboku-bergs": "myoboku_toad",
    "ernte auf dem myoboku-berg": "myoboku_tai",
    "nin-jutsu myoboku-berg": "myoboku_ninjutsu",
    "niedrige veredelungszeichen": "refine_mark_low",
    "mittlere veredelungszeichen": "refine_mark_mid",
    "höhere veredelungszeichen": "refine_mark_high",
    "hohere veredelungszeichen": "refine_mark_high",
    "top veredelungszeichen": "refine_mark_top",
    "entsiegelungszeichen": "unseal_mark",
    "entsiegelungspakete": "unseal_mark",
    "amulettsteine": "amulet_stone",
    "amulettpaket": "amulet_stone",
    "beschwörungsverträge": "summon_contract",
    "beschwoervertraege": "summon_contract",
    "kampftaktikfragment-auswahlpaket": "combat_tactic_fragment_choice_pack",
}

logger = logging.getLogger("tempo_optimizer")
_FAULTHANDLER_STREAM: Optional[IO[str]] = None

try:
    import mysql.connector as mysql_connector
except ImportError:
    mysql_connector = None  # type: ignore

try:
    import tkinter as tk
    from tkinter import messagebox, scrolledtext, filedialog, simpledialog, ttk
except ImportError:
    tk = None  # type: ignore
    messagebox = None  # type: ignore
    scrolledtext = None  # type: ignore
    filedialog = None  # type: ignore
    simpledialog = None  # type: ignore
    ttk = None  # type: ignore


def _prune_old_logs() -> None:
    """EN: Keep only the newest LOG_KEEP_RUNS log files so the folder cannot grow forever.

    DE: Behält nur die neuesten LOG_KEEP_RUNS Logdateien, damit der Ordner nicht endlos wächst.
    """
    try:
        log_files = sorted(LOG_DIR.glob("run_*.log"), key=lambda path: path.name)
        for stale in log_files[:-LOG_KEEP_RUNS]:
            stale.unlink(missing_ok=True)
    except OSError:
        pass


def _setup_logging(verbose: bool = False) -> Optional[Path]:
    """EN: Write a fresh log file for every run and mirror it to the console.

    Also enables faulthandler and installs exception hooks, so a hard crash during the
    optimization (segfault, MemoryError, uncaught exception in the GUI worker thread)
    still leaves a traceback behind in the log file.

    DE: Legt für jeden Programmlauf eine neue Logdatei an und spiegelt sie auf die Konsole.

    Aktiviert außerdem faulthandler und die Exception-Hooks, damit auch ein harter Absturz
    während der Optimierung (Segfault, Speicherüberlauf, unbehandelter Fehler im
    GUI-Hintergrund-Thread) noch einen Traceback in der Logdatei hinterlässt.
    """
    log_path: Optional[Path] = None
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(logging.DEBUG if verbose else logging.INFO)
    console.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(console)

    try:
        LOG_DIR.mkdir(exist_ok=True)
        log_path = LOG_DIR / f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"
        file_handler = logging.FileHandler(log_path, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG)
        file_handler.setFormatter(
            logging.Formatter("%(asctime)s.%(msecs)03d %(levelname)-7s %(threadName)-12s %(message)s", datefmt="%H:%M:%S")
        )
        logger.addHandler(file_handler)
        # Low-level crashes bypass Python exception handling, so let faulthandler append
        # the C-level stack to the same log file. Keep the handle so it is closed at exit.
        global _FAULTHANDLER_STREAM
        if _FAULTHANDLER_STREAM is not None:
            try:
                faulthandler.disable()
                _FAULTHANDLER_STREAM.close()
            except Exception:
                pass
            _FAULTHANDLER_STREAM = None
        _FAULTHANDLER_STREAM = open(log_path, "a", encoding="utf-8")
        faulthandler.enable(file=_FAULTHANDLER_STREAM)
        atexit.register(_close_faulthandler_stream)
        _prune_old_logs()
    except OSError as exc:
        logger.warning("Could not create log file: %s", exc)

    def _log_uncaught(exc_type, exc_value, exc_traceback) -> None:
        """EN: Log an exception that nobody handled, then fall back to the default hook."""
        logger.critical("Uncaught exception", exc_info=(exc_type, exc_value, exc_traceback))
        sys.__excepthook__(exc_type, exc_value, exc_traceback)

    sys.excepthook = _log_uncaught

    def _log_thread_exception(args) -> None:
        """EN: Log an exception that killed a background thread (e.g. the optimizer worker)."""
        logger.critical(
            "Uncaught exception in thread %s",
            getattr(args.thread, "name", "?"),
            exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
        )

    threading.excepthook = _log_thread_exception

    logger.info("Log file: %s", log_path if log_path else "(none)")
    logger.debug("Python %s on %s", sys.version.split()[0], platform.platform())
    return log_path


def _close_faulthandler_stream() -> None:
    """EN: Close the faulthandler log stream opened by _setup_logging."""
    global _FAULTHANDLER_STREAM
    if _FAULTHANDLER_STREAM is None:
        return
    try:
        faulthandler.disable()
    except Exception:
        pass
    try:
        _FAULTHANDLER_STREAM.close()
    except Exception:
        pass
    _FAULTHANDLER_STREAM = None


@dataclass(frozen=True)
class LevelRequirement:
    level: int
    cost_options: List[Dict[str, float]]
    speed_gain: float


@dataclass(frozen=True)
class PowerSystem:
    name: str
    display_name: str
    levels: List[LevelRequirement]


@dataclass(frozen=True)
class PackOption:
    pack_type: str
    description: str
    item_type: str
    item_count: int


@dataclass
class UpgradeSummary:
    system_name: str
    start_level: int
    end_level: int
    items_used: Dict[str, float]
    speed_gained: float


# -----------------------------------------------------------------------------
# User configuration block
# -----------------------------------------------------------------------------
# Set your available pack inventory for each pack type.
power_pack_inventory: Dict[str, int] = {
    "Kampfkraft Paket": 0,
    "Kampfkraft Paket 2": 0,
}

# Set your current progression levels for the tempo systems.
# Use the exact system names from the loaded tempo data. Veredelung is split into five separate item slots:
#   "veredelung_helm", "veredelung_klinge", "veredelung_ruestung", "veredelung_schriftrolle", "veredelung_kette".
# Schriftsteine are five independent stones with individual levels: "schriftstein_1" ... "schriftstein_5".
# Leave a system out or set it to 0 if it has not been unlocked yet.
current_levels: Dict[str, int] = {
    "amulette": 0,
    "schriftstein_1": 0,
    "schriftstein_2": 0,
    "schriftstein_3": 0,
    "schriftstein_4": 0,
    "schriftstein_5": 0,
    "geheimrollen": 0,
    "geister": 0,
    "teamarbeit": 0,
    "myoboku_balance": 0,
    "myoboku_control": 0,
    "myoboku_toad": 0,
    "myoboku_tai": 0,
    "myoboku_ninjutsu": 0,
    "veredelung_helm": 0,
    "veredelung_klinge": 0,
    "veredelung_ruestung": 0,
    "veredelung_schriftrolle": 0,
    "veredelung_kette": 0,
}

# Teamarbeit: several independent units; each unit is at a (level, step) position.
# Tempo is awarded at specific steps within a level, not when finishing the level.
# Roster maps (level, step) -> count of units at that position.
teamarbeit_roster: Dict[Tuple[int, int], int] = {}

# Per level: (total steps, {step number: tempo gain on that step}).
TEAMARBEIT_LEVEL_CONFIG: Dict[int, Tuple[int, Dict[int, float]]] = {
    1: (10, {4: 22, 9: 25}),
    2: (10, {5: 25, 10: 35}),
    3: (10, {6: 37, 10: 37}),
    4: (10, {2: 45, 8: 45}),
    5: (10, {1: 30, 6: 33, 10: 30}),
    6: (10, {5: 57, 10: 60}),
    7: (11, {5: 38, 7: 45, 11: 50}),
    8: (12, {2: 43, 6: 52, 12: 47}),
    9: (13, {5: 62, 8: 45, 13: 55}),
    10: (13, {2: 53, 6: 65, 12: 57}),
}

TEAMARBEIT_LEVEL_NODES: Dict[int, int] = {
    level: steps for level, (steps, _rewards) in TEAMARBEIT_LEVEL_CONFIG.items()
}
TEAMARBEIT_STEP_TEMPO: Dict[int, Dict[int, float]] = {
    level: rewards for level, (_steps, rewards) in TEAMARBEIT_LEVEL_CONFIG.items()
}

# Training potion cost per step; loaded from the Teamarbeit CSV.
TEAMARBEIT_COST_PER_NODE: Dict[int, int] = {}

def _item_display_name(item_type: str) -> str:
    """EN: Human-readable item name for the GUI and result text.

    DE: Lesbarer Itemname für Oberfläche und Ergebnistext.
    """
    return ITEM_DISPLAY_NAMES.get(item_type, item_type)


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


def _pack_relevant_items_needed(items_needed: Dict[str, float]) -> Dict[str, float]:
    """EN: Drop zero-count entries from an item requirement dict.

    DE: Entfernt Null-Mengen aus einer Item-Anforderung.
    """
    return {item: need for item, need in items_needed.items() if need > 0}


def _apply_item_inventory(
    items_needed: Dict[str, float],
    item_inventory: Dict[str, int],
) -> Tuple[Dict[str, float], Dict[str, float]]:
    """EN: Cover as much demand as possible from loose inventory; return remainder + spent.

    DE: Deckt so viel Bedarf wie möglich aus dem losen Inventar; Restbedarf und Verbrauch.
    """
    remaining: Dict[str, float] = {}
    consumed: Dict[str, float] = {}
    for item, need in _pack_relevant_items_needed(items_needed).items():
        have = float(item_inventory.get(item, 0) or 0)
        used = min(need, have) if have > 0 else 0.0
        if used > 0:
            consumed[item] = used
        rest = need - used
        if rest > 0:
            remaining[item] = rest
    return remaining, consumed


# Pack options for each pack type. Each pack can be redeemed for exactly one reward.
# Pack type names stay as in-game identifiers; reward labels use English display names.
power_pack_type_options: Dict[str, List[PackOption]] = {
    "Kampfkraft Paket": [
        PackOption("Kampfkraft Paket", "Training Potion x25", "training_potion", 25),
        PackOption("Kampfkraft Paket", "Cave Key x20", "cave_key", 20),
        PackOption("Kampfkraft Paket", "Secret Scroll Fragments x15", "secret_scroll_fragment", 15),
        PackOption("Kampfkraft Paket", "Bottles of Truth x12", "bottle_of_truth", 12),
        PackOption("Kampfkraft Paket", "Gift of Mt. Myoboku x25", "myoboku_balance", 25),
        PackOption("Kampfkraft Paket", "Wisdom of Mt. Myoboku x25", "myoboku_control", 25),
        PackOption("Kampfkraft Paket", "Experience of Mt. Myoboku x25", "myoboku_toad", 25),
        PackOption("Kampfkraft Paket", "Low Refine Marks x20", "refine_mark_low", 20),
        PackOption("Kampfkraft Paket", "Mid Refine Marks x12", "refine_mark_mid", 12),
        PackOption("Kampfkraft Paket", "High Refine Marks x6", "refine_mark_high", 6),
        PackOption("Kampfkraft Paket", "Top Refine Marks x4", "refine_mark_top", 4),
        # 25 unseal-mark packs from the Combat Power pack = 250 marks for the optimizer.
        PackOption("Kampfkraft Paket", "Unseal Mark Packs x25", "unseal_mark", 250),
        PackOption("Kampfkraft Paket", "Amulet Stones x2", "amulet_stone", 2),
        # Other non-tempo rewards are intentionally omitted or treated as zero-value in this model.
    ],
    "Kampfkraft Paket 2": [
        PackOption("Kampfkraft Paket 2", "Training Potion x25", "training_potion", 25),
        PackOption("Kampfkraft Paket 2", "Cave Key x20", "cave_key", 20),
        PackOption("Kampfkraft Paket 2", "Secret Scroll Fragments x13", "secret_scroll_fragment", 13),
        PackOption("Kampfkraft Paket 2", "Bottles of Truth x10", "bottle_of_truth", 10),
        PackOption("Kampfkraft Paket 2", "Gift of Mt. Myoboku x25", "myoboku_balance", 25),
        PackOption("Kampfkraft Paket 2", "Wisdom of Mt. Myoboku x25", "myoboku_control", 25),
        PackOption("Kampfkraft Paket 2", "Experience of Mt. Myoboku x25", "myoboku_toad", 25),
        PackOption("Kampfkraft Paket 2", "Harvest of Mt. Myoboku x25", "myoboku_tai", 25),
        PackOption("Kampfkraft Paket 2", "Low Refine Marks x20", "refine_mark_low", 20),
        PackOption("Kampfkraft Paket 2", "Mid Refine Marks x12", "refine_mark_mid", 12),
        PackOption("Kampfkraft Paket 2", "High Refine Marks x6", "refine_mark_high", 6),
        PackOption("Kampfkraft Paket 2", "Top Refine Marks x4", "refine_mark_top", 4),
        # 25 unseal-mark packs = 250 marks.
        PackOption("Kampfkraft Paket 2", "Unseal Mark Packs x25", "unseal_mark", 250),
        PackOption("Kampfkraft Paket 2", "Amulet Stones x2", "amulet_stone", 2),
        # Placeholder; does not currently contribute to the tempo systems.
        PackOption("Kampfkraft Paket 2", "Combat Tactic Fragment Choice Pack x1", "combat_tactic_fragment_choice_pack", 1),
    ],
}


def _item_aliases() -> Dict[str, str]:
    """EN: Map lowercased item ids and display/alias names to canonical item_type."""
    aliases: Dict[str, str] = dict(ITEM_NAME_ALIASES)
    for item_type, display in ITEM_DISPLAY_NAMES.items():
        aliases[item_type.lower()] = item_type
        aliases[display.lower()] = item_type
    return aliases


def _resolve_item_type(token: str) -> Optional[str]:
    """EN: Accept an item id or known display/alias name; return canonical item_type or None."""
    key = str(token or "").strip().lower()
    if not key:
        return None
    return _item_aliases().get(key)


def _pack_option_description(item_type: str, item_count: int) -> str:
    """EN: Build the usual 'Display name xN' label for a pack reward.

    Unseal marks are redeemed as packs of 10: a Combat Power pack's "x25" unseal-mark
    packs yield 250 marks, which is what the optimizer counts.
    """
    if item_type == "unseal_mark" and int(item_count) == 250:
        return "Unseal Mark Packs x25"
    return f"{_item_display_name(item_type)} x{item_count}"


def _system_display_name(system_name: str, fallback: str = "") -> str:
    """EN: English display label for a tempo system id."""
    fixed = {
        "amulette": "Amulets",
        "teamarbeit": "Teamwork",
        "geheimrollen": "Secret Scrolls",
        "geister": "Spirits",
        "schriftsteine": "Script Stones",
        "veredelung_helm": "Refine Helm",
        "veredelung_klinge": "Refine Blade",
        "veredelung_ruestung": "Refine Armor",
        "veredelung_schriftrolle": "Refine Scroll",
        "veredelung_kette": "Refine Necklace",
        "myoboku_balance": "Myoboku Balance Training",
        "myoboku_control": "Myoboku Control",
        "myoboku_toad": "Myoboku Toad Handshake",
        "myoboku_tai": "Myoboku Tai Training",
        "myoboku_ninjutsu": "Myoboku Ninjutsu Training",
    }
    if system_name in fixed:
        return fixed[system_name]
    if system_name.startswith("schriftstein_"):
        suffix = system_name.rsplit("_", 1)[-1]
        return f"Script Stone {suffix}"
    if system_name.startswith("geheimrolle_"):
        return fallback or system_name.replace("geheimrolle_", "Secret Scroll ").replace("_", " ").title()
    for name, display in RED_GEIST_SPIRITS:
        if name == system_name:
            return display
    return fallback or system_name


def _localize_power_systems(systems: List[PowerSystem]) -> List[PowerSystem]:
    """EN: Replace German SQL/CSV display names with English UI labels."""
    return [
        PowerSystem(name=system.name, display_name=_system_display_name(system.name, system.display_name), levels=system.levels)
        for system in systems
    ]


def _localize_pack_options(pack_type_options: Dict[str, List[PackOption]]) -> Dict[str, List[PackOption]]:
    """EN: Rebuild pack reward labels with English item display names."""
    localized: Dict[str, List[PackOption]] = {}
    for pack_name, options in pack_type_options.items():
        localized[pack_name] = [
            PackOption(pack_name, _pack_option_description(opt.item_type, opt.item_count), opt.item_type, opt.item_count)
            for opt in options
        ]
    return localized


def _load_custom_pack_definitions() -> Dict[str, List[PackOption]]:
    """EN: Load extra pack types from custom_packs.json next to the program.

    DE: Lädt zusätzliche Paketarten aus custom_packs.json neben dem Programm.
    """
    if not CUSTOM_PACKS_PATH.exists():
        return {}
    try:
        with CUSTOM_PACKS_PATH.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        logger.exception("Could not read %s", CUSTOM_PACKS_PATH)
        return {}
    packs: Dict[str, List[PackOption]] = {}
    raw_packs = data.get("packs", data) if isinstance(data, dict) else {}
    if not isinstance(raw_packs, dict):
        return {}
    for pack_name, options in raw_packs.items():
        name = str(pack_name).strip()
        if not name or not isinstance(options, list):
            continue
        parsed: List[PackOption] = []
        for entry in options:
            if not isinstance(entry, dict):
                continue
            item_type = str(entry.get("item_type") or "").strip()
            try:
                item_count = int(entry.get("item_count") or 0)
            except (TypeError, ValueError):
                continue
            if not item_type or item_count <= 0:
                continue
            description = str(entry.get("description") or "").strip() or _pack_option_description(item_type, item_count)
            parsed.append(PackOption(name, description, item_type, item_count))
        if parsed:
            packs[name] = parsed
    return packs


def _atomic_write_json(path: Path, payload: Dict) -> None:
    """EN: Write JSON via a temp file + os.replace so a crash cannot leave a half-written file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2, ensure_ascii=False)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp_path, path)


def _save_custom_pack_definitions(packs: Dict[str, List[PackOption]]) -> None:
    """EN: Persist custom pack types as JSON."""
    payload = {
        "packs": {
            name: [
                {"description": opt.description, "item_type": opt.item_type, "item_count": opt.item_count}
                for opt in options
            ]
            for name, options in packs.items()
        }
    }
    try:
        _atomic_write_json(CUSTOM_PACKS_PATH, payload)
    except OSError:
        logger.exception("Could not write %s", CUSTOM_PACKS_PATH)
        raise


def _merge_pack_type_options(
    base: Dict[str, List[PackOption]], extra: Dict[str, List[PackOption]]
) -> Dict[str, List[PackOption]]:
    """EN: Add custom pack types. Names that already exist keep the original rewards.

    DE: Fügt eigene Paketarten hinzu. Namen, die schon existieren, behalten die Originalbelohnungen.
    """
    merged = {name: list(options) for name, options in base.items()}
    for name, options in extra.items():
        if name in merged:
            logger.warning(
                "Custom pack '%s' ignored because that name already has original rewards.",
                name,
            )
            continue
        merged[name] = list(options)
    return merged


def _parse_named_count(raw: str) -> Tuple[str, int]:
    """EN: Parse 'Name=12' or 'Name:12' into (name, count).

    DE: Liest 'Name=12' oder 'Name:12' als (Name, Anzahl).
    """
    text = str(raw).strip()
    if "=" in text:
        name, count_text = text.split("=", 1)
    elif ":" in text:
        name, count_text = text.split(":", 1)
    else:
        raise ValueError(f"Expected Name=Count, got: {raw}")
    name = name.strip()
    if not name:
        raise ValueError(f"Empty name in: {raw}")
    try:
        count = int(count_text.strip())
    except ValueError as exc:
        raise ValueError(f"Invalid count in: {raw}") from exc
    if count < 0:
        raise ValueError(f"Count must not be negative: {raw}")
    return name, count


def _parse_define_pack_spec(raw: str) -> Tuple[str, List[PackOption]]:
    """EN: Parse 'Pack name|item:count|item:count' into a pack type and its rewards."""
    parts = [part.strip() for part in str(raw).split("|") if part.strip()]
    if len(parts) < 2:
        raise ValueError(
            "Expected 'PackName|item:count|...' e.g. "
            "'Kampfkraft Paket 3|training_potion:25|cave_key:20'"
        )
    pack_name = parts[0]
    options: List[PackOption] = []
    for part in parts[1:]:
        item_token, count = _parse_named_count(part)
        item_type = _resolve_item_type(item_token) or item_token
        options.append(PackOption(pack_name, _pack_option_description(item_type, count), item_type, count))
    return pack_name, options


def _upsert_custom_pack(pack_name: str, options: List[PackOption]) -> None:
    """EN: Add or replace one custom pack and write custom_packs.json."""
    if not pack_name.strip():
        raise ValueError("Pack name is missing.")
    if pack_name.strip() in power_pack_type_options:
        raise ValueError("Original packs cannot be overwritten. Choose a new name.")
    if not options:
        raise ValueError("A pack needs at least one reward.")
    custom = _load_custom_pack_definitions()
    custom[pack_name.strip()] = [
        PackOption(pack_name.strip(), opt.description, opt.item_type, opt.item_count) for opt in options
    ]
    _save_custom_pack_definitions(custom)
    logger.info("Saved custom pack '%s' with %d rewards to %s", pack_name.strip(), len(options), CUSTOM_PACKS_PATH)


def _print_known_items() -> None:
    """EN: Print item ids that packs can award."""
    logger.info("Known items (ID = display name):")
    for item_type, display in ITEM_DISPLAY_NAMES.items():
        logger.info("  %-36s  %s", item_type, display)


def _print_known_packs(pack_type_options: Dict[str, List[PackOption]]) -> None:
    """EN: Print every loaded pack type and its rewards."""
    if not pack_type_options:
        logger.info("No packs loaded.")
        return
    logger.info("Pack types:")
    for pack_name, options in pack_type_options.items():
        logger.info("  %s", pack_name)
        for opt in options:
            logger.info("    - %s (%s x%d)", opt.description, opt.item_type, opt.item_count)


def _run_add_pack_wizard() -> None:
    """EN: Interactive console flow to define a new pack type."""
    _print_known_items()
    print()
    pack_name = input("Pack name: ").strip()
    if not pack_name:
        raise ValueError("No pack name given.")
    print("Rewards: 'Item Count' (ID or display name), e.g. Training Potion 25")
    print("Empty line ends input.")
    options: List[PackOption] = []
    while True:
        line = input("> ").strip()
        if not line:
            break
        parts = line.split()
        if len(parts) < 2:
            print("Enter 'Item Count'.")
            continue
        count_token = parts[-1]
        item_token = " ".join(parts[:-1])
        try:
            count = int(count_token)
        except ValueError:
            print("Count must be a whole number.")
            continue
        if count <= 0:
            print("Count must be greater than 0.")
            continue
        item_type = _resolve_item_type(item_token) or item_token
        options.append(PackOption(pack_name, _pack_option_description(item_type, count), item_type, count))
        print(f"  + {_pack_option_description(item_type, count)}")
    _upsert_custom_pack(pack_name, options)


# -----------------------------------------------------------------------------
# Power-system definitions
# -----------------------------------------------------------------------------

def _parse_int(value: str) -> int:
    """EN: Read a whole number from a CSV cell; empty, "-" and percent signs are tolerated.

    DE: Liest eine Ganzzahl aus einer CSV-Zelle; leer, "-" und Prozentzeichen sind erlaubt.
    """
    if value is None:
        return 0
    text = str(value).strip().replace("%", "")
    if text == "" or text == "-":
        return 0
    return int(float(text))


def _parse_float(value: str) -> float:
    """EN: Read a decimal number from a CSV cell; empty, "-" and percent signs are tolerated.

    DE: Liest eine Dezimalzahl aus einer CSV-Zelle; leer, "-" und Prozentzeichen sind erlaubt.
    """
    if value is None:
        return 0.0
    text = str(value).strip().replace("%", "")
    if text == "" or text == "-":
        return 0.0
    return float(text)


def _parse_target_level(level_field: str) -> int:
    """EN: Get the target level from a cell like "3->4", "3→4" or a plain "4".

    DE: Ermittelt das Ziel-Level aus einer Zelle wie "3->4", "3→4" oder einfach "4".
    """
    field = str(level_field).strip()
    for separator in ("->", "→"):
        if separator in field:
            try:
                return int(field.split(separator)[-1].strip())
            except ValueError:
                break
    if field.isdigit():
        return int(field)
    raise ValueError(f"Cannot parse target level from '{level_field}'")


def _read_csv(path: Path, delimiter: str = ",") -> List[Dict[str, str]]:
    """EN: Read a spreadsheet export into a list of column-name -> value rows.

    Leading blank lines are skipped so the first non-empty row acts as the header, empty
    rows are dropped, and a missing file yields an empty list instead of an error.

    DE: Liest einen Tabellen-Export als Liste von Zeilen mit Spaltenname -> Wert ein.

    Führende Leerzeilen werden übersprungen, sodass die erste nicht leere Zeile als
    Kopfzeile dient; leere Zeilen fallen weg, und eine fehlende Datei ergibt eine leere
    Liste statt eines Fehlers.
    """
    try:
        with path.open(mode="r", encoding="utf-8-sig", errors="replace") as f:
            rows = list(csv.reader(f, delimiter=delimiter))
    except FileNotFoundError:
        return []

    start = 0
    while start < len(rows) and all(str(value).strip() == "" for value in rows[start]):
        start += 1
    if start >= len(rows):
        return []

    header = rows[start]
    data_rows = rows[start + 1 :]
    result = []
    for row in data_rows:
        if not any(str(value).strip() for value in row):
            continue
        result.append({header[i]: row[i] if i < len(row) else "" for i in range(len(header))})
    return result


def _load_amulette(path: Path) -> PowerSystem:
    """EN: Load the amulet level curve; its "Tempo +" is a raw percentage, not a flat value.

    DE: Lädt die Amulett-Levelkurve; "Tempo +" ist hier ein Prozentwert, kein fester Wert.
    """
    rows = _read_csv(path)
    levels = []
    for row in rows:
        level_field = str(row.get("LEVEL", "")).strip()
        try:
            target_level = _parse_target_level(level_field)
        except ValueError:
            continue
        cost = _parse_int(row.get("COST"))
        speed_gain = _parse_float(row.get("Tempo +"))
        if speed_gain <= 0 or cost <= 0:
            continue
        levels.append(LevelRequirement(level=target_level, cost_options=[{"amulet_stone": float(cost)}], speed_gain=speed_gain))
    return PowerSystem(name="amulette", display_name="Amulets", levels=levels)


def _load_teamarbeit_costs(path: Path) -> PowerSystem:
    """EN: Load the Teamarbeit cost per node and fill TEAMARBEIT_COST_PER_NODE.

    The tempo itself is not stored per level here: it is awarded on individual steps and
    comes from TEAMARBEIT_LEVEL_CONFIG, so every level requirement carries a gain of 0.

    DE: Lädt die Teamarbeit-Kosten pro Knoten und füllt TEAMARBEIT_COST_PER_NODE.

    Das Tempo steckt hier nicht in den Leveln: Es wird auf einzelnen Steps vergeben und
    stammt aus TEAMARBEIT_LEVEL_CONFIG, deshalb hat jede Levelstufe den Gewinn 0.
    """
    rows = _read_csv(path)
    levels = []
    for row in rows:
        level_field = str(row.get("Level", "")).strip()
        if not level_field.isdigit():
            continue
        target_level = int(level_field)
        cost_per_node = _parse_int(row.get("Cost Per Node"))
        if cost_per_node > 0:
            TEAMARBEIT_COST_PER_NODE[target_level] = cost_per_node
        # Match dbtempo.sql: full potion cost for the level and the CSV tempo rise.
        # The roster optimizer still uses TEAMARBEIT_COST_PER_NODE + TEAMARBEIT_LEVEL_CONFIG.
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
    return PowerSystem(name="teamarbeit", display_name="Teamwork", levels=levels)


def _load_teamarbeit(path: Path) -> PowerSystem:
    """EN: Load the Teamarbeit system (thin wrapper around the cost loader).

    DE: Lädt das Teamarbeit-System (schlanke Hülle um den Kosten-Loader).
    """
    return _load_teamarbeit_costs(path)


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


def _legacy_teamarbeit_levels_to_roster(level_counts: Dict[int, int]) -> Dict[Tuple[int, int], int]:
    """EN: Convert old profile format (completed level -> count) to a (level, step) roster.

    DE: Wandelt das alte Profilformat (abgeschlossenes Level -> Anzahl) in eine
    (Level, Step)-Aufstellung um.
    """
    roster: Dict[Tuple[int, int], int] = {}
    for completed_level, count in level_counts.items():
        if count <= 0:
            continue
        if completed_level <= 0:
            position = (1, 0)
        elif completed_level >= 10:
            position = (10, TEAMARBEIT_LEVEL_NODES.get(10, 13))
        else:
            position = (completed_level + 1, 0)
        roster[position] = roster.get(position, 0) + count
    return roster


def _parse_teamarbeit_roster(text: str) -> Dict[Tuple[int, int], int]:
    """EN: Parse 'level:step:count' entries (e.g. '3:5:2, 1:0:1').

    Legacy 'level:count' (without step) is still accepted and mapped to the start
    of the next incomplete level.

    DE: Liest Einträge der Form 'level:step:anzahl' (z.B. '3:5:2, 1:0:1').

    Das alte Format 'level:anzahl' (ohne Step) wird weiterhin akzeptiert und auf den
    Anfang des nächsten unfertigen Levels abgebildet.
    """
    result: Dict[Tuple[int, int], int] = {}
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
            converted = _legacy_teamarbeit_levels_to_roster({completed_level: count})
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
        max_step = TEAMARBEIT_LEVEL_NODES.get(level, 0)
        if max_step <= 0:
            raise ValueError(f"Unknown Teamwork level {level}")
        if step < 0 or step > max_step:
            raise ValueError(f"Step must be 0-{max_step} for level {level}: '{chunk}'")
        if count > 0:
            result[(level, step)] = result.get((level, step), 0) + count
    return result


def _format_teamarbeit_roster(roster: Dict[Tuple[int, int], int]) -> str:
    """EN: Render a roster back into the 'level:step:count' text shown in the GUI.

    DE: Wandelt eine Aufstellung zurück in den Text 'level:step:anzahl' für die Oberfläche.
    """
    return ", ".join(
        f"{level}:{step}:{count}"
        for (level, step), count in sorted(roster.items())
        if count > 0
    )


def _load_teamarbeit_roster_from_profile(profile_data: Dict) -> Dict[Tuple[int, int], int]:
    """EN: Read the Teamarbeit roster from a saved profile, converting the legacy format.

    DE: Liest die Teamarbeit-Aufstellung aus einem gespeicherten Profil und wandelt dabei
    das alte Format um.
    """
    if profile_data.get("teamarbeit_roster"):
        roster: Dict[Tuple[int, int], int] = {}
        for key, value in profile_data["teamarbeit_roster"].items():
            level_str, step_str = str(key).split(":", 1)
            roster[(int(level_str), int(step_str))] = int(value)
        return roster
    if profile_data.get("teamarbeit_levels"):
        return _legacy_teamarbeit_levels_to_roster(
            {int(level): int(count) for level, count in profile_data["teamarbeit_levels"].items()}
        )
    return {}


def _serialize_teamarbeit_roster(roster: Dict[Tuple[int, int], int]) -> Dict[str, int]:
    """EN: Turn a roster into JSON-friendly keys ("level:step") for user_settings.json.

    DE: Wandelt eine Aufstellung in JSON-taugliche Schlüssel ("level:step") für
    user_settings.json um.
    """
    return {f"{level}:{step}": count for (level, step), count in roster.items() if count > 0}


def _ensure_teamarbeit_config() -> None:
    """EN: Make sure the Teamarbeit cost table is loaded, even when data came from SQL.

    The SQL dump stores the costs per level, but the step logic needs the "cost per node"
    column that only exists in the CSV, so it is read from there on demand.

    DE: Stellt sicher, dass die Teamarbeit-Kostentabelle geladen ist, auch wenn die Daten
    aus SQL kommen.

    Der SQL-Dump enthält die Kosten pro Level, die Step-Logik braucht aber die Spalte
    "Kosten pro Knoten", die es nur in der CSV gibt - sie wird deshalb bei Bedarf von dort
    nachgeladen.
    """
    if TEAMARBEIT_COST_PER_NODE:
        return
    csv_path = (
        _resource_dir()
        / "Tempo Systems"
        / "Teamwork"
        / "teamwork.csv"
    )
    _load_teamarbeit_costs(csv_path)


def _load_myoboku_system(path: Path, system_name: str, display_name: str, item_type: str) -> PowerSystem:
    """EN: Load one Myoboku training track; a level ("Seite") costs Etappen x pro Etappe.

    DE: Lädt eine Myoboku-Trainingsart; ein Level ("Seite") kostet Etappen x pro Etappe.
    """
    rows = _read_csv(path)
    levels = []
    for row in rows:
        page = row.get("Seite")
        etappen = _parse_int(row.get("Etappen"))
        per_etappe = _parse_int(row.get("pro Etappe"))
        speed_gain = _parse_float(row.get("Tempo +"))
        if page is None or speed_gain <= 0 or etappen <= 0 or per_etappe <= 0:
            continue
        target_level = _parse_int(page)
        cost = etappen * per_etappe
        levels.append(LevelRequirement(level=target_level, cost_options=[{item_type: cost}], speed_gain=speed_gain))
    return PowerSystem(name=system_name, display_name=display_name, levels=levels)


SECRET_SCROLL_UNITS: Dict[str, int] = {
    "geheimrolle_kampffahig": 6,
    "geheimrolle_wunderhande": 5,
}
DEFAULT_SECRET_SCROLL_UNITS = 7
REDUCED_SECRET_SCROLL_GAINS: Dict[int, float] = {
    2: 16.0,
    3: 18.0,
    4: 20.0,
    5: 22.0,
    6: 26.0,
    7: 28.0,
    8: 32.0,
    9: 34.0,
    10: 38.0,
    11: 40.0,
    12: 42.0,
    13: 46.0,
    14: 50.0,
    15: 52.0,
    16: 57.0,
    17: 60.0,
    18: 62.0,
    19: 65.0,
}
REDUCED_SECRET_SCROLL_SYSTEMS = frozenset(
    {
        "geheimrolle_hart_im_nehmen",
        "geheimrolle_nin_jutsu_beherrschen",
        "geheimrolle_kampffahig",
        "geheimrolle_wunderhande",
        "geheimrolle_starker_korper",
    }
)
SECRET_SCROLL_SYSTEMS: Tuple[Tuple[str, str], ...] = (
    ("geheimrolle_detonation", "Geheimrolle: Detonation"),
    ("geheimrolle_zerstorungsmacht", "Geheimrolle: Zerstörungsmacht"),
    ("geheimrolle_todlicher_angriff", "Geheimrolle: Tödlicher Angriff"),
    ("geheimrolle_kettenangriff", "Geheimrolle: Kettenangriff"),
    ("geheimrolle_todesschlag", "Geheimrolle: Todesschlag"),
    ("geheimrolle_kraft_der_raserei", "Geheimrolle: Kraft der Raserei"),
    ("geheimrolle_niederschmettern", "Geheimrolle: Niederschmettern"),
    ("geheimrolle_hart_im_nehmen", "Geheimrolle: Hart im Nehmen"),
    ("geheimrolle_ninja_kunst_durchdringen", "Geheimrolle: Ninja-Kunst-Durchdringen"),
    ("geheimrolle_raumreiender_blitz", "Geheimrolle: Raumreißender Blitz"),
    ("geheimrolle_heilungs_jutsu", "Geheimrolle: Heilungs-Jutsu"),
    ("geheimrolle_schutz_der_verteidigung", "Geheimrolle: Schutz der Verteidigung"),
    ("geheimrolle_zerbrecher", "Geheimrolle: Zerbrecher"),
    ("geheimrolle_stich", "Geheimrolle: Stich"),
    ("geheimrolle_jutsu_der_konfusion", "Geheimrolle: Jutsu der Konfusion"),
    ("geheimrolle_fatales_geheim_jutsu", "Geheimrolle: Fatales Geheim-Jutsu"),
    ("geheimrolle_immer_besser", "Geheimrolle: Immer besser"),
    ("geheimrolle_wiederbelebung", "Geheimrolle: Wiederbelebung"),
    ("geheimrolle_nin_jutsu_beherrschen", "Geheimrolle: Nin-Jutsu beherrschen"),
    ("geheimrolle_opak_kontrolle", "Geheimrolle: Opak-Kontrolle"),
    ("geheimrolle_tai_jutsu_razzien", "Geheimrolle: Tai-Jutsu-Razzien"),
    ("geheimrolle_um_jeden_preis_verteidigen", "Geheimrolle: Um jeden Preis verteidigen"),
    ("geheimrolle_verletzungsschutz", "Geheimrolle: Verletzungsschutz"),
    ("geheimrolle_schadensminderungszauber", "Geheimrolle: Schadensminderungszauber"),
    ("geheimrolle_kettenschloss_jutsu", "Geheimrolle: Kettenschloss-Jutsu"),
    ("geheimrolle_schattenflug_kombi", "Geheimrolle: Schattenflug-Kombi"),
    ("geheimrolle_steinhaut", "Geheimrolle: Steinhaut"),
    ("geheimrolle_nin_jutsu_ausbruch", "Geheimrolle: Nin-Jutsu-Ausbruch"),
    ("geheimrolle_brutaler_angriff", "Geheimrolle: Brutaler Angriff"),
    ("geheimrolle_schutz_der_ninjas", "Geheimrolle: Schutz der Ninjas"),
    ("geheimrolle_glanzende_lebenskraft", "Geheimrolle: Glänzende Lebenskraft"),
    ("geheimrolle_voller_tatkraft", "Geheimrolle: Voller Tatkraft"),
    ("geheimrolle_jutsu_der_manipulation", "Geheimrolle: Jutsu der Manipulation"),
    ("geheimrolle_unverletzlich", "Geheimrolle: Unverletzlich"),
    ("geheimrolle_sternenfeuer", "Geheimrolle: Sternenfeuer"),
    ("geheimrolle_standhafte_verteidigung", "Geheimrolle: Standhafte Verteidigung"),
    ("geheimrolle_nin_jutsu_schild", "Geheimrolle: Nin-Jutsu-Schild"),
    ("geheimrolle_kampffahig", "Geheimrolle: Kampffähig"),
    ("geheimrolle_wunderhande", "Geheimrolle: Wunderhände"),
    ("geheimrolle_starker_korper", "Geheimrolle: Starker Körper"),
)


def _load_geheimrollen(path: Path) -> PowerSystem:
    """EN: Load the Geheimrollen level curve.

    A CSV row lists the tempo gained when *reaching* that level, but the costs required
    to *leave* it for the next one - the last row therefore has cost 0. So reaching
    level N costs what row N-1 lists. Fragments and bottles are both required together,
    not alternatives.
    """
    rows = _read_csv(path)
    levels = []
    previous_costs: Dict[str, float] = {}
    for row in rows:
        level_field = str(row.get("Level", "")).strip()
        if not level_field.isdigit():
            continue
        target_level = int(level_field)
        speed_gain = _parse_float(row.get("Tempo +"))
        if previous_costs and speed_gain > 0:
            levels.append(
                LevelRequirement(level=target_level, cost_options=[dict(previous_costs)], speed_gain=speed_gain)
            )
        previous_costs = {}
        cost_a = _parse_int(row.get("Geheimrollen-Fragment"))
        cost_b = _parse_int(row.get("Flasche der Wahrheit"))
        if cost_a > 0:
            previous_costs["secret_scroll_fragment"] = cost_a
        if cost_b > 0:
            previous_costs["bottle_of_truth"] = cost_b
    return PowerSystem(name="geheimrollen", display_name="Secret Scrolls", levels=levels)


def _expand_geheimrolle_systems(template: PowerSystem) -> List[PowerSystem]:
    """EN: Copy the shared scroll curve onto every individual secret scroll.

    Fragment costs are scaled by scroll units (default 7). A few scrolls also use a
    reduced tempo curve from historical EU data.
    """
    if not template.levels:
        return []
    expanded: List[PowerSystem] = []
    for name, display_name in SECRET_SCROLL_SYSTEMS:
        units = SECRET_SCROLL_UNITS.get(name, DEFAULT_SECRET_SCROLL_UNITS)
        levels: List[LevelRequirement] = []
        for req in template.levels:
            gain = REDUCED_SECRET_SCROLL_GAINS.get(req.level, req.speed_gain) if name in REDUCED_SECRET_SCROLL_SYSTEMS else req.speed_gain
            cost_options: List[Dict[str, float]] = []
            for option in req.cost_options:
                scaled = dict(option)
                if "secret_scroll_fragment" in scaled:
                    base = float(scaled["secret_scroll_fragment"])
                    scaled["secret_scroll_fragment"] = base / DEFAULT_SECRET_SCROLL_UNITS * units
                cost_options.append(scaled)
            levels.append(LevelRequirement(level=req.level, cost_options=cost_options, speed_gain=gain))
        expanded.append(PowerSystem(name=name, display_name=display_name, levels=levels))
    return expanded


# Red spirit tracks share the same level curve as the legacy aggregate `geister` system.
RED_GEIST_SPIRITS: Tuple[Tuple[str, str], ...] = (
    ("geist_kurama_jung", "Kurama [Young]"),
    ("geist_shima", "Shima"),
    ("geist_grosse_spinne", "Giant Spider"),
    ("geist_hunderfussler", "Centipede"),
    ("geist_manda_ryuuchidou", "Manda [Ryuuchidou]"),
    ("geist_aoda", "Aoda"),
    ("geist_gamakichi_grosser_ninja_krieg", "Gamakichi [Great Ninja War]"),
    ("geist_gamahiro", "Gamahiro"),
    ("geist_manda", "Manda"),
    ("geist_fukasaku", "Fukasaku"),
    ("geist_katsuyu", "Katsuyu"),
    ("geist_fuenffaches_rashomon", "Fivefold Rashomon"),
    ("geist_hai", "Hai"),
)

GEIST_LEVEL_OPTIONS: Tuple[Tuple[int, str], ...] = (
    (0, "0 - Not unlocked"),
    (1, "1 - Wind"),
    (2, "2 - Lightning"),
    (3, "3 - Fire"),
    (4, "4 - Water"),
    (5, "5 - Mountain"),
    (6, "6 - Lake"),
    (7, "7 - Earth"),
    (8, "8 - Explosive"),
)
GEIST_LEVEL_LABELS: Tuple[str, ...] = tuple(label for _level, label in GEIST_LEVEL_OPTIONS)
_GEIST_LEVEL_BY_LABEL: Dict[str, int] = {label: level for level, label in GEIST_LEVEL_OPTIONS}
# Older German profile labels still map to the same levels.
_GEIST_LEVEL_BY_LABEL.update(
    {
        "0 - Nicht freigeschaltet": 0,
        "1 - Wind": 1,
        "2 - Lightning": 2,
        "3 - Fire": 3,
        "4 - Water": 4,
        "5 - Mountain": 5,
        "6 - Lake": 6,
        "7 - Earth": 7,
        "8 - Explosive": 8,
    }
)


def _format_geist_level(level: int) -> str:
    """EN: Turn a numeric spirit level into its GUI label (e.g. 3 -> "3 - Fire").

    DE: Wandelt ein Geist-Level in die Beschriftung der Oberfläche um (z.B. 3 -> "3 - Fire").
    """
    for value, label in GEIST_LEVEL_OPTIONS:
        if value == level:
            return label
    return GEIST_LEVEL_OPTIONS[0][1]


def _parse_geist_level(value: str, field_name: str) -> int:
    """EN: Read a spirit level back from its GUI label or a plain number 0-8.

    DE: Liest ein Geist-Level aus der Beschriftung der Oberfläche oder einer Zahl 0-8.
    """
    text = str(value).strip()
    if text == "":
        return 0
    if text in _GEIST_LEVEL_BY_LABEL:
        return _GEIST_LEVEL_BY_LABEL[text]
    try:
        parsed = int(text)
        if 0 <= parsed <= 8:
            return parsed
    except ValueError:
        pass
    raise ValueError(f"Please select a valid level for {field_name}.")


def _expand_geist_systems(template: PowerSystem) -> List[PowerSystem]:
    """EN: Copy the shared spirit level curve onto every individual red spirit.

    DE: Überträgt die gemeinsame Geist-Levelkurve auf jeden einzelnen roten Geist.
    """
    if not template.levels:
        return []
    return [
        PowerSystem(name=name, display_name=display_name, levels=list(template.levels))
        for name, display_name in RED_GEIST_SPIRITS
    ]


def _load_geister(path: Path) -> PowerSystem:
    """EN: Load the shared spirit curve; each level needs contracts and unseal marks together.

    DE: Lädt die gemeinsame Geist-Kurve; jedes Level braucht Verträge und
    Entsiegelungszeichen gleichzeitig.
    """
    rows = _read_csv(path)
    levels = []
    for index, row in enumerate(rows):
        target_level = index + 1
        cost_contracts = _parse_int(row.get("Beschwörungsverträge"))
        cost_signs = _parse_int(row.get("Entsiegelungszeichen"))
        speed_gain = _parse_float(row.get("Tempo +"))
        if cost_contracts == 0 and cost_signs == 0:
            continue
        levels.append(LevelRequirement(
            level=target_level,
            cost_options=[{"summon_contract": cost_contracts, "unseal_mark": cost_signs}],
            speed_gain=speed_gain,
        ))
    return PowerSystem(name="geister", display_name="Spirits", levels=levels)


def _load_veredelung_systems(path: Path) -> List[PowerSystem]:
    """EN: Load the refinement curve and copy it onto the five equipment slots.

    Which mark type a level consumes (low/mid/high/top) comes from the CSV column.

    DE: Lädt die Veredelungskurve und überträgt sie auf die fünf Ausrüstungsslots.

    Welche Zeichenart ein Level verbraucht (niedrig/mittel/höher/top), steht in der
    CSV-Spalte.
    """
    rows = _read_csv(path)
    type_map = {
        "Niedrige Veredelungszeichen": "refine_mark_low",
        "Mittlere Veredelungszeichen": "refine_mark_mid",
        "Höhere Veredelungszeichen": "refine_mark_high",
        "Top Veredelungszeichen": "refine_mark_top",
    }
    levels = []
    for row in rows:
        level_field = str(row.get("Level", "")).strip()
        try:
            target_level = _parse_target_level(level_field)
        except ValueError:
            continue
        cost = _parse_int(row.get("Base Cost") or row.get("Discounted Cost"))
        item_label = str(row.get("Veredlungszeichen", "")).strip()
        item_type = type_map.get(item_label)
        if not item_type or cost == 0:
            continue
        speed_gain = _parse_float(row.get("Tempo +"))
        levels.append(LevelRequirement(level=target_level, cost_options=[{item_type: cost}], speed_gain=speed_gain))

    if not levels:
        return []

    system_templates = [
        ("veredelung_helm", "Refine Helm"),
        ("veredelung_klinge", "Refine Blade"),
        ("veredelung_ruestung", "Refine Armor"),
        ("veredelung_schriftrolle", "Refine Scroll"),
        ("veredelung_kette", "Refine Necklace"),
    ]
    return [PowerSystem(name=name, display_name=display_name, levels=list(levels)) for name, display_name in system_templates]


def _load_schriftsteine(path: Path) -> PowerSystem:
    """EN: Load the scripture stone curve; cost is the average number of cave keys per level.

    DE: Lädt die Schriftstein-Kurve; die Kosten sind die durchschnittlichen
    Höhlenschlüssel pro Level.
    """
    rows = _read_csv(path)
    levels = []
    for row in rows:
        level_field = str(row.get("Level", "")).strip()
        try:
            target_level = _parse_target_level(level_field)
        except ValueError:
            continue
        cost = _parse_float(row.get("Avg. Keys"))
        speed_gain = _parse_float(row.get("Tempo +"))
        if cost <= 0.0:
            continue
        levels.append(LevelRequirement(level=target_level, cost_options=[{"cave_key": cost}], speed_gain=speed_gain))
    return PowerSystem(name="schriftsteine", display_name="Script Stones", levels=levels)


# A player owns five Schriftsteine, each levelled independently but all sharing the
# same cost/tempo table, so the loaded aggregate system is expanded into five slots
# (same approach as Veredelung).
SCHRIFTSTEIN_SLOTS: Tuple[Tuple[str, str], ...] = tuple(
    (f"schriftstein_{index}", f"Script Stone {index}") for index in range(1, 6)
)
SCHRIFTSTEIN_SYSTEM_NAMES: Tuple[str, ...] = tuple(name for name, _display in SCHRIFTSTEIN_SLOTS)


def _expand_schriftstein_systems(systems: List[PowerSystem]) -> List[PowerSystem]:
    """EN: Replace the aggregate "schriftsteine" system with the five individual stones.

    Applied to every data source (SQLite dump, CSV, MySQL) so all of them yield the
    same per-stone systems.

    DE: Ersetzt das Sammel-System "schriftsteine" durch die fünf einzelnen Steine.

    Wird auf jede Datenquelle angewendet (SQLite-Dump, CSV, MySQL), damit alle die
    gleichen Einzelsysteme liefern.
    """
    if any(system.name in SCHRIFTSTEIN_SYSTEM_NAMES for system in systems):
        return systems

    expanded: List[PowerSystem] = []
    for system in systems:
        if system.name != "schriftsteine":
            expanded.append(system)
            continue
        expanded.extend(
            PowerSystem(name=name, display_name=display_name, levels=list(system.levels))
            for name, display_name in SCHRIFTSTEIN_SLOTS
        )
    return expanded


def _migrate_schriftstein_levels(levels: Dict[str, int]) -> Dict[str, int]:
    """EN: Map a legacy single "schriftsteine" level onto the five per-stone levels.

    DE: Überträgt ein altes einzelnes "schriftsteine"-Level auf die fünf Einzelsteine.
    """
    if "schriftsteine" not in levels:
        return levels
    migrated = dict(levels)
    legacy_level = int(migrated.pop("schriftsteine", 0) or 0)
    for name in SCHRIFTSTEIN_SYSTEM_NAMES:
        migrated.setdefault(name, legacy_level)
    return migrated


def _connect_mysql(config: Dict[str, str]):
    """EN: Open a MySQL connection for the optional --use-mysql data source.

    DE: Öffnet eine MySQL-Verbindung für die optionale Datenquelle --use-mysql.
    """
    if mysql_connector is None:
        raise RuntimeError("MySQL connector is not installed. Install mysql-connector-python to use MySQL input.")
    return mysql_connector.connect(
        host=config["host"],
        user=config["user"],
        password=config["password"],
        database=config["database"],
        port=int(config.get("port", 3306)),
    )


def _build_power_systems_from_mysql(config: Dict[str, str]) -> List[PowerSystem]:
    """EN: Load systems, levels and costs from MySQL; systems without levels are dropped.

    DE: Lädt Systeme, Level und Kosten aus MySQL; Systeme ohne Level werden verworfen.
    """
    connection = _connect_mysql(config)
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("SELECT id, name, display_name FROM tempo_system ORDER BY id")
        systems = []
        system_map = {}
        for row in cursor.fetchall():
            system = PowerSystem(name=row["name"], display_name=row["display_name"], levels=[])
            systems.append(system)
            system_map[row["id"]] = system

        cursor.execute("SELECT id, system_id, level, speed_gain FROM tempo_level ORDER BY system_id, level")
        level_map = {}
        for row in cursor.fetchall():
            system = system_map.get(row["system_id"])
            if system is None:
                continue
            requirement = LevelRequirement(
                level=int(row["level"]),
                cost_options=[],
                speed_gain=float(row["speed_gain"]),
            )
            system.levels.append(requirement)
            level_map[row["id"]] = requirement

        cursor.execute("SELECT level_id, item_type, item_count FROM tempo_cost_option ORDER BY id")
        for row in cursor.fetchall():
            requirement = level_map.get(row["level_id"])
            if requirement is None:
                continue
            requirement.cost_options.append({row["item_type"]: float(row["item_count"])})

        return [system for system in systems if system.levels]
    finally:
        connection.close()


def _build_cost_options_for_level(system_name: str, entries: List[Tuple[str, float]]) -> List[Dict[str, float]]:
    """EN: Turn the raw (item_type, count) rows for one (system, level) into cost_options.

    Most systems have only one cost item per level, so this is trivial. Some systems
    need MULTIPLE items spent together (combined) to reach a level: "geister" needs
    summon contracts AND unseal marks at once, and "geheimrollen" (including each of
    the individual "geheimrolle_*" scroll tracks) needs scroll fragments AND bottles
    of truth at once (confirmed - these are not alternatives, both are required
    simultaneously for every level).

    DE: Wandelt die rohen (Item, Anzahl)-Zeilen eines (System, Level) in cost_options um.

    Die meisten Systeme haben nur ein Kostenitem pro Level, das ist also trivial. Manche
    brauchen MEHRERE Items gleichzeitig: "geister" verlangt Beschwörungsverträge UND
    Entsiegelungszeichen zusammen, "geheimrollen" (samt aller einzelnen
    "geheimrolle_*"-Rollen) Fragmente UND Flaschen der Wahrheit zusammen (bestätigt - das
    sind keine Alternativen, beides ist auf jeder Stufe gleichzeitig fällig).
    """
    if not entries:
        return []
    if system_name == "geister" or system_name.startswith("geist_") or system_name == "geheimrollen" or system_name.startswith("geheimrolle_"):
        merged: Dict[str, float] = {}
        for item_type, count in entries:
            merged[item_type] = merged.get(item_type, 0.0) + count
        return [merged] if merged else []
    return [{item_type: count} for item_type, count in entries]


def _load_from_sqlite(sql_dump_path: Path) -> Tuple[List[PowerSystem], Dict[str, List[PackOption]]]:
    """EN: Load tempo systems and pack options directly from the dbtempo.sql dump.

    dbtempo.sql is a SQLite text dump (BEGIN TRANSACTION / CREATE TABLE / INSERT / COMMIT),
    so it is executed against an in-memory SQLite database and then queried normally.

    DE: Lädt Tempo-Systeme und Paketinhalte direkt aus dem Dump dbtempo.sql.

    dbtempo.sql ist ein SQLite-Textdump (BEGIN TRANSACTION / CREATE TABLE / INSERT /
    COMMIT); er wird in einer Datenbank im Arbeitsspeicher ausgeführt und dann normal
    abgefragt. Es entsteht keine Datei auf der Platte.
    """
    if not sql_dump_path.exists():
        raise RuntimeError(f"SQLite dump not found at {sql_dump_path}")

    script = sql_dump_path.read_text(encoding="utf-8")
    conn = sqlite3.connect(":memory:")
    try:
        conn.row_factory = sqlite3.Row
        conn.executescript(script)
        cur = conn.cursor()

        # --- tempo systems -------------------------------------------------
        cur.execute("SELECT id, name, display_name FROM tempo_system ORDER BY id")
        system_by_id = {row["id"]: {"name": row["name"], "display_name": row["display_name"]} for row in cur.fetchall()}

        cur.execute("SELECT system_id, level, item_type, item_count FROM tempo_cost_option ORDER BY system_id, level, id")
        raw_costs: Dict[Tuple[int, int], List[Tuple[str, float]]] = {}
        for row in cur.fetchall():
            key = (row["system_id"], row["level"])
            raw_costs.setdefault(key, []).append((row["item_type"], float(row["item_count"])))

        cur.execute("SELECT system_id, level, speed_gain FROM tempo_level ORDER BY system_id, level")
        levels_by_system: Dict[int, List[LevelRequirement]] = {}
        for row in cur.fetchall():
            sid = row["system_id"]
            info = system_by_id.get(sid)
            if info is None:
                continue
            entries = raw_costs.get((sid, row["level"]), [])
            cost_options = _build_cost_options_for_level(info["name"], entries)
            if not cost_options:
                # No known cost for this level -> can't be used in the optimizer.
                continue
            requirement = LevelRequirement(level=int(row["level"]), cost_options=cost_options, speed_gain=float(row["speed_gain"]))
            levels_by_system.setdefault(sid, []).append(requirement)

        power_systems_result: List[PowerSystem] = []
        for sid, info in system_by_id.items():
            lvls = levels_by_system.get(sid, [])
            if not lvls:
                continue
            lvls.sort(key=lambda requirement: requirement.level)
            power_systems_result.append(PowerSystem(name=info["name"], display_name=info["display_name"], levels=lvls))

        # --- pack options ----------------------------------------------------
        cur.execute(
            """
            SELECT pt.name AS pack_type, po.description AS description,
                   po.item_type AS item_type, po.item_count AS item_count
            FROM pack_option po
            JOIN pack_type pt ON po.pack_type_id = pt.id
            ORDER BY pt.id, po.id
            """
        )
        pack_type_options: Dict[str, List[PackOption]] = {}
        for row in cur.fetchall():
            raw_count = float(row["item_count"])
            if not math.isclose(raw_count, round(raw_count), abs_tol=1e-9):
                raise RuntimeError(
                    f"Non-integral pack_option count for {row['pack_type']!r} "
                    f"({row['description']!r}): {raw_count}"
                )
            pack_type_options.setdefault(row["pack_type"], []).append(
                PackOption(row["pack_type"], row["description"], row["item_type"], int(round(raw_count)))
            )

        return power_systems_result, pack_type_options
    finally:
        conn.close()


def _resolve_amulette_percentages(systems: List[PowerSystem], levels: Dict[str, int]) -> List[PowerSystem]:
    """EN: Amulette's "speed_gain" is stored as a raw percentage (e.g. 15.0 == 15%) that
    buffs the player's current Schriftsteine tempo total, not a flat tempo value.

    This converts each Amulette level's stored percentage into an equivalent flat
    tempo number based on the tempo already earned from all five Schriftsteine at
    their given current levels, so the rest of the optimizer (which assumes flat,
    additive speed_gain values) can treat it like any other system.

    Note: this is an approximation. If Schriftsteine is *also* leveled up within
    the same optimization run, Amulette's real bonus would grow accordingly, but
    the optimizer treats systems independently, so that extra coupling is not
    modeled here.

    DE: Der "speed_gain" des Amuletts ist ein reiner Prozentwert (z.B. 15.0 == 15%), der
    das aktuelle Gesamttempo der Schriftsteine erhöht - kein fester Tempo-Wert.

    Diese Funktion rechnet den Prozentwert jeder Amulett-Stufe in einen gleichwertigen
    festen Tempo-Wert um, basierend auf dem Tempo, das die fünf Schriftsteine auf ihren
    aktuellen Leveln schon liefern. Damit kann der restliche Optimierer das Amulett wie
    jedes andere System behandeln, das feste, addierbare Werte hat.

    Hinweis: Das ist eine Näherung. Werden im selben Lauf auch die Schriftsteine
    hochgezogen, würde der echte Amulett-Bonus mitwachsen. Diese Kopplung modelliert die
    Funktion nicht - dafür gibt es _build_joint_amulette_schriftsteine_targets().
    """
    schriftsteine_base = 0.0
    for system in systems:
        if system.name not in SCHRIFTSTEIN_SYSTEM_NAMES:
            continue
        stone_level = levels.get(system.name, 0)
        schriftsteine_base += sum(req.speed_gain for req in system.levels if req.level <= stone_level)

    resolved = []
    for system in systems:
        if system.name != "amulette":
            resolved.append(system)
            continue
        new_levels = [
            LevelRequirement(
                level=req.level,
                cost_options=req.cost_options,
                speed_gain=req.speed_gain / 100.0 * schriftsteine_base,
            )
            for req in system.levels
        ]
        resolved.append(PowerSystem(name=system.name, display_name=system.display_name, levels=new_levels))
    return resolved


def _build_power_systems() -> List[PowerSystem]:
    """EN: Build all tempo systems from the CSV files under "Tempo Systems" (--use-csv)."""
    root = _resource_dir()
    systems = []
    systems.append(_load_amulette(root / "Tempo Systems" / "Amulets" / "amulets.csv"))
    systems.extend(
        _expand_schriftstein_systems(
            [_load_schriftsteine(root / "Tempo Systems" / "Script Stones" / "script_stones.csv")]
        )
    )
    geheim_template = _load_geheimrollen(root / "Tempo Systems" / "Secret Scrolls" / "secret_scrolls.csv")
    systems.append(geheim_template)
    systems.extend(_expand_geheimrolle_systems(geheim_template))
    geister_template = _load_geister(root / "Tempo Systems" / "Spirits" / "spirits.csv")
    systems.append(geister_template)
    systems.extend(_expand_geist_systems(geister_template))
    systems.append(_load_teamarbeit(root / "Tempo Systems" / "Teamwork" / "teamwork.csv"))
    systems.extend(_load_veredelung_systems(root / "Tempo Systems" / "Refine" / "refine.csv"))
    systems.append(_load_myoboku_system(root / "Tempo Systems" / "Mt Myoboku" / "myoboku_balance.csv", "myoboku_balance", "Myoboku Balance Training", "myoboku_balance"))
    systems.append(_load_myoboku_system(root / "Tempo Systems" / "Mt Myoboku" / "myoboku_control.csv", "myoboku_control", "Myoboku Control", "myoboku_control"))
    systems.append(_load_myoboku_system(root / "Tempo Systems" / "Mt Myoboku" / "myoboku_toad.csv", "myoboku_toad", "Myoboku Toad Handshake", "myoboku_toad"))
    systems.append(_load_myoboku_system(root / "Tempo Systems" / "Mt Myoboku" / "myoboku_tai.csv", "myoboku_tai", "Myoboku Tai Training", "myoboku_tai"))
    systems.append(_load_myoboku_system(root / "Tempo Systems" / "Mt Myoboku" / "myoboku_ninjutsu.csv", "myoboku_ninjutsu", "Myoboku Ninjutsu Training", "myoboku_ninjutsu"))
    return [system for system in systems if system.levels]


power_systems: List[PowerSystem] = []
# Unmodified systems as loaded from the data source (Amulette still holds raw
# percentages here). `power_systems` above is the version actually used for
# optimization, with Amulette's percentages resolved against the current
# Schriftsteine level via _resolve_amulette_percentages().
raw_power_systems: List[PowerSystem] = []


def _get_relevant_item_types() -> List[str]:
    """EN: Collect every item type that appears in any level cost, sorted for stable order.

    The sorted order matters: it defines the index of each item in the cost vectors that
    the optimizer uses as state keys.

    DE: Sammelt alle Item-Arten, die in irgendwelchen Levelkosten auftauchen, sortiert.

    Die Sortierung ist wichtig: Sie legt fest, an welcher Stelle ein Item in den
    Kostenvektoren steht, die der Optimierer als Zustandsschlüssel verwendet.
    """
    item_types = set()
    for system in power_systems:
        for level in system.levels:
            for option in level.cost_options:
                item_types.update(option.keys())
    return sorted(item_types)


def _usable_pack_inventory(
    pack_inventory: Dict[str, int],
    pack_type_options: Dict[str, List[PackOption]],
) -> Dict[str, int]:
    """EN: Keep only pack types that have a positive count and known rewards.

    Zero-count extra packs must not change the optimizer (the 1-/2-pack solver is exact;
    the old >2-pack fallback was wrong).

    DE: Behält nur Paketarten mit Stückzahl > 0 und bekannten Belohnungen.

    Extra-Pakete mit 0 Stück dürfen den Optimizer nicht umschalten (1-/2-Paket-Lösung ist
    exakt; der alte Fallback für mehr als zwei Arten war falsch).
    """
    usable: Dict[str, int] = {}
    for ptype, count in pack_inventory.items():
        try:
            n = int(count)
        except (TypeError, ValueError):
            continue
        if n <= 0 or not pack_type_options.get(ptype):
            continue
        usable[str(ptype)] = n
    return usable


def _cover_many_pack_types(
    items_needed: Dict[str, float],
    pack_inventory: Dict[str, int],
    pack_type_options: Dict[str, List[PackOption]],
    integer: bool,
) -> Tuple[bool, Dict[Tuple[str, str], int]]:
    """EN: Cover item demand with 3+ pack types by exclusive items first, then tightest source.

    DE: Deckt den Itembedarf mit 3+ Paketarten: zuerst exklusive Items, dann die knappste Quelle.
    """
    need = dict(_pack_relevant_items_needed(items_needed))
    stock = {ptype: float(count) for ptype, count in pack_inventory.items()}
    allocation: Dict[Tuple[str, str], int] = {}

    def sources_for(item: str) -> List[Tuple[str, float, str, float]]:
        found: List[Tuple[str, float, str, float]] = []
        for ptype, avail in stock.items():
            if avail <= 1e-12:
                continue
            y, desc = _item_yield(pack_type_options, ptype, item)
            if y > 0:
                found.append((ptype, float(y), desc, avail))
        return found

    def spend(ptype: str, desc: str, packs: float, item: str, y: float) -> None:
        if packs <= 0:
            return
        stock[ptype] = stock.get(ptype, 0.0) - packs
        remaining = need.get(item, 0.0) - packs * y
        if remaining <= 1e-9:
            need.pop(item, None)
        else:
            need[item] = remaining
        if integer:
            whole = int(round(packs))
            if whole > 0:
                allocation[(ptype, desc)] = allocation.get((ptype, desc), 0) + whole

    steps = 0
    while need:
        steps += 1
        if steps > 800:
            return False, {}
        exclusive: List[Tuple[str, float, Tuple[str, float, str, float]]] = []
        multi: List[Tuple[str, float, List[Tuple[str, float, str, float]]]] = []
        for item, amount in list(need.items()):
            srcs = sources_for(item)
            if not srcs:
                return False, {}
            if len(srcs) == 1:
                exclusive.append((item, amount, srcs[0]))
            else:
                multi.append((item, amount, srcs))
        if exclusive:
            for item, amount, (ptype, y, desc, avail) in exclusive:
                packs = math.ceil(amount / y - 1e-12) if integer else (amount / y)
                if packs > avail + 1e-9:
                    return False, {}
                spend(ptype, desc, packs, item, y)
            continue
        ranked = []
        for item, amount, srcs in multi:
            srcs_sorted = sorted(srcs, key=lambda entry: entry[1], reverse=True)
            ptype, y, desc, avail = srcs_sorted[0]
            slack = (avail * y) / amount if amount else 0.0
            ranked.append((len(srcs_sorted), slack, item, amount, srcs_sorted[0]))
        ranked.sort(key=lambda row: (row[0], row[1]))
        _n_src, _slack, item, amount, (ptype, y, desc, avail) = ranked[0]
        packs = math.ceil(amount / y - 1e-12) if integer else (amount / y)
        packs = min(packs, avail)
        if packs <= 1e-12:
            return False, {}
        spend(ptype, desc, packs, item, y)

    if integer and any(left < -1e-6 for left in stock.values()):
        return False, {}
    return True, {key: value for key, value in allocation.items() if value > 0}


def _item_yield(pack_type_options: Dict[str, List[PackOption]], ptype: str, item: str) -> Tuple[float, str]:
    """EN: Return (yield_count, description) for a given pack type + item, or (0, '') if none.

    DE: Gibt (Menge, Beschreibung) für eine Paketart und ein Item zurück, sonst (0, '').
    """
    for opt in pack_type_options.get(ptype, []):
        if opt.item_type == item:
            return opt.item_count, opt.description
    return 0.0, ""


def _check_feasible_fast(
    items_needed: Dict[str, float],
    pack_inventory: Dict[str, int],
    pack_type_options: Dict[str, List[PackOption]],
) -> bool:
    """EN: Fast feasibility check: can `items_needed` be covered by the available packs?

    This replaces a brute-force enumeration of every possible pack-count combination
    (which scales terribly with pack counts - effectively unusable above a few hundred
    packs) with a direct greedy "water-filling" computation over the (at most two) pack
    types. It solves the continuous relaxation of the covering problem exactly and
    optimally, then treats that as the feasibility answer.

    This is called extremely often (once per candidate state in the optimizer's search),
    so it must not depend on the magnitude of `pack_inventory` counts - only on the
    number of distinct item types and pack types involved, which is always small.

    Trade-off: because it's a continuous relaxation, it can be off by a handful of
    pack units at the integer-rounding boundary (never by more than the number of
    distinct items sharing a pool). For the sizes involved here (typically dozens to
    thousands of packs needed), this is negligible and vastly faster than an exact
    integer search.

    DE: Schnelle Machbarkeitsprüfung: Lässt sich `items_needed` aus den vorhandenen
    Paketen decken?

    Statt alle möglichen Paketaufteilungen durchzuprobieren (was mit steigender Paketzahl
    völlig unbrauchbar wird), rechnet die Funktion direkt gierig über die (höchstens zwei)
    Paketarten. Sie löst die kontinuierliche Relaxation des Deckungsproblems exakt und
    optimal und nimmt das Ergebnis als Antwort.

    Sie wird extrem oft aufgerufen (einmal pro Kandidatenzustand der Suche) und darf
    deshalb nicht von der Höhe der Paketanzahlen abhängen, sondern nur von der Anzahl
    unterschiedlicher Item- und Paketarten - und die ist immer klein.

    Kompromiss: Weil es eine kontinuierliche Relaxation ist, kann das Ergebnis an der
    Rundungsgrenze um einige Pakete abweichen (nie mehr als die Anzahl der Items, die sich
    einen Vorrat teilen). Bei den hier üblichen Größenordnungen ist das
    vernachlässigbar - und um Größenordnungen schneller als eine exakte Suche.
    """
    pack_inventory = _usable_pack_inventory(pack_inventory, pack_type_options)
    pack_types = list(pack_inventory.keys())
    needed_items = _pack_relevant_items_needed(items_needed)
    if not needed_items:
        return True

    if len(pack_types) <= 1:
        ptype = pack_types[0] if pack_types else None
        if ptype is None:
            return False
        avail = pack_inventory[ptype]
        total_packs_needed = 0.0
        for item, need in needed_items.items():
            y, _ = _item_yield(pack_type_options, ptype, item)
            if y <= 0:
                return False
            total_packs_needed += need / y
        return total_packs_needed <= avail - len(needed_items)

    if len(pack_types) != 2:
        relaxed = {ptype: (count if count <= 1 else count - 1) for ptype, count in pack_inventory.items()}
        ok, _ = _cover_many_pack_types(needed_items, relaxed, pack_type_options, integer=False)
        return ok

    pA, pB = pack_types
    availA, availB = float(pack_inventory[pA]), float(pack_inventory[pB])

    forced_a = 0.0  # pool-A packs required by items only obtainable from pool A
    baseline_b = 0.0  # pool-B packs required if every dual-source item used only pool B
    dual_items = []  # (rate = B saved per A unit, max_useful_a, yA, yB)

    for item, need in needed_items.items():
        yA, _ = _item_yield(pack_type_options, pA, item)
        yB, _ = _item_yield(pack_type_options, pB, item)
        if yA <= 0 and yB <= 0:
            return False
        if yB <= 0:
            forced_a += need / yA
        elif yA <= 0:
            baseline_b += need / yB
        else:
            baseline_b += need / yB
            max_useful_a = need / yA
            rate = yA / yB  # B-packs saved per A-pack spent on this item
            dual_items.append((rate, max_useful_a))

    # Integer-rounding safety margin: since the real allocation must round every
    # item's pack usage up to a whole pack, the continuous relaxation below can
    # be off by roughly one pack per distinct item. Reserve that headroom so this
    # check never reports "feasible" for something the exact integer allocator
    # would actually reject (a false positive would surface later as an
    # inconsistent "optimal" result with no real allocation behind it).
    margin = float(len(needed_items) + 1)
    availA = max(0.0, availA - margin)
    availB = max(0.0, availB - margin)

    if forced_a > availA:
        return False
    remaining_a = availA - forced_a

    # Greedily spend remaining pool-A budget on whichever dual item saves the most
    # pool-B packs per pool-A pack spent (classic fractional-knapsack / water-filling).
    dual_items.sort(key=lambda entry: entry[0], reverse=True)
    total_b_needed = baseline_b
    for rate, max_useful_a in dual_items:
        if remaining_a <= 0:
            break
        use_a = min(remaining_a, max_useful_a)
        total_b_needed -= use_a * rate
        remaining_a -= use_a

    return total_b_needed <= availB


def _greedy_pack_allocation(
    items_needed: Dict[str, float],
    pack_inventory: Dict[str, int],
    pack_type_options: Dict[str, List[PackOption]],
) -> Tuple[bool, Dict[Tuple[str, str], int]]:
    """EN: Build one concrete, integer pack allocation satisfying `items_needed`.

    Uses the same greedy water-filling idea as `_check_feasible_fast`, then rounds to
    integers and does a small local repair pass if rounding pushed any pool over its
    budget. Meant to be called once (on the final chosen result), not inside a hot loop.

    DE: Erzeugt eine konkrete, ganzzahlige Paketaufteilung, die `items_needed` deckt.

    Nutzt die gleiche gierige Idee wie `_check_feasible_fast`, rundet danach auf ganze
    Pakete und repariert in einem kleinen Nachlauf, falls die Rundung einen Vorrat
    überzieht. Gedacht für einen einmaligen Aufruf auf dem Endergebnis, nicht für die
    innere Schleife.
    """
    pack_inventory = _usable_pack_inventory(pack_inventory, pack_type_options)
    pack_types = list(pack_inventory.keys())
    needed_items = _pack_relevant_items_needed(items_needed)
    allocation: Dict[Tuple[str, str], int] = {}
    if not needed_items:
        return True, allocation

    if len(pack_types) <= 1:
        ptype = pack_types[0] if pack_types else None
        if ptype is None:
            return False, {}
        used_total = 0
        for item, need in needed_items.items():
            y, desc = _item_yield(pack_type_options, ptype, item)
            if y <= 0:
                return False, {}
            use = math.ceil(need / y)
            used_total += use
            if use > 0:
                allocation[(ptype, desc)] = allocation.get((ptype, desc), 0) + use
        if used_total > pack_inventory[ptype]:
            return False, {}
        return True, allocation

    if len(pack_types) != 2:
        return _cover_many_pack_types(needed_items, pack_inventory, pack_type_options, integer=True)

    pA, pB = pack_types
    availA = float(pack_inventory[pA])

    used_a: Dict[str, float] = {}
    dual_items = []  # (rate, max_useful_a, item)

    for item, need in needed_items.items():
        yA, _ = _item_yield(pack_type_options, pA, item)
        yB, _ = _item_yield(pack_type_options, pB, item)
        if yA <= 0 and yB <= 0:
            return False, {}
        if yB <= 0:
            used_a[item] = need / yA
        elif yA <= 0:
            continue
        else:
            dual_items.append((yA / yB, need / yA, item))

    if sum(used_a.values()) > availA:
        return False, {}
    remaining_a = availA - sum(used_a.values())

    dual_items.sort(key=lambda entry: entry[0], reverse=True)
    dual_a_used: Dict[str, float] = {}
    for _rate, max_useful_a, item in dual_items:
        use_a = min(remaining_a, max_useful_a) if remaining_a > 0 else 0.0
        dual_a_used[item] = use_a
        remaining_a -= use_a

    # Now round every pool-A usage up to an integer pack count, then compute the
    # remaining pool-B need per item from what pool A didn't cover, rounded up too.
    total_a = 0
    for item, need in needed_items.items():
        yA, descA = _item_yield(pack_type_options, pA, item)
        yB, descB = _item_yield(pack_type_options, pB, item)
        a_amount = used_a.get(item, dual_a_used.get(item, 0.0))
        xa = math.ceil(a_amount) if a_amount > 0 else 0
        if yA > 0 and xa > 0:
            allocation[(pA, descA)] = allocation.get((pA, descA), 0) + xa
            total_a += xa
        covered = xa * yA if yA > 0 else 0.0
        remaining_need = max(0.0, need - covered)
        if remaining_need > 0:
            if yB <= 0:
                return False, {}
            xb = math.ceil(remaining_need / yB)
            allocation[(pB, descB)] = allocation.get((pB, descB), 0) + xb

    total_b = sum(count for (ptype, _), count in allocation.items() if ptype == pB)

    if total_a > pack_inventory[pA] or total_b > pack_inventory[pB]:
        # Rare integer-rounding overshoot right at the capacity boundary: shift a
        # unit of usage from the over-budget pool to the other pool item by item
        # until both pools fit, or give up if that's not possible.
        for _ in range(len(needed_items) + 2):
            over_a = total_a - pack_inventory[pA]
            over_b = total_b - pack_inventory[pB]
            if over_a <= 0 and over_b <= 0:
                break
            if over_a > 0:
                shifted = False
                for item in list(needed_items.keys()):
                    yA, descA = _item_yield(pack_type_options, pA, item)
                    yB, descB = _item_yield(pack_type_options, pB, item)
                    key_a = (pA, descA)
                    if yA > 0 and yB > 0 and allocation.get(key_a, 0) > 0:
                        allocation[key_a] -= 1
                        total_a -= 1
                        extra_b = math.ceil(yA / yB)
                        key_b = (pB, descB)
                        allocation[key_b] = allocation.get(key_b, 0) + extra_b
                        total_b += extra_b
                        shifted = True
                        break
                if not shifted:
                    return False, {}
            elif over_b > 0:
                return False, {}
        if total_a > pack_inventory[pA] or total_b > pack_inventory[pB]:
            return False, {}

    allocation = {k: v for k, v in allocation.items() if v > 0}
    return True, allocation


def _cumulative_cost(system: PowerSystem, from_level: int, to_level: int) -> Dict[str, float]:
    """EN: Total item cost to go from `from_level` up to `to_level`.

    DE: Gesamte Item-Kosten für den Weg von `from_level` bis `to_level`.
    """
    cost: Dict[str, float] = {}
    for req in system.levels:
        if from_level < req.level <= to_level:
            for opt in req.cost_options:  # Amulette/Schriftsteine only have one cost option per level
                for item_type, count in opt.items():
                    cost[item_type] = cost.get(item_type, 0.0) + count
    return cost


def _cumulative_gain(system: PowerSystem, level: int) -> float:
    """EN: Total tempo a system provides at the given level (sum of all levels up to it).

    DE: Gesamtes Tempo eines Systems auf dem angegebenen Level (Summe aller Stufen bis dahin).
    """
    return sum(req.speed_gain for req in system.levels if req.level <= level)


def _pareto_prune(
    entries: List[Tuple[Dict[str, float], float, object]], item_types: Sequence[str]
) -> List[Tuple[Dict[str, float], float, object]]:
    """EN: Drop every (cost, gain, payload) entry that another entry beats on both cost and gain.

    Sorting by the cost vector guarantees a dominating entry is always seen before the
    entry it dominates, so each candidate only has to be checked against what was kept.

    DE: Entfernt jeden (Kosten, Gewinn, Nutzlast)-Eintrag, den ein anderer Eintrag sowohl
    bei den Kosten als auch beim Gewinn schlägt.

    Die Sortierung nach dem Kostenvektor stellt sicher, dass ein überlegener Eintrag immer
    vor dem unterlegenen gesehen wird; jeder Kandidat muss deshalb nur gegen die schon
    behaltenen Einträge geprüft werden.
    """

    def vec(cost: Dict[str, float]) -> Tuple[float, ...]:
        """EN: Cost dict as a fixed-order tuple, so entries can be compared directly.

        DE: Kosten-Dict als Tupel in fester Reihenfolge, damit Einträge vergleichbar sind.
        """
        return tuple(cost.get(item, 0.0) for item in item_types)

    ordered = sorted(entries, key=lambda entry: (vec(entry[0]), -entry[1]))
    kept: List[Tuple[Tuple[float, ...], float, Tuple[Dict[str, float], float, object]]] = []
    for entry in ordered:
        candidate_vec = vec(entry[0])
        candidate_gain = entry[1]
        if any(
            kept_gain >= candidate_gain and all(k <= c for k, c in zip(kept_vec, candidate_vec, strict=True))
            for kept_vec, kept_gain, _kept_entry in kept
        ):
            continue
        kept.append((candidate_vec, candidate_gain, entry))
    return [entry for _vec, _gain, entry in kept]


def _build_joint_amulette_schriftsteine_targets(
    schrift_systems: List[PowerSystem],
    amulette_system: PowerSystem,
    curr_schrift_levels: Dict[str, int],
    curr_amulette_level: int,
) -> List[Tuple[float, Dict[str, float], Dict[str, "UpgradeSummary"]]]:
    """EN: Amulette's tempo bonus is a percentage of the *combined* tempo of all five
    Schriftsteine, so the six systems can't be optimized independently - the value of an
    Amulette level depends on where the stones end up, and the value of a stone level
    depends on the Amulette multiplier.

    Enumerating all (stone level)^5 x (amulette level) combinations would be far too many,
    but for a fixed Amulette level the ranking of stone combinations only depends on their
    combined tempo, so the stones can first be reduced to the Pareto frontier of
    (cave key cost -> best reachable combined tempo). That frontier is only a couple of
    hundred entries, and it is then crossed with the Amulette levels so the surrounding
    beam search can treat "Amulette+Schriftsteine" as a single joint step.

    DE: Der Amulett-Bonus ist ein Prozentwert auf das *gemeinsame* Tempo aller fünf
    Schriftsteine. Die sechs Systeme lassen sich deshalb nicht unabhängig optimieren: Was
    eine Amulett-Stufe wert ist, hängt davon ab, wo die Steine landen - und umgekehrt.

    Alle (Steinlevel)^5 x (Amulettlevel)-Kombinationen aufzuzählen wären viel zu viele.
    Bei festem Amulettlevel entscheidet aber nur das gemeinsame Tempo der Steine über die
    Rangfolge. Also werden die Steine zuerst auf die Pareto-Front
    (Schlüsselkosten -> bestes erreichbares Gesamttempo) reduziert - nur ein paar hundert
    Einträge - und diese dann mit den Amulett-Stufen gekreuzt. So kann die umgebende
    Beam Search "Amulett + Schriftsteine" als einen einzigen Schritt behandeln.
    """
    stone_items = sorted(
        {item for system in schrift_systems for req in system.levels for opt in req.cost_options for item in opt}
    )

    # Each frontier entry: (combined cost, combined tempo gain, {system name: (end level, cost, gain)}).
    frontier: List[Tuple[Dict[str, float], float, object]] = [({}, 0.0, {})]
    for system in schrift_systems:
        curr_level = curr_schrift_levels.get(system.name, 0)
        base_gain = _cumulative_gain(system, curr_level)
        stone_options = [(None, {}, 0.0)]
        for req in system.levels:
            if req.level <= curr_level:
                continue
            stone_options.append(
                (
                    req.level,
                    _cumulative_cost(system, curr_level, req.level),
                    _cumulative_gain(system, req.level) - base_gain,
                )
            )

        candidates: List[Tuple[Dict[str, float], float, object]] = []
        for cost, gain, upgrades in frontier:
            for end_level, stone_cost, stone_gain in stone_options:
                merged_cost = dict(cost)
                for item_type, count in stone_cost.items():
                    merged_cost[item_type] = merged_cost.get(item_type, 0.0) + count
                merged_upgrades = dict(upgrades)
                if end_level is not None:
                    merged_upgrades[system.name] = (end_level, stone_cost, stone_gain)
                candidates.append((merged_cost, gain + stone_gain, merged_upgrades))
        frontier = _pareto_prune(candidates, stone_items)

    def amulette_cum_pct(level: int) -> float:
        """EN: Total amulet bonus in percent at the given level.

        DE: Gesamter Amulett-Bonus in Prozent auf dem angegebenen Level.
        """
        return _cumulative_gain(amulette_system, level)

    amulette_end_options = sorted(
        {curr_amulette_level} | {req.level for req in amulette_system.levels if req.level > curr_amulette_level}
    )

    base_schrift_total = sum(
        _cumulative_gain(system, curr_schrift_levels.get(system.name, 0)) for system in schrift_systems
    )
    base_amulette_bonus = amulette_cum_pct(curr_amulette_level) / 100.0 * base_schrift_total

    combinations: List[Tuple[Dict[str, float], float, object]] = []
    for stone_cost, stone_gain, stone_upgrades in frontier:
        end_schrift_total = base_schrift_total + stone_gain

        for amulette_end in amulette_end_options:
            if not stone_upgrades and amulette_end == curr_amulette_level:
                continue

            a_cost = _cumulative_cost(amulette_system, curr_amulette_level, amulette_end)
            a_gain = amulette_cum_pct(amulette_end) / 100.0 * end_schrift_total - base_amulette_bonus

            combined_cost: Dict[str, float] = dict(stone_cost)
            for item_type, count in a_cost.items():
                combined_cost[item_type] = combined_cost.get(item_type, 0.0) + count

            summaries: Dict[str, UpgradeSummary] = {}
            for system in schrift_systems:
                upgrade = stone_upgrades.get(system.name)
                if upgrade is None:
                    continue
                end_level, single_cost, single_gain = upgrade
                summaries[system.name] = UpgradeSummary(
                    system.display_name,
                    curr_schrift_levels.get(system.name, 0),
                    end_level,
                    single_cost,
                    single_gain,
                )
            if amulette_end != curr_amulette_level:
                summaries["amulette"] = UpgradeSummary(
                    amulette_system.display_name, curr_amulette_level, amulette_end, a_cost, a_gain
                )

            combinations.append((combined_cost, stone_gain + a_gain, summaries))

    joint_items = sorted(set(stone_items) | {item for cost, _gain, _s in combinations for item in cost})
    targets: List[Tuple[float, Dict[str, float], Dict[str, UpgradeSummary]]] = [(0.0, {}, {})]
    for cost, gain, summaries in _pareto_prune(combinations, joint_items):
        targets.append((gain, cost, summaries))
    return targets


def _build_teamarbeit_targets(
    teamarbeit_system: PowerSystem, roster: Dict[Tuple[int, int], int]
) -> List[Tuple[float, Dict[str, float], "UpgradeSummary"]]:
    """EN: Build cumulative Teamarbeit upgrade targets from step-based tempo rewards.

    Each unit sits at (level, step) = current level and last completed step in that
    level. Steps must be bought in order; tempo is only granted on specific steps.
    Upgrades are ordered globally by (level, step) so cheaper early steps are
    considered before later ones, matching the old level-ordered roster logic.

    DE: Baut die kumulativen Teamarbeit-Ziele aus den Step-Belohnungen auf.

    Jede Einheit steht auf (Level, Step) = aktuelles Level und letzter abgeschlossener
    Step darin. Steps müssen in Reihenfolge gekauft werden, Tempo gibt es nur auf
    bestimmten Steps. Die Ausbaustufen sind global nach (Level, Step) sortiert, damit die
    günstigen frühen Steps vor den späteren betrachtet werden.
    """
    targets: List[Tuple[float, Dict[str, float], UpgradeSummary]] = [(0.0, {}, None)]
    total_units = sum(roster.values())
    if total_units <= 0:
        return targets

    cumulative_gain = 0.0
    cumulative_cost: Dict[str, float] = {}
    for level in sorted(TEAMARBEIT_LEVEL_CONFIG):
        max_step, step_rewards = TEAMARBEIT_LEVEL_CONFIG[level]
        cost_per_node = TEAMARBEIT_COST_PER_NODE.get(level, 0)
        if cost_per_node <= 0:
            continue
        for step in range(1, max_step + 1):
            units_needing_step = sum(
                count
                for (unit_level, unit_step), count in roster.items()
                if _teamarbeit_position_before(unit_level, unit_step, level, step)
            )
            if units_needing_step <= 0:
                continue
            tempo_gain = float(step_rewards.get(step, 0.0))
            for _ in range(units_needing_step):
                cumulative_gain += tempo_gain
                cumulative_cost["training_potion"] = cumulative_cost.get("training_potion", 0.0) + cost_per_node
                summary = UpgradeSummary(
                    teamarbeit_system.display_name,
                    0,
                    0,
                    dict(cumulative_cost),
                    cumulative_gain,
                )
                targets.append((cumulative_gain, dict(cumulative_cost), summary))

    return targets


def _build_system_targets(system: PowerSystem, curr_lvl: int) -> List[Tuple[float, Dict[str, float], "UpgradeSummary"]]:
    """EN: Build (gain, cost, summary) targets for every level the given system could be
    upgraded to from curr_lvl, including every intermediate stopping point.

    For a level with several *alternative* cost options (e.g. Geheimrollen: pay with
    scroll fragments OR bottles of truth), the speed_gain for reaching a given end level
    is always the same regardless of which alternatives were chosen along the way - only
    the resulting cost vector differs. So instead of recursively branching into every
    combination of alternatives across every level (which is exponential: 2^18 for an
    18-level system with 2 options each), this keeps only the Pareto-frontier of
    cost vectors after each level (dropping any vector that uses at least as much of
    everything as another). That frontier grows at most linearly with the number of
    levels processed, since each level can only add one new "extreme" trade-off point.

    DE: Erzeugt (Gewinn, Kosten, Zusammenfassung) für jedes Level, auf das das System von
    curr_lvl aus ausgebaut werden könnte - einschließlich aller Zwischenstufen.

    Hat ein Level mehrere *alternative* Kostenvarianten, ist der Tempo-Gewinn für ein
    bestimmtes Ziel-Level immer gleich, egal welche Variante man unterwegs gewählt hat -
    nur der Kostenvektor unterscheidet sich. Statt rekursiv in jede Kombination aller
    Varianten zu verzweigen (exponentiell: 2^18 bei 18 Leveln mit je 2 Varianten), behält
    die Funktion nach jedem Level nur die Pareto-Front der Kostenvektoren; jeder Vektor,
    der von allem mindestens so viel braucht wie ein anderer, fällt weg. Diese Front
    wächst höchstens linear mit der Anzahl verarbeiteter Level, weil jedes Level nur einen
    neuen "extremen" Kompromisspunkt hinzufügen kann.
    """
    remaining_levels = [req for req in system.levels if req.level > curr_lvl]
    targets: List[Tuple[float, Dict[str, float], UpgradeSummary]] = [(0.0, {}, None)]
    if not remaining_levels:
        return targets

    local_items = sorted({item for req in remaining_levels for opt in req.cost_options for item in opt})
    n_local = len(local_items)

    def vec_key(cost: Dict[str, float]) -> Tuple[float, ...]:
        """EN: Cost dict -> tuple in fixed item order, usable as a set key.

        DE: Kosten-Dict -> Tupel in fester Item-Reihenfolge, als Set-Schlüssel nutzbar.
        """
        return tuple(cost.get(item, 0.0) for item in local_items)

    def vec_to_dict(vec: Tuple[float, ...]) -> Dict[str, float]:
        """EN: Reverse of vec_key(); zero entries are left out.

        DE: Umkehrung von vec_key(); Nullwerte werden weggelassen.
        """
        return {local_items[i]: vec[i] for i in range(n_local) if vec[i] != 0}

    frontier = {vec_key({})}
    cumulative_gain = 0.0

    for req in remaining_levels:
        cumulative_gain += req.speed_gain
        candidate_vecs = set()
        for vec in frontier:
            base = vec_to_dict(vec)
            for opt in req.cost_options:
                new_cost = dict(base)
                for k, v in opt.items():
                    new_cost[k] = new_cost.get(k, 0.0) + v
                candidate_vecs.add(vec_key(new_cost))

        # Keep only the Pareto-minimal cost vectors (no vector that uses at least as
        # much of every item as another survives).
        candidates = list(candidate_vecs)
        pareto = []
        for v in candidates:
            dominated = False
            for other in candidates:
                if other == v:
                    continue
                if all(a <= b for a, b in zip(other, v, strict=True)) and any(a < b for a, b in zip(other, v, strict=True)):
                    dominated = True
                    break
            if not dominated:
                pareto.append(v)
        frontier = set(pareto)

        for vec in frontier:
            cost_dict = vec_to_dict(vec)
            summary = UpgradeSummary(system.display_name, curr_lvl, req.level, cost_dict, cumulative_gain)
            targets.append((cumulative_gain, cost_dict, summary))

    return targets


def optimize_pack_allocation(
    pack_inventory: Dict[str, int],
    pack_type_options: Dict[str, List[PackOption]],
    progress_callback=None,
    item_inventory: Optional[Dict[str, int]] = None,
) -> Tuple[Dict[Tuple[str, str], int], float, Dict[str, UpgradeSummary], Dict[str, float]]:
    """EN: Find the pack allocation that yields the most tempo, using a beam search.

    The search walks through the systems one at a time. A "state" is the vector of items
    spent so far, mapped to the tempo reached and the chosen upgrades. For each system,
    every state is combined with every possible target level; infeasible combinations are
    filtered out early, dominated states are dropped, and only the best 500 states survive
    into the next system. At the end the best state is turned into a concrete allocation.

    Returns (pack allocation, total tempo gain, upgrades per system).

    DE: Sucht mit einer Beam Search die Paketaufteilung mit dem meisten Tempo.

    Die Suche geht die Systeme einzeln durch. Ein "Zustand" ist der Vektor der bisher
    ausgegebenen Items, dazu das erreichte Tempo und die gewählten Ausbaustufen. Pro System
    wird jeder Zustand mit jedem möglichen Ziel-Level kombiniert; unmögliche Kombinationen
    fallen früh heraus, unterlegene Zustände werden verworfen, und nur die besten 500
    Zustände kommen ins nächste System. Am Ende wird der beste Zustand in eine konkrete
    Paketaufteilung umgerechnet.

    Rückgabe: (Paketaufteilung, gesamter Tempo-Gewinn, Ausbaustufen pro System).
    """
    run_started = time.monotonic()
    pack_inventory = _usable_pack_inventory(pack_inventory, pack_type_options)
    stock = {k: int(v) for k, v in (item_inventory or {}).items() if int(v) > 0}
    logger.info("Starting optimization...")
    logger.debug("Pack inventory: %s", pack_inventory)
    logger.debug("Item inventory: %s", stock)
    logger.debug("Current levels: %s", {k: v for k, v in sorted(current_levels.items()) if v})
    logger.debug("Teamarbeit roster: %s", teamarbeit_roster)
    item_types = _get_relevant_item_types()
    if not item_types:
        logger.warning("No tempo-relevant item types found - nothing to optimize.")
        return {}, 0.0, {}, {}
        
    initial_items = tuple(0.0 for _ in item_types)
    states = {initial_items: (0.0, {})}
    memo_satisfiable = {}
    
    total_packs = sum(pack_inventory.values())
    stock_by_index = [float(stock.get(item, 0) or 0) for item in item_types]
    max_yields = []
    for item in item_types:
        y = 0
        for ptype in pack_inventory:
            for opt in pack_type_options.get(ptype, []):
                if opt.item_type == item:
                    y = max(y, opt.item_count)
        max_yields.append(y)

    # Amulette and the five Schriftsteine are handled together as one joint step (see
    # _build_joint_amulette_schriftsteine_targets) instead of independently, since
    # Amulette's tempo bonus is a percentage of the combined Schriftsteine tempo.
    schrift_systems = [s for s in power_systems if s.name in SCHRIFTSTEIN_SYSTEM_NAMES]
    amulette_system = next((s for s in power_systems if s.name == "amulette"), None)
    joint_pair_active = bool(schrift_systems) and amulette_system is not None

    processing_list: List = []
    joint_inserted = False
    for s in power_systems:
        if s.name in SCHRIFTSTEIN_SYSTEM_NAMES or s.name == "amulette":
            if joint_pair_active:
                if not joint_inserted:
                    processing_list.append("__joint_amulette_schriftsteine__")
                    joint_inserted = True
            else:
                processing_list.append(s)
            continue
        if s.name == "teamarbeit":
            processing_list.append("__teamarbeit_roster__")
            continue
        if s.name in EXCLUDED_SYSTEMS:
            continue
        processing_list.append(s)

    logger.debug("Item types (%d): %s", len(item_types), item_types)
    logger.debug("Processing order (%d steps)", len(processing_list))

    for step, system in enumerate(processing_list, start=1):
        step_started = time.monotonic()
        is_joint = system == "__joint_amulette_schriftsteine__"
        is_teamarbeit_roster = system == "__teamarbeit_roster__"
        if is_joint:
            display_name = "Amulets + Script Stones (combined)"
        elif is_teamarbeit_roster:
            display_name = "Teamwork (all units)"
        else:
            display_name = system.display_name

        if progress_callback:
            progress_callback(f"Processing {display_name}... current states: {len(states)}")
        logger.info(
            "[%d/%d] Processing %s... current states: %d", step, len(processing_list), display_name, len(states)
        )

        if is_joint:
            curr_schrift_levels = {s.name: current_levels.get(s.name, 0) for s in schrift_systems}
            curr_amulette = current_levels.get("amulette", 0)
            targets = _build_joint_amulette_schriftsteine_targets(
                schrift_systems, amulette_system, curr_schrift_levels, curr_amulette
            )
        elif is_teamarbeit_roster:
            teamarbeit_system = next((s for s in power_systems if s.name == "teamarbeit"), None)
            targets = (
                _build_teamarbeit_targets(teamarbeit_system, teamarbeit_roster)
                if teamarbeit_system is not None
                else [(0.0, {}, None)]
            )
        else:
            curr_lvl = current_levels.get(system.name, 0)
            targets = _build_system_targets(system, curr_lvl)

        logger.info("  Targets generated: %d", len(targets))
        logger.debug("  Combinations to evaluate: %d", len(states) * len(targets))
        
        new_states = {}
        for items_tuple, (tempo, summaries) in states.items():
            for target_gain, target_cost, target_summary in targets:
                new_items = list(items_tuple)
                for k, v in target_cost.items():
                    idx = item_types.index(k)
                    new_items[idx] += v
                new_items_tuple = tuple(new_items)
                
                # Fast pre-filter (demand minus loose inventory, then packs)
                min_packs = 0.0
                impossible = False
                for i, val in enumerate(new_items_tuple):
                    remaining_val = val - stock_by_index[i]
                    if remaining_val > 0:
                        if max_yields[i] == 0:
                            impossible = True
                            break
                        min_packs += remaining_val / max_yields[i]
                if impossible or min_packs > total_packs:
                    continue

                if new_items_tuple not in memo_satisfiable:
                    items_needed_dict = _pack_relevant_items_needed(
                        {item_types[i]: val for i, val in enumerate(new_items_tuple) if val > 0}
                    )
                    remaining_needed, _ = _apply_item_inventory(items_needed_dict, stock)
                    memo_satisfiable[new_items_tuple] = _check_feasible_fast(
                        remaining_needed, pack_inventory, pack_type_options
                    )
                
                is_sat = memo_satisfiable[new_items_tuple]
                
                if is_sat:
                    new_tempo = tempo + target_gain
                    if new_items_tuple not in new_states or new_tempo > new_states[new_items_tuple][0]:
                        new_summaries = dict(summaries)
                        if target_summary:
                            if isinstance(target_summary, dict):
                                new_summaries.update(target_summary)
                            elif is_teamarbeit_roster:
                                new_summaries["teamarbeit"] = target_summary
                            else:
                                new_summaries[system.name] = target_summary
                        new_states[new_items_tuple] = (new_tempo, new_summaries)
                        
        logger.info("  New states after combinations: %d", len(new_states))
        logger.debug("  Feasibility cache size: %d", len(memo_satisfiable))
        pruned_states = {}
        sorted_items = sorted(new_states.keys(), key=lambda k: new_states[k][0], reverse=True)
        for items_tuple in sorted_items:
            tempo = new_states[items_tuple][0]
            is_dominated = False
            for p_items in pruned_states.keys():
                p_tempo = pruned_states[p_items][0]
                if p_tempo >= tempo:
                    if all(p <= i for p, i in zip(p_items, items_tuple, strict=True)):
                        is_dominated = True
                        break
            if not is_dominated:
                pruned_states[items_tuple] = new_states[items_tuple]
                
            if len(pruned_states) > 500: # Reduced beam size for speed
                break
                
        states = pruned_states
        logger.info("  States after pruning: %d (%.2fs)", len(states), time.monotonic() - step_started)

    if not states:
        logger.warning("No feasible states left after processing all systems.")
        return {}, 0.0, {}, {}
        
    best_items = max(states.keys(), key=lambda k: states[k][0])
    best_tempo, best_summaries = states[best_items]
    logger.info("Best tempo found: %.1f over %d systems", best_tempo, len(best_summaries))
    logger.debug("Best item requirement: %s", {item_types[i]: v for i, v in enumerate(best_items) if v > 0})
    
    best_items_needed = _pack_relevant_items_needed(
        {item_types[i]: val for i, val in enumerate(best_items) if val > 0}
    )
    remaining_needed, inventory_used = _apply_item_inventory(best_items_needed, stock)
    is_sat, best_alloc = _greedy_pack_allocation(remaining_needed, pack_inventory, pack_type_options)
    if not is_sat:
        # Should not happen (best_items was already confirmed feasible by the fast
        # relaxation check above) - fail safe rather than crash.
        logger.error("Greedy allocation failed for a state that passed the feasibility check: %s", remaining_needed)
        best_alloc = {}
    
    logger.info("Optimization finished in %.2fs", time.monotonic() - run_started)
    return best_alloc, best_tempo, best_summaries, inventory_used


def format_allocation_summary(
    allocation: Dict[Tuple[str, str], int],
    summaries: Dict[str, UpgradeSummary],
    total_speed_gain: float,
    title: str,
    total_packs: int,
    inventory_used: Optional[Dict[str, float]] = None,
) -> str:
    """EN: Render the result as readable text: inventory, pack choices, upgrades.

    DE: Formatiert das Ergebnis als lesbaren Text: Inventar, Paketwahl, Ausbaustufen.
    """
    lines: List[str] = []
    lines.append(title)
    lines.append("=" * len(title))
    lines.append(f"Total packs available: {total_packs}")
    lines.append(f"Total estimated speed gain: {total_speed_gain:.1f}")
    lines.append("")
    used_inv = {k: v for k, v in (inventory_used or {}).items() if v > 0}
    if not allocation and not used_inv:
        lines.append("No positive tempo allocation was found for the available pack/item configuration.")
        return "\n".join(lines)

    if used_inv:
        lines.append("Inventory used (loose items):")
        for item_type, count in sorted(used_inv.items(), key=lambda kv: _item_display_name(kv[0])):
            lines.append(f"- {count:g} x {_item_display_name(item_type)}")
        lines.append("")
    if allocation:
        lines.append("Packs redeemed:")
        for (pack_type, description), count in sorted(allocation.items()):
            lines.append(f"- {count} x {description} ({pack_type})")
        lines.append("")
    lines.append("Selected system upgrades:")
    for summary in summaries.values():
        if summary.system_name in ("Teamarbeit", "Teamwork"):
            lines.append(
                f"- {summary.system_name} (step upgrades): speed gain {summary.speed_gained:.1f}"
            )
        else:
            lines.append(
                f"- {summary.system_name}: Level {summary.start_level} -> {summary.end_level}, "
                f"speed gain {summary.speed_gained:.1f}"
            )
        for item_type, used in summary.items_used.items():
            lines.append(f"   used {used:g} x {item_type}")
    return "\n".join(lines)


def _load_user_settings() -> Dict:
    """EN: Read user_settings.json, upgrading old formats and surviving a broken file.

    A missing or unreadable file yields an empty "Default" profile instead of an error.

    DE: Liest user_settings.json, hebt alte Formate an und übersteht eine defekte Datei.

    Fehlt die Datei oder ist sie unlesbar, entsteht ein leeres Profil "Default" statt eines
    Fehlers.
    """
    if not USER_SETTINGS_PATH.exists():
        return {
            "active_profile": "Default",
            "profiles": {"Default": {"levels": {}, "pack_inventory": {}, "item_inventory": {}, "region": DEFAULT_REGION_ID}},
        }
    try:
        with USER_SETTINGS_PATH.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        if "profiles" not in data:
            return {
                "active_profile": "Default",
                "profiles": {
                    "Default": {
                        "levels": _migrate_schriftstein_levels(
                            {key: int(value) for key, value in data.get("levels", {}).items()}
                        ),
                        "pack_inventory": {key: int(value) for key, value in data.get("pack_inventory", {}).items()},
                        "item_inventory": {key: int(value) for key, value in data.get("item_inventory", {}).items()},
                        "region": str(data.get("region") or DEFAULT_REGION_ID),
                    }
                }
            }
        for profile in data.get("profiles", {}).values():
            if not isinstance(profile, dict):
                continue
            if isinstance(profile.get("levels"), dict):
                profile["levels"] = _migrate_schriftstein_levels(profile["levels"])
            profile.setdefault("item_inventory", {})
            profile.setdefault("region", DEFAULT_REGION_ID)
        return data
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        bak_path = USER_SETTINGS_PATH.with_suffix(USER_SETTINGS_PATH.suffix + ".bak")
        try:
            if USER_SETTINGS_PATH.exists():
                os.replace(USER_SETTINGS_PATH, bak_path)
                logger.error(
                    "Could not read %s - kept a backup at %s and starting with an empty default profile",
                    USER_SETTINGS_PATH,
                    bak_path,
                )
            else:
                logger.exception("Could not read %s - falling back to an empty default profile", USER_SETTINGS_PATH)
        except OSError:
            logger.exception("Could not read %s - falling back to an empty default profile", USER_SETTINGS_PATH)
        return {
            "active_profile": "Default",
            "profiles": {"Default": {"levels": {}, "pack_inventory": {}, "item_inventory": {}, "region": DEFAULT_REGION_ID}},
        }

def _save_user_settings(settings_data: Dict) -> None:
    """EN: Write all profiles back to user_settings.json atomically."""
    try:
        _atomic_write_json(USER_SETTINGS_PATH, settings_data)
    except OSError:
        logger.exception("Could not write %s", USER_SETTINGS_PATH)


def _show_error(message: str) -> None:
    """EN: Log an input error and show it as a dialog when a GUI is available.

    DE: Protokolliert einen Eingabefehler und zeigt ihn als Dialog, wenn eine
    Oberfläche vorhanden ist.
    """
    logger.error(message)
    if messagebox is not None:
        messagebox.showerror("Input error", message)


# Legacy aggregate systems; individual geist_* / geheimrolle_* / schriftstein_* tracks replace them.
EXCLUDED_SYSTEMS = frozenset({"geheimrollen", "geister", "schriftsteine"})


def _get_system_gui_category(system_name: str) -> str:
    """EN: Map a system to its GUI tab, or "" for systems that get no level input row."""
    if system_name == "amulette":
        return "Amulets"
    if system_name in SCHRIFTSTEIN_SYSTEM_NAMES:
        return "Script Stones"
    if system_name.startswith("veredelung_"):
        return "Refine"
    if system_name.startswith("myoboku_"):
        return "Mt. Myoboku"
    if system_name.startswith("geist_"):
        return "Spirits"
    if system_name.startswith("geheimrolle_"):
        return "Secret Scrolls"
    return ""


CATEGORY_HINTS: Dict[str, str] = {
    "Amulets": "The amulet gives a percentage bonus on total Script Stone tempo.",
    "Script Stones": "Five individual Script Stones, each with its own level (0 = not unlocked yet).",
    "Refine": "Five equipment slots, each with its own refine level.",
    "Mt. Myoboku": "The five training tracks of Mt. Myoboku.",
    "Spirits": "Pick the stage level for each spirit.",
    "Secret Scrolls": "Level per Secret Scroll (0 = not unlocked).",
}


# -----------------------------------------------------------------------------
# GUI theme
# -----------------------------------------------------------------------------
UI_BG = "#0e1a28"
UI_PANEL = "#16273a"
UI_PANEL_ALT = "#122032"
UI_SIDEBAR = "#132132"
UI_SIDEBAR_ACTIVE = "#1d3149"
UI_BORDER = "#24405c"
UI_TEXT = "#e7eef7"
UI_MUTED = "#93a7bd"
UI_ACCENT = "#e3a940"
UI_ACCENT_BLUE = "#3f9ad8"
UI_INPUT_BG = "#0d1826"

UI_FONT = "Segoe UI"
UI_FONT_BASE = (UI_FONT, 10)
UI_FONT_SMALL = (UI_FONT, 8)
UI_FONT_LABEL = (UI_FONT, 9)
UI_FONT_TITLE = (UI_FONT, 17, "bold")
UI_FONT_SECTION = (UI_FONT, 12, "bold")
UI_FONT_STAT = (UI_FONT, 20, "bold")


def _apply_dark_theme(root: tk.Widget) -> None:
    """EN: Recolour the ttk widgets (combobox, progress bar, scrollbar) for the dark theme.

    Plain tk widgets are coloured directly where they are created; only ttk needs styles.

    DE: Färbt die ttk-Widgets (Combobox, Fortschrittsbalken, Scrollbar) für das dunkle Design.

    Normale tk-Widgets werden direkt beim Erzeugen eingefärbt; nur ttk braucht Styles.
    """
    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(
        "Dark.TCombobox",
        fieldbackground=UI_INPUT_BG,
        background=UI_INPUT_BG,
        foreground=UI_TEXT,
        arrowcolor=UI_MUTED,
        bordercolor=UI_BORDER,
        lightcolor=UI_INPUT_BG,
        darkcolor=UI_INPUT_BG,
        selectbackground=UI_INPUT_BG,
        selectforeground=UI_TEXT,
        padding=4,
    )
    style.map(
        "Dark.TCombobox",
        fieldbackground=[("readonly", UI_INPUT_BG)],
        foreground=[("readonly", UI_TEXT)],
        bordercolor=[("focus", UI_ACCENT)],
        arrowcolor=[("active", UI_ACCENT)],
    )
    root.option_add("*TCombobox*Listbox.background", UI_PANEL)
    root.option_add("*TCombobox*Listbox.foreground", UI_TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", UI_SIDEBAR_ACTIVE)
    root.option_add("*TCombobox*Listbox.selectForeground", UI_TEXT)

    style.configure(
        "Dark.Horizontal.TProgressbar",
        troughcolor=UI_PANEL_ALT,
        background=UI_ACCENT,
        bordercolor=UI_PANEL_ALT,
        lightcolor=UI_ACCENT,
        darkcolor=UI_ACCENT,
        thickness=6,
    )
    # Arrow-less scrollbar so it reads as a thin modern track instead of the classic
    # clam widget with light arrow buttons.
    style.layout(
        "Dark.Vertical.TScrollbar",
        [
            (
                "Vertical.Scrollbar.trough",
                {
                    "sticky": "ns",
                    "children": [("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})],
                },
            )
        ],
    )
    style.configure(
        "Dark.Vertical.TScrollbar",
        background=UI_SIDEBAR_ACTIVE,
        troughcolor=UI_PANEL_ALT,
        bordercolor=UI_PANEL_ALT,
        lightcolor=UI_SIDEBAR_ACTIVE,
        darkcolor=UI_SIDEBAR_ACTIVE,
        arrowcolor=UI_MUTED,
        gripcount=0,
        width=8,
    )
    style.map("Dark.Vertical.TScrollbar", background=[("active", UI_ACCENT_BLUE)])


def _make_card(parent: tk.Widget, title: str = "", subtitle: str = "") -> tk.Frame:
    """EN: Create a bordered panel and return the frame that content should go into.

    DE: Erzeugt eine umrandete Karte und gibt den Rahmen für den Inhalt zurück.
    """
    card = tk.Frame(parent, bg=UI_PANEL, highlightbackground=UI_BORDER, highlightthickness=1)
    card.pack(fill=tk.BOTH, expand=True)
    if title:
        tk.Label(card, text=title, bg=UI_PANEL, fg=UI_TEXT, font=UI_FONT_SECTION, anchor="w").pack(
            fill=tk.X, padx=16, pady=(14, 2)
        )
    if subtitle:
        tk.Label(
            card, text=subtitle, bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_SMALL, anchor="w", justify=tk.LEFT
        ).pack(fill=tk.X, padx=16, pady=(0, 8))
    body = tk.Frame(card, bg=UI_PANEL)
    body.pack(fill=tk.BOTH, expand=True, padx=16, pady=(4, 14))
    return body


def _make_stat_card(parent: tk.Widget, label: str, accent: bool = False) -> tk.Label:
    """EN: Create a KPI tile and return the label holding its value.

    DE: Erzeugt eine Kennzahl-Kachel und gibt das Label mit dem Wert zurück.
    """
    card = tk.Frame(parent, bg=UI_PANEL_ALT, highlightbackground=UI_BORDER, highlightthickness=1)
    card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 8))
    tk.Label(card, text=label.upper(), bg=UI_PANEL_ALT, fg=UI_MUTED, font=UI_FONT_SMALL, anchor="w").pack(
        fill=tk.X, padx=12, pady=(10, 0)
    )
    value = tk.Label(
        card,
        text="-",
        bg=UI_PANEL_ALT,
        fg=UI_ACCENT if accent else UI_TEXT,
        font=UI_FONT_STAT,
        anchor="w",
    )
    value.pack(fill=tk.X, padx=12, pady=(0, 12))
    return value


def _make_entry(parent: tk.Widget, textvariable: tk.StringVar, width: int) -> tk.Entry:
    """EN: Create a dark input field with an accent-coloured focus border.

    DE: Erzeugt ein dunkles Eingabefeld mit farbigem Rahmen bei Fokus.
    """
    return tk.Entry(
        parent,
        textvariable=textvariable,
        width=width,
        bg=UI_INPUT_BG,
        fg=UI_TEXT,
        insertbackground=UI_ACCENT,
        relief=tk.FLAT,
        bd=0,
        highlightthickness=1,
        highlightbackground=UI_BORDER,
        highlightcolor=UI_ACCENT,
        font=UI_FONT_BASE,
    )


def _make_button(parent: tk.Widget, text: str, command, primary: bool = False) -> tk.Button:
    """EN: Create a flat button; `primary` gives the filled accent style for the main action.

    DE: Erzeugt einen flachen Button; `primary` gibt der Hauptaktion die gefüllte
    Akzentfarbe.
    """
    background = UI_ACCENT if primary else UI_PANEL_ALT
    foreground = "#1a1206" if primary else UI_TEXT
    button = tk.Button(
        parent,
        text=text,
        command=command,
        bg=background,
        fg=foreground,
        activebackground=UI_ACCENT_BLUE if not primary else "#f0bb5c",
        activeforeground=foreground,
        disabledforeground=UI_MUTED,
        relief=tk.FLAT,
        bd=0,
        highlightthickness=1,
        highlightbackground=UI_ACCENT if primary else UI_BORDER,
        font=(UI_FONT, 10, "bold") if primary else UI_FONT_BASE,
        cursor="hand2",
        padx=16,
        pady=7,
    )
    return button


def _make_scrollable_area(parent: tk.Widget) -> tk.Frame:
    """EN: Create a vertically scrollable region and return the inner frame for content.

    The mouse wheel is only bound while the pointer is inside, so several scroll areas do
    not fight over it.

    DE: Erzeugt einen senkrecht scrollbaren Bereich und gibt den inneren Rahmen zurück.

    Das Mausrad ist nur belegt, solange der Zeiger darin ist, damit sich mehrere
    Scrollbereiche nicht in die Quere kommen.
    """
    container = tk.Frame(parent, bg=UI_PANEL)
    canvas = tk.Canvas(container, highlightthickness=0, bg=UI_PANEL)
    scrollbar = ttk.Scrollbar(container, orient="vertical", command=canvas.yview, style="Dark.Vertical.TScrollbar")
    inner = tk.Frame(canvas, bg=UI_PANEL)
    inner.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))
    window_id = canvas.create_window((0, 0), window=inner, anchor="nw")
    canvas.configure(yscrollcommand=scrollbar.set)

    def _on_canvas_configure(event: tk.Event) -> None:
        """EN: Keep the inner frame as wide as the canvas.

        DE: Hält den inneren Rahmen so breit wie die Zeichenfläche.
        """
        canvas.itemconfigure(window_id, width=event.width)

    canvas.bind("<Configure>", _on_canvas_configure)

    def _on_mousewheel(event: tk.Event) -> None:
        """EN: Scroll the canvas by mouse wheel notches.

        DE: Scrollt die Zeichenfläche um die Rasterschritte des Mausrads.
        """
        canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _bind_mousewheel(_event: tk.Event) -> None:
        """EN: Take over the mouse wheel while the pointer is inside this area.

        DE: Übernimmt das Mausrad, solange der Zeiger in diesem Bereich ist.
        """
        canvas.bind_all("<MouseWheel>", _on_mousewheel)

    def _unbind_mousewheel(_event: tk.Event) -> None:
        """EN: Release the mouse wheel again when the pointer leaves.

        DE: Gibt das Mausrad wieder frei, wenn der Zeiger den Bereich verlässt.
        """
        canvas.unbind_all("<MouseWheel>")

    canvas.bind("<Enter>", _bind_mousewheel)
    canvas.bind("<Leave>", _unbind_mousewheel)

    canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
    container.pack(fill=tk.BOTH, expand=True)
    return inner


def _prompt_custom_pack_dialog(
    parent: tk.Widget, reserved_names: Optional[Sequence[str]] = None
) -> Optional[Tuple[str, List[PackOption]]]:
    """EN: Dialog to name a pack and enter reward counts per known item.

    DE: Dialog für Paketnamen und Belohnungsmengen je bekanntem Item.
    """
    dialog = tk.Toplevel(parent)
    dialog.title("Add pack")
    dialog.configure(bg=UI_BG)
    dialog.transient(parent)
    dialog.grab_set()
    dialog.geometry("560x640")

    result: Dict[str, Optional[Tuple[str, List[PackOption]]]] = {"value": None}

    tk.Label(
        dialog,
        text="New pack",
        bg=UI_BG,
        fg=UI_TEXT,
        font=UI_FONT_SECTION,
        anchor="w",
    ).pack(fill=tk.X, padx=16, pady=(14, 4))
    tk.Label(
        dialog,
        text="Name and reward amounts. 0 or empty = not in this pack.",
        bg=UI_BG,
        fg=UI_MUTED,
        font=UI_FONT_SMALL,
        anchor="w",
    ).pack(fill=tk.X, padx=16, pady=(0, 10))

    name_row = tk.Frame(dialog, bg=UI_BG)
    name_row.pack(fill=tk.X, padx=16, pady=(0, 10))
    tk.Label(name_row, text="Pack name", bg=UI_BG, fg=UI_MUTED, font=UI_FONT_LABEL, width=14, anchor="w").pack(side=tk.LEFT)
    name_var = tk.StringVar()
    _make_entry(name_row, name_var, 36).pack(side=tk.LEFT, fill=tk.X, expand=True)

    item_vars: Dict[str, tk.StringVar] = {}
    list_host = tk.Frame(dialog, bg=UI_PANEL)
    list_host.pack(fill=tk.BOTH, expand=True, padx=16, pady=(0, 10))
    inner = _make_scrollable_area(list_host)
    for row, item_type in enumerate(ITEM_DISPLAY_NAMES):
        tk.Label(
            inner,
            text=_item_display_name(item_type),
            bg=UI_PANEL,
            fg=UI_MUTED,
            font=UI_FONT_LABEL,
            anchor="w",
            width=36,
        ).grid(row=row, column=0, sticky="w", padx=(2, 10), pady=3)
        var = tk.StringVar(value="")
        item_vars[item_type] = var
        _make_entry(inner, var, 8).grid(row=row, column=1, sticky="w", pady=3)

    def _cancel() -> None:
        dialog.destroy()

    def _save() -> None:
        pack_name = name_var.get().strip()
        if not pack_name:
            _show_error("Please enter a pack name.")
            return
        blocked = {str(name) for name in (reserved_names or [])}
        blocked.update(power_pack_type_options.keys())
        if pack_name in blocked:
            _show_error("Original packs cannot be overwritten. Choose a new name.")
            return
        options: List[PackOption] = []
        for item_type, var in item_vars.items():
            raw = var.get().strip()
            if not raw:
                continue
            try:
                count = int(raw)
            except ValueError:
                _show_error(f"Invalid count for {_item_display_name(item_type)}.")
                return
            if count < 0:
                _show_error(f"Count for {_item_display_name(item_type)} must not be negative.")
                return
            if count == 0:
                continue
            options.append(PackOption(pack_name, _pack_option_description(item_type, count), item_type, count))
        if not options:
            _show_error("Enter at least one reward greater than 0.")
            return
        result["value"] = (pack_name, options)
        dialog.destroy()

    buttons = tk.Frame(dialog, bg=UI_BG)
    buttons.pack(fill=tk.X, padx=16, pady=(0, 14))
    _make_button(buttons, "Cancel", _cancel).pack(side=tk.RIGHT)
    _make_button(buttons, "Save", _save, primary=True).pack(side=tk.RIGHT, padx=(0, 8))

    dialog.wait_window()
    return result["value"]


def _build_gui(initial_pack_inventory: Dict[str, int], pack_type_options: Dict[str, List[PackOption]]) -> str:
    """EN: Build and run the whole window. Returns "reload" if the region changed.

    DE: Baut das gesamte Fenster auf. Gibt "reload" zurück, wenn die Region gewechselt wurde.
    """
    if tk is None or scrolledtext is None:
        logger.error("Tkinter is not available. Please run the script with command-line arguments instead.")
        return "quit"

    _ensure_teamarbeit_config()

    root = tk.Tk()
    root.title("Naruto Online Tempo Optimizer")
    root.geometry("1080x840")
    root.minsize(960, 720)
    root.configure(bg=UI_BG)
    _apply_dark_theme(root)

    settings_data = _load_user_settings()
    active_profile = tk.StringVar(value=settings_data.get("active_profile", "Default"))
    profiles = settings_data.get("profiles", {"Default": {"levels": {}, "pack_inventory": {}, "item_inventory": {}, "region": DEFAULT_REGION_ID}})
    close_action = {"mode": "quit"}
    region_registry = _load_region_registry()
    region_ids = [str(entry.get("id")) for entry in region_registry.get("regions", [])]
    region_names = {str(entry.get("id")): str(entry.get("name") or entry.get("id")) for entry in region_registry.get("regions", [])}
    loaded_region_id = _profile_region_id(profiles.get(active_profile.get(), {}))

    current_level_vars: Dict[str, tk.StringVar] = {}
    pack_vars: Dict[str, tk.StringVar] = {}
    item_vars: Dict[str, tk.StringVar] = {}
    teamarbeit_var: tk.StringVar = tk.StringVar(value="")
    region_name_to_id = {name: rid for rid, name in region_names.items()}
    region_var = tk.StringVar(
        value=region_names.get(
            _profile_region_id(profiles.get(active_profile.get(), {})),
            region_names.get(DEFAULT_REGION_ID, "Europe"),
        )
    )

    def _collect_gui_settings() -> Tuple[Dict[str, int], Dict[str, int], Dict[str, int]]:
        """EN: Read all input fields; raises ValueError after reporting an invalid entry.

        DE: Liest alle Eingabefelder; löst ValueError aus, nachdem ein ungültiger Wert
        gemeldet wurde.
        """

        def _parse_int_value(value: str, field_name: str) -> int:
            """EN: Parse one field as a non-negative integer; empty means 0.

            DE: Liest ein Feld als nicht negative Ganzzahl; leer bedeutet 0.
            """
            value = str(value).strip()
            if value == "":
                return 0
            try:
                parsed = int(value)
                if parsed < 0: raise ValueError
                return parsed
            except ValueError:
                _show_error(f"Please enter a valid non-negative integer for {field_name}.")
                raise

        gui_current_levels = {}
        for system_name, var in current_level_vars.items():
            if system_name.startswith("geist_"):
                try:
                    gui_current_levels[system_name] = _parse_geist_level(var.get(), system_name)
                except ValueError as exc:
                    _show_error(str(exc))
                    raise
            else:
                gui_current_levels[system_name] = _parse_int_value(var.get(), system_name)
        gui_pack_inventory = {
            pack_type: _parse_int_value(var.get(), pack_type)
            for pack_type, var in pack_vars.items()
        }
        gui_item_inventory = {
            item_type: _parse_int_value(var.get(), _item_display_name(item_type))
            for item_type, var in item_vars.items()
        }
        return gui_current_levels, gui_pack_inventory, gui_item_inventory

    def _collect_teamarbeit_roster() -> Dict[Tuple[int, int], int]:
        """EN: Parse the Teamarbeit input field and report a malformed entry.

        DE: Liest das Teamarbeit-Feld und meldet eine fehlerhafte Eingabe.
        """
        try:
            return _parse_teamarbeit_roster(teamarbeit_var.get())
        except ValueError as exc:
            _show_error(f"Teamwork: {exc}")
            raise

    def _persist_gui_settings() -> None:
        """EN: Save the current inputs into the active profile; invalid input is skipped.

        DE: Speichert die aktuellen Eingaben im aktiven Profil; ungültige Eingaben werden
        übersprungen.
        """
        try:
            levels, packs, items = _collect_gui_settings()
            roster = _collect_teamarbeit_roster()
            prof_name = active_profile.get()
            previous = profiles.get(prof_name, {})
            region_id = region_name_to_id.get(region_var.get(), previous.get("region", DEFAULT_REGION_ID))
            profiles[prof_name] = {
                "levels": levels,
                "pack_inventory": packs,
                "item_inventory": items,
                "teamarbeit_roster": _serialize_teamarbeit_roster(roster),
                "region": region_id,
            }
            settings_data["profiles"] = profiles
            settings_data["active_profile"] = prof_name
            _save_user_settings(settings_data)
        except ValueError:
            pass

    def _on_profile_change(*args):
        """EN: Switch profiles: save the old one, then load its values into all fields.

        DE: Wechselt das Profil: erst das alte sichern, dann die Werte in alle Felder laden.
        """
        _persist_gui_settings() # Save current before switching
        prof = active_profile.get()
        p_data = profiles.get(prof, {"levels": {}, "pack_inventory": {}, "item_inventory": {}})
        new_region = _profile_region_id(p_data)
        if new_region != loaded_region_id:
            settings_data["active_profile"] = prof
            settings_data["profiles"] = profiles
            _save_user_settings(settings_data)
            close_action["mode"] = "reload"
            root.destroy()
            return
        for system in power_systems:
            if system.name in current_level_vars:
                stored_level = int(p_data.get("levels", {}).get(system.name, 0))
                if system.name.startswith("geist_"):
                    current_level_vars[system.name].set(_format_geist_level(stored_level))
                else:
                    current_level_vars[system.name].set(str(stored_level))
        for ptype in pack_vars:
            pack_vars[ptype].set(str(p_data.get("pack_inventory", {}).get(ptype, 0)))
        for item_type in item_vars:
            item_vars[item_type].set(str(p_data.get("item_inventory", {}).get(item_type, 0)))
        teamarbeit_var.set(_format_teamarbeit_roster(_load_teamarbeit_roster_from_profile(p_data)))
        region_var.set(region_names.get(_profile_region_id(p_data), region_names.get(DEFAULT_REGION_ID, "Europe")))

    def _new_profile():
        """EN: Ask for a name and add an empty profile (all levels 0).

        DE: Fragt nach einem Namen und legt ein leeres Profil an (alle Level 0).
        """
        _persist_gui_settings()
        name = simpledialog.askstring("New profile", "Name of the new profile:")
        if name and name not in profiles:
            profiles[name] = {
                "levels": {},
                "pack_inventory": {},
                "item_inventory": {},
                "teamarbeit_roster": {},
                "region": DEFAULT_REGION_ID,
            }
            profile_cb["values"] = list(profiles.keys())
            active_profile.set(name)
            _on_profile_change()

    header = tk.Frame(root, bg=UI_PANEL)
    header.pack(fill=tk.X)

    header_left = tk.Frame(header, bg=UI_PANEL)
    header_left.pack(side=tk.LEFT, padx=20, pady=(14, 12))
    tk.Label(header_left, text="Tempo Optimizer", bg=UI_PANEL, fg=UI_TEXT, font=UI_FONT_TITLE, anchor="w").pack(anchor="w")
    tk.Label(
        header_left, text="Naruto Online · Tempo planner (packs + inventory)", bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_SMALL, anchor="w"
    ).pack(anchor="w")
    tk.Label(
        header_left,
        text="Regions have different packs and tempo data.",
        bg=UI_PANEL,
        fg=UI_MUTED,
        font=UI_FONT_SMALL,
        anchor="w",
    ).pack(anchor="w")

    header_right = tk.Frame(header, bg=UI_PANEL)
    header_right.pack(side=tk.RIGHT, padx=20, pady=16)
    tk.Label(header_right, text="Region", bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_LABEL).pack(side=tk.LEFT, padx=(0, 8))

    def _on_region_change(_event=None) -> None:
        """EN: Persist, warn, then reload the GUI with the region's data.

        DE: Speichert, warnt, und lädt die Oberfläche mit den Regionsdaten neu.
        """
        new_id = region_name_to_id.get(region_var.get(), DEFAULT_REGION_ID)
        old_id = _profile_region_id(profiles.get(active_profile.get(), {}))
        if new_id == old_id:
            return
        if messagebox is not None:
            ok = messagebox.askokcancel(
                "Switch region",
                "Each region has different packs and tempo content.\n"
                "Americas and Asia have no data yet - the optimizer will not run there.\n\n"
                "The interface will reload.",
            )
            if not ok:
                region_var.set(region_names.get(old_id, region_names.get(DEFAULT_REGION_ID, "Europe")))
                return
        _persist_gui_settings()
        prof_name = active_profile.get()
        if prof_name in profiles:
            profiles[prof_name]["region"] = new_id
            settings_data["profiles"] = profiles
            _save_user_settings(settings_data)
        close_action["mode"] = "reload"
        root.destroy()

    region_cb = ttk.Combobox(
        header_right,
        textvariable=region_var,
        state="readonly",
        values=[region_names[rid] for rid in region_ids],
        width=14,
        style="Dark.TCombobox",
    )
    region_cb.pack(side=tk.LEFT, padx=(0, 16))
    region_cb.bind("<<ComboboxSelected>>", _on_region_change)
    tk.Label(header_right, text="Profile", bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_LABEL).pack(side=tk.LEFT, padx=(0, 8))
    profile_cb = ttk.Combobox(
        header_right,
        textvariable=active_profile,
        state="readonly",
        values=list(profiles.keys()),
        width=18,
        style="Dark.TCombobox",
    )
    profile_cb.pack(side=tk.LEFT, padx=(0, 8))
    profile_cb.bind("<<ComboboxSelected>>", _on_profile_change)
    _make_button(header_right, "New profile", _new_profile).pack(side=tk.LEFT)

    tk.Frame(root, bg=UI_ACCENT_BLUE, height=2).pack(fill=tk.X)

    body = tk.Frame(root, bg=UI_BG)
    body.pack(fill=tk.BOTH, expand=True)

    sidebar = tk.Frame(body, bg=UI_SIDEBAR, width=196)
    sidebar.pack(side=tk.LEFT, fill=tk.Y)
    sidebar.pack_propagate(False)
    tk.Label(
        sidebar, text="NAVIGATION", bg=UI_SIDEBAR, fg=UI_MUTED, font=(UI_FONT, 8, "bold"), anchor="w"
    ).pack(fill=tk.X, padx=16, pady=(18, 10))
    nav_frame = tk.Frame(sidebar, bg=UI_SIDEBAR)
    nav_frame.pack(fill=tk.X)
    tk.Label(
        sidebar,
        text=f"Region:\n{region_var.get()}\n\nTempo data from\ndbtempo.sql\n\nLogs in\n{LOG_DIR.name}/",
        bg=UI_SIDEBAR,
        fg="#5c718a",
        font=UI_FONT_SMALL,
        justify=tk.LEFT,
    ).pack(side=tk.BOTTOM, anchor="w", padx=16, pady=16)

    content = tk.Frame(body, bg=UI_BG)
    content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=16, pady=14)
    content.grid_rowconfigure(0, weight=1)
    content.grid_columnconfigure(0, weight=1)

    pages: Dict[str, tk.Frame] = {}
    nav_items: Dict[str, Tuple[tk.Frame, tk.Label]] = {}
    active_page = {"name": ""}

    def _select_page(name: str) -> None:
        """EN: Raise the given page and mark its sidebar entry as active.

        DE: Holt die angegebene Seite nach vorn und hebt ihren Eintrag in der
        Seitenleiste hervor.
        """
        for item_name, (strip, label) in nav_items.items():
            is_active = item_name == name
            strip.configure(bg=UI_ACCENT if is_active else UI_SIDEBAR)
            label.configure(
                bg=UI_SIDEBAR_ACTIVE if is_active else UI_SIDEBAR,
                fg=UI_TEXT if is_active else UI_MUTED,
                font=(UI_FONT, 10, "bold") if is_active else UI_FONT_BASE,
            )
        active_page["name"] = name
        pages[name].tkraise()

    def _add_page(name: str) -> tk.Frame:
        """EN: Create a page plus its sidebar entry and return the empty page frame.

        All pages share one grid cell; switching is done by raising one of them.

        DE: Erzeugt eine Seite samt Eintrag in der Seitenleiste und gibt den leeren
        Seitenrahmen zurück.

        Alle Seiten liegen in derselben Gitterzelle; gewechselt wird durch Nach-vorn-Holen.
        """
        page = tk.Frame(content, bg=UI_BG)
        page.grid(row=0, column=0, sticky="nsew")
        pages[name] = page

        row = tk.Frame(nav_frame, bg=UI_SIDEBAR)
        row.pack(fill=tk.X, pady=1)
        strip = tk.Frame(row, bg=UI_SIDEBAR, width=3)
        strip.pack(side=tk.LEFT, fill=tk.Y)
        label = tk.Label(
            row, text=name, bg=UI_SIDEBAR, fg=UI_MUTED, font=UI_FONT_BASE, anchor="w", padx=13, pady=9, cursor="hand2"
        )
        label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        for widget in (row, label):
            widget.bind("<Button-1>", lambda _event, page_name=name: _select_page(page_name))

        def _on_enter(_event, page_name=name, target=label) -> None:
            """EN: Brighten an inactive sidebar entry on hover.

            DE: Hellt einen inaktiven Eintrag auf, wenn die Maus darüber fährt.
            """
            if active_page["name"] != page_name:
                target.configure(fg=UI_TEXT)

        def _on_leave(_event, page_name=name, target=label) -> None:
            """EN: Restore the muted colour when the pointer leaves.

            DE: Setzt die gedämpfte Farbe zurück, wenn der Zeiger den Eintrag verlässt.
            """
            if active_page["name"] != page_name:
                target.configure(fg=UI_MUTED)

        label.bind("<Enter>", _on_enter)
        label.bind("<Leave>", _on_leave)
        nav_items[name] = (strip, label)
        return page

    category_order = ("Amulets", "Script Stones", "Teamwork", "Refine", "Mt. Myoboku", "Spirits", "Secret Scrolls")
    has_teamarbeit = any(s.name == "teamarbeit" for s in power_systems)
    visible_categories = tuple(
        category for category in category_order if category != "Teamwork" or has_teamarbeit
    )
    systems_by_category: Dict[str, List[PowerSystem]] = {category: [] for category in category_order}
    for system in power_systems:
        if system.name == "teamarbeit" or system.name in EXCLUDED_SYSTEMS:
            continue
        category = _get_system_gui_category(system.name)
        if category in systems_by_category:
            systems_by_category[category].append(system)

    geist_order = {name: index for index, (name, _display) in enumerate(RED_GEIST_SPIRITS)}
    systems_by_category["Spirits"].sort(key=lambda system: geist_order.get(system.name, 999))

    prof_data = profiles.get(active_profile.get(), {"levels": {}, "pack_inventory": {}})

    def _add_level_row(parent: tk.Widget, row: int, column: int, system: PowerSystem) -> None:
        """EN: Add one "name + level" input row and register its variable.

        Spirits get a dropdown because their levels are named stages; everything else a
        plain number field.

        DE: Fügt eine Eingabezeile "Name + Level" hinzu und merkt sich deren Variable.

        Geister bekommen ein Auswahlfeld, weil ihre Level benannte Stufen sind; alles andere
        ein einfaches Zahlenfeld.
        """
        tk.Label(
            parent,
            text=system.display_name,
            bg=UI_PANEL,
            fg=UI_MUTED,
            font=UI_FONT_LABEL,
            anchor="w",
            width=30,
        ).grid(row=row, column=column, sticky="w", padx=(2, 10), pady=4)
        stored_level = int(prof_data.get("levels", {}).get(system.name, 0))
        if system.name.startswith("geist_"):
            var = tk.StringVar(value=_format_geist_level(stored_level))
            ttk.Combobox(
                parent,
                textvariable=var,
                values=GEIST_LEVEL_LABELS,
                state="readonly",
                width=20,
                style="Dark.TCombobox",
            ).grid(row=row, column=column + 1, sticky="w", padx=(0, 22), pady=4)
        else:
            var = tk.StringVar(value=str(stored_level))
            _make_entry(parent, var, 8).grid(row=row, column=column + 1, sticky="w", padx=(0, 22), pady=4)
        current_level_vars[system.name] = var

    for category in visible_categories:
        page = _add_page(category)
        card_body = _make_card(page, category, CATEGORY_HINTS.get(category, ""))

        if category == "Teamwork":
            teamarbeit_var.set(_format_teamarbeit_roster(_load_teamarbeit_roster_from_profile(prof_data)))
            tk.Label(
                card_body,
                text="Several Teamwork units (level + last completed step):",
                bg=UI_PANEL, fg=UI_TEXT, font=UI_FONT_LABEL, anchor="w",
            ).pack(anchor="w", pady=(0, 8))
            teamarbeit_row = tk.Frame(card_body, bg=UI_PANEL)
            teamarbeit_row.pack(anchor="w", fill=tk.X)
            tk.Label(
                teamarbeit_row, text="Units", bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_LABEL, anchor="w", width=12
            ).pack(side=tk.LEFT)
            _make_entry(teamarbeit_row, teamarbeit_var, 44).pack(side=tk.LEFT)
            for note in (
                "Format: level:step:count  (e.g. \"1:0:2, 3:5:1\" = 2 units at level 1 step 0, 1 unit at level 3 step 5)",
                "Tempo only appears on certain steps (e.g. L1 step 4/9, L2 step 5/10, …).",
            ):
                tk.Label(
                    card_body, text=note, bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_SMALL, anchor="w", justify=tk.LEFT
                ).pack(anchor="w", pady=(8, 0))
            continue

        category_systems = systems_by_category[category]
        columns = 2 if len(category_systems) > 12 else 1
        rows_needed = -(-len(category_systems) // columns)
        host = _make_scrollable_area(card_body) if rows_needed > 13 else card_body
        for index, system in enumerate(category_systems):
            _add_level_row(host, index // columns, (index % columns) * 2, system)
        for column in range(columns):
            host.grid_columnconfigure(column * 2 + 1, weight=1)

    packs_page = _add_page("Packs & Inventory")
    packs_body = _make_card(
        packs_page,
        "Region packs",
        "Original packs stay unchanged. Custom packs are only extra types. Empty field = 0.",
    )
    pack_types = sorted(set(list(initial_pack_inventory.keys()) + list(pack_type_options.keys())))
    if not pack_types:
        tk.Label(
            packs_body,
            text="No pack data for this region yet.",
            bg=UI_PANEL,
            fg=UI_MUTED,
            font=UI_FONT_SMALL,
            anchor="w",
            justify=tk.LEFT,
        ).grid(row=0, column=0, sticky="w", pady=5)
    for pack_row, pack_type in enumerate(pack_types):
        tk.Label(
            packs_body, text=pack_type, bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_LABEL, anchor="w", width=36
        ).grid(row=pack_row, column=0, sticky="w", padx=(2, 10), pady=5)
        var = tk.StringVar(value=str(prof_data.get("pack_inventory", {}).get(pack_type, 0)))
        pack_vars[pack_type] = var
        _make_entry(packs_body, var, 8).grid(row=pack_row, column=1, sticky="w", pady=5)

    def _add_custom_pack_from_gui() -> None:
        """EN: Save a user-defined pack type and reload so it appears in the list.

        DE: Speichert eine selbst definierte Paketart und lädt neu, damit sie in der Liste steht.
        """
        created = _prompt_custom_pack_dialog(root, reserved_names=list(pack_type_options.keys()))
        if not created:
            return
        pack_name, options = created
        try:
            _upsert_custom_pack(pack_name, options)
        except (OSError, ValueError) as exc:
            _show_error(str(exc))
            return
        _persist_gui_settings()
        close_action["mode"] = "reload"
        root.destroy()

    _make_button(packs_body, "Add pack", _add_custom_pack_from_gui).grid(
        row=max(len(pack_types), 1), column=0, columnspan=2, sticky="w", pady=(10, 0)
    )
    packs_body.grid_columnconfigure(1, weight=1)

    item_types_for_gui = _get_relevant_item_types()
    items_body = _make_card(
        packs_page,
        "Item inventory",
        "Loose items from inventory. The optimizer spends them first; packs cover the rest.",
    )
    items_host = _make_scrollable_area(items_body) if len(item_types_for_gui) > 12 else items_body
    if not item_types_for_gui:
        tk.Label(
            items_host,
            text="No item costs loaded (region without tempo data).",
            bg=UI_PANEL,
            fg=UI_MUTED,
            font=UI_FONT_SMALL,
            anchor="w",
        ).grid(row=0, column=0, sticky="w", pady=5)
    for item_row, item_type in enumerate(item_types_for_gui):
        tk.Label(
            items_host,
            text=_item_display_name(item_type),
            bg=UI_PANEL,
            fg=UI_MUTED,
            font=UI_FONT_LABEL,
            anchor="w",
            width=36,
        ).grid(row=item_row, column=0, sticky="w", padx=(2, 10), pady=4)
        var = tk.StringVar(value=str(prof_data.get("item_inventory", {}).get(item_type, 0)))
        item_vars[item_type] = var
        _make_entry(items_host, var, 8).grid(row=item_row, column=1, sticky="w", pady=4)
    items_host.grid_columnconfigure(1, weight=1)

    result_page = _add_page("Result")

    stats_row = tk.Frame(result_page, bg=UI_BG)
    stats_row.pack(fill=tk.X, pady=(0, 12))
    stat_gain = _make_stat_card(stats_row, "Tempo gain", accent=True)
    stat_packs_total = _make_stat_card(stats_row, "Packs available")
    stat_packs_used = _make_stat_card(stats_row, "Packs used")
    stat_systems = _make_stat_card(stats_row, "Systems upgraded")

    result_body = _make_card(result_page, "Empfohlene Verteilung")
    output_box = scrolledtext.ScrolledText(
        result_body,
        wrap=tk.WORD,
        bg=UI_INPUT_BG,
        fg=UI_TEXT,
        insertbackground=UI_ACCENT,
        selectbackground=UI_SIDEBAR_ACTIVE,
        relief=tk.FLAT,
        highlightthickness=1,
        highlightbackground=UI_BORDER,
        font=("Consolas", 9),
        height=14,
    )
    # ScrolledText embeds a classic tk scrollbar, which would stay light grey.
    output_box.vbar.configure(
        bg=UI_SIDEBAR_ACTIVE,
        activebackground=UI_ACCENT_BLUE,
        troughcolor=UI_PANEL_ALT,
        highlightthickness=0,
        bd=0,
        width=10,
        relief=tk.FLAT,
    )
    output_box.pack(fill=tk.BOTH, expand=True)

    def _export_md():
        """EN: Save the result text as a Markdown file.

        DE: Speichert den Ergebnistext als Markdown-Datei.
        """
        f = filedialog.asksaveasfilename(defaultextension=".md", filetypes=[("Markdown files", "*.md"), ("All files", "*.*")])
        if f:
            with open(f, "w", encoding="utf-8") as out:
                out.write(output_box.get("1.0", tk.END))

    def _export_txt():
        """EN: Save the result text as a plain text file.

        DE: Speichert den Ergebnistext als einfache Textdatei.
        """
        f = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("Text files", "*.txt"), ("All files", "*.*")])
        if f:
            with open(f, "w", encoding="utf-8") as out:
                out.write(output_box.get("1.0", tk.END))

    export_row = tk.Frame(result_body, bg=UI_PANEL)
    export_row.pack(fill=tk.X, pady=(10, 0))
    btn_exp_md = _make_button(export_row, "Export Markdown", _export_md)
    btn_exp_md.configure(state=tk.DISABLED)
    btn_exp_md.pack(side=tk.RIGHT)
    btn_exp_txt = _make_button(export_row, "Export TXT", _export_txt)
    btn_exp_txt.configure(state=tk.DISABLED)
    btn_exp_txt.pack(side=tk.RIGHT, padx=(0, 8))

    footer = tk.Frame(root, bg=UI_PANEL)
    footer.pack(fill=tk.X, side=tk.BOTTOM)
    progress_bar = ttk.Progressbar(footer, orient="horizontal", mode="indeterminate", style="Dark.Horizontal.TProgressbar")

    footer_inner = tk.Frame(footer, bg=UI_PANEL)
    footer_inner.pack(fill=tk.X, padx=20, pady=14)
    status_dot = tk.Label(footer_inner, text="●", bg=UI_PANEL, fg=UI_MUTED, font=(UI_FONT, 11))
    status_dot.pack(side=tk.LEFT, padx=(0, 8))
    status_label = tk.Label(footer_inner, text="Ready", bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_BASE, anchor="w")
    status_label.pack(side=tk.LEFT)

    def _set_status(text: str, color: str = UI_MUTED) -> None:
        """EN: Update the footer status text and the colour of the dot in front of it.

        DE: Aktualisiert den Statustext in der Fußzeile und die Farbe des Punkts davor.
        """
        status_label.configure(text=text, fg=color)
        status_dot.configure(fg=color)

    def _show_results(
        gui_pack_inventory: Dict[str, int],
        optimal_allocation: Dict[Tuple[str, str], int],
        optimal_gain: float,
        optimal_summaries: Dict[str, UpgradeSummary],
        inventory_used: Optional[Dict[str, float]] = None,
    ) -> None:
        """EN: Show the finished result: KPI tiles, text output, exports, status.

        Runs on the GUI thread (posted via root.after) because Tk must not be touched from
        the worker thread.

        DE: Zeigt das fertige Ergebnis: Kennzahl-Kacheln, Textausgabe, Export, Status.

        Läuft im GUI-Thread (über root.after eingereiht), weil Tk nicht aus dem
        Hintergrund-Thread heraus angesprochen werden darf.
        """
        total_packs = sum(gui_pack_inventory.values())
        output_box.delete("1.0", tk.END)
        output_box.insert(
            tk.END,
            format_allocation_summary(
                optimal_allocation, optimal_summaries, optimal_gain,
                "Optimal Pack Allocation", total_packs, inventory_used,
            ),
        )
        output_box.insert(
            tk.END,
            "\n\nNote: Loose inventory items are spent first, then packs from the selected region.",
        )
        logger.info(
            "Result: tempo %.1f, %d packs used of %d, %d systems upgraded, inventory items %s",
            optimal_gain,
            sum(optimal_allocation.values()),
            total_packs,
            len(optimal_summaries),
            inventory_used or {},
        )
        logger.debug(
            "Result detail:\n%s",
            format_allocation_summary(
                optimal_allocation, optimal_summaries, optimal_gain, "Optimal Pack Allocation", total_packs, inventory_used
            ),
        )
        stat_gain.configure(text=f"{optimal_gain:.0f}")
        stat_packs_total.configure(text=str(total_packs))
        stat_packs_used.configure(text=str(sum(optimal_allocation.values())))
        stat_systems.configure(text=str(len(optimal_summaries)))
        _set_status("Done", "#4cc38a")
        optimize_button.config(state=tk.NORMAL)
        progress_bar.pack_forget()
        progress_bar.stop()
        btn_exp_md.config(state=tk.NORMAL)
        btn_exp_txt.config(state=tk.NORMAL)
        _select_page("Result")

    def _run_optimization() -> None:
        """EN: Validate the inputs, then start the optimization in a background thread."""
        global current_levels, teamarbeit_roster
        _set_status("Optimizing…", UI_ACCENT)
        optimize_button.config(state=tk.DISABLED)
        btn_exp_md.config(state=tk.DISABLED)
        btn_exp_txt.config(state=tk.DISABLED)
        
        try:
            gui_current_levels, gui_pack_inventory, gui_item_inventory = _collect_gui_settings()
            gui_teamarbeit_roster = _collect_teamarbeit_roster()
        except ValueError:
            logger.warning("Optimization aborted: invalid input values")
            _set_status("Please fix invalid inputs.", "#e05561")
            optimize_button.config(state=tk.NORMAL)
            return

        _persist_gui_settings()

        if not power_systems:
            logger.warning("Optimization aborted: no tempo data for this region")
            _set_status("No tempo/pack data for this region yet.", "#e05561")
            optimize_button.config(state=tk.NORMAL)
            return

        if not any(count > 0 for count in gui_pack_inventory.values()) and not any(
            count > 0 for count in gui_item_inventory.values()
        ):
            logger.warning("Optimization aborted: no packs or items entered")
            _select_page("Packs & Inventory")
            _set_status("No packs and no inventory items entered.", "#e05561")
            optimize_button.config(state=tk.NORMAL)
            return

        logger.info("=" * 60)
        logger.info("Run requested from GUI (profile '%s')", active_profile.get())

        current_levels = gui_current_levels
        teamarbeit_roster = gui_teamarbeit_roster

        _select_page("Result")
        progress_bar.pack(fill=tk.X, side=tk.TOP, before=footer_inner)
        progress_bar.start(15)

        def worker() -> None:
            """EN: Run the optimization off the GUI thread and hand the result back.

            DE: Führt die Optimierung außerhalb des GUI-Threads aus und gibt das Ergebnis
            zurück.
            """

            def update_progress(msg: str):
                """EN: Forward a progress message to the GUI thread.

                DE: Reicht eine Fortschrittsmeldung an den GUI-Thread weiter.
                """
                root.after(0, lambda: _set_status(msg, UI_ACCENT))

            try:
                optimal_allocation, optimal_gain, optimal_summaries, inventory_used = optimize_pack_allocation(
                    gui_pack_inventory,
                    pack_type_options,
                    progress_callback=update_progress,
                    item_inventory=gui_item_inventory,
                )
            except Exception as exc:
                logger.exception("Optimization failed")
                err_msg = str(exc)

                def show_error(message: str = err_msg) -> None:
                    """EN: Report the failure in the window and re-enable the button."""
                    output_box.delete("1.0", tk.END)
                    output_box.insert(tk.END, f"Unexpected error during optimization:\n{message}\n")
                    if messagebox is not None:
                        messagebox.showerror("Optimization error", message)
                    _set_status("Error", "#e05561")
                    optimize_button.config(state=tk.NORMAL)
                    progress_bar.pack_forget()
                    progress_bar.stop()

                root.after(0, show_error)
                return

            root.after(
                0,
                lambda: _show_results(
                    gui_pack_inventory,
                    optimal_allocation,
                    optimal_gain,
                    optimal_summaries,
                    inventory_used,
                ),
            )

        threading.Thread(target=worker, name="optimizer", daemon=True).start()

    optimize_button = _make_button(footer_inner, "Optimize", _run_optimization, primary=True)
    optimize_button.pack(side=tk.RIGHT)

    _select_page(visible_categories[0] if visible_categories else "Packs & Inventory")

    def _on_close() -> None:
        """EN: Save the inputs before the window closes.

        DE: Sichert die Eingaben, bevor das Fenster geschlossen wird.
        """
        _persist_gui_settings()
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", _on_close)
    root.mainloop()
    return close_action["mode"]

def parse_args() -> argparse.Namespace:
    """EN: Define and read the command line options.

    DE: Legt die Kommandozeilen-Optionen fest und liest sie ein.
    """
    parser = argparse.ArgumentParser(
        description="Optimize Naruto Online tempo pack selection for available Kampfkraft packs."
    )
    parser.add_argument(
        "--kraft1",
        type=int,
        default=None,
        help="Number of Kampfkraft Paket available",
    )
    parser.add_argument(
        "--kraft2",
        type=int,
        default=None,
        help="Number of Kampfkraft Paket 2 available",
    )
    parser.add_argument(
        "--pack",
        action="append",
        default=[],
        metavar="NAME=COUNT",
        help="Pack inventory entry, repeatable (e.g. --pack \"Kampfkraft Paket=10\")",
    )
    parser.add_argument(
        "--item",
        action="append",
        default=[],
        metavar="ITEM=COUNT",
        help="Loose item inventory entry, repeatable (id or German name)",
    )
    parser.add_argument(
        "--add-pack",
        action="store_true",
        help="Interactive console wizard to define a new pack type (saved to custom_packs.json)",
    )
    parser.add_argument(
        "--define-pack",
        action="append",
        default=[],
        metavar="SPEC",
        help="Define a pack non-interactively: 'Name|item:count|item:count'",
    )
    parser.add_argument(
        "--list-packs",
        action="store_true",
        help="Print known pack types and rewards, then exit",
    )
    parser.add_argument(
        "--list-items",
        action="store_true",
        help="Print known item ids, then exit",
    )
    parser.add_argument(
        "--no-gui",
        action="store_true",
        help="Do not open the GUI; print the optimization result to the console",
    )
    parser.add_argument(
        "--gui",
        action="store_true",
        help="Open an interactive GUI for entering current levels and pack counts",
    )
    parser.add_argument(
        "--use-mysql",
        action="store_true",
        help="Load tempo system data from MySQL instead of dbtempo.sql / local CSV files",
    )
    parser.add_argument(
        "--use-csv",
        action="store_true",
        help="Load tempo system data from the local CSV files instead of dbtempo.sql",
    )
    parser.add_argument(
        "--region",
        type=str,
        default=None,
        help="Region id from regions.json (eu, na, asia). Default: profile region or eu",
    )
    parser.add_argument(
        "--db",
        type=str,
        default=None,
        help="Path to a SQL dump (overrides the region's dump)",
    )
    parser.add_argument("--mysql-host", type=str, default="localhost", help="MySQL host")
    parser.add_argument("--mysql-port", type=int, default=3306, help="MySQL port")
    parser.add_argument("--mysql-user", type=str, default="root", help="MySQL user")
    parser.add_argument("--mysql-password", type=str, default="", help="MySQL password")
    parser.add_argument("--mysql-database", type=str, default="tempo_data", help="MySQL database name")
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Also print the detailed debug output that always goes into the log file",
    )
    return parser.parse_args()


def main() -> None:
    """EN: Entry point: set up logging, load the data, then start the GUI or the CLI run.

    Without --kraft1/--kraft2/--pack/--item/--no-gui the GUI opens.

    DE: Einstiegspunkt: Logging einrichten, Daten laden, dann Oberfläche oder
    Kommandozeilenlauf starten.

    Ohne --kraft1/--kraft2/--pack/--item/--no-gui öffnet sich die Oberfläche.
    """
    global power_systems, raw_power_systems, current_levels, teamarbeit_roster
    args = parse_args()
    log_path = _setup_logging(verbose=args.verbose)
    logger.debug("Arguments: %s", vars(args))

    mysql_config = {
        "host": args.mysql_host,
        "port": args.mysql_port,
        "user": args.mysql_user,
        "password": args.mysql_password,
        "database": args.mysql_database,
    }

    def _load_from_sources(region_id: str) -> Tuple[List[PowerSystem], Dict[str, List[PackOption]]]:
        """EN: Load systems and pack types for one region (or CSV/MySQL/override dump).

        DE: Lädt Systeme und Paketarten für eine Region (oder CSV/MySQL/expliziten Dump).
        """
        loaded_packs = dict(power_pack_type_options)
        loaded_systems: List[PowerSystem] = []
        if args.use_mysql:
            loaded_systems = _localize_power_systems(_build_power_systems_from_mysql(mysql_config))
            return loaded_systems, _localize_pack_options(
                _merge_pack_type_options(loaded_packs, _load_custom_pack_definitions())
            )
        if args.use_csv:
            loaded_systems = _localize_power_systems(_build_power_systems())
            return loaded_systems, _localize_pack_options(
                _merge_pack_type_options(loaded_packs, _load_custom_pack_definitions())
            )
        if args.db:
            db_path = Path(args.db)
        else:
            db_path = _region_db_path(region_id)
        if db_path is None:
            logger.warning(
                "Region '%s' (%s) has no tempo/pack data yet",
                region_id,
                _region_display_name(region_id),
            )
            return [], _localize_pack_options(
                _merge_pack_type_options({}, _load_custom_pack_definitions())
            )
        loaded_systems, region_packs = _load_from_sqlite(db_path)
        if region_packs:
            loaded_packs = region_packs
        loaded_packs = _localize_pack_options(
            _merge_pack_type_options(loaded_packs, _load_custom_pack_definitions())
        )
        return _localize_power_systems(loaded_systems), loaded_packs

    settings_data = _load_user_settings()
    profiles = settings_data.get("profiles", {})
    active_profile_name = settings_data.get("active_profile", "Default")
    profile_data = profiles.get(active_profile_name, {})
    region_id = args.region or _profile_region_id(profile_data)

    def _apply_profile_and_data(region_id: str) -> Tuple[Dict[str, int], Dict[str, List[PackOption]], Dict[str, int]]:
        """EN: Reload systems for the region and apply the active profile inventories.

        DE: Lädt Systeme der Region neu und setzt Inventare aus dem aktiven Profil.
        """
        global power_systems, raw_power_systems, current_levels, teamarbeit_roster
        settings_now = _load_user_settings()
        profiles_now = settings_now.get("profiles", {})
        active_name = settings_now.get("active_profile", "Default")
        pdata = profiles_now.get(active_name, {})
        effective_region = args.region or _profile_region_id(pdata)
        if region_id:
            effective_region = region_id
        loaded_systems, loaded_packs = _load_from_sources(effective_region)
        power_systems = _expand_schriftstein_systems(loaded_systems)
        raw_power_systems = power_systems
        logger.info("Region: %s (%s)", _region_display_name(effective_region), effective_region)
        logger.debug("Loaded %d tempo systems", len(power_systems))
        _ensure_teamarbeit_config()
        profile_levels = _migrate_schriftstein_levels({k: int(v) for k, v in pdata.get("levels", {}).items()})
        if profile_levels:
            current_levels = {**current_levels, **profile_levels}
        teamarbeit_roster = _load_teamarbeit_roster_from_profile(pdata)
        pack_inventory = dict(power_pack_inventory)
        pack_inventory.update({k: int(v) for k, v in pdata.get("pack_inventory", {}).items()})
        for ptype in loaded_packs:
            pack_inventory.setdefault(ptype, 0)
        item_inventory = {k: int(v) for k, v in pdata.get("item_inventory", {}).items()}
        return pack_inventory, loaded_packs, item_inventory

    pack_inventory, pack_type_options, item_inventory = _apply_profile_and_data(region_id)

    if args.list_items:
        _print_known_items()
        return

    if args.add_pack or args.define_pack:
        try:
            for spec in args.define_pack:
                name, options = _parse_define_pack_spec(spec)
                _upsert_custom_pack(name, options)
            if args.add_pack:
                _run_add_pack_wizard()
        except (ValueError, OSError, EOFError) as exc:
            logger.error("%s", exc)
            return
        pack_inventory, pack_type_options, item_inventory = _apply_profile_and_data(region_id)

    if args.list_packs:
        _print_known_packs(pack_type_options)
        return

    if args.kraft1 is not None:
        pack_inventory["Kampfkraft Paket"] = args.kraft1
    if args.kraft2 is not None:
        pack_inventory["Kampfkraft Paket 2"] = args.kraft2
    for raw_pack in args.pack:
        try:
            name, count = _parse_named_count(raw_pack)
        except ValueError as exc:
            logger.error("%s", exc)
            return
        pack_inventory[name] = count
        if name not in pack_type_options:
            logger.warning("Pack '%s' is not a known pack type (use --add-pack / --define-pack).", name)
    for raw_item in args.item:
        try:
            name, count = _parse_named_count(raw_item)
        except ValueError as exc:
            logger.error("%s", exc)
            return
        item_type = _resolve_item_type(name) or name
        item_inventory[item_type] = count

    cli_inventory = bool(args.pack or args.item or args.kraft1 is not None or args.kraft2 is not None)
    use_gui = args.gui or (not args.no_gui and not cli_inventory)
    if use_gui:
        while True:
            settings_data = _load_user_settings()
            active_profile_name = settings_data.get("active_profile", "Default")
            profile_data = settings_data.get("profiles", {}).get(active_profile_name, {})
            region_id = args.region or _profile_region_id(profile_data)
            pack_inventory, pack_type_options, item_inventory = _apply_profile_and_data(region_id)
            if args.kraft1 is not None:
                pack_inventory["Kampfkraft Paket"] = args.kraft1
            if args.kraft2 is not None:
                pack_inventory["Kampfkraft Paket 2"] = args.kraft2
            logger.info("Starting GUI (profile '%s', region '%s')", active_profile_name, region_id)
            try:
                action = _build_gui(pack_inventory, pack_type_options)
            finally:
                logger.info("GUI closed")
            if action != "reload":
                break
        return

    if not power_systems:
        logger.error("No tempo system data for region '%s'. Aborting.", region_id)
        return

    logger.info("Power Pack Optimization for Naruto Online Tempo Systems")
    logger.info("=" * 55)
    logger.info("Region: %s", _region_display_name(region_id))
    logger.info("Current tempo system levels:")
    for system in power_systems:
        logger.info("  - %s: Level %d", system.display_name, current_levels.get(system.name, 0))
    logger.info("")
    logger.info("Pack inventory:")
    for pack_type, count in pack_inventory.items():
        logger.info("  - %s: %d", pack_type, count)
    logger.info("Item inventory:")
    for item_type, count in sorted(item_inventory.items()):
        if count:
            logger.info("  - %s: %d", _item_display_name(item_type), count)
    logger.info("")

    total_packs = sum(pack_inventory.values())

    try:
        optimal_allocation, optimal_gain, optimal_summaries, inventory_used = optimize_pack_allocation(
            pack_inventory, pack_type_options, item_inventory=item_inventory
        )
    except Exception:
        logger.exception("Optimization failed")
        raise
    logger.info(
        format_allocation_summary(
            optimal_allocation, optimal_summaries, optimal_gain, "Optimal Pack Allocation", total_packs, inventory_used
        )
    )
    logger.info("")
    logger.info("Note: Loose inventory is spent first; remaining cost is covered by regional packs.")
    if log_path:
        logger.info("Log written to %s", log_path)


if __name__ == "__main__":
    main()