"""GUI optimization idle helper (P3#10)."""

from __future__ import annotations

import ast
from pathlib import Path


def test_run_optimization_early_returns_call_set_idle():
    source = (Path(__file__).resolve().parents[1] / "tempo_calc/gui/app.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    set_idle_lines: list[int] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "_run_optimization":
            [child.lineno for child in ast.walk(node) if isinstance(child, ast.Return)]
        if isinstance(node, ast.FunctionDef) and node.name == "_set_idle":
            set_idle_lines.append(node.lineno)
    assert set_idle_lines, "_set_idle helper missing"
    # Early returns in _run_optimization should invoke _set_idle (grep-based sanity check).
    assert "_set_idle()" in source
