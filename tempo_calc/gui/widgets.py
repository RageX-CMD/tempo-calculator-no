from __future__ import annotations

from collections.abc import Sequence

from tempo_calc.gui.theme import (
    UI_ACCENT,
    UI_ACCENT_BLUE,
    UI_BG,
    UI_BORDER,
    UI_FONT,
    UI_FONT_BASE,
    UI_FONT_LABEL,
    UI_FONT_SECTION,
    UI_FONT_SMALL,
    UI_FONT_STAT,
    UI_INPUT_BG,
    UI_MUTED,
    UI_PANEL,
    UI_PANEL_ALT,
    UI_SIDEBAR_ACTIVE,
    UI_TEXT,
)
from tempo_calc.items import (
    ITEM_DISPLAY_NAMES,
    _item_display_name,
    _pack_option_description,
    power_pack_type_options,
)
from tempo_calc.models import PackOption
from tempo_calc.settings import _show_error
import contextlib

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, scrolledtext, simpledialog, ttk
except ImportError:
    tk = None  # type: ignore
    messagebox = None  # type: ignore
    scrolledtext = None  # type: ignore
    filedialog = None  # type: ignore
    simpledialog = None  # type: ignore
    ttk = None  # type: ignore

UI_INVALID = "#e05561"


def _set_entry_valid(entry: tk.Entry, valid: bool) -> None:
    """Highlight an input field as valid (default border) or invalid (red border)."""
    if valid:
        entry.configure(highlightbackground=UI_BORDER, highlightcolor=UI_ACCENT)
    else:
        entry.configure(highlightbackground=UI_INVALID, highlightcolor=UI_INVALID)


def _apply_dark_theme(root: tk.Misc) -> None:
    """EN: Recolour the ttk widgets (combobox, progress bar, scrollbar) for the dark theme.

    Plain tk widgets are coloured directly where they are created; only ttk needs styles.

    DE: Färbt die ttk-Widgets (Combobox, Fortschrittsbalken, Scrollbar) für das dunkle Design.

    Normale tk-Widgets werden direkt beim Erzeugen eingefärbt; nur ttk braucht Styles.
    """
    style = ttk.Style(root)
    with contextlib.suppress(tk.TclError):
        style.theme_use("clam")

    style.configure(
        "Dark.TCombobox",
        fieldbackground=UI_INPUT_BG,
        background=UI_INPUT_BG,
        foreground=UI_TEXT,
        arrowcolor=UI_MUTED,
        bordercolor=UI_BORDER,
        lightcolor=UI_INPUT_BG,
        darkcolor=UI_INPUT_BG,
        selectbackground=UI_INPUT_BG,
        selectforeground=UI_TEXT,
        padding=4,
    )
    style.map(
        "Dark.TCombobox",
        fieldbackground=[("readonly", UI_INPUT_BG)],
        foreground=[("readonly", UI_TEXT)],
        bordercolor=[("focus", UI_ACCENT)],
        arrowcolor=[("active", UI_ACCENT)],
    )
    root.option_add("*TCombobox*Listbox.background", UI_PANEL)
    root.option_add("*TCombobox*Listbox.foreground", UI_TEXT)
    root.option_add("*TCombobox*Listbox.selectBackground", UI_SIDEBAR_ACTIVE)
    root.option_add("*TCombobox*Listbox.selectForeground", UI_TEXT)

    style.configure(
        "Dark.Horizontal.TProgressbar",
        troughcolor=UI_PANEL_ALT,
        background=UI_ACCENT,
        bordercolor=UI_PANEL_ALT,
        lightcolor=UI_ACCENT,
        darkcolor=UI_ACCENT,
        thickness=6,
    )
    # Arrow-less scrollbar so it reads as a thin modern track instead of the classic
    # clam widget with light arrow buttons.
    style.layout(
        "Dark.Vertical.TScrollbar",
        [
            (  # type: ignore[list-item]
                "Vertical.Scrollbar.trough",
                {
                    "sticky": "ns",
                    "children": [("Vertical.Scrollbar.thumb", {"expand": "1", "sticky": "nswe"})],
                },
            )
        ],
    )
    style.configure(
        "Dark.Vertical.TScrollbar",
        background=UI_SIDEBAR_ACTIVE,
        troughcolor=UI_PANEL_ALT,
        bordercolor=UI_PANEL_ALT,
        lightcolor=UI_SIDEBAR_ACTIVE,
        darkcolor=UI_SIDEBAR_ACTIVE,
        arrowcolor=UI_MUTED,
        gripcount=0,
        width=8,
    )
    style.map("Dark.Vertical.TScrollbar", background=[("active", UI_ACCENT_BLUE)])


