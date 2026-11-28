from __future__ import annotations

from tempo_calc.models import PackOption, PowerSystem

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
def _item_display_name(item_type: str) -> str:
    """EN: Human-readable item name for the GUI and result text.

    DE: Lesbarer Itemname für Oberfläche und Ergebnistext.
    """
    return ITEM_DISPLAY_NAMES.get(item_type, item_type)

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
    from tempo_calc.data import RED_GEIST_SPIRITS

    for name, display in RED_GEIST_SPIRITS:
        if name == system_name:
            return display
    return fallback or system_name


def _localize_power_systems(systems: list[PowerSystem]) -> list[PowerSystem]:
    """Replace German SQL/CSV display names with English UI labels."""
    return [
        PowerSystem(
            name=system.name,
            display_name=_system_display_name(system.name, system.display_name),
            levels=system.levels,
        )
        for system in systems
    ]


def _localize_pack_options(pack_type_options: dict[str, list[PackOption]]) -> dict[str, list[PackOption]]:
    """Rebuild pack reward labels with English item display names."""
    localized: dict[str, list[PackOption]] = {}
    for pack_name, options in pack_type_options.items():
        localized[pack_name] = [
            PackOption(
                pack_name,
                _pack_option_description(opt.item_type, opt.item_count),
                opt.item_type,
                opt.item_count,
            )
            for opt in options
        ]
    return localized

