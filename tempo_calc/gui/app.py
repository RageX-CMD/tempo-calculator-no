from __future__ import annotations

import queue
import threading
from threading import Event

from tempo_calc import __version__
from tempo_calc.data import (
    GEIST_LEVEL_LABELS,
    RED_GEIST_SPIRITS,
    _format_geist_level,
    _get_relevant_item_types,
    _parse_geist_level,
)
from tempo_calc.gui.theme import (
    CATEGORY_HINTS,
    UI_ACCENT,
    UI_ACCENT_BLUE,
    UI_BG,
    UI_BORDER,
    UI_FONT,
    UI_FONT_BASE,
    UI_FONT_LABEL,
    UI_FONT_SMALL,
    UI_FONT_TITLE,
    UI_INPUT_BG,
    UI_MUTED,
    UI_PANEL,
    UI_PANEL_ALT,
    UI_SIDEBAR,
    UI_SIDEBAR_ACTIVE,
    UI_TEXT,
    _get_system_gui_category,
)
from tempo_calc.gui.widgets import (
    _apply_dark_theme,
    _make_button,
    _make_card,
    _make_entry,
    _make_scrollable_area,
    _make_stat_card,
    _prompt_custom_pack_dialog,
    _set_entry_valid,
    filedialog,
    messagebox,
    scrolledtext,
    simpledialog,
    tk,
    ttk,
)
from tempo_calc.items import _item_display_name
from tempo_calc.models import OptimizerInput, PowerSystem, UpgradeSummary
from tempo_calc.beam import BEAM_WARN_ABOVE, clamp_beam_width
from tempo_calc.session import Session
from tempo_calc.optimizer import format_allocation_summary, optimize_pack_allocation
from tempo_calc.paths import DEFAULT_REGION_ID, LOG_DIR, logger
from tempo_calc.paths import _resource_dir
from tempo_calc.regions import (
    _load_region_registry,
    _profile_region_id,
    _region_db_path,
    _region_display_name,
    _region_has_data,
)
from tempo_calc.settings import _load_user_settings, _save_user_settings, _show_error, _upsert_custom_pack
from tempo_calc.targets import EXCLUDED_SYSTEMS
from tempo_calc.teamarbeit import (
        _format_teamarbeit_roster,
    _load_teamarbeit_roster_from_profile,
    _parse_teamarbeit_roster,
    _serialize_teamarbeit_roster,
)


def _max_level_for_system(system: PowerSystem) -> int:
    if system.name.startswith("geist_"):
        return 8
    if not system.levels:
        return 0
    return max(req.level for req in system.levels)


def _system_by_name(systems: list[PowerSystem], name: str) -> PowerSystem | None:
    return next((s for s in systems if s.name == name), None)


def build_gui(session: Session, initial_pack_inventory: dict[str, int]) -> str:
    """EN: Build and run the whole window. Returns "reload" if the region changed.

    DE: Baut das gesamte Fenster auf. Gibt "reload" zurück, wenn die Region gewechselt wurde.
    """
    if tk is None or scrolledtext is None:
        logger.error("Tkinter is not available. Please run the script with command-line arguments instead.")
        return "quit"
    return TempoOptimizerApp(session, initial_pack_inventory).run()


