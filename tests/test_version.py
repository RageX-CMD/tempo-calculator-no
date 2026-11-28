"""Single version source (P3#15)."""

from __future__ import annotations

import re
from pathlib import Path

import tempo_calc

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_pyproject_version_matches_package():
    text = (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
    assert match is not None
    assert match.group(1) == tempo_calc.__version__
