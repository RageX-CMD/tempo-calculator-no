#!/usr/bin/env python3
"""Refactor build_gui into TempoOptimizerApp (run once)."""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "tempo_calc/gui/app.py"

SELF_NAMES = frozenset({
    "session", "initial_pack_inventory", "pack_type_options", "button_box", "root",
    "settings_data", "beam_var", "active_profile", "profiles", "close_action",
    "region_registry", "region_ids", "region_names", "loaded_region_id",
    "current_level_vars", "pack_vars", "item_vars", "field_entries",
    "teamarbeit_var", "teamarbeit_entry_ref", "region_name_to_id", "region_var",
    "profile_cb", "body", "sidebar", "content", "pages", "nav_items", "active_page",
    "nav_frame", "visible_categories", "systems_by_category", "prof_data",
    "output_box", "stat_gain", "stat_packs_total", "stat_packs_used", "stat_systems",
    "btn_exp_md", "btn_exp_txt", "btn_copy", "footer", "progress_bar", "footer_inner",
    "status_dot", "status_label", "last_had_results", "result_queue", "cancel_event",
    "region_cb",
})

METHOD_NAMES = frozenset({
    "_mark_field_valid", "_reset_field_validation", "_collect_gui_settings",
    "_collect_teamarbeit_roster", "_persist_gui_settings", "_on_profile_change",
    "_new_profile", "_show_about", "_on_region_change", "_select_page", "_add_page",
    "_add_level_row", "_add_custom_pack_from_gui", "_export_md", "_export_txt",
    "_copy_result", "_set_status", "_show_results", "_set_idle", "_poll_optimizer_queue",
    "_run_optimization", "_cancel_optimization", "_on_close", "_optimizer_worker",
})

LOCAL_ALIASES = {
    "button_box": "self.button_box",
    "root": "self.root",
    "settings_data": "self.settings_data",
    "beam_var": "self.beam_var",
    "active_profile": "self.active_profile",
    "profiles": "self.profiles",
    "close_action": "self.close_action",
    "region_registry": "self.region_registry",
    "region_ids": "self.region_ids",
    "region_names": "self.region_names",
    "loaded_region_id": "self.loaded_region_id",
    "current_level_vars": "self.current_level_vars",
    "pack_vars": "self.pack_vars",
    "item_vars": "self.item_vars",
    "field_entries": "self.field_entries",
    "teamarbeit_var": "self.teamarbeit_var",
    "teamarbeit_entry_ref": "self.teamarbeit_entry_ref",
    "region_name_to_id": "self.region_name_to_id",
    "region_var": "self.region_var",
    "pages": "self.pages",
    "nav_items": "self.nav_items",
    "active_page": "self.active_page",
    "nav_frame": "self.nav_frame",
    "visible_categories": "self.visible_categories",
    "systems_by_category": "self.systems_by_category",
    "prof_data": "self.prof_data",
    "output_box": "self.output_box",
    "stat_gain": "self.stat_gain",
    "stat_packs_total": "self.stat_packs_total",
    "stat_packs_used": "self.stat_packs_used",
    "stat_systems": "self.stat_systems",
    "btn_exp_md": "self.btn_exp_md",
    "btn_exp_txt": "self.btn_exp_txt",
    "btn_copy": "self.btn_copy",
    "footer": "self.footer",
    "progress_bar": "self.progress_bar",
    "footer_inner": "self.footer_inner",
    "status_dot": "self.status_dot",
    "status_label": "self.status_label",
    "last_had_results": "self.last_had_results",
    "result_queue": "self.result_queue",
    "cancel_event": "self.cancel_event",
    "profile_cb": "self.profile_cb",
    "body": "self.body",
    "sidebar": "self.sidebar",
    "content": "self.content",
}


def replace_names_with_self(code: str, names: frozenset[str]) -> str:
    """Replace bare state names with self.name (heuristic; avoids kw-only LHS)."""
    for name in sorted(names, key=len, reverse=True):
        code = re.sub(
            rf"(?<![.\w\"'])\b{name}\b(?![.\w])",
            f"self.{name}",
            code,
        )
        code = re.sub(
            rf"\bself\.{re.escape(name)}(\s*=)(?!\s*self\.)",
            f"{name}\\1",
            code,
        )
    code = code.replace("self.self.", "self.")
    return code


def add_self_to_method_def(line: str, name: str) -> str:
    if f"def {name}(self" in line:
        return line
    line = re.sub(rf"^(    )def {name}\(", rf"\1def {name}(self, ", line)
    return line.replace("(self, )", "(self)")


def main() -> None:
    text = APP.read_text(encoding="utf-8")
    lines = text.splitlines()
    bg = next(i for i, l in enumerate(lines) if l.startswith("def build_gui"))
    head = "\n".join(lines[:bg])
    start = next(i for i in range(bg, len(lines)) if "pack_type_options = session" in lines[i])
    end = next(i for i in range(start, len(lines)) if lines[i].strip() == 'return close_action["mode"]')
    body_lines = lines[start:end]
    body = "\n".join(body_lines)

    def _leading_spaces(s: str) -> int:
        return len(s) - len(s.lstrip(" "))

    # Split body into statement blocks and function defs at indent 4.
    items: list[tuple[str, list[str]]] = []
    i = 0
    while i < len(body_lines):
        line = body_lines[i]
        m = re.match(r"^    def (\w+)\(", line)
        if m:
            fname = m.group(1)
            chunk = [line]
            i += 1
            paren_depth = line.count("(") - line.count(")")
            while paren_depth > 0 and i < len(body_lines):
                chunk.append(body_lines[i])
                paren_depth += body_lines[i].count("(") - body_lines[i].count(")")
                i += 1
            while i < len(body_lines):
                nxt = body_lines[i]
                if not nxt.strip():
                    chunk.append(nxt)
                    i += 1
                    continue
                indent = _leading_spaces(nxt)
                if indent <= 4:
                    break
                chunk.append(nxt)
                i += 1
            items.append((f"fn:{fname}", chunk))
            continue
        chunk = [line]
        i += 1
        while i < len(body_lines):
            nxt = body_lines[i]
            if re.match(r"^    def ", nxt) and _leading_spaces(nxt) == 4:
                break
            chunk.append(nxt)
            i += 1
        items.append(("stmt", chunk))

    methods: dict[str, str] = {}
    chunks: dict[str, list[str]] = {
        "init": [], "header": [], "nav": [], "level": [], "packs": [], "result": [], "footer": [],
    }
    phase = "init"

    for kind, chunk in items:
        if kind.startswith("fn:"):
            fname = kind.split(":", 1)[1]
            if fname == "worker":
                inner = "\n".join(chunk[1:])
                inner = replace_names_with_self(inner, SELF_NAMES)
                methods["_optimizer_worker"] = (
                    "    def _optimizer_worker(self, opt_input: OptimizerInput, gui_pack_inventory: dict[str, int]) -> None:\n"
                    + "\n".join("        " + l if l.strip() else l for l in inner.splitlines())
                )
                continue
            fn = fname
            chunk[0] = add_self_to_method_def(chunk[0], fn)
            header = chunk[0]
            header = re.sub(r"def self\._", "def _", header)
            body_text = replace_names_with_self("\n".join(chunk[1:]), SELF_NAMES)
            methods[fn] = header + "\n" + body_text
            continue

        joined = "\n".join(chunk)
        if "header = tk.Frame" in joined and phase == "init":
            a, b = joined.split("    header = tk.Frame", 1)
            chunks["init"].append(a)
            chunks["header"].append("    header = tk.Frame" + b)
            phase = "header"
            continue
        if "    body = tk.Frame" in joined:
            a, b = joined.split("    body = tk.Frame", 1)
            if phase == "header" and a.strip():
                chunks["header"].append(a)
            chunks["nav"].append("    body = tk.Frame" + b)
            phase = "nav"
            continue
        if "    packs_page = _add_page" in joined:
            a, b = joined.split("    packs_page = _add_page", 1)
            chunks["level"].append(a)
            chunks["packs"].append("    packs_page = _add_page" + b)
            phase = "packs"
            continue
        if "    result_page = _add_page" in joined and phase in {"packs", "level"}:
            a, b = joined.split("    result_page = _add_page", 1)
            if a.strip():
                chunks["packs"].append(a)
            chunks["result"].append("    result_page = _add_page" + b)
            phase = "result"
            continue
        if "    footer = tk.Frame" in joined:
            a, b = joined.split("    footer = tk.Frame", 1)
            if a.strip():
                chunks["result"].append(a)
            chunks["footer"].append("    footer = tk.Frame" + b)
            phase = "footer"
            continue
        chunks[phase].append(joined)

    # Rewrite init assignments
    init_src = "\n".join(chunks["init"])
    for name, repl in LOCAL_ALIASES.items():
        init_src = re.sub(
            rf"^    {re.escape(name)}(?::[^=]+)? =",
            f"    {repl} =",
            init_src,
            flags=re.M,
        )
    init_src = re.sub(r"^    pack_type_options = self\.session\.pack_type_options\n", "", init_src, count=1, flags=re.M)
    init_src = replace_names_with_self(init_src, SELF_NAMES)

    def wrap_build(name: str, content: str) -> str:
        content = replace_names_with_self(content, SELF_NAMES)
        indented = "\n".join("    " + l if l.strip() else l for l in content.splitlines())
        return f"    def {name}(self) -> None:\n{indented}\n"

    footer = "\n".join(chunks["footer"])
    footer = re.sub(
        r"        def worker\(\) -> None:[\s\S]*?        threading\.Thread\(target=worker, name=\"optimizer\", daemon=True\)\.start\(\)",
        "        threading.Thread(\n"
        "            target=self._optimizer_worker,\n"
        "            args=(opt_input, gui_pack_inventory),\n"
        "            name=\"optimizer\",\n"
        "            daemon=True,\n"
        "        ).start()",
        footer,
        count=1,
    )
    footer = footer.split("    root.after(50, _poll_optimizer_queue)")[0]

    wrapper = '''def build_gui(session: Session, initial_pack_inventory: dict[str, int]) -> str:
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
        self.initial_pack_inventory = initial_pack_inventory
        self.pack_type_options = session.pack_type_options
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

'''

    parts = [head, wrapper, wrap_build("_init_window_and_state", init_src)]
    parts.append(wrap_build("build_header", "\n".join(chunks["header"])))
    parts.append(wrap_build("_init_body_and_navigation", "\n".join(chunks["nav"])))
    parts.append(wrap_build("build_level_pages", "\n".join(chunks["level"])))
    parts.append(wrap_build("build_packs_page", "\n".join(chunks["packs"])))
    parts.append(wrap_build("build_result_page", "\n".join(chunks["result"])))
    parts.append(wrap_build("build_footer", footer))

    method_blocks = []
    order = [
        "_mark_field_valid", "_reset_field_validation", "_collect_gui_settings",
        "_collect_teamarbeit_roster", "_persist_gui_settings", "_on_profile_change",
        "_new_profile", "_show_about", "_on_region_change", "_select_page", "_add_page",
        "_add_level_row", "_add_custom_pack_from_gui", "_export_md", "_export_txt",
        "_copy_result", "_set_status", "_show_results", "_set_idle", "_poll_optimizer_queue",
        "_run_optimization", "_cancel_optimization", "_on_close", "_optimizer_worker",
    ]
    for name in order:
        if name in methods:
            block = methods[name]
            head, _, rest = block.partition("\n")
            head = re.sub(r"^(\s*)def self\._", r"\1def _", head)
            block = head + "\n" + replace_names_with_self(rest, SELF_NAMES)
            fixed_lines = []
            for line in block.splitlines():
                if line.lstrip().startswith("def "):
                    fixed_lines.append(line)
                    continue
                for mn in METHOD_NAMES:
                    line = re.sub(rf"(?<!self\.)(?<![\w\.]){mn}\(", f"self.{mn}(", line)
                fixed_lines.append(line)
            block = "\n".join(fixed_lines)
            block = block.replace("self.self.", "self.")
            block = re.sub(
                r"self\.root\.after\(50, _poll_optimizer_queue\)",
                "self.root.after(50, self._poll_optimizer_queue)",
                block,
            )
            block = block.replace("_make_button(footer_inner", "_make_button(self.footer_inner")
            block = re.sub(
                r"_make_button\(([^,]+), \"Optimize\", _run_optimization",
                r"_make_button(\1, \"Optimize\", self._run_optimization",
                block,
            )
            block = re.sub(
                r"_make_button\(([^,]+), \"Cancel\", _cancel_optimization",
                r"_make_button(\1, \"Cancel\", self._cancel_optimization",
                block,
            )
            method_blocks.append(block)

    out = "\n".join(parts) + "\n\n" + "\n\n".join(method_blocks) + "\n"
    out = re.sub(r"\bself\.(cancel_event|beam_width|profiles|settings_data)(\s*)=", r"\1\2=", out)
    out = re.sub(r"(?<![\w.])(cancel_event)(=self\.cancel_event)", r"\1\2", out)
    try:
        ast.parse(out)
    except SyntaxError as exc:
        Path("/tmp/gui_class_fail.py").write_text(out, encoding="utf-8")
        raise RuntimeError(f"generated syntax error (spilled to /tmp/gui_class_fail.py): {exc}") from exc
    APP.write_text(out, encoding="utf-8")
    print("OK", len(out.splitlines()), "lines")

if __name__ == "__main__":
    main()