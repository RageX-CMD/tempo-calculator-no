"""run_optimizer.bat must not duplicate --no-gui (P3#16)."""

from __future__ import annotations

from pathlib import Path


def test_run_optimizer_no_gui_branch_has_no_shift():
    bat = (Path(__file__).resolve().parents[1] / "run_optimizer.bat").read_text(encoding="utf-8")
    block_start = bat.lower().index('"%1"=="--no-gui"')
    block = bat[block_start : block_start + 200]
    assert "shift" not in block.lower()
    assert "power_pack_optimizer.py --no-gui" in block
