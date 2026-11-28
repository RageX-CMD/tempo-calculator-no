from __future__ import annotations

from dataclasses import dataclass, field

from tempo_calc.models import (
    DEFAULT_CURRENT_LEVELS,
    EU_TEAMARBEIT_LEVEL_CONFIG,
    PackOption,
    PowerSystem,
)


@dataclass
class Session:
    """Mutable app state for CLI/GUI (optimizer uses OptimizerInput snapshots only)."""

    power_systems: list[PowerSystem] = field(default_factory=list)
    raw_power_systems: list[PowerSystem] = field(default_factory=list)
    current_levels: dict[str, int] = field(default_factory=lambda: dict(DEFAULT_CURRENT_LEVELS))
    teamarbeit_roster: dict[tuple[int, int], int] = field(default_factory=dict)
    pack_type_options: dict[str, list[PackOption]] = field(default_factory=dict)
    teamarbeit_level_config: dict[int, tuple[int, dict[int, float]]] = field(
        default_factory=lambda: dict(EU_TEAMARBEIT_LEVEL_CONFIG)
    )
    teamarbeit_costs: dict[int, int] = field(default_factory=dict)

    def teamarbeit_level_nodes(self) -> dict[int, int]:
        return {level: steps for level, (steps, _r) in self.teamarbeit_level_config.items()}

    def apply_teamarbeit_config(self, config: dict[int, tuple[int, dict[int, float]]]) -> None:
        if not config:
            return
        self.teamarbeit_level_config = dict(config)
