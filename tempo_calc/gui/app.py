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


_CATEGORY_ORDER = ("Charms", "Rune Stones", "Ninja Assists", "Refines", "Mt. Myoboku", "Summons", "Secret Scrolls")
_COLOR_OK = "#4cc38a"
_COLOR_ERROR = "#e05561"


class TempoOptimizerApp:
    """EN: The main window. One method per page/area; callbacks are methods, state lives on self.

    ``run()`` blocks in the Tk main loop and returns ``"quit"`` or ``"reload"`` (region or
    custom-pack change needs the data to be loaded again).

    DE: Das Hauptfenster. Eine Methode pro Seite/Bereich; Callbacks sind Methoden, der Zustand
    liegt auf ``self``. ``run()`` gibt ``"quit"`` oder ``"reload"`` zurück.
    """

    def __init__(self, session: Session, initial_pack_inventory: dict[str, int]) -> None:
        self.session = session
        self.initial_pack_inventory = initial_pack_inventory
        self.pack_type_options = session.pack_type_options
        self.close_action = "quit"

        self.root = tk.Tk()
        self.root.title("Naruto Online Tempo Optimizer")
        self.root.minsize(960, 720)
        self.root.configure(bg=UI_BG)
        _apply_dark_theme(self.root)

        self.settings_data = _load_user_settings()
        self._restore_geometry()
        self._set_icon()

        self.beam_var = tk.StringVar(value=str(self.settings_data.get("beam_width", 500)))
        self.active_profile = tk.StringVar(value=self.settings_data.get("active_profile", "Default"))
        self.profiles: dict[str, dict] = self.settings_data.get(
            "profiles",
            {"Default": {"levels": {}, "pack_inventory": {}, "item_inventory": {}, "region": DEFAULT_REGION_ID}},
        )
        registry = _load_region_registry()
        self.region_ids = [str(entry.get("id")) for entry in registry.get("regions", [])]
        self.region_names = {
            str(entry.get("id")): str(entry.get("name") or entry.get("id")) for entry in registry.get("regions", [])
        }
        self.region_name_to_id = {name: rid for rid, name in self.region_names.items()}
        self.loaded_region_id = _profile_region_id(self.profiles.get(self.active_profile.get(), {}))
        self.region_var = tk.StringVar(value=self._region_label(self.loaded_region_id))
        self.prof_data: dict = self.profiles.get(self.active_profile.get(), {"levels": {}, "pack_inventory": {}})
        # Profile whose values are currently in the fields. The profile combobox updates
        # ``active_profile`` *before* <<ComboboxSelected>> fires, so saving must target this
        # name, not ``active_profile.get()`` (that used to overwrite the newly chosen profile).
        self.fields_profile = self.active_profile.get()

        self.current_level_vars: dict[str, tk.StringVar] = {}
        self.pack_vars: dict[str, tk.StringVar] = {}
        self.item_vars: dict[str, tk.StringVar] = {}
        self.field_entries: dict[str, tk.Entry] = {}
        self.teamarbeit_var = tk.StringVar(value="")
        self.teamarbeit_entry: tk.Entry | None = None

        self.pages: dict[str, tk.Frame] = {}
        self.nav_items: dict[str, tuple[tk.Frame, tk.Label]] = {}
        self.active_page_name = ""
        self.last_had_results = False
        self.result_queue: queue.Queue = queue.Queue()
        self.cancel_event = Event()

        self._build_header()
        self._build_body()
        self._build_level_pages()
        self._build_packs_page()
        self._build_result_page()
        self._build_footer()

        self._select_page(self.visible_categories[0] if self.visible_categories else "Packs & Inventory")
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.after(50, self._poll_optimizer_queue)

    def run(self) -> str:
        self.root.mainloop()
        return self.close_action

    # ------------------------------------------------------------------ setup helpers

    def _restore_geometry(self) -> None:
        saved = self.settings_data.get("window_geometry")
        if isinstance(saved, str) and saved.strip():
            try:
                self.root.geometry(saved.strip())
                return
            except tk.TclError:
                pass
        self.root.geometry("1080x840")

    def _set_icon(self) -> None:
        icon_path = _resource_dir() / "assets" / "icon.png"
        if icon_path.is_file():
            try:
                self.root.iconphoto(True, tk.PhotoImage(file=str(icon_path)))
            except tk.TclError:
                logger.debug("Could not set window icon from %s", icon_path)

    def _region_label(self, region_id: str) -> str:
        return self.region_names.get(region_id, self.region_names.get(DEFAULT_REGION_ID, "Europe"))

    def _reload(self) -> None:
        self.close_action = "reload"
        self.root.destroy()

    # ------------------------------------------------------------------ input handling

    def _mark_field_valid(self, field_key: str, valid: bool) -> None:
        entry = self.field_entries.get(field_key)
        if entry is not None:
            _set_entry_valid(entry, valid)

    def _reset_field_validation(self) -> None:
        for entry in self.field_entries.values():
            _set_entry_valid(entry, True)

    def _parse_int_field(self, value: str, field_name: str, field_key: str) -> int:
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

    def _collect_gui_settings(self) -> tuple[dict[str, int], dict[str, int], dict[str, int]]:
        """EN: Read all input fields; raises ValueError after reporting an invalid entry.

        DE: Liest alle Eingabefelder; löst ValueError aus, nachdem ein ungültiger Wert
        gemeldet wurde.
        """
        self._reset_field_validation()
        levels: dict[str, int] = {}
        for system_name, var in self.current_level_vars.items():
            if system_name.startswith("geist_"):
                try:
                    parsed = _parse_geist_level(var.get(), system_name)
                except ValueError as exc:
                    _show_error(str(exc))
                    raise
                parsed = min(parsed, 8)
                levels[system_name] = parsed
                var.set(_format_geist_level(parsed))
            else:
                parsed = self._parse_int_field(var.get(), system_name, system_name)
                system = _system_by_name(self.session.power_systems, system_name)
                if system is not None:
                    max_lvl = _max_level_for_system(system)
                    if max_lvl and parsed > max_lvl:
                        parsed = max_lvl
                        var.set(str(parsed))
                levels[system_name] = parsed
        packs = {
            pack_type: self._parse_int_field(var.get(), pack_type, f"pack:{pack_type}")
            for pack_type, var in self.pack_vars.items()
        }
        items = {
            item_type: self._parse_int_field(var.get(), _item_display_name(item_type), f"item:{item_type}")
            for item_type, var in self.item_vars.items()
        }
        return levels, packs, items

    def _collect_teamarbeit_roster(self) -> dict[tuple[int, int], int]:
        """EN: Parse the Teamarbeit input field and report a malformed entry.

        DE: Liest das Teamarbeit-Feld und meldet eine fehlerhafte Eingabe.
        """
        try:
            return _parse_teamarbeit_roster(
                self.teamarbeit_var.get(), level_nodes=self.session.teamarbeit_level_nodes()
            )
        except ValueError as exc:
            if self.teamarbeit_entry is not None:
                _set_entry_valid(self.teamarbeit_entry, False)
            _show_error(f"Ninja Assists: {exc}")
            raise

    def _beam_width_from_field(self) -> int:
        try:
            return clamp_beam_width(int(str(self.beam_var.get()).strip() or "500"))
        except ValueError:
            return clamp_beam_width(500)

    def _persist_gui_settings(self) -> None:
        """EN: Save the current inputs into the active profile; invalid input is skipped.

        DE: Speichert die aktuellen Eingaben im aktiven Profil; ungültige Eingaben werden
        übersprungen.
        """
        try:
            levels, packs, items = self._collect_gui_settings()
            roster = self._collect_teamarbeit_roster()
        except ValueError:
            return
        prof_name = self.fields_profile
        previous = self.profiles.get(prof_name, {})
        region_id = self.region_name_to_id.get(self.region_var.get(), previous.get("region", DEFAULT_REGION_ID))
        self.profiles[prof_name] = {
            "levels": levels,
            "pack_inventory": packs,
            "item_inventory": items,
            "teamarbeit_roster": _serialize_teamarbeit_roster(roster),
            "region": region_id,
        }
        self.settings_data["beam_width"] = self._beam_width_from_field()
        self.settings_data["profiles"] = self.profiles
        self.settings_data["active_profile"] = self.active_profile.get()
        self.settings_data["window_geometry"] = self.root.geometry()
        _save_user_settings(self.settings_data)

    # ------------------------------------------------------------------ profile / region

    def _on_profile_change(self, *_args) -> None:
        """EN: Switch profiles: save the old one, then load its values into all fields.

        DE: Wechselt das Profil: erst das alte sichern, dann die Werte in alle Felder laden.
        """
        self._persist_gui_settings()
        prof = self.active_profile.get()
        p_data = self.profiles.get(prof, {"levels": {}, "pack_inventory": {}, "item_inventory": {}})
        if _profile_region_id(p_data) != self.loaded_region_id:
            self.settings_data["active_profile"] = prof
            self.settings_data["profiles"] = self.profiles
            _save_user_settings(self.settings_data)
            self._reload()
            return
        for system in self.session.power_systems:
            if system.name in self.current_level_vars:
                stored_level = int(p_data.get("levels", {}).get(system.name, 0))
                if system.name.startswith("geist_"):
                    self.current_level_vars[system.name].set(_format_geist_level(stored_level))
                else:
                    self.current_level_vars[system.name].set(str(stored_level))
        for ptype, var in self.pack_vars.items():
            var.set(str(p_data.get("pack_inventory", {}).get(ptype, 0)))
        for item_type, var in self.item_vars.items():
            var.set(str(p_data.get("item_inventory", {}).get(item_type, 0)))
        self.teamarbeit_var.set(self._profile_roster_text(p_data))
        self.region_var.set(self._region_label(_profile_region_id(p_data)))
        self.fields_profile = prof

    def _profile_roster_text(self, profile_data: dict) -> str:
        return _format_teamarbeit_roster(
            _load_teamarbeit_roster_from_profile(profile_data, level_config=self.session.teamarbeit_level_config)
        )

    def _new_profile(self) -> None:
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
                self.region_var.set(self._region_label(old_id))
                return
        self._persist_gui_settings()
        prof_name = self.active_profile.get()
        if prof_name in self.profiles:
            self.profiles[prof_name]["region"] = new_id
            self.settings_data["profiles"] = self.profiles
            _save_user_settings(self.settings_data)
        self._reload()

    def _show_about(self) -> None:
        if messagebox is None:
            return
        messagebox.showinfo(
            "About Tempo Optimizer",
            f"Naruto Online tempo pack optimizer\nVersion {__version__}\n\n"
            "Open source · no telemetry · local data only.",
        )

    # ------------------------------------------------------------------ layout: header / body

    def _build_header(self) -> None:
        header = tk.Frame(self.root, bg=UI_PANEL)
        header.pack(fill=tk.X)

        header_left = tk.Frame(header, bg=UI_PANEL)
        header_left.pack(side=tk.LEFT, padx=20, pady=(14, 12))
        tk.Label(header_left, text="Tempo Optimizer", bg=UI_PANEL, fg=UI_TEXT, font=UI_FONT_TITLE, anchor="w").pack(
            anchor="w"
        )
        for line in ("Naruto Online · Tempo planner (packs + inventory)", "Regions have different packs and tempo data."):
            tk.Label(header_left, text=line, bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_SMALL, anchor="w").pack(anchor="w")

        header_right = tk.Frame(header, bg=UI_PANEL)
        header_right.pack(side=tk.RIGHT, padx=20, pady=16)
        tk.Label(header_right, text="Region", bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_LABEL).pack(
            side=tk.LEFT, padx=(0, 8)
        )
        region_cb = ttk.Combobox(
            header_right,
            textvariable=self.region_var,
            state="readonly",
            values=[self.region_names[rid] for rid in self.region_ids],
            width=14,
            style="Dark.TCombobox",
        )
        region_cb.pack(side=tk.LEFT, padx=(0, 16))
        region_cb.bind("<<ComboboxSelected>>", self._on_region_change)
        tk.Label(header_right, text="Profile", bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_LABEL).pack(
            side=tk.LEFT, padx=(0, 8)
        )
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

        tk.Frame(self.root, bg=UI_ACCENT_BLUE, height=2).pack(fill=tk.X)

    def _build_body(self) -> None:
        body = tk.Frame(self.root, bg=UI_BG)
        body.pack(fill=tk.BOTH, expand=True)

        sidebar = tk.Frame(body, bg=UI_SIDEBAR, width=196)
        sidebar.pack(side=tk.LEFT, fill=tk.Y)
        sidebar.pack_propagate(False)
        tk.Label(
            sidebar, text="NAVIGATION", bg=UI_SIDEBAR, fg=UI_MUTED, font=(UI_FONT, 8, "bold"), anchor="w"
        ).pack(fill=tk.X, padx=16, pady=(18, 10))
        self.nav_frame = tk.Frame(sidebar, bg=UI_SIDEBAR)
        self.nav_frame.pack(fill=tk.X)
        region_dump = _region_db_path(self.loaded_region_id)
        data_source_line = region_dump.name if region_dump is not None else "no dump configured"
        tk.Label(
            sidebar,
            text=(
                f"Region:\n{self.region_var.get()}\n\n"
                f"Tempo data:\n{data_source_line}\n\n"
                f"Logs in\n{LOG_DIR.name}/"
            ),
            bg=UI_SIDEBAR,
            fg="#5c718a",
            font=UI_FONT_SMALL,
            justify=tk.LEFT,
        ).pack(side=tk.BOTTOM, anchor="w", padx=16, pady=16)

        self.content = tk.Frame(body, bg=UI_BG)
        self.content.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=16, pady=14)

        if not self.session.power_systems or not _region_has_data(self.loaded_region_id):
            empty_banner = tk.Frame(self.content, bg=UI_PANEL, highlightbackground=UI_BORDER, highlightthickness=1)
            empty_banner.pack(fill=tk.X, pady=(0, 10))
            tk.Label(
                empty_banner,
                text=(
                    f"No tempo or pack data for {_region_display_name(self.loaded_region_id)} yet.\n"
                    "Point regions.json at a per-region SQL dump (e.g. dbtempo_na.sql) or switch to Europe.\n"
                    "You can still edit profiles and inventory; optimization stays disabled until data exists."
                ),
                bg=UI_PANEL,
                fg=UI_MUTED,
                font=UI_FONT_SMALL,
                justify=tk.LEFT,
                anchor="w",
            ).pack(fill=tk.X, padx=14, pady=12)
        self.content.grid_rowconfigure(0, weight=1)
        self.content.grid_columnconfigure(0, weight=1)

    # ------------------------------------------------------------------ navigation

    def _select_page(self, name: str) -> None:
        """EN: Raise the given page and mark its sidebar entry as active.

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
        self.active_page_name = name
        self.pages[name].tkraise()

    def _add_page(self, name: str) -> tk.Frame:
        """EN: Create a page plus its sidebar entry and return the empty page frame.

        All pages share one grid cell; switching is done by raising one of them.

        DE: Erzeugt eine Seite samt Eintrag in der Seitenleiste und gibt den leeren
        Seitenrahmen zurück. Alle Seiten liegen in derselben Gitterzelle.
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
            widget.bind("<Button-1>", lambda _event, page_name=name: self._select_page(page_name))  # type: ignore[misc]

        def _on_enter(_event, page_name: str = name, target: tk.Label = label) -> None:
            self._hover(page_name, target, UI_TEXT)

        def _on_leave(_event, page_name: str = name, target: tk.Label = label) -> None:
            self._hover(page_name, target, UI_MUTED)

        label.bind("<Enter>", _on_enter)
        label.bind("<Leave>", _on_leave)
        self.nav_items[name] = (strip, label)
        return page

    def _hover(self, page_name: str, target: tk.Label, color: str) -> None:
        """EN: Brighten / restore an inactive sidebar entry on hover. DE: Hover-Effekt der Seitenleiste."""
        if self.active_page_name != page_name:
            target.configure(fg=color)

    # ------------------------------------------------------------------ pages

    def _build_level_pages(self) -> None:
        has_teamarbeit = any(s.name == "teamarbeit" for s in self.session.power_systems)
        self.visible_categories = tuple(c for c in _CATEGORY_ORDER if c != "Ninja Assists" or has_teamarbeit)
        systems_by_category: dict[str, list[PowerSystem]] = {c: [] for c in _CATEGORY_ORDER}
        for system in self.session.power_systems:
            if system.name == "teamarbeit" or system.name in EXCLUDED_SYSTEMS:
                continue
            category = _get_system_gui_category(system.name)
            if category in systems_by_category:
                systems_by_category[category].append(system)
        geist_order = {name: index for index, (name, _display) in enumerate(RED_GEIST_SPIRITS)}
        systems_by_category["Summons"].sort(key=lambda system: geist_order.get(system.name, 999))

        for category in self.visible_categories:
            page = self._add_page(category)
            card_body = _make_card(page, category, CATEGORY_HINTS.get(category, ""))
            if category == "Ninja Assists":
                self._build_teamwork_card(card_body)
                continue
            category_systems = systems_by_category[category]
            columns = 2 if len(category_systems) > 12 else 1
            rows_needed = -(-len(category_systems) // columns)
            host = _make_scrollable_area(card_body) if rows_needed > 13 else card_body
            for index, system in enumerate(category_systems):
                self._add_level_row(host, index // columns, (index % columns) * 2, system)
            for column in range(columns):
                host.grid_columnconfigure(column * 2 + 1, weight=1)

    def _build_teamwork_card(self, card_body: tk.Frame) -> None:
        self.teamarbeit_var.set(self._profile_roster_text(self.prof_data))
        tk.Label(
            card_body,
            text="Several Ninja Assists units (level + last completed step):",
            bg=UI_PANEL,
            fg=UI_TEXT,
            font=UI_FONT_LABEL,
            anchor="w",
        ).pack(anchor="w", pady=(0, 8))
        teamarbeit_row = tk.Frame(card_body, bg=UI_PANEL)
        teamarbeit_row.pack(anchor="w", fill=tk.X)
        tk.Label(
            teamarbeit_row, text="Units", bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_LABEL, anchor="w", width=12
        ).pack(side=tk.LEFT)
        entry = _make_entry(teamarbeit_row, self.teamarbeit_var, 44)
        entry.pack(side=tk.LEFT)
        self.teamarbeit_entry = entry
        self.field_entries["teamarbeit"] = entry
        for note in (
            "Format: level:step:count  (e.g. \"1:0:2, 3:5:1\" = 2 units at level 1 step 0, 1 unit at level 3 step 5)",
            "Tempo only appears on certain steps (e.g. L1 step 4/9, L2 step 5/10, …).",
        ):
            tk.Label(
                card_body, text=note, bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_SMALL, anchor="w", justify=tk.LEFT
            ).pack(anchor="w", pady=(8, 0))

    def _add_level_row(self, parent: tk.Widget, row: int, column: int, system: PowerSystem) -> None:
        """EN: Add one "name + level" input row and register its variable.

        Summons get a dropdown because their levels are named stages; everything else a
        plain number field.

        DE: Fügt eine Eingabezeile "Name + Level" hinzu und merkt sich deren Variable.
        Geister bekommen ein Auswahlfeld, alles andere ein Zahlenfeld.
        """
        tk.Label(
            parent, text=system.display_name, bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_LABEL, anchor="w", width=30
        ).grid(row=row, column=column, sticky="w", padx=(2, 10), pady=4)
        stored_level = int(self.prof_data.get("levels", {}).get(system.name, 0))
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

    def _labeled_int_field(
        self, parent: tk.Widget, row: int, label: str, var: tk.StringVar, field_key: str, pady: int
    ) -> None:
        tk.Label(parent, text=label, bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_LABEL, anchor="w", width=36).grid(
            row=row, column=0, sticky="w", padx=(2, 10), pady=pady
        )
        entry = _make_entry(parent, var, 8)
        entry.grid(row=row, column=1, sticky="w", pady=pady)
        self.field_entries[field_key] = entry

    def _build_packs_page(self) -> None:
        packs_page = self._add_page("Packs & Inventory")
        packs_body = _make_card(
            packs_page,
            "Region packs",
            "Original packs stay unchanged. Custom packs are only extra types. Empty field = 0.",
        )
        pack_types = sorted(set(self.initial_pack_inventory) | set(self.pack_type_options))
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
            var = tk.StringVar(value=str(self.prof_data.get("pack_inventory", {}).get(pack_type, 0)))
            self.pack_vars[pack_type] = var
            self._labeled_int_field(packs_body, pack_row, pack_type, var, f"pack:{pack_type}", 5)
        _make_button(packs_body, "Add pack", self._add_custom_pack_from_gui).grid(
            row=max(len(pack_types), 1), column=0, columnspan=2, sticky="w", pady=(10, 0)
        )
        packs_body.grid_columnconfigure(1, weight=1)

        item_types = _get_relevant_item_types(list(self.session.power_systems))
        items_body = _make_card(
            packs_page,
            "Item inventory",
            "Loose items from inventory. The optimizer spends them first; packs cover the rest.",
        )
        items_host = _make_scrollable_area(items_body) if len(item_types) > 12 else items_body
        if not item_types:
            tk.Label(
                items_host,
                text="No item costs loaded (region without tempo data).",
                bg=UI_PANEL,
                fg=UI_MUTED,
                font=UI_FONT_SMALL,
                anchor="w",
            ).grid(row=0, column=0, sticky="w", pady=5)
        for item_row, item_type in enumerate(item_types):
            var = tk.StringVar(value=str(self.prof_data.get("item_inventory", {}).get(item_type, 0)))
            self.item_vars[item_type] = var
            self._labeled_int_field(items_host, item_row, _item_display_name(item_type), var, f"item:{item_type}", 4)
        items_host.grid_columnconfigure(1, weight=1)

        advanced_body = _make_card(
            packs_page,
            "Advanced",
            "Beam width limits how many intermediate states the optimizer keeps (higher = slower, sometimes better).",
        )
        self._labeled_int_field(advanced_body, 0, "Beam width", self.beam_var, "beam_width", 5)
        advanced_body.grid_columnconfigure(1, weight=1)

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
        self._reload()

    def _build_result_page(self) -> None:
        result_page = self._add_page("Result")
        stats_row = tk.Frame(result_page, bg=UI_BG)
        stats_row.pack(fill=tk.X, pady=(0, 12))
        self.stat_gain = _make_stat_card(stats_row, "Tempo gain", accent=True)
        self.stat_packs_total = _make_stat_card(stats_row, "Packs available")
        self.stat_packs_used = _make_stat_card(stats_row, "Packs used")
        self.stat_systems = _make_stat_card(stats_row, "Systems upgraded")

        result_body = _make_card(result_page, "Recommended allocation")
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
        self.btn_exp_md.pack(side=tk.RIGHT)
        self.btn_exp_txt = _make_button(export_row, "Export TXT", self._export_txt)
        self.btn_exp_txt.pack(side=tk.RIGHT, padx=(0, 8))
        self.btn_copy = _make_button(export_row, "Copy to clipboard", self._copy_result)
        self.btn_copy.pack(side=tk.RIGHT, padx=(0, 8))
        self._set_exports_enabled(False)

    def _build_footer(self) -> None:
        footer = tk.Frame(self.root, bg=UI_PANEL)
        footer.pack(fill=tk.X, side=tk.BOTTOM)
        self.progress_bar = ttk.Progressbar(
            footer, orient="horizontal", mode="indeterminate", style="Dark.Horizontal.TProgressbar"
        )
        self.footer_inner = tk.Frame(footer, bg=UI_PANEL)
        self.footer_inner.pack(fill=tk.X, padx=20, pady=14)
        self.status_dot = tk.Label(self.footer_inner, text="●", bg=UI_PANEL, fg=UI_MUTED, font=(UI_FONT, 11))
        self.status_dot.pack(side=tk.LEFT, padx=(0, 8))
        self.status_label = tk.Label(
            self.footer_inner, text="Ready", bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_BASE, anchor="w"
        )
        self.status_label.pack(side=tk.LEFT)

        self.optimize_button = _make_button(self.footer_inner, "Optimize", self._run_optimization, primary=True)
        self.optimize_button.pack(side=tk.RIGHT, padx=(8, 0))
        self.cancel_button = _make_button(self.footer_inner, "Cancel", self._cancel_optimization)
        self.cancel_button.config(state=tk.DISABLED)
        self.cancel_button.pack(side=tk.RIGHT)

    # ------------------------------------------------------------------ result / export

    def _result_text(self) -> str:
        return self.output_box.get("1.0", tk.END)

    def _export(self, extension: str, label: str) -> None:
        path = filedialog.asksaveasfilename(
            defaultextension=extension, filetypes=[(label, f"*{extension}"), ("All files", "*.*")]
        )
        if path:
            with open(path, "w", encoding="utf-8") as out:
                out.write(self._result_text())

    def _export_md(self) -> None:
        """EN: Save the result text as a Markdown file. DE: Ergebnis als Markdown speichern."""
        self._export(".md", "Markdown files")

    def _export_txt(self) -> None:
        """EN: Save the result text as a plain text file. DE: Ergebnis als Textdatei speichern."""
        self._export(".txt", "Text files")

    def _copy_result(self) -> None:
        text = self._result_text().strip()
        if not text:
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self._set_status("Copied to clipboard", _COLOR_OK)

    def _set_exports_enabled(self, enabled: bool) -> None:
        for button in (self.btn_exp_md, self.btn_exp_txt, self.btn_copy):
            if enabled:
                button.config(state=tk.NORMAL)
            else:
                button.config(state=tk.DISABLED)

    def _set_status(self, text: str, color: str = UI_MUTED) -> None:
        """EN: Update the footer status text and the colour of the dot in front of it.

        DE: Aktualisiert den Statustext in der Fußzeile und die Farbe des Punkts davor.
        """
        self.status_label.configure(text=text, fg=color)
        self.status_dot.configure(fg=color)

    def _show_results(
        self,
        gui_pack_inventory: dict[str, int],
        optimal_allocation: dict[tuple[str, str], int],
        optimal_gain: float,
        optimal_summaries: dict[str, UpgradeSummary],
        inventory_used: dict[str, float] | None = None,
        optimization_meta=None,
    ) -> None:
        """EN: Show the finished result: KPI tiles, text output, exports, status.

        Runs on the GUI thread (posted via the result queue) because Tk must not be touched
        from the worker thread.

        DE: Zeigt das fertige Ergebnis: Kennzahl-Kacheln, Textausgabe, Export, Status. Läuft im
        GUI-Thread, weil Tk nicht aus dem Hintergrund-Thread angesprochen werden darf.
        """
        total_packs = sum(gui_pack_inventory.values())
        summary_text = format_allocation_summary(
            optimal_allocation,
            optimal_summaries,
            optimal_gain,
            "Optimal Pack Allocation",
            total_packs,
            inventory_used,
            optimization_meta=optimization_meta,
        )
        self.output_box.delete("1.0", tk.END)
        self.output_box.insert(tk.END, summary_text)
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
        logger.debug("Result detail:\n%s", summary_text)
        self.stat_gain.configure(text=f"{optimal_gain:.0f}")
        self.stat_packs_total.configure(text=str(total_packs))
        self.stat_packs_used.configure(text=str(sum(optimal_allocation.values())))
        self.stat_systems.configure(text=str(len(optimal_summaries)))
        self.last_had_results = True
        self._set_status("Done", _COLOR_OK)
        self._set_idle()
        self._select_page("Result")

    # ------------------------------------------------------------------ optimization run

    def _set_idle(self, *, restore_exports: bool = True) -> None:
        self.optimize_button.config(state=tk.NORMAL)
        self.cancel_button.config(state=tk.DISABLED)
        self.progress_bar.pack_forget()
        self.progress_bar.stop()
        if restore_exports and self.last_had_results:
            self._set_exports_enabled(True)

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
                    self._set_status("Error", _COLOR_ERROR)
                    self._set_idle()
                elif kind == "cancelled":
                    self._set_status("Cancelled", UI_MUTED)
                    self._set_idle()
                elif kind == "done":
                    self._show_results(
                        msg["pack_inventory"],
                        msg["allocation"],
                        msg["gain"],
                        msg["summaries"],
                        msg["inventory_used"],
                        msg.get("optimization_meta"),
                    )
        except queue.Empty:
            pass
        self.root.after(50, self._poll_optimizer_queue)

    def _run_optimization(self) -> None:
        """Validate the inputs, then start the optimization in a background thread."""
        self._set_status("Optimizing…", UI_ACCENT)
        self.optimize_button.config(state=tk.DISABLED)
        self.cancel_button.config(state=tk.NORMAL)
        self._set_exports_enabled(False)

        try:
            levels, packs, items = self._collect_gui_settings()
            roster = self._collect_teamarbeit_roster()
        except ValueError:
            logger.warning("Optimization aborted: invalid input values")
            self._set_status("Please fix invalid inputs.", _COLOR_ERROR)
            self._set_idle()
            return

        self._persist_gui_settings()

        if not self.session.power_systems:
            logger.warning("Optimization aborted: no tempo data for this region")
            self._set_status("No tempo/pack data for this region yet.", _COLOR_ERROR)
            self._set_idle()
            return

        if not any(count > 0 for count in packs.values()) and not any(count > 0 for count in items.values()):
            logger.warning("Optimization aborted: no packs or items entered")
            self._select_page("Packs & Inventory")
            self._set_status("No packs and no inventory items entered.", _COLOR_ERROR)
            self._set_idle()
            return

        logger.info("=" * 60)
        logger.info("Run requested from GUI (profile '%s')", self.active_profile.get())

        beam = self._beam_width_from_field()
        if beam > BEAM_WARN_ABOVE and messagebox is not None:
            messagebox.showwarning(
                "Large beam width",
                f"Beam width {beam} can be very slow. Values above {BEAM_WARN_ABOVE} are "
                "usually only needed for small searches.",
            )
        opt_input = OptimizerInput(
            systems=tuple(self.session.power_systems),
            current_levels=dict(levels),
            roster=dict(roster),
            pack_inventory=dict(packs),
            pack_options=self.pack_type_options,
            item_inventory=dict(items),
            teamarbeit_costs=dict(self.session.teamarbeit_costs),
            teamarbeit_level_config=dict(self.session.teamarbeit_level_config),
            beam_width=beam,
        )

        self._select_page("Result")
        self.progress_bar.pack(fill=tk.X, side=tk.TOP, before=self.footer_inner)
        self.progress_bar.start(15)
        self.cancel_event.clear()
        threading.Thread(
            target=self._optimizer_worker, args=(opt_input, packs), name="optimizer", daemon=True
        ).start()

    def _optimizer_worker(self, opt_input: OptimizerInput, pack_inventory: dict[str, int]) -> None:
        """Background thread: run the optimizer and post the outcome to the result queue."""

        def update_progress(text: str) -> None:
            self.result_queue.put({"kind": "progress", "text": text})

        try:
            allocation, gain, summaries, inventory_used, meta = optimize_pack_allocation(
                optimizer_input=opt_input,
                progress_callback=update_progress,
                cancel_event=self.cancel_event,
            )
        except Exception as exc:
            logger.exception("Optimization failed")
            self.result_queue.put({"kind": "error", "text": str(exc)})
            return

        if self.cancel_event.is_set():
            self.result_queue.put({"kind": "cancelled"})
            return
        self.result_queue.put(
            {
                "kind": "done",
                "pack_inventory": pack_inventory,
                "allocation": allocation,
                "gain": gain,
                "summaries": summaries,
                "inventory_used": inventory_used,
                "optimization_meta": meta,
            }
        )

    def _cancel_optimization(self) -> None:
        self.cancel_event.set()
        self._set_status("Cancelling…", UI_MUTED)

    def _on_close(self) -> None:
        """EN: Save the inputs (incl. window geometry) before the window closes.

        DE: Sichert die Eingaben (inkl. Fenstergröße), bevor das Fenster geschlossen wird.
        """
        try:
            self._persist_gui_settings()
        except OSError:
            logger.exception("Could not save settings on close")
        self.root.destroy()


def build_gui(session: Session, initial_pack_inventory: dict[str, int]) -> str:
    """EN: Build and run the whole window. Returns "reload" if the region changed.

    DE: Baut das gesamte Fenster auf. Gibt "reload" zurück, wenn die Region gewechselt wurde.
    """
    if tk is None or scrolledtext is None:
        logger.error("Tkinter is not available. Please run the script with command-line arguments instead.")
        return "quit"
    return TempoOptimizerApp(session, initial_pack_inventory).run()
