from __future__ import annotations

from collections.abc import Sequence

from tempo_calc.models import PowerSystem, UpgradeSummary
from tempo_calc.teamarbeit import _teamarbeit_position_before


def _cumulative_cost(system: PowerSystem, from_level: int, to_level: int) -> dict[str, float]:
    """EN: Total item cost to go from `from_level` up to `to_level`.

    DE: Gesamte Item-Kosten für den Weg von `from_level` bis `to_level`.
    """
    cost: dict[str, float] = {}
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


def _pareto_prune[ParetoPayload](
    entries: list[tuple[dict[str, float], float, ParetoPayload]], item_types: Sequence[str]
) -> list[tuple[dict[str, float], float, ParetoPayload]]:
    """EN: Drop every (cost, gain, payload) entry that another entry beats on both cost and gain.

    Sorting by the cost vector guarantees a dominating entry is always seen before the
    entry it dominates, so each candidate only has to be checked against what was kept.

    DE: Entfernt jeden (Kosten, Gewinn, Nutzlast)-Eintrag, den ein anderer Eintrag sowohl
    bei den Kosten als auch beim Gewinn schlägt.

    Die Sortierung nach dem Kostenvektor stellt sicher, dass ein überlegener Eintrag immer
    vor dem unterlegenen gesehen wird; jeder Kandidat muss deshalb nur gegen die schon
    behaltenen Einträge geprüft werden.
    """

    def vec(cost: dict[str, float]) -> tuple[float, ...]:
        """EN: Cost dict as a fixed-order tuple, so entries can be compared directly.

        DE: Kosten-dict als Tupel in fester Reihenfolge, damit Einträge vergleichbar sind.
        """
        return tuple(cost.get(item, 0.0) for item in item_types)

    ordered = sorted(entries, key=lambda entry: (vec(entry[0]), -entry[1]))
    kept: list[tuple[tuple[float, ...], float, tuple[dict[str, float], float, ParetoPayload]]] = []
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
    schrift_systems: list[PowerSystem],
    amulette_system: PowerSystem,
    curr_schrift_levels: dict[str, int],
    curr_amulette_level: int,
) -> list[tuple[float, dict[str, float], dict[str, UpgradeSummary]]]:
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
    StoneUpgradeMeta = dict[str, tuple[int, dict[str, float], float]]
    frontier: list[tuple[dict[str, float], float, StoneUpgradeMeta]] = [({}, 0.0, {})]
    for system in schrift_systems:
        curr_level = curr_schrift_levels.get(system.name, 0)
        base_gain = _cumulative_gain(system, curr_level)
        stone_options: list[tuple[int | None, dict[str, float], float]] = [(None, {}, 0.0)]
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

        candidates: list[tuple[dict[str, float], float, StoneUpgradeMeta]] = []
        for cost, gain, upgrades in frontier:
            for end_level, stone_cost, stone_gain in stone_options:
                merged_cost = dict(cost)
                for item_type, count in stone_cost.items():
                    merged_cost[item_type] = merged_cost.get(item_type, 0.0) + count
                merged_upgrades: StoneUpgradeMeta = dict(upgrades)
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

    combinations: list[tuple[dict[str, float], float, dict[str, UpgradeSummary]]] = []
    for stone_cost, stone_gain, stone_upgrades in frontier:
        end_schrift_total = base_schrift_total + stone_gain

        for amulette_end in amulette_end_options:
            if not stone_upgrades and amulette_end == curr_amulette_level:
                continue

            a_cost = _cumulative_cost(amulette_system, curr_amulette_level, amulette_end)
            a_gain = amulette_cum_pct(amulette_end) / 100.0 * end_schrift_total - base_amulette_bonus

            combined_cost: dict[str, float] = dict(stone_cost)
            for item_type, count in a_cost.items():
                combined_cost[item_type] = combined_cost.get(item_type, 0.0) + count

            summaries: dict[str, UpgradeSummary] = {}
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
            # Also when the amulet keeps its level: its % bonus still grows with the stones,
            # and that tempo must be attributed (it used to be counted but in no summary).
            if amulette_end != curr_amulette_level or a_gain > 1e-9:
                summaries["amulette"] = UpgradeSummary(
                    amulette_system.display_name, curr_amulette_level, amulette_end, a_cost, a_gain
                )

            combinations.append((combined_cost, stone_gain + a_gain, summaries))

    joint_items = sorted(set(stone_items) | {item for cost, _gain, _s in combinations for item in cost})
    targets: list[tuple[float, dict[str, float], dict[str, UpgradeSummary]]] = [(0.0, {}, {})]
    for cost, gain, summaries in _pareto_prune(combinations, joint_items):
        targets.append((gain, cost, summaries))
    return targets