def _make_card(parent: tk.Widget, title: str = "", subtitle: str = "") -> tk.Frame:
    """EN: Create a bordered panel and return the frame that content should go into.

    DE: Erzeugt eine umrandete Karte und gibt den Rahmen für den Inhalt zurück.
    """
    card = tk.Frame(parent, bg=UI_PANEL, highlightbackground=UI_BORDER, highlightthickness=1)
    card.pack(fill=tk.BOTH, expand=True)
    if title:
        tk.Label(card, text=title, bg=UI_PANEL, fg=UI_TEXT, font=UI_FONT_SECTION, anchor="w").pack(
            fill=tk.X, padx=16, pady=(14, 2)
        )
    if subtitle:
        tk.Label(
            card, text=subtitle, bg=UI_PANEL, fg=UI_MUTED, font=UI_FONT_SMALL, anchor="w", justify=tk.LEFT
        ).pack(fill=tk.X, padx=16, pady=(0, 8))
    body = tk.Frame(card, bg=UI_PANEL)
    body.pack(fill=tk.BOTH, expand=True, padx=16, pady=(4, 14))
    return body


def _make_stat_card(parent: tk.Widget, label: str, accent: bool = False) -> tk.Label:
    """EN: Create a KPI tile and return the label holding its value.

    DE: Erzeugt eine Kennzahl-Kachel und gibt das Label mit dem Wert zurück.
    """
    card = tk.Frame(parent, bg=UI_PANEL_ALT, highlightbackground=UI_BORDER, highlightthickness=1)
    card.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 8))
    tk.Label(card, text=label.upper(), bg=UI_PANEL_ALT, fg=UI_MUTED, font=UI_FONT_SMALL, anchor="w").pack(
        fill=tk.X, padx=12, pady=(10, 0)
    )
    value = tk.Label(
        card,
        text="-",
        bg=UI_PANEL_ALT,
        fg=UI_ACCENT if accent else UI_TEXT,
        font=UI_FONT_STAT,
        anchor="w",
    )
    value.pack(fill=tk.X, padx=12, pady=(0, 12))
    return value


def _make_entry(parent: tk.Widget, textvariable: tk.StringVar, width: int) -> tk.Entry:
    """EN: Create a dark input field with an accent-coloured focus border.

    DE: Erzeugt ein dunkles Eingabefeld mit farbigem Rahmen bei Fokus.
    """
    return tk.Entry(
        parent,
        textvariable=textvariable,
        width=width,
        bg=UI_INPUT_BG,
        fg=UI_TEXT,
        insertbackground=UI_ACCENT,
        relief=tk.FLAT,
        bd=0,
        highlightthickness=1,
        highlightbackground=UI_BORDER,
        highlightcolor=UI_ACCENT,
        font=UI_FONT_BASE,
    )


def _make_button(parent: tk.Widget, text: str, command, primary: bool = False) -> tk.Button:
    """EN: Create a flat button; `primary` gives the filled accent style for the main action.

    DE: Erzeugt einen flachen Button; `primary` gibt der Hauptaktion die gefüllte
    Akzentfarbe.
    """
    background = UI_ACCENT if primary else UI_PANEL_ALT
    foreground = "#1a1206" if primary else UI_TEXT
    button = tk.Button(
        parent,
        text=text,
        command=command,
        bg=background,
        fg=foreground,
        activebackground=UI_ACCENT_BLUE if not primary else "#f0bb5c",
        activeforeground=foreground,
        disabledforeground=UI_MUTED,
        relief=tk.FLAT,
        bd=0,
        highlightthickness=1,
        highlightbackground=UI_ACCENT if primary else UI_BORDER,
        font=(UI_FONT, 10, "bold") if primary else UI_FONT_BASE,
        cursor="hand2",
        padx=16,
        pady=7,
    )
    return button


def _make_scrollable_area(parent: tk.Widget) -> tk.Frame:
    """EN: Create a vertically scrollable region and return the inner frame for content.

    The mouse wheel is only bound while the pointer is inside, so several scroll areas do
    not fight over it.

    DE: Erzeugt einen senkrecht scrollbaren Bereich und gibt den inneren Rahmen zurück.

    Das Mausrad ist nur belegt, solange der Zeiger darin ist, damit sich mehrere
    Scrollbereiche nicht in die Quere kommen.
    """
    container = tk.Frame(parent, bg=UI_PANEL)
    canvas = tk.Canvas(container, highlightthickness=0, bg=UI_PANEL)
    scrollbar = ttk.Scrollbar(container, orient="vertical", command=canvas.yview, style="Dark.Vertical.TScrollbar")
    inner = tk.Frame(canvas, bg=UI_PANEL)
    inner.bind("<Configure>", lambda _event: canvas.configure(scrollregion=canvas.bbox("all")))
    window_id = canvas.create_window((0, 0), window=inner, anchor="nw")
    canvas.configure(yscrollcommand=scrollbar.set)

    def _on_canvas_configure(event: tk.Event) -> None:
        """EN: Keep the inner frame as wide as the canvas.

        DE: Hält den inneren Rahmen so breit wie die Zeichenfläche.
        """
        canvas.itemconfigure(window_id, width=event.width)

    canvas.bind("<Configure>", _on_canvas_configure)

    def _on_mousewheel(event: tk.Event) -> None:
        """EN: Scroll the canvas by mouse wheel notches.

        DE: Scrollt die Zeichenfläche um die Rasterschritte des Mausrads.
        """
        canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")

    def _bind_mousewheel(_event: tk.Event) -> None:
        """EN: Take over the mouse wheel while the pointer is inside this area.

        DE: Übernimmt das Mausrad, solange der Zeiger in diesem Bereich ist.
        """
        canvas.bind_all("<MouseWheel>", _on_mousewheel)

    def _unbind_mousewheel(_event: tk.Event) -> None:
        """EN: Release the mouse wheel again when the pointer leaves.

        DE: Gibt das Mausrad wieder frei, wenn der Zeiger den Bereich verlässt.
        """
        canvas.unbind_all("<MouseWheel>")

    canvas.bind("<Enter>", _bind_mousewheel)
    canvas.bind("<Leave>", _unbind_mousewheel)

    canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
    container.pack(fill=tk.BOTH, expand=True)
    return inner