class TempoOptimizerApp:
    """Tkinter shell: one builder method per major page plus optimizer worker."""

    def __init__(self, session: Session, initial_pack_inventory: dict[str, int]) -> None:
        self.session = session
        self.initial_pack_inventory = self.initial_pack_inventory
        pack_type_options = self.session.pack_type_options
        self.button_box: dict[str, tk.Button] = {}
        self.close_action: dict[str, str] = {"mode": "quit"}

    def run(self) -> str:
        self._init_window_and_state()
        self.build_header()
        tk.Frame(self.root, bg=UI_ACCENT_BLUE, height=2).pack(fill=tk.X)
        self._init_body_and_navigation()
        self.build_level_pages()
        self.build_packs_page()
        self.build_result_page()
        self.build_footer()
        first = self.visible_categories[0] if self.visible_categories else "Packs & Inventory"
        self._select_page(first)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(50, self._poll_optimizer_queue)
        self.root.mainloop()
        return self.close_action["mode"]


    def _init_window_and_state(self) -> None:
        self.root = tk.Tk()
        self.root.title("Naruto Online Tempo Optimizer")
        self.root.minsize(960, 720)
        self.root.configure(bg=UI_BG)
        _apply_dark_theme(self.root)

        settings_data = _load_user_settings()
        saved_geometry = self.settings_data.get("window_geometry")
        if isinstance(saved_geometry, str) and saved_geometry.strip():
            try:
                self.root.geometry(saved_geometry.strip())
            except tk.TclError:
                self.root.geometry("1080x840")
        else:
            self.root.geometry("1080x840")

        icon_path = _resource_dir() / "assets" / "icon.png"
        if icon_path.is_file():
            try:
                self.root.iconphoto(True, tk.PhotoImage(file=str(icon_path)))
            except tk.TclError:
                logger.debug("Could not set window icon from %s", icon_path)
        beam_var = tk.StringVar(value=str(self.settings_data.get("beam_width", 500)))
        active_profile = tk.StringVar(value=self.settings_data.get("active_profile", "Default"))
        profiles = self.settings_data.get(
            "profiles",
            {"Default": {"levels": {}, "pack_inventory": {}, "item_inventory": {}, "region": DEFAULT_REGION_ID}},
        )
        region_registry = _load_region_registry()
        region_ids = [str(entry.get("id")) for entry in self.region_registry.get("regions", [])]
        region_names = {
            str(entry.get("id")): str(entry.get("name") or entry.get("id"))
            for entry in self.region_registry.get("regions", [])
        }
        loaded_region_id = _profile_region_id(self.profiles.get(self.active_profile.get(), {}))

        current_level_vars = {}
        pack_vars = {}
        item_vars = {}
        field_entries = {}
        teamarbeit_var = tk.StringVar(value="")
        self.teamarbeit_entry_ref = [None]
        self.region_name_to_id = {name: rid for rid, name in self.region_names.items()}
        region_var = tk.StringVar(
            value=self.region_names.get(
                _profile_region_id(self.profiles.get(self.active_profile.get(), {})),
                self.region_names.get(DEFAULT_REGION_ID, "Europe"),
            )
        )


    def build_header(self) -> None:
        header = tk.Frame(self.root, bg=UI_PANEL)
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

        self.region_cb = ttk.Combobox(
            header_right,
            textvariable=self.region_var,
            state="readonly",
            values=[self.region_names[rid] for rid in self.region_ids],
            width=14,
            style="Dark.TCombobox",
        )
        self.region_cb.pack(side=tk.LEFT, padx=(0, 16))
        self.region_cb.bind("<<ComboboxSelected>>", self._on_region_change)
        tk.Label(header_right, text="Profile", bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_LABEL).pack(side=tk.LEFT, padx=(0, 8))
        self.profile_cb = ttk.Combobox(
            header_right,
            textvariable=self.active_profile,
            state="readonly",
            values=list(self.profiles.keys()),
            width=18,
            style="Dark.TCombobox",
        )
        self.profile_cb.pack(side=tk.LEFT, padx=(0, 8))
        self.profile_cb.bind("<<ComboboxSelected>>", self._on_profile_change)
        _make_button(header_right, "New profile", self._new_profile).pack(side=tk.LEFT, padx=(0, 8))
        _make_button(header_right, "About", self._show_about).pack(side=tk.LEFT)



    def _init_body_and_navigation(self) -> None:
        self.body = tk.Frame(self.root, bg=UI_BG)
        self.body.pack(fill=tk.BOTH, expand=True)

        self.sidebar = tk.Frame(self.body, bg=UI_SIDEBAR, width=196)
        self.sidebar.pack(side=tk.LEFT, fill=tk.Y)
        self.sidebar.pack_propagate(False)
        tk.Label(
            self.sidebar, text="NAVIGATION", bg=UI_SIDEBAR, fg=UI_MUTED, font=(UI_FONT, 8, "bold"), anchor="w"
        ).pack(fill=tk.X, padx=16, pady=(18, 10))
        self.nav_frame = tk.Frame(self.sidebar, bg=UI_SIDEBAR)
        self.nav_frame.pack(fill=tk.X)
        region_dump = _region_db_path(self.loaded_region_id)
        data_source_line = region_dump.name if region_dump is not None else "no dump configured"
        sidebar_data_label = tk.Label(
            self.sidebar,
            text=(
                f"Region:\n{self.region_var.get()}\n\n"
                f"Tempo data:\n{data_source_line}\n\n"
                f"Logs in\n{LOG_DIR.name}/"
            ),
            bg=UI_SIDEBAR,
            fg="#5c718a",
            font=UI_FONT_SMALL,
            justify=tk.LEFT,
        )
        sidebar_data_label.pack(side=tk.BOTTOM, anchor="w", padx=16, pady=16)

        self.content = tk.Frame(self.body, bg=UI_BG)
        self.content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=16, pady=14)

        if not self.session.power_systems or not _region_has_data(self.loaded_region_id):
            empty_banner = tk.Frame(self.content, bg=UI_PANEL, highlightbackground=UI_BORDER, highlightthickness=1)
            empty_banner.pack(fill=tk.X, pady=(0, 10))
            tk.Label(
                empty_banner,
                text=(
                    f"No tempo or pack data for {_region_display_name(self.loaded_region_id)} yet.\n"
                    "Point regions.json at a per-region SQL dump (e.g. dbtempo_na.sql) or switch to Europe.\n"
                    "You can still edit self.profiles and inventory; optimization stays disabled until data exists."
                ),
                bg=UI_PANEL,
                fg=UI_MUTED,
                font=UI_FONT_SMALL,
                justify=tk.LEFT,
                anchor="w",
            ).pack(fill=tk.X, padx=14, pady=12)
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)

        self.pages: dict[str, tk.Frame] = {}
        self.nav_items: dict[str, tuple[tk.Frame, tk.Label]] = {}
        self.active_page = {"name": ""}

        category_order = ("Amulets", "Script Stones", "Teamwork", "Refine", "Mt. Myoboku", "Spirits", "Secret Scrolls")
        has_teamarbeit = any(s.name == "teamarbeit" for s in self.session.power_systems)
        visible_categories = tuple(
            category for category in category_order if category != "Teamwork" or has_teamarbeit
        )
        self.systems_by_category: dict[str, list[PowerSystem]] = {category: [] for category in category_order}
        for system in self.session.power_systems:
            if system.name == "teamarbeit" or system.name in EXCLUDED_SYSTEMS:
                continue
            category = _get_system_gui_category(system.name)
            if category in self.systems_by_category:
                self.systems_by_category[category].append(system)

        geist_order = {name: index for index, (name, _display) in enumerate(RED_GEIST_SPIRITS)}
        self.systems_by_category["Spirits"].sort(key=lambda system: geist_order.get(system.name, 999))

        self.prof_data = self.profiles.get(self.active_profile.get(), {"levels": {}, "pack_inventory": {}})

    def build_level_pages(self) -> None:
        for category in self.visible_categories:
            page = self._add_page(category)
            card_body = _make_card(page, category, CATEGORY_HINTS.get(category, ""))

            if category == "Teamwork":
                self.teamarbeit_var.set(_format_teamarbeit_roster(_load_teamarbeit_roster_from_profile(self.prof_data)))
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
                entry = _make_entry(teamarbeit_row, self.teamarbeit_var, 44)
                entry.pack(side=tk.LEFT)
                self.teamarbeit_entry_ref[0] = entry
                self.field_entries["teamarbeit"] = entry
                for note in (
                    "Format: level:step:count  (e.g. \"1:0:2, 3:5:1\" = 2 units at level 1 step 0, 1 unit at level 3 step 5)",
                    "Tempo only appears on certain steps (e.g. L1 step 4/9, L2 step 5/10, …).",
                ):
                    tk.Label(
                        card_body, text=note, bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_SMALL, anchor="w", justify=tk.LEFT
                    ).pack(anchor="w", pady=(8, 0))
                continue

            category_systems = self.systems_by_category[category]
            columns = 2 if len(category_systems) > 12 else 1
            rows_needed = -(-len(category_systems) // columns)
            host = _make_scrollable_area(card_body) if rows_needed > 13 else card_body
            for index, system in enumerate(category_systems):
                self._add_level_row(host, index // columns, (index % columns) * 2, system)
            for column in range(columns):
                host.grid_columnconfigure(column * 2 + 1, weight=1)


    def build_packs_page(self) -> None:
        packs_page = self._add_page("Packs & Inventory")
        packs_body = _make_card(
            packs_page,
            "Region packs",
            "Original packs stay unchanged. Custom packs are only extra types. Empty field = 0.",
        )
        pack_types = sorted(set(list(self.initial_pack_inventory.keys()) + list(self.pack_type_options.keys())))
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
            var = tk.StringVar(value=str(self.self.prof_data.get("pack_inventory", {}).get(pack_type, 0)))
            self.pack_vars[pack_type] = var
            pack_entry = _make_entry(packs_body, var, 8)
            pack_entry.grid(row=pack_row, column=1, sticky="w", pady=5)
            self.field_entries[f"pack:{pack_type}"] = pack_entry

        _make_button(packs_body, "Add pack", self._add_custom_pack_from_gui).grid(
            row=max(len(pack_types), 1), column=0, columnspan=2, sticky="w", pady=(10, 0)
        )
        packs_body.grid_columnconfigure(1, weight=1)

        item_types_for_gui = _get_relevant_item_types(list(self.session.power_systems))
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
            var = tk.StringVar(value=str(self.self.prof_data.get("item_inventory", {}).get(item_type, 0)))
            self.item_vars[item_type] = var
            item_entry = _make_entry(items_host, var, 8)
            item_entry.grid(row=item_row, column=1, sticky="w", pady=4)
            self.field_entries[f"item:{item_type}"] = item_entry
        items_host.grid_columnconfigure(1, weight=1)

        advanced_body = _make_card(
            packs_page,
            "Advanced",
            "Beam width limits how many intermediate states the optimizer keeps (higher = slower, sometimes better).",
        )
        tk.Label(
            advanced_body,
            text="Beam width",
            bg=UI_PANEL,
            fg=UI_MUTED,
            font=UI_FONT_LABEL,
            anchor="w",
            width=36,
        ).grid(row=0, column=0, sticky="w", padx=(2, 10), pady=5)
        beam_entry = _make_entry(advanced_body, self.beam_var, 8)
        beam_entry.grid(row=0, column=1, sticky="w", pady=5)
        self.field_entries["beam_width"] = beam_entry
        advanced_body.grid_columnconfigure(1, weight=1)


    def build_result_page(self) -> None:
        result_page = self._add_page("Result")

        stats_row = tk.Frame(result_page, bg=UI_BG)
        stats_row.pack(fill=tk.X, pady=(0, 12))
        self.stat_gain = _make_stat_card(stats_row, "Tempo gain", accent=True)
        self.stat_packs_total = _make_stat_card(stats_row, "Packs available")
        self.stat_packs_used = _make_stat_card(stats_row, "Packs used")
        self.stat_systems = _make_stat_card(stats_row, "Systems upgraded")

        result_body = _make_card(result_page, "Empfohlene Verteilung")
        self.output_box = scrolledtext.ScrolledText(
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
        self.output_box.vbar.configure(
            bg=UI_SIDEBAR_ACTIVE,
            activebackground=UI_ACCENT_BLUE,
            troughcolor=UI_PANEL_ALT,
            highlightthickness=0,
            bd=0,
            width=10,
            relief=tk.FLAT,
        )
        self.output_box.pack(fill=tk.BOTH, expand=True)

        export_row = tk.Frame(result_body, bg=UI_PANEL)
        export_row.pack(fill=tk.X, pady=(10, 0))
        self.btn_exp_md = _make_button(export_row, "Export Markdown", self._export_md)
        self.btn_exp_md.configure(state=tk.DISABLED)
        self.btn_exp_md.pack(side=tk.RIGHT)
        self.btn_exp_txt = _make_button(export_row, "Export TXT", self._export_txt)
        self.btn_exp_txt.configure(state=tk.DISABLED)
        self.btn_exp_txt.pack(side=tk.RIGHT, padx=(0, 8))
        self.btn_copy = _make_button(export_row, "Copy to clipboard", self._copy_result)
        self.btn_copy.configure(state=tk.DISABLED)
        self.btn_copy.pack(side=tk.RIGHT, padx=(0, 8))


    def build_footer(self) -> None:
        self.footer = tk.Frame(self.root, bg=UI_PANEL)
        self.footer.pack(fill=tk.X, side=tk.BOTTOM)
        self.progress_bar = ttk.Progressbar(
            self.footer, orient="horizontal", mode="indeterminate", style="Dark.Horizontal.TProgressbar"
        )

        self.footer_inner = tk.Frame(self.footer, bg=UI_PANEL)
        self.footer_inner.pack(fill=tk.X, padx=20, pady=14)
        self.status_dot = tk.Label(self.footer_inner, text="●", bg=UI_PANEL, fg=UI_MUTED, font=(UI_FONT, 11))
        self.status_dot.pack(side=tk.LEFT, padx=(0, 8))
        self.status_label = tk.Label(self.footer_inner, text="Ready", bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_BASE, anchor="w")
        self.status_label.pack(side=tk.LEFT)

        self.last_had_results = {"value": False}

        self.result_queue: queue.Queue = queue.Queue()
        self.cancel_event = Event()

        optimize_button = _make_button(self.footer_inner, "Optimize", self._run_optimization, primary=True)
        self.button_box["optimize"] = optimize_button
        optimize_button.pack(side=tk.RIGHT, padx=(8, 0))
        cancel_button = _make_button(self.footer_inner, "Cancel", self._cancel_optimization)
        self.button_box["cancel"] = cancel_button
        self.button_box["cancel"].config(state=tk.DISABLED)
        cancel_button.pack(side=tk.RIGHT)



    def _mark_field_valid(self, field_key: str, valid: bool) -> None:
        entry = self.field_entries.get(field_key)
        if entry is not None:
            _set_entry_valid(entry, valid)

    def _reset_field_validation(self) -> None:
        for entry in self.field_entries.values():
            _set_entry_valid(entry, True)

    def _collect_gui_settings(self) -> tuple[dict[str, int], dict[str, int], dict[str, int]]:
        """EN: Read all input fields; raises ValueError after reporting an invalid entry.

        DE: Liest alle Eingabefelder; löst ValueError aus, nachdem ein ungültiger Wert
        gemeldet wurde.
        """
        self._reset_field_validation()

        def _parse_int_value(value: str, field_name: str, field_key: str) -> int:
            """EN: Parse one field as a non-negative integer; empty means 0.

            DE: Liest ein Feld als nicht negative Ganzzahl; leer bedeutet 0.
            """
            value = str(value).strip()
            if value == "":
                return 0
            try:
                parsed = int(value)
                if parsed < 0:
                    raise ValueError
                return parsed
            except ValueError:
                self._mark_field_valid(field_key, False)
                _show_error(f"Please enter a valid non-negative integer for {field_name}.")
                raise

        gui_current_levels = {}
        for system_name, var in self.current_level_vars.items():
            if system_name.startswith("geist_"):
                try:
                    parsed = _parse_geist_level(var.get(), system_name)
                except ValueError as exc:
                    _show_error(str(exc))
                    raise
                parsed = min(parsed, 8)
                gui_current_levels[system_name] = parsed
                var.set(_format_geist_level(parsed))
            else:
                parsed = _parse_int_value(var.get(), system_name, system_name)
                system = _system_by_name(self.session.power_systems, system_name)
                if system is not None:
                    max_lvl = _max_level_for_system(system)
                    if max_lvl and parsed > max_lvl:
                        parsed = max_lvl
                        var.set(str(parsed))
                gui_current_levels[system_name] = parsed
        gui_pack_inventory = {
            pack_type: _parse_int_value(var.get(), pack_type, f"pack:{pack_type}")
            for pack_type, var in self.pack_vars.items()
        }
        gui_item_inventory = {
            item_type: _parse_int_value(var.get(), _item_display_name(item_type), f"item:{item_type}")
            for item_type, var in self.item_vars.items()
        }
        return gui_current_levels, gui_pack_inventory, gui_item_inventory

    def _collect_teamarbeit_roster(self) -> dict[tuple[int, int], int]:
        """EN: Parse the Teamarbeit input field and report a malformed entry.

        DE: Liest das Teamarbeit-Feld und meldet eine fehlerhafte Eingabe.
        """
        try:
            return _parse_teamarbeit_roster(
                self.teamarbeit_var.get(), level_nodes=self.session.teamarbeit_level_nodes()
            )
        except ValueError as exc:
            if self.teamarbeit_entry_ref[0] is not None:
                _set_entry_valid(self.teamarbeit_entry_ref[0], False)
            _show_error(f"Teamwork: {exc}")
            raise

    def _persist_gui_settings(self) -> None:
        """EN: Save the current inputs into the active profile; invalid input is skipped.

        DE: Speichert die aktuellen Eingaben im aktiven Profil; ungültige Eingaben werden
        übersprungen.
        """
        try:
            levels, packs, items = self._collect_gui_settings()
            roster = self._collect_teamarbeit_roster()
            prof_name = self.active_profile.get()
            previous = self.profiles.get(prof_name, {})
            region_id = self.region_name_to_id.get(self.region_var.get(), previous.get("region", DEFAULT_REGION_ID))
            self.profiles[prof_name] = {
                "levels": levels,
                "pack_inventory": packs,
                "item_inventory": items,
                "teamarbeit_roster": _serialize_teamarbeit_roster(roster),
                "region": region_id,
            }
            try:
                self.settings_data["beam_width"] = clamp_beam_width(int(str(self.beam_var.get()).strip() or "500"))
            except ValueError:
                self.settings_data["beam_width"] = clamp_beam_width(500)
            self.settings_data["profiles"] = self.profiles
            self.settings_data["active_profile"] = prof_name
            self.settings_data["window_geometry"] = self.root.geometry()
            _save_user_settings(self.settings_data)
        except ValueError:
            pass

    def _on_profile_change(self, *args):
        """EN: Switch self.profiles: save the old one, then load its values into all fields.

        DE: Wechselt das Profil: erst das alte sichern, dann die Werte in alle Felder laden.
        """
        self._persist_gui_settings() # Save current before switching
        prof = self.active_profile.get()
        p_data = self.profiles.get(prof, {"levels": {}, "pack_inventory": {}, "item_inventory": {}})
        new_region = _profile_region_id(p_data)
        if new_region != self.loaded_region_id:
            self.settings_data["active_profile"] = prof
            self.settings_data["profiles"] = self.profiles
            _save_user_settings(self.settings_data)
            self.close_action["mode"] = "reload"
            self.root.destroy()
            return
        for system in self.session.power_systems:
            if system.name in self.current_level_vars:
                stored_level = int(p_data.get("levels", {}).get(system.name, 0))
                if system.name.startswith("geist_"):
                    self.current_level_vars[system.name].set(_format_geist_level(stored_level))
                else:
                    self.current_level_vars[system.name].set(str(stored_level))
        for ptype in self.pack_vars:
            self.pack_vars[ptype].set(str(p_data.get("pack_inventory", {}).get(ptype, 0)))
        for item_type in self.item_vars:
            self.item_vars[item_type].set(str(p_data.get("item_inventory", {}).get(item_type, 0)))
        self.teamarbeit_var.set(_format_teamarbeit_roster(_load_teamarbeit_roster_from_profile(p_data, level_config=self.session.teamarbeit_level_config)))
        self.region_var.set(self.region_names.get(_profile_region_id(p_data), self.region_names.get(DEFAULT_REGION_ID, "Europe")))

    def _new_profile(self):
        """EN: Ask for a name and add an empty profile (all levels 0).

        DE: Fragt nach einem Namen und legt ein leeres Profil an (alle Level 0).
        """
        self._persist_gui_settings()
        name = simpledialog.askstring("New profile", "Name of the new profile:")
        if name and name not in self.profiles:
            self.profiles[name] = {
                "levels": {},
                "pack_inventory": {},
                "item_inventory": {},
                "teamarbeit_roster": {},
                "region": DEFAULT_REGION_ID,
            }
            self.profile_cb["values"] = list(self.profiles.keys())
            self.active_profile.set(name)
            self._on_profile_change()

    def _show_about(self) -> None:
        if messagebox is None:
            return
        messagebox.showinfo(
            "About Tempo Optimizer",
            f"Naruto Online tempo pack optimizer\nVersion {__version__}\n\n"
            "Open source · no telemetry · local data only.",
        )

    def _on_region_change(self, _event=None) -> None:
        """EN: Persist, warn, then reload the GUI with the region's data.

        DE: Speichert, warnt, und lädt die Oberfläche mit den Regionsdaten neu.
        """
        new_id = self.region_name_to_id.get(self.region_var.get(), DEFAULT_REGION_ID)
        old_id = _profile_region_id(self.profiles.get(self.active_profile.get(), {}))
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
                self.region_var.set(self.region_names.get(old_id, self.region_names.get(DEFAULT_REGION_ID, "Europe")))
                return
        self._persist_gui_settings()
        prof_name = self.active_profile.get()
        if prof_name in self.profiles:
            self.profiles[prof_name]["region"] = new_id
            self.settings_data["profiles"] = self.profiles
            _save_user_settings(self.settings_data)
        self.close_action["mode"] = "reload"
        self.root.destroy()

    def _select_page(self, name: str) -> None:
        """EN: Raise the given page and mark its self.sidebar entry as active.

        DE: Holt die angegebene Seite nach vorn und hebt ihren Eintrag in der
        Seitenleiste hervor.
        """
        for item_name, (strip, label) in self.nav_items.items():
            is_active = item_name == name
            strip.configure(bg=UI_ACCENT if is_active else UI_SIDEBAR)
            label.configure(
                bg=UI_SIDEBAR_ACTIVE if is_active else UI_SIDEBAR,
                fg=UI_TEXT if is_active else UI_MUTED,
                font=(UI_FONT, 10, "bold") if is_active else UI_FONT_BASE,
            )
        self.active_page["name"] = name
        self.pages[name].tkraise()

    def _add_page(self, name: str) -> tk.Frame:
        """EN: Create a page plus its self.sidebar entry and return the empty page frame.

        All self.pages share one grid cell; switching is done by raising one of them.

        DE: Erzeugt eine Seite samt Eintrag in der Seitenleiste und gibt den leeren
        Seitenrahmen zurück.

        Alle Seiten liegen in derselben Gitterzelle; gewechselt wird durch Nach-vorn-Holen.
        """
        page = tk.Frame(self.content, bg=UI_BG)
        page.grid(row=0, column=0, sticky="nsew")
        self.pages[name] = page

        row = tk.Frame(self.nav_frame, bg=UI_SIDEBAR)
        row.pack(fill=tk.X, pady=1)
        strip = tk.Frame(row, bg=UI_SIDEBAR, width=3)
        strip.pack(side=tk.LEFT, fill=tk.Y)
        label = tk.Label(
            row, text=name, bg=UI_SIDEBAR, fg=UI_MUTED, font=UI_FONT_BASE, anchor="w", padx=13, pady=9, cursor="hand2"
        )
        label.pack(side=tk.LEFT, fill=tk.X, expand=True)
        for widget in (row, label):
            widget.bind(
                "<Button-1>",
                lambda _event, page_name=name: self._select_page(page_name),  # type: ignore[misc]
            )

        def _on_enter(_event, page_name=name, target=label) -> None:
            """EN: Brighten an inactive self.sidebar entry on hover.

            DE: Hellt einen inaktiven Eintrag auf, wenn die Maus darüber fährt.
            """
            if self.active_page["name"] != page_name:
                target.configure(fg=UI_TEXT)

        def _on_leave(_event, page_name=name, target=label) -> None:
            """EN: Restore the muted colour when the pointer leaves.

            DE: Setzt die gedämpfte Farbe zurück, wenn der Zeiger den Eintrag verlässt.
            """
            if self.active_page["name"] != page_name:
                target.configure(fg=UI_MUTED)

        label.bind("<Enter>", _on_enter)
        label.bind("<Leave>", _on_leave)
        self.nav_items[name] = (strip, label)
        return page

    def _add_level_row(self, parent: tk.Widget, row: int, column: int, system: PowerSystem) -> None:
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
        stored_level = int(self.self.prof_data.get("levels", {}).get(system.name, 0))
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
            entry = _make_entry(parent, var, 8)
            entry.grid(row=row, column=column + 1, sticky="w", padx=(0, 22), pady=4)
            self.field_entries[system.name] = entry
        self.current_level_vars[system.name] = var

    def _add_custom_pack_from_gui(self) -> None:
        """EN: Save a user-defined pack type and reload so it appears in the list.

        DE: Speichert eine selbst definierte Paketart und lädt neu, damit sie in der Liste steht.
        """
        created = _prompt_custom_pack_dialog(self.root, reserved_names=list(self.pack_type_options.keys()))
        if not created:
            return
        pack_name, options = created
        try:
            _upsert_custom_pack(pack_name, options)
        except (OSError, ValueError) as exc:
            _show_error(str(exc))
            return
        self._persist_gui_settings()
        self.close_action["mode"] = "reload"
        self.root.destroy()

    def _export_md(self):
        """EN: Save the result text as a Markdown file.

        DE: Speichert den Ergebnistext als Markdown-Datei.
        """
        f = filedialog.asksaveasfilename(defaultextension=".md", filetypes=[("Markdown files", "*.md"), ("All files", "*.*")])
        if f:
            with open(f, "w", encoding="utf-8") as out:
                out.write(self.output_box.get("1.0", tk.END))

    def _export_txt(self):
        """EN: Save the result text as a plain text file.

        DE: Speichert den Ergebnistext als einfache Textdatei.
        """
        f = filedialog.asksaveasfilename(defaultextension=".txt", filetypes=[("Text files", "*.txt"), ("All files", "*.*")])
        if f:
            with open(f, "w", encoding="utf-8") as out:
                out.write(self.output_box.get("1.0", tk.END))

    def _copy_result(self) -> None:
        text = self.output_box.get("1.0", tk.END).strip()
        if not text:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self._set_status("Copied to clipboard", "#4cc38a")

    def _set_status(self, text: str, color: str = UI_MUTED) -> None:
        """EN: Update the self.footer status text and the colour of the dot in front of it.

        DE: Aktualisiert den Statustext in der Fußzeile und die Farbe des Punkts davor.
        """
        self.status_label.configure(text=text, fg=color)
        self.status_dot.configure(fg=color)

    def _show_results(self, 
        gui_pack_inventory: dict[str, int],
        optimal_allocation: dict[tuple[str, str], int],
        optimal_gain: float,
        optimal_summaries: dict[str, UpgradeSummary],
        inventory_used: dict[str, float] | None = None,
        optimization_meta=None,
    ) -> None:
        """EN: Show the finished result: KPI tiles, text output, exports, status.

        Runs on the GUI thread (posted via self.root.after) because Tk must not be touched from
        the worker thread.

        DE: Zeigt das fertige Ergebnis: Kennzahl-Kacheln, Textausgabe, Export, Status.

        Läuft im GUI-Thread (über self.root.after eingereiht), weil Tk nicht aus dem
        Hintergrund-Thread heraus angesprochen werden darf.
        """
        total_packs = sum(gui_pack_inventory.values())
        self.output_box.delete("1.0", tk.END)
        self.output_box.insert(
            tk.END,
            format_allocation_summary(
                optimal_allocation,
                optimal_summaries,
                optimal_gain,
                "Optimal Pack Allocation",
                total_packs,
                inventory_used,
                optimization_meta=optimization_meta,
            ),
        )
        self.output_box.insert(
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
                optimal_allocation,
                optimal_summaries,
                optimal_gain,
                "Optimal Pack Allocation",
                total_packs,
                inventory_used,
                optimization_meta=optimization_meta,
            ),
        )
        self.stat_gain.configure(text=f"{optimal_gain:.0f}")
        self.stat_packs_total.configure(text=str(total_packs))
        self.stat_packs_used.configure(text=str(sum(optimal_allocation.values())))
        self.stat_systems.configure(text=str(len(optimal_summaries)))
        self._set_status("Done", "#4cc38a")
        self.button_box["optimize"].config(state=tk.NORMAL)
        self.progress_bar.pack_forget()
        self.progress_bar.stop()
        self.btn_exp_md.config(state=tk.NORMAL)
        self.btn_exp_txt.config(state=tk.NORMAL)
        self.btn_copy.config(state=tk.NORMAL)
        self._select_page("Result")
        self.last_had_results["value"] = True

    def _set_idle(self, *, restore_exports: bool = True) -> None:
        self.button_box["optimize"].config(state=tk.NORMAL)
        self.button_box["cancel"].config(state=tk.DISABLED)
        self.progress_bar.pack_forget()
        self.progress_bar.stop()
        if restore_exports and self.last_had_results["value"]:
            self.btn_exp_md.config(state=tk.NORMAL)
            self.btn_exp_txt.config(state=tk.NORMAL)
            self.btn_copy.config(state=tk.NORMAL)

    def _poll_optimizer_queue(self) -> None:
        try:
            while True:
                msg = self.result_queue.get_nowait()
                kind = msg.get("kind")
                if kind == "progress":
                    self._set_status(msg["text"], UI_ACCENT)
                elif kind == "error":
                    self.output_box.delete("1.0", tk.END)
                    self.output_box.insert(tk.END, f"Unexpected error during optimization:\n{msg['text']}\n")
                    if messagebox is not None:
                        messagebox.showerror("Optimization error", msg["text"])
                    self._set_status("Error", "#e05561")
                    self.button_box["optimize"].config(state=tk.NORMAL)
                    self.button_box["cancel"].config(state=tk.DISABLED)
                    self.progress_bar.pack_forget()
                    self.progress_bar.stop()
                elif kind == "cancelled":
                    self._set_status("Cancelled", UI_MUTED)
                    self.button_box["optimize"].config(state=tk.NORMAL)
                    self.button_box["cancel"].config(state=tk.DISABLED)
                    self.progress_bar.pack_forget()
                    self.progress_bar.stop()
                elif kind == "done":
                    self._show_results(
                        msg["pack_inventory"],
                        msg["allocation"],
                        msg["gain"],
                        msg["summaries"],
                        msg["inventory_used"],
                        msg.get("optimization_meta"),
                    )
                    self.button_box["cancel"].config(state=tk.DISABLED)
        except queue.Empty:
            pass
        self.root.after(50, self._poll_optimizer_queue)

    def _run_optimization(self) -> None:
        """Validate the inputs, then start the optimization in a background thread."""
        self._set_status("Optimizing…", UI_ACCENT)
        self.button_box["optimize"].config(state=tk.DISABLED)
        self.button_box["cancel"].config(state=tk.NORMAL)
        self.btn_exp_md.config(state=tk.DISABLED)
        self.btn_exp_txt.config(state=tk.DISABLED)
        self.btn_copy.config(state=tk.DISABLED)

        try:
            gui_current_levels, gui_pack_inventory, gui_item_inventory = self._collect_gui_settings()
            gui_teamarbeit_roster = self._collect_teamarbeit_roster()
        except ValueError:
            logger.warning("Optimization aborted: invalid input values")
            self._set_status("Please fix invalid inputs.", "#e05561")
            self._set_idle()
            return

        self._persist_gui_settings()

        if not self.session.power_systems:
            logger.warning("Optimization aborted: no tempo data for this region")
            self._set_status("No tempo/pack data for this region yet.", "#e05561")
            self._set_idle()
            return

        if not any(count > 0 for count in gui_pack_inventory.values()) and not any(
            count > 0 for count in gui_item_inventory.values()
        ):
            logger.warning("Optimization aborted: no packs or items entered")
            self._select_page("Packs & Inventory")
            self._set_status("No packs and no inventory items entered.", "#e05561")
            self._set_idle()
            return

        logger.info("=" * 60)
        logger.info("Run requested from GUI (profile '%s')", self.active_profile.get())

        try:
            gui_beam = clamp_beam_width(int(str(self.beam_var.get()).strip() or "500"))
        except ValueError:
            gui_beam = clamp_beam_width(500)
        if gui_beam > BEAM_WARN_ABOVE and messagebox is not None:
            messagebox.showwarning(
                "Large beam width",
                f"Beam width {gui_beam} can be very slow. Values above {BEAM_WARN_ABOVE} are "
                "usually only needed for small searches.",
            )
        opt_input = OptimizerInput(
            systems=tuple(self.session.power_systems),
            current_levels=dict(gui_current_levels),
            roster=dict(gui_teamarbeit_roster),
            pack_inventory=dict(gui_pack_inventory),
            pack_options=self.pack_type_options,
            item_inventory=dict(gui_item_inventory),
            teamarbeit_costs=dict(self.session.teamarbeit_costs),
            teamarbeit_level_config=dict(self.session.teamarbeit_level_config),
            beam_width=gui_beam,
        )

        self._select_page("Result")
        self.progress_bar.pack(fill=tk.X, side=tk.TOP, before=self.footer_inner)
        self.progress_bar.start(15)
        self.cancel_event.clear()

        threading.Thread(
            target=self._optimizer_worker,
            args=(opt_input, gui_pack_inventory),
            name="optimizer",
            daemon=True,
        ).start()

    def _optimizer_worker(self, opt_input: OptimizerInput, gui_pack_inventory: dict[str, int]) -> None:
        def update_progress(msg: str) -> None:
            self.result_queue.put({"kind": "progress", "text": msg})

        try:
            optimal_allocation, optimal_gain, optimal_summaries, inventory_used, opt_meta = (
                optimize_pack_allocation(
                    optimizer_input=opt_input,
                    progress_callback=update_progress,
                    cancel_event=self.cancel_event,
                )
            )
        except Exception as exc:
            logger.exception("Optimization failed")
            self.result_queue.put({"kind": "error", "text": str(exc)})
            return

        if self.cancel_event.is_set():
            self.result_queue.put({"kind": "cancelled"})
            return
        if (
            not optimal_allocation
            and not optimal_summaries
            and not inventory_used
            and self.cancel_event.is_set()
        ):
            self.result_queue.put({"kind": "cancelled"})
            return

        self.result_queue.put(
            {
                "kind": "done",
                "pack_inventory": gui_pack_inventory,
                "allocation": optimal_allocation,
                "gain": optimal_gain,
                "summaries": optimal_summaries,
                "inventory_used": inventory_used,
                "optimization_meta": opt_meta,
            }
        )

    def _cancel_optimization(self) -> None:
        self.cancel_event.set()
        self._set_status("Cancelling…", UI_MUTED)

    def _on_close(self) -> None:
        """EN: Save the inputs before the window closes.

        DE: Sichert die Eingaben, bevor das Fenster geschlossen wird.
        """
        try:
            self.settings_data = _load_user_settings()
            self.settings_data["window_geometry"] = self.root.geometry()
            _save_user_settings(self.settings_data)
        except OSError:
            logger.exception("Could not save window geometry")
        self._persist_gui_settings()
        self.root.destroy()