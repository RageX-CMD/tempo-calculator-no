"""Drive the real ``TempoOptimizerApp`` against a fake Tk (O6): build, optimize, switch, close."""

from __future__ import annotations

import pytest

from tempo_calc.gui import app as gui_app
from tempo_calc.gui import widgets as gui_widgets
from tempo_calc.session import Session
from tests.fake_tk import build_fake_modules


class _InlineThread:
    def __init__(self, target, args=(), **_kwargs) -> None:
        self._target = target
        self._args = args

    def start(self) -> None:
        self._target(*self._args)


@pytest.fixture
def harness(monkeypatch, loaded_eu):
    fakes = build_fake_modules()
    for module in (gui_app, gui_widgets):
        for name, fake in fakes.items():
            if hasattr(module, name):
                monkeypatch.setattr(module, name, fake)
    saved: list[dict] = []
    errors: list[str] = []
    store = {
        "active_profile": "Default",
        "beam_width": 200,
        "profiles": {"Default": {"levels": {}, "pack_inventory": {}, "item_inventory": {}, "region": "eu"}},
    }
    monkeypatch.setattr(gui_app, "_load_user_settings", lambda: store)
    monkeypatch.setattr(gui_app, "_save_user_settings", lambda data: saved.append(dict(data)))
    monkeypatch.setattr(gui_app, "_show_error", errors.append)
    monkeypatch.setattr(gui_app.threading, "Thread", _InlineThread)

    systems, packs, level_config, ta_costs = loaded_eu
    session = Session()
    session.power_systems = list(systems)
    session.pack_type_options = dict(packs)
    session.apply_teamarbeit_config(level_config)
    session.teamarbeit_costs = dict(ta_costs)
    app = gui_app.TempoOptimizerApp(session, {ptype: 0 for ptype in packs})
    return app, fakes, saved, errors


def _pump(app) -> None:
    pending = list(app.root.after_queue)
    app.root.after_queue.clear()
    for callback in pending:
        callback()


def test_builds_all_pages(harness):
    app, *_ = harness
    assert "Result" in app.pages and "Packs & Inventory" in app.pages
    assert app.current_level_vars and app.pack_vars and app.item_vars
    assert app.active_page_name == app.visible_categories[0]
    assert app.btn_copy.cget("state") == "disabled"


def test_full_optimization_round_trip(harness):
    app, _fakes, saved, errors = harness
    app.pack_vars["Kampfkraft Paket"].set("60")
    app.pack_vars["Kampfkraft Paket 2"].set("40")
    app.optimize_button.invoke()
    _pump(app)
    assert not errors
    assert "Optimal Pack Allocation" in app.output_box.content
    assert float(app.stat_gain.cget("text")) > 0
    assert app.stat_packs_total.cget("text") == "100"
    assert app.active_page_name == "Result"
    assert app.optimize_button.cget("state") == "normal"
    assert app.cancel_button.cget("state") == "disabled"
    assert app.btn_copy.cget("state") == "normal"
    assert saved and saved[-1]["profiles"]["Default"]["pack_inventory"]["Kampfkraft Paket"] == 60

    app.btn_copy.invoke()
    assert "Optimal Pack Allocation" in app.root.clipboard


def test_invalid_input_marks_field_and_stays_idle(harness):
    app, _fakes, _saved, errors = harness
    app.pack_vars["Kampfkraft Paket"].set("-3")
    app.optimize_button.invoke()
    assert errors and "non-negative integer" in errors[0]
    assert app.field_entries["pack:Kampfkraft Paket"].cget("highlightbackground") is not None
    assert app.optimize_button.cget("state") == "normal"
    assert app.cancel_button.cget("state") == "disabled"


def test_no_packs_redirects_to_packs_page(harness):
    app, *_ = harness
    app.optimize_button.invoke()
    assert app.active_page_name == "Packs & Inventory"
    assert "No packs" in app.status_label.cget("text")


def test_profile_switch_loads_values(harness):
    app, *_ = harness
    app.profiles["Alt"] = {"levels": {"amulette": 3}, "pack_inventory": {"Kampfkraft Paket": 7}, "region": "eu"}
    app.active_profile.set("Alt")
    app._on_profile_change()
    assert app.current_level_vars["amulette"].get() == "3"
    assert app.pack_vars["Kampfkraft Paket"].get() == "7"
    assert not app.root.destroyed


def test_close_persists_and_destroys(harness):
    app, _fakes, saved, _errors = harness
    app.pack_vars["Kampfkraft Paket"].set("5")
    app.root.protocols["WM_DELETE_WINDOW"]()
    assert app.root.destroyed
    assert saved[-1]["profiles"]["Default"]["pack_inventory"]["Kampfkraft Paket"] == 5
    assert app.run() == "quit"


def test_profile_switch_does_not_overwrite_target_profile(harness):
    """Regression: switching saved the old fields into the *new* profile (combobox sets the var first)."""
    app, *_ = harness
    app.pack_vars["Kampfkraft Paket"].set("11")
    app.profiles["Alt"] = {"levels": {}, "pack_inventory": {"Kampfkraft Paket": 99}, "region": "eu"}
    app.active_profile.set("Alt")  # what the combobox does before the event fires
    app._on_profile_change()
    assert app.pack_vars["Kampfkraft Paket"].get() == "99"
    assert app.profiles["Default"]["pack_inventory"]["Kampfkraft Paket"] == 11
    assert app.profiles["Alt"]["pack_inventory"]["Kampfkraft Paket"] == 99
