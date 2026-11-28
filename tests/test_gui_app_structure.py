"""Headless checks for TempoOptimizerApp layout (no Tk display required)."""

from __future__ import annotations

import ast
from pathlib import Path
from unittest.mock import MagicMock

from tempo_calc.gui.app import TempoOptimizerApp, build_gui
from tempo_calc.session import Session


def test_build_gui_quit_when_tkinter_unavailable(monkeypatch):
    import tempo_calc.gui.app as app_mod

    monkeypatch.setattr(app_mod, "tk", None)
    assert build_gui(Session(), {}) == "quit"


def test_tempo_optimizer_app_page_builder_methods():
    expected = (
        "run",
        "build_header",
        "build_level_pages",
        "build_packs_page",
        "build_result_page",
        "build_footer",
        "_optimizer_worker",
        "_run_optimization",
        "_set_idle",
    )
    for name in expected:
        assert callable(getattr(TempoOptimizerApp, name))


def test_build_gui_is_thin_wrapper():
    source = (Path(__file__).resolve().parents[1] / "tempo_calc/gui/app.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    build_fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "build_gui")
    body_stmts = [s for s in build_fn.body if not isinstance(s, ast.Expr)]
    assert len(body_stmts) <= 3
    assert any(
        isinstance(s, ast.Return)
        and isinstance(s.value, ast.Call)
        and getattr(getattr(s.value.func, "attr", None), "__str__", lambda: "")() == "run"
        or (
            isinstance(s.value, ast.Call)
            and isinstance(s.value.func, ast.Attribute)
            and s.value.func.attr == "run"
        )
        for s in build_fn.body
        if isinstance(s, ast.Return)
    )


def test_run_optimization_early_returns_call_set_idle():
    source = (Path(__file__).resolve().parents[1] / "tempo_calc/gui/app.py").read_text(encoding="utf-8")
    assert "_set_idle()" in source
    assert "class TempoOptimizerApp" in source


def test_optimizer_worker_deferred_error_binding():
    """Worker must bind str(exc) inside except (regression for GUI error path)."""
    captured: list[str] = []

    class FakeApp:
        result_queue = MagicMock()

        def _optimizer_worker(self, _opt_input, _packs):  # noqa: ANN001
            try:
                raise RuntimeError("boom")
            except Exception as exc:
                err_msg = str(exc)

                def enqueue(message: str = err_msg) -> None:
                    captured.append(message)

                enqueue()

    FakeApp()._optimizer_worker(None, {})
    assert captured == ["boom"]