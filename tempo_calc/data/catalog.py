from __future__ import annotations

SECRET_SCROLL_UNITS: dict[str, int] = {
    "geheimrolle_kampffahig": 6,
    "geheimrolle_wunderhande": 5,
}
DEFAULT_SECRET_SCROLL_UNITS = 7
REDUCED_SECRET_SCROLL_GAINS: dict[int, float] = {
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
SECRET_SCROLL_SYSTEMS: tuple[tuple[str, str], ...] = (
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

RED_GEIST_SPIRITS: tuple[tuple[str, str], ...] = (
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

GEIST_LEVEL_OPTIONS: tuple[tuple[int, str], ...] = (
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
GEIST_LEVEL_LABELS: tuple[str, ...] = tuple(label for _level, label in GEIST_LEVEL_OPTIONS)
_GEIST_LEVEL_BY_LABEL: dict[str, int] = {label: level for level, label in GEIST_LEVEL_OPTIONS}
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

SCHRIFTSTEIN_SLOTS: tuple[tuple[str, str], ...] = tuple(
    (f"schriftstein_{index}", f"Script Stone {index}") for index in range(1, 6)
)
SCHRIFTSTEIN_SYSTEM_NAMES: tuple[str, ...] = tuple(name for name, _display in SCHRIFTSTEIN_SLOTS)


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
