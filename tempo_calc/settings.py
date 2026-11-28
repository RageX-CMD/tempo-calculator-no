from __future__ import annotations

import json
import os
from pathlib import Path

from tempo_calc.items import (
    ITEM_DISPLAY_NAMES,
    _item_display_name,
    _pack_option_description,
    _resolve_item_type,
    power_pack_type_options,
)
from tempo_calc.models import PackOption
from tempo_calc import paths
from tempo_calc.paths import DEFAULT_REGION_ID, logger

try:
    from tkinter import messagebox
except ImportError:
    messagebox = None  # type: ignore


def _pack_relevant_items_needed(items_needed: dict[str, float]) -> dict[str, float]:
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
def _load_custom_pack_definitions() -> Dict[str, List[PackOption]]:
    """EN: Load extra pack types from custom_packs.json next to the program.

    DE: Lädt zusätzliche Paketarten aus custom_packs.json neben dem Programm.
    """
    if not paths.CUSTOM_PACKS_PATH.exists():
        return {}
    try:
        with paths.CUSTOM_PACKS_PATH.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        logger.exception("Could not read %s", paths.CUSTOM_PACKS_PATH)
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
        _atomic_write_json(paths.CUSTOM_PACKS_PATH, payload)
    except OSError:
        logger.exception("Could not write %s", paths.CUSTOM_PACKS_PATH)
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
    logger.info("Saved custom pack '%s' with %d rewards to %s", pack_name.strip(), len(options), paths.CUSTOM_PACKS_PATH)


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
    """Get the target level from a cell like "3->4", "3→4" or a plain "4"."""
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


def _migrate_schriftstein_levels(levels: dict[str, int]) -> dict[str, int]:
    """EN: Map a legacy single "schriftsteine" level onto the five per-stone levels.

    DE: Überträgt ein altes einzelnes "schriftsteine"-Level auf die fünf Einzelsteine.
    """
    if "schriftsteine" not in levels:
        return levels
    migrated = dict(levels)
    legacy_level = int(migrated.pop("schriftsteine", 0) or 0)
    from tempo_calc.data import SCHRIFTSTEIN_SYSTEM_NAMES

    for name in SCHRIFTSTEIN_SYSTEM_NAMES:
        migrated.setdefault(name, legacy_level)
    return migrated

def _load_user_settings() -> Dict:
    """EN: Read user_settings.json, upgrading old formats and surviving a broken file.

    A missing or unreadable file yields an empty "Default" profile instead of an error.

    DE: Liest user_settings.json, hebt alte Formate an und übersteht eine defekte Datei.

    Fehlt die Datei oder ist sie unlesbar, entsteht ein leeres Profil "Default" statt eines
    Fehlers.
    """
    if not paths.USER_SETTINGS_PATH.exists():
        return {
            "active_profile": "Default",
            "profiles": {"Default": {"levels": {}, "pack_inventory": {}, "item_inventory": {}, "region": DEFAULT_REGION_ID}},
        }
    try:
        with paths.USER_SETTINGS_PATH.open("r", encoding="utf-8") as handle:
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
        bak_path = paths.USER_SETTINGS_PATH.with_suffix(paths.USER_SETTINGS_PATH.suffix + ".bak")
        try:
            if paths.USER_SETTINGS_PATH.exists():
                os.replace(paths.USER_SETTINGS_PATH, bak_path)
                logger.error(
                    "Could not read %s - kept a backup at %s and starting with an empty default profile",
                    paths.USER_SETTINGS_PATH,
                    bak_path,
                )
            else:
                logger.exception("Could not read %s - falling back to an empty default profile", paths.USER_SETTINGS_PATH)
        except OSError:
            logger.exception("Could not read %s - falling back to an empty default profile", paths.USER_SETTINGS_PATH)
        return {
            "active_profile": "Default",
            "profiles": {"Default": {"levels": {}, "pack_inventory": {}, "item_inventory": {}, "region": DEFAULT_REGION_ID}},
        }

def _save_user_settings(settings_data: Dict) -> None:
    """EN: Write all profiles back to user_settings.json atomically."""
    try:
        _atomic_write_json(paths.USER_SETTINGS_PATH, settings_data)
    except OSError:
        logger.exception("Could not write %s", paths.USER_SETTINGS_PATH)


def _show_error(message: str) -> None:
    """EN: Log an input error and show it as a dialog when a GUI is available.

    DE: Protokolliert einen Eingabefehler und zeigt ihn als Dialog, wenn eine
    Oberfläche vorhanden ist.
    """
    logger.error(message)
    if messagebox is not None:
        messagebox.showerror("Input error", message)
