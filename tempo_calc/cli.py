from __future__ import annotations

import argparse
import sys
from pathlib import Path

from tempo_calc import __version__
from tempo_calc.security import MYSQL_PASSWORD_ENV, redact_for_log, resolve_mysql_password

try:
    import mysql.connector as mysql_connector
except ImportError:
    mysql_connector = None

from tempo_calc.data import (
    _build_power_systems,
    _build_power_systems_from_mysql,
    _expand_schriftstein_systems,
    _load_from_sqlite,
)
from tempo_calc.gui import build_gui
from tempo_calc.items import (
    _item_display_name,
    _localize_pack_options,
    _localize_power_systems,
    _resolve_item_type,
    power_pack_type_options,
)
from tempo_calc.models import (
    DEFAULT_CURRENT_LEVELS,
    EU_TEAMARBEIT_LEVEL_CONFIG,
    OptimizerInput,
    PackOption,
    PowerSystem,
    power_pack_inventory,
)
from tempo_calc.optimizer import format_allocation_summary, optimize_pack_allocation
from tempo_calc.paths import _setup_logging, logger
from tempo_calc.regions import _profile_region_id, _region_db_path, _region_display_name
from tempo_calc.settings import (
    _load_custom_pack_definitions,
    _load_user_settings,
    _merge_pack_type_options,
    _migrate_schriftstein_levels,
    _parse_define_pack_spec,
    _parse_named_count,
    _print_known_items,
    _print_known_packs,
    _run_add_pack_wizard,
    _upsert_custom_pack,
)
from tempo_calc.beam import clamp_beam_width
from tempo_calc.session import Session
from tempo_calc.self_test import run_self_test
from tempo_calc.teamarbeit import _load_teamarbeit_roster_from_profile, load_teamarbeit_costs_from_bundled_csv, load_teamarbeit_step_config_from_csv

