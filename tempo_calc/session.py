from __future__ import annotations

from dataclasses import dataclass, field

from tempo_calc import models
from tempo_calc.models import (
    DEFAULT_CURRENT_LEVELS,
    EU_TEAMARBEIT_LEVEL_CONFIG,
    PackOption,
    PowerSystem,
)
from tempo_calc.teamarbeit import apply_teamarbeit_level_config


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
        apply_teamarbeit_level_config(config)

    def publish_legacy_models(self) -> None:
        """Keep power_pack_optimizer / tests that still read models.* working."""
        models.power_systems.clear()
        models.power_systems.extend(self.power_systems)
        models.raw_power_systems.clear()
        models.raw_power_systems.extend(self.raw_power_systems)
        models.current_levels.clear()
        models.current_levels.update(self.current_levels)
        models.teamarbeit_roster.clear()
        models.teamarbeit_roster.update(self.teamarbeit_roster)
