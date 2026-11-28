#!/usr/bin/env python3
"""Apply manual fixes after gui_class_refactor.py."""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "tempo_calc/gui/app.py"

INIT_BLOCK = '''    def _init_window_and_state(self) -> None:
        self.root = tk.Tk()
        self.root.title("Naruto Online Tempo Optimizer")
        self.root.minsize(960, 720)
        self.root.configure(bg=UI_BG)
        _apply_dark_theme(self.root)

        self.settings_data = _load_user_settings()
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
        self.beam_var = tk.StringVar(value=str(self.settings_data.get("beam_width", 500)))
        self.active_profile = tk.StringVar(value=self.settings_data.get("active_profile", "Default"))
        self.profiles = self.settings_data.get(
            "profiles",
            {"Default": {"levels": {}, "pack_inventory": {}, "item_inventory": {}, "region": DEFAULT_REGION_ID}},
        )
        self.region_registry = _load_region_registry()
        self.region_ids = [str(entry.get("id")) for entry in self.region_registry.get("regions", [])]
        self.region_names = {
            str(entry.get("id")): str(entry.get("name") or entry.get("id"))
            for entry in self.region_registry.get("regions", [])
        }
        self.loaded_region_id = _profile_region_id(self.profiles.get(self.active_profile.get(), {}))

        self.current_level_vars = {}
        self.pack_vars = {}
        self.item_vars = {}
        self.field_entries = {}
        self.teamarbeit_var = tk.StringVar(value="")
        self.teamarbeit_entry_ref = [None]
        self.region_name_to_id = {name: rid for rid, name in self.region_names.items()}
        self.region_var = tk.StringVar(
            value=self.region_names.get(
                _profile_region_id(self.profiles.get(self.active_profile.get(), {})),
                self.region_names.get(DEFAULT_REGION_ID, "Europe"),
            )
        )
'''


def self_fix(text: str) -> str:
    start = text.index("class TempoOptimizerApp")
    head, tail = text[:start], text[start:]
    lines = tail.splitlines()

    NAMES = [
        "profiles", "active_profile", "region_var", "region_names", "region_ids",
        "loaded_region_id", "prof_data", "field_entries", "current_level_vars",
        "pack_vars", "item_vars", "teamarbeit_var", "beam_var", "settings_data",
        "cancel_event", "result_queue", "output_box", "progress_bar",
        "footer_inner", "status_label", "status_dot", "last_had_results", "nav_items",
        "pages", "nav_frame", "active_page", "content", "body", "sidebar", "visible_categories",
        "systems_by_category", "profile_cb", "region_cb", "stat_gain", "stat_packs_total",
        "stat_packs_used", "stat_systems", "btn_exp_md", "btn_exp_txt", "btn_copy",
        "initial_pack_inventory", "pack_type_options", "region_registry",
    ]
    METHODS = [
        "_on_region_change", "_on_profile_change", "_new_profile", "_show_about",
        "_select_page", "_add_page", "_add_level_row", "_add_custom_pack_from_gui",
        "_export_md", "_export_txt", "_copy_result", "_mark_field_valid", "_reset_field_validation",
        "_collect_gui_settings", "_collect_teamarbeit_roster", "_persist_gui_settings",
        "_set_status", "_show_results", "_set_idle", "_run_optimization", "_cancel_optimization",
    ]

    def fix_line(line: str) -> str:
        if line.lstrip().startswith(("def ", "class ")):
            return line
        m = re.match(r"^(\s*)([A-Za-z_][\w]*)(\s*[:=])", line)
        if m and m.group(2) in NAMES:
            line = f"{m.group(1)}self.{m.group(2)}{m.group(3)}" + line[m.end() :]
        for name in sorted(NAMES, key=len, reverse=True):
            line = re.sub(rf"(?<![.\w\"'])\b{re.escape(name)}\b", f"self.{name}", line)
            line = re.sub(rf"\bself\.{re.escape(name)}(\s*=)(?!\s*self\.)", rf"{name}\1", line)
        for mn in METHODS:
            line = re.sub(rf"(?<!self\.)(?<![\w\.]){mn}\b", f"self.{mn}", line)
        line = line.replace("self.self.", "self.")
        line = re.sub(r"(?<!self\.)(?<![\w])root\.", "self.root.", line)
        return line

    lines = [fix_line(l) for l in lines]
    tail = "\n".join(lines)
    tail = tail.replace("session.", "self.session.")
    tail = tail.replace("self.self.session.", "self.session.")
    tail = re.sub(r"\bself\.(cancel_event|beam_width|profiles|settings_data)(\s*)=", r"\1\2=", tail)
    tail = tail.replace("region_name_to_id.get", "self.region_name_to_id.get")
    tail = tail.replace("self.root.after(50, _poll_optimizer_queue)", "self.root.after(50, self._poll_optimizer_queue)")
    tail = tail.replace("self.self.prof_data", "self.prof_data")
    tail = tail.replace("tempo self.content", "tempo content")
    return head + tail