def parse_args() -> argparse.Namespace:
    """EN: Define and read the command line options.

    DE: Legt die Kommandozeilen-Optionen fest und liest sie ein.
    """
    parser = argparse.ArgumentParser(
        description="Optimize Naruto Online tempo pack selection for available Kampfkraft packs.",
    )
    parser.add_argument(
        "--version",
        action="version",
        version=f"%(prog)s {__version__}",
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
    parser.add_argument(
        "--mysql-password",
        type=str,
        default="",
        help=f"Deprecated: use {MYSQL_PASSWORD_ENV} or an interactive prompt instead",
    )
    parser.add_argument("--mysql-database", type=str, default="tempo_data", help="MySQL database name")
    parser.add_argument(
        "--verbose",
        action="store_true",
        help="Also print the detailed debug output that always goes into the log file",
    )
    parser.add_argument(
        "--beam",
        type=int,
        default=500,
        metavar="N",
        help="Beam-search width (default 500; raise for deeper search)",
    )
    parser.add_argument(
        "--describe",
        action="store_true",
        help="Print systems, items and pack types as JSON (for launchers), then exit",
    )
    parser.add_argument(
        "--json-in",
        metavar="FILE",
        default=None,
        help="Run one optimization from a JSON request ('-' = stdin) and print JSON, then exit",
    )
    parser.add_argument(
        "--json-out",
        metavar="FILE",
        default=None,
        help="With --json-in/--describe: write the JSON result here instead of stdout",
    )
    parser.add_argument(
        "--self-test",
        metavar="OUTFILE",
        dest="self_test",
        default=None,
        help="Load bundled data, run a tiny optimization, write the result to OUTFILE, then exit",
    )
    return parser.parse_args()


def main() -> None:
    """EN: Entry point: set up logging, load the data, then start the GUI or the CLI run.

    Without --kraft1/--kraft2/--pack/--item/--no-gui the GUI opens.

    DE: Einstiegspunkt: Logging einrichten, Daten laden, dann Oberfläche oder
    Kommandozeilenlauf starten.

    Ohne --kraft1/--kraft2/--pack/--item/--no-gui öffnet sich die Oberfläche.
    """
    args = parse_args()
    json_mode = bool(args.describe or args.json_in is not None)
    log_path = _setup_logging(verbose=args.verbose, console_stream=sys.stderr if json_mode else None)
    logger.debug("Arguments: %s", redact_for_log(vars(args)))

    if args.describe or args.json_in is not None:
        from tempo_calc.json_api import main_json

        raise SystemExit(main_json(args.json_in, args.json_out, args.describe, args.region))

    if args.self_test is not None:
        out_path = Path(args.self_test)
        try:
            run_self_test(out_path)
        except Exception as exc:
            logger.exception("Self-test failed: %s", exc)
            raise SystemExit(1) from exc
        logger.info("Self-test passed; wrote %s", out_path.resolve())
        raise SystemExit(0)

    mysql_password = resolve_mysql_password(args.mysql_password)
    mysql_config = {
        "host": args.mysql_host,
        "port": args.mysql_port,
        "user": args.mysql_user,
        "password": mysql_password,
        "database": args.mysql_database,
    }

    def _load_from_sources(
        region_id: str,
    ) -> tuple[list[PowerSystem], dict[str, list[PackOption]], dict[int, tuple[int, dict[int, float]]]]:
        """EN: Load systems and pack types for one region (or CSV/MySQL/override dump).

        DE: Lädt Systeme und Paketarten für eine Region (oder CSV/MySQL/expliziten Dump).
        """
        loaded_packs = dict(power_pack_type_options)
        loaded_systems: list[PowerSystem] = []
        if args.use_mysql:
            loaded_systems = _localize_power_systems(_build_power_systems_from_mysql(mysql_config))
            packs = _localize_pack_options(
                _merge_pack_type_options(loaded_packs, _load_custom_pack_definitions())
            )
            return loaded_systems, packs, dict(EU_TEAMARBEIT_LEVEL_CONFIG)
        if args.use_csv:
            loaded_systems = _localize_power_systems(_build_power_systems())
            packs = _localize_pack_options(
                _merge_pack_type_options(loaded_packs, _load_custom_pack_definitions())
            )
            return loaded_systems, packs, load_teamarbeit_step_config_from_csv()
        if args.db:
            db_path: Path | None = Path(args.db)
        else:
            db_path = _region_db_path(region_id)
        if db_path is None:
            logger.warning(
                "Region '%s' (%s) has no tempo/pack data yet",
                region_id,
                _region_display_name(region_id),
            )
            packs = _localize_pack_options(_merge_pack_type_options({}, _load_custom_pack_definitions()))
            return [], packs, dict(EU_TEAMARBEIT_LEVEL_CONFIG)
        loaded_systems, region_packs, teamarbeit_cfg = _load_from_sqlite(db_path)
        if region_packs:
            loaded_packs = region_packs
        loaded_packs = _localize_pack_options(
            _merge_pack_type_options(loaded_packs, _load_custom_pack_definitions())
        )
        return _localize_power_systems(loaded_systems), loaded_packs, teamarbeit_cfg

    settings_data = _load_user_settings()
    profiles = settings_data.get("profiles", {})
    active_profile_name = settings_data.get("active_profile", "Default")
    profile_data = profiles.get(active_profile_name, {})
    region_id = args.region or _profile_region_id(profile_data)

    def _apply_profile_and_data(region_id: str) -> tuple[Session, dict[str, int], dict[str, int]]:
        """EN: Reload systems for the region and apply the active profile inventories.

        DE: Lädt Systeme der Region neu und setzt Inventare aus dem aktiven Profil.
        """
        settings_now = _load_user_settings()
        profiles_now = settings_now.get("profiles", {})
        active_name = settings_now.get("active_profile", "Default")
        pdata = profiles_now.get(active_name, {})
        effective_region = args.region or _profile_region_id(pdata)
        if region_id:
            effective_region = region_id
        loaded_systems, loaded_packs, teamarbeit_cfg = _load_from_sources(effective_region)
        expanded = _expand_schriftstein_systems(loaded_systems)
        session = Session()
        session.power_systems = list(expanded)
        session.raw_power_systems = list(expanded)
        session.pack_type_options = dict(loaded_packs)
        logger.info("Region: %s (%s)", _region_display_name(effective_region), effective_region)
        logger.debug("Loaded %d tempo systems", len(session.power_systems))
        session.apply_teamarbeit_config(teamarbeit_cfg)
        session.teamarbeit_costs = load_teamarbeit_costs_from_bundled_csv()
        profile_levels = _migrate_schriftstein_levels({k: int(v) for k, v in pdata.get("levels", {}).items()})
        if profile_levels:
            session.current_levels = {**DEFAULT_CURRENT_LEVELS, **profile_levels}
        session.teamarbeit_roster = _load_teamarbeit_roster_from_profile(
            pdata, level_config=session.teamarbeit_level_config
        )
        pack_inventory = dict(power_pack_inventory)
        pack_inventory.update({k: int(v) for k, v in pdata.get("pack_inventory", {}).items()})
        for ptype in loaded_packs:
            pack_inventory.setdefault(ptype, 0)
        item_inventory = {k: int(v) for k, v in pdata.get("item_inventory", {}).items()}
        return session, pack_inventory, item_inventory

    session, pack_inventory, item_inventory = _apply_profile_and_data(region_id)
    pack_type_options = session.pack_type_options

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
        session, pack_inventory, item_inventory = _apply_profile_and_data(region_id)
        pack_type_options = session.pack_type_options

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
            session, pack_inventory, item_inventory = _apply_profile_and_data(region_id)
            pack_type_options = session.pack_type_options
            if args.kraft1 is not None:
                pack_inventory["Kampfkraft Paket"] = args.kraft1
            if args.kraft2 is not None:
                pack_inventory["Kampfkraft Paket 2"] = args.kraft2
            logger.info("Starting GUI (profile '%s', region '%s')", active_profile_name, region_id)
            try:
                action = build_gui(session, pack_inventory)
            finally:
                logger.info("GUI closed")
            if action != "reload":
                break
        return

    if not session.power_systems:
        logger.error("No tempo system data for region '%s'. Aborting.", region_id)
        return

    logger.info("Power Pack Optimization for Naruto Online Tempo Systems")
    logger.info("=" * 55)
    logger.info("Region: %s", _region_display_name(region_id))
    logger.info("Current tempo system levels:")
    for system in session.power_systems:
        logger.info("  - %s: Level %d", system.display_name, session.current_levels.get(system.name, 0))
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
        opt_in = OptimizerInput(
            systems=tuple(session.power_systems),
            current_levels=dict(session.current_levels),
            roster=dict(session.teamarbeit_roster),
            pack_inventory=dict(pack_inventory),
            pack_options=pack_type_options,
            item_inventory=dict(item_inventory),
            teamarbeit_costs=dict(session.teamarbeit_costs),
            teamarbeit_level_config=dict(session.teamarbeit_level_config),
            beam_width=clamp_beam_width(int(args.beam)),
        )
        optimal_allocation, optimal_gain, optimal_summaries, inventory_used, opt_meta = optimize_pack_allocation(
            optimizer_input=opt_in,
        )
    except Exception:
        logger.exception("Optimization failed")
        raise
    logger.info(
        format_allocation_summary(
            optimal_allocation,
            optimal_summaries,
            optimal_gain,
            "Optimal Pack Allocation",
            total_packs,
            inventory_used,
            optimization_meta=opt_meta,
        )
    )
    logger.info("")
    logger.info("Note: Loose inventory is spent first; remaining cost is covered by regional packs.")
    if log_path:
        logger.info("Log written to %s", log_path)


if __name__ == "__main__":
    main()