def _prompt_custom_pack_dialog(
    parent: tk.Misc, reserved_names: Sequence[str] | None = None
) -> tuple[str, list[PackOption]] | None:
    """EN: Dialog to name a pack and enter reward counts per known item.

    DE: Dialog für Paketnamen und Belohnungsmengen je bekanntem Item.
    """
    dialog = tk.Toplevel(parent)
    dialog.title("Add pack")
    dialog.configure(bg=UI_BG)
    dialog.transient(parent)  # type: ignore[call-overload]
    dialog.grab_set()
    dialog.geometry("560x640")

    result: dict[str, tuple[str, list[PackOption]] | None] = {"value": None}

    tk.Label(
        dialog,
        text="New pack",
        bg=UI_BG,
        fg=UI_TEXT,
        font=UI_FONT_SECTION,
        anchor="w",
    ).pack(fill=tk.X, padx=16, pady=(14, 4))
    tk.Label(
        dialog,
        text="Name and reward amounts. 0 or empty = not in this pack.",
        bg=UI_BG,
        fg=UI_MUTED,
        font=UI_FONT_SMALL,
        anchor="w",
    ).pack(fill=tk.X, padx=16, pady=(0, 10))

    name_row = tk.Frame(dialog, bg=UI_BG)
    name_row.pack(fill=tk.X, padx=16, pady=(0, 10))
    tk.Label(name_row, text="Pack name", bg=UI_BG, fg=UI_MUTED, font=UI_FONT_LABEL, width=14, anchor="w").pack(side=tk.LEFT)
    name_var = tk.StringVar()
    _make_entry(name_row, name_var, 36).pack(side=tk.LEFT, fill=tk.X, expand=True)

    item_vars: dict[str, tk.StringVar] = {}
    list_host = tk.Frame(dialog, bg=UI_PANEL)
    list_host.pack(fill=tk.BOTH, expand=True, padx=16, pady=(0, 10))
    inner = _make_scrollable_area(list_host)
    for row, item_type in enumerate(ITEM_DISPLAY_NAMES):
        tk.Label(
            inner,
            text=_item_display_name(item_type),
            bg=UI_PANEL,
            fg=UI_MUTED,
            font=UI_FONT_LABEL,
            anchor="w",
            width=36,
        ).grid(row=row, column=0, sticky="w", padx=(2, 10), pady=3)
        var = tk.StringVar(value="")
        item_vars[item_type] = var
        _make_entry(inner, var, 8).grid(row=row, column=1, sticky="w", pady=3)

    def _cancel() -> None:
        dialog.destroy()

    def _save() -> None:
        pack_name = name_var.get().strip()
        if not pack_name:
            _show_error("Please enter a pack name.")
            return
        blocked = {str(name) for name in (reserved_names or [])}
        blocked.update(power_pack_type_options.keys())
        if pack_name in blocked:
            _show_error("Original packs cannot be overwritten. Choose a new name.")
            return
        options: list[PackOption] = []
        for item_type, var in item_vars.items():
            raw = var.get().strip()
            if not raw:
                continue
            try:
                count = int(raw)
            except ValueError:
                _show_error(f"Invalid count for {_item_display_name(item_type)}.")
                return
            if count < 0:
                _show_error(f"Count for {_item_display_name(item_type)} must not be negative.")
                return
            if count == 0:
                continue
            options.append(PackOption(pack_name, _pack_option_description(item_type, count), item_type, count))
        if not options:
            _show_error("Enter at least one reward greater than 0.")
            return
        result["value"] = (pack_name, options)
        dialog.destroy()

    buttons = tk.Frame(dialog, bg=UI_BG)
    buttons.pack(fill=tk.X, padx=16, pady=(0, 14))
    _make_button(buttons, "Cancel", _cancel).pack(side=tk.RIGHT)
    _make_button(buttons, "Save", _save, primary=True).pack(side=tk.RIGHT, padx=(0, 8))

    dialog.wait_window()
    return result["value"]