def main() -> int:
    text = APP.read_text(encoding="utf-8")
    if "class TempoOptimizerApp" not in text:
        subprocess.check_call([sys.executable, str(ROOT / "scripts/gui_class_refactor.py")], cwd=ROOT)
        text = APP.read_text(encoding="utf-8")
    text = re.sub(
        r"    def _init_window_and_state\(self\) -> None:.*?(?=\n    def build_header)",
        INIT_BLOCK + "\n",
        text,
        count=1,
        flags=re.S,
    )
    text = self_fix(text)
    replacements = [
        ("        body = tk.Frame(self.root, bg=UI_BG)\n        self.body.pack", "        self.body = tk.Frame(self.root, bg=UI_BG)\n        self.body.pack"),
        ("        sidebar = tk.Frame(self.body, bg=UI_SIDEBAR, width=196)\n        self.sidebar.pack", "        self.sidebar = tk.Frame(self.body, bg=UI_SIDEBAR, width=196)\n        self.sidebar.pack"),
        ("        content = tk.Frame(self.body, bg=UI_BG)\n        self.content.pack", "        self.content = tk.Frame(self.body, bg=UI_BG)\n        self.content.pack"),
        ("        region_cb = ttk.Combobox", "        self.region_cb = ttk.Combobox"),
        ("        profile_cb = ttk.Combobox", "        self.profile_cb = ttk.Combobox"),
        ("        nav_frame = tk.Frame", "        self.nav_frame = tk.Frame"),
        ("        active_page = {\"name\": \"\"}", "        self.active_page = {\"name\": \"\"}"),
        ("        prof_data = self.profiles.get", "        self.prof_data = self.profiles.get"),
        ("prof_data.get", "self.prof_data.get"),
        ("        stat_gain = _make_stat_card", "        self.stat_gain = _make_stat_card"),
        ("        stat_packs_total = _make_stat_card", "        self.stat_packs_total = _make_stat_card"),
        ("        stat_packs_used = _make_stat_card", "        self.stat_packs_used = _make_stat_card"),
        ("        stat_systems = _make_stat_card", "        self.stat_systems = _make_stat_card"),
        ("        output_box = scrolledtext.ScrolledText", "        self.output_box = scrolledtext.ScrolledText"),
        ("        btn_exp_md = _make_button", "        self.btn_exp_md = _make_button"),
        ("        btn_exp_txt = _make_button", "        self.btn_exp_txt = _make_button"),
        ("        btn_copy = _make_button", "        self.btn_copy = _make_button"),
        (
            "        tk.Frame(self.root, bg=UI_ACCENT_BLUE, height=2).pack(fill=tk.X)\n\n\n    def _init_body_and_navigation",
            "\n\n    def _init_body_and_navigation",
        ),
    ]
    for old, new in replacements:
        text = text.replace(old, new)

    footer_old = """    def build_footer(self) -> None:
        footer = tk.Frame(self.root, bg=UI_PANEL)
        footer.pack(fill=tk.X, side=tk.BOTTOM)
        progress_bar = ttk.Progressbar(self.footer, orient="horizontal", mode="indeterminate", style="Dark.Horizontal.TProgressbar")

        footer_inner = tk.Frame(self.footer, bg=UI_PANEL)
        self.footer_inner.pack(fill=tk.X, padx=20, pady=14)
        status_dot = tk.Label(self.footer_inner, text="●", bg=UI_PANEL, fg=UI_MUTED, font=(UI_FONT, 11))
        self.status_dot.pack(side=tk.LEFT, padx=(0, 8))
        status_label = tk.Label(self.footer_inner, text="Ready", bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_BASE, anchor="w")
        self.status_label.pack(side=tk.LEFT)

        last_had_results = {"value": False}

        self.result_queue: queue.Queue = queue.Queue()
        cancel_event = Event()"""

    footer_new = """    def build_footer(self) -> None:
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
        cancel_button.pack(side=tk.RIGHT)"""

    if footer_old in text:
        text = text.replace(footer_old, footer_new)

    worker_old = """        def worker() -> None:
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

        threading.Thread(target=worker, name="optimizer", daemon=True).start()"""

    worker_new = """        threading.Thread(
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
        )"""

    if worker_old in text:
        text = text.replace(worker_old, worker_new)

    text = text.replace("tempo self.content", "tempo content")
    text = text.replace(
        "            settings_data = _load_user_settings()\n            self.settings_data[\"window_geometry\"]",
        "            self.settings_data = _load_user_settings()\n            self.settings_data[\"window_geometry\"]",
    )
    import ast

    ast.parse(text)
    APP.write_text(text, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())