from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from collections.abc import Sequence

ItemVector = tuple[float, ...]


@dataclass(frozen=True, slots=True)
class LevelRequirement:
    level: int
    cost_options: list[dict[str, float]]
    speed_gain: float


@dataclass(frozen=True, slots=True)
class PowerSystem:
    name: str
    display_name: str
    levels: list[LevelRequirement]


@dataclass(frozen=True, slots=True)
class PackOption:
    pack_type: str
    description: str
    item_type: str
    item_count: int


@dataclass(slots=True)
class UpgradeSummary:
    system_name: str
    start_level: int
    end_level: int
    items_used: dict[str, float]
    speed_gained: float


Target = tuple[float, dict[str, float], UpgradeSummary | dict[str, UpgradeSummary] | None]


@dataclass(frozen=True, slots=True)
class MarginalUpgrade:
    """Approximate next-step value for one system (tempo gain vs packs needed)."""

    system_key: str
    display_name: str
    next_gain: float
    approx_packs: float


@dataclass(frozen=True, slots=True)
class OptimizationMeta:
    optimality_label: str
    beam_width: int
    beam_truncated: bool
    feasibility_heuristic: bool
    elapsed_seconds: float
    marginal_upgrades: tuple[MarginalUpgrade, ...] = ()


@dataclass(frozen=True, slots=True)
class OptimizerInput:
    """Immutable snapshot passed into the pack optimizer (no module globals)."""

    systems: tuple[PowerSystem, ...]
    current_levels: dict[str, int]
    roster: dict[tuple[int, int], int]
    pack_inventory: dict[str, int]
    pack_options: dict[str, list[PackOption]]
    item_inventory: dict[str, int] = field(default_factory=dict)
    teamarbeit_costs: dict[int, int] = field(default_factory=dict)
    teamarbeit_level_config: dict[int, tuple[int, dict[int, float]]] | None = None
    beam_width: int = 500


@dataclass(frozen=True, slots=True)
class JointAmuletteSchriftsteineStep:
    schrift_systems: tuple[PowerSystem, ...]
    amulette_system: PowerSystem

    @property
    def display_name(self) -> str:
        return "Amulets + Script Stones (combined)"

    def build_targets(
        self,
        current_levels: dict[str, int],
        _roster: dict[tuple[int, int], int],
        *,
        teamarbeit_costs: dict[int, int] | None = None,
        teamarbeit_level_config: dict[int, tuple[int, dict[int, float]]] | None = None,
    ) -> list[Target]:
        from tempo_calc.targets import _build_joint_amulette_schriftsteine_targets

        curr_schrift = {s.name: current_levels.get(s.name, 0) for s in self.schrift_systems}
        curr_amulette = current_levels.get("amulette", 0)
        return cast(
            list[Target],
            _build_joint_amulette_schriftsteine_targets(
                list(self.schrift_systems), self.amulette_system, curr_schrift, curr_amulette
            ),
        )


@dataclass(frozen=True, slots=True)
class TeamarbeitRosterStep:
    teamarbeit_system: PowerSystem

    @property
    def display_name(self) -> str:
        return "Teamwork (all units)"

    def build_targets(
        self,
        _current_levels: dict[str, int],
        roster: dict[tuple[int, int], int],
        *,
        teamarbeit_costs: dict[int, int] | None = None,
        teamarbeit_level_config: dict[int, tuple[int, dict[int, float]]] | None = None,
    ) -> list[Target]:
        from tempo_calc.targets import _build_teamarbeit_targets

        if teamarbeit_costs is None or teamarbeit_level_config is None:
            raise TypeError("teamarbeit_costs and teamarbeit_level_config are required for Teamarbeit targets")
        return cast(
            list[Target],
            _build_teamarbeit_targets(
                self.teamarbeit_system,
                roster,
                cost_per_node=teamarbeit_costs,
                level_config=teamarbeit_level_config,
            ),
        )


@dataclass(frozen=True, slots=True)
class SystemStep:
    system: PowerSystem

    @property
    def display_name(self) -> str:
        return self.system.display_name

    def build_targets(
        self,
        current_levels: dict[str, int],
        _roster: dict[tuple[int, int], int],
        *,
        teamarbeit_costs: dict[int, int] | None = None,
        teamarbeit_level_config: dict[int, tuple[int, dict[int, float]]] | None = None,
    ) -> list[Target]:
        from tempo_calc.targets import _build_system_targets

        curr_lvl = current_levels.get(self.system.name, 0)
        return cast(list[Target], _build_system_targets(self.system, curr_lvl))


# Default CLI/GUI inventories (optimizer does not read these directly).
power_pack_inventory: dict[str, int] = {
    "Kampfkraft Paket": 0,
    "Kampfkraft Paket 2": 0,
}

DEFAULT_CURRENT_LEVELS: dict[str, int] = {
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

current_levels: dict[str, int] = dict(DEFAULT_CURRENT_LEVELS)
teamarbeit_roster: dict[tuple[int, int], int] = {}

# Loaded from data (SQL/CSV); defaults match legacy EU hard-coded values until data load runs.
EU_TEAMARBEIT_LEVEL_CONFIG: dict[int, tuple[int, dict[int, float]]] = {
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

TEAMARBEIT_LEVEL_CONFIG: dict[int, tuple[int, dict[int, float]]] = dict(EU_TEAMARBEIT_LEVEL_CONFIG)
TEAMARBEIT_LEVEL_NODES: dict[int, int] = {
    level: steps for level, (steps, _rewards) in TEAMARBEIT_LEVEL_CONFIG.items()
}
TEAMARBEIT_STEP_TEMPO: dict[int, dict[int, float]] = {
    level: rewards for level, (_steps, rewards) in TEAMARBEIT_LEVEL_CONFIG.items()
}
TEAMARBEIT_COST_PER_NODE: dict[int, int] = {}

# Runtime session state for CLI/GUI (not read by optimizer).
power_systems: list[PowerSystem] = []
raw_power_systems: list[PowerSystem] = []


def build_processing_steps(
    systems: Sequence[PowerSystem],
) -> list[JointAmuletteSchriftsteineStep | TeamarbeitRosterStep | SystemStep]:
    from tempo_calc.data import SCHRIFTSTEIN_SYSTEM_NAMES
    from tempo_calc.targets import EXCLUDED_SYSTEMS

    schrift_systems = [s for s in systems if s.name in SCHRIFTSTEIN_SYSTEM_NAMES]
    amulette_system = next((s for s in systems if s.name == "amulette"), None)
    joint_pair_active = bool(schrift_systems) and amulette_system is not None

    processing: list[JointAmuletteSchriftsteineStep | TeamarbeitRosterStep | SystemStep] = []
    joint_inserted = False
    for s in systems:
        if s.name in SCHRIFTSTEIN_SYSTEM_NAMES or s.name == "amulette":
            if joint_pair_active:
                if not joint_inserted and amulette_system is not None:
                    processing.append(
                        JointAmuletteSchriftsteineStep(tuple(schrift_systems), amulette_system)
                    )
                    joint_inserted = True
            else:
                processing.append(SystemStep(s))
            continue
        if s.name == "teamarbeit":
            processing.append(TeamarbeitRosterStep(s))
            continue
        if s.name in EXCLUDED_SYSTEMS:
            continue
        processing.append(SystemStep(s))
    return processing