def _build_teamarbeit_targets(
    teamarbeit_system: PowerSystem,
    roster: dict[tuple[int, int], int],
    *,
    cost_per_node: dict[int, int] | None = None,
    level_config: dict[int, tuple[int, dict[int, float]]] | None = None,
) -> list[tuple[float, dict[str, float], UpgradeSummary | None]]:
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
    if cost_per_node is None or level_config is None:
        raise ValueError("teamarbeit_costs and teamarbeit_level_config are required")
    costs = cost_per_node
    config = level_config
    targets: list[tuple[float, dict[str, float], UpgradeSummary | None]] = [(0.0, {}, None)]
    total_units = sum(roster.values())
    if total_units <= 0:
        return targets

    cumulative_gain = 0.0
    cumulative_cost: dict[str, float] = {}
    for level in sorted(config):
        max_step, step_rewards = config[level]
        node_cost = costs.get(level, 0)
        if node_cost <= 0:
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
                cumulative_cost["training_potion"] = cumulative_cost.get("training_potion", 0.0) + node_cost
                summary = UpgradeSummary(
                    teamarbeit_system.display_name,
                    0,
                    0,
                    dict(cumulative_cost),
                    cumulative_gain,
                )
                targets.append((cumulative_gain, dict(cumulative_cost), summary))

    return targets


def _build_system_targets(
    system: PowerSystem, curr_lvl: int
) -> list[tuple[float, dict[str, float], UpgradeSummary | None]]:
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
    targets: list[tuple[float, dict[str, float], UpgradeSummary | None]] = [(0.0, {}, None)]
    if not remaining_levels:
        return targets

    local_items = sorted({item for req in remaining_levels for opt in req.cost_options for item in opt})
    n_local = len(local_items)

    def vec_key(cost: dict[str, float]) -> tuple[float, ...]:
        """EN: Cost dict -> tuple in fixed item order, usable as a set key.

        DE: Kosten-dict -> Tupel in fester Item-Reihenfolge, als Set-Schlüssel nutzbar.
        """
        return tuple(cost.get(item, 0.0) for item in local_items)

    def vec_to_dict(vec: tuple[float, ...]) -> dict[str, float]:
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
                for item_key, item_count in opt.items():
                    new_cost[item_key] = new_cost.get(item_key, 0.0) + item_count
                candidate_vecs.add(vec_key(new_cost))

        # Keep only the Pareto-minimal cost vectors (no vector that uses at least as
        # much of every item as another survives).
        candidates = list(candidate_vecs)
        pareto: list[tuple[float, ...]] = []
        for cost_vec in candidates:
            dominated = False
            for other in candidates:
                if other == cost_vec:
                    continue
                if all(a <= b for a, b in zip(other, cost_vec, strict=True)) and any(
                    a < b for a, b in zip(other, cost_vec, strict=True)
                ):
                    dominated = True
                    break
            if not dominated:
                pareto.append(cost_vec)
        frontier = set(pareto)

        for vec in frontier:
            cost_dict = vec_to_dict(vec)
            summary = UpgradeSummary(system.display_name, curr_lvl, req.level, cost_dict, cumulative_gain)
            targets.append((cumulative_gain, cost_dict, summary))

    return targets
# Legacy aggregate systems; individual geist_* / geheimrolle_* / schriftstein_* tracks replace them.
EXCLUDED_SYSTEMS = frozenset({"geheimrollen", "geister", "schriftsteine"})
