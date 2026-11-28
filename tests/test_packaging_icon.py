"""Packaging assets (P2#7)."""

from __future__ import annotations

from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_icon_ico_present_for_windows_build():
    ico = REPO_ROOT / "assets" / "icon.ico"
    assert ico.is_file()
    assert ico.stat().st_size > 100


def test_pyinstaller_spec_uses_ico():
    spec = (REPO_ROOT / "TempoCalculator.spec").read_text(encoding="utf-8")
    assert "icon.ico" in spec
    assert "power_pack_optimizer.py" in spec
