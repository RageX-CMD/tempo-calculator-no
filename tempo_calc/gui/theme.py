from __future__ import annotations

from tempo_calc.data import SCHRIFTSTEIN_SYSTEM_NAMES


def _get_system_gui_category(system_name: str) -> str:
    """EN: Map a system to its GUI tab, or "" for systems that get no level input row."""
    if system_name == "amulette":
        return "Charms"
    if system_name in SCHRIFTSTEIN_SYSTEM_NAMES:
        return "Rune Stones"
    if system_name.startswith("veredelung_"):
        return "Refines"
    if system_name.startswith("myoboku_"):
        return "Mt. Myoboku"
    if system_name.startswith("geist_"):
        return "Summons"
    if system_name.startswith("geheimrolle_"):
        return "Secret Scrolls"
    return ""


CATEGORY_HINTS: dict[str, str] = {
    "Charms": "The charm gives a percentage bonus on total Rune Stone tempo.",
    "Rune Stones": "Five individual Rune Stones, each with its own level (0 = not unlocked yet).",
    "Refines": "Five equipment slots, each with its own refine level.",
    "Mt. Myoboku": "Five Mt. Myoboku Cultivation tabs (Balance Cultivation, Oil Control, Frog Kata, Physical Training, Ninjutsu Training).",
    "Summons": "Pick the stage level for each summon.",
    "Secret Scrolls": "Level per Secret Scroll (0 = not unlocked).",
}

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

