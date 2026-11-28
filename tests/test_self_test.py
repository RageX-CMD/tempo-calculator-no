"""Bundled-data smoke test (--self-test) for frozen builds and dev installs."""

from __future__ import annotations

from pathlib import Path

import pytest

from tempo_calc.self_test import run_self_test


def test_run_self_test_writes_nonempty_result(tmp_path: Path) -> None:
    out_file = tmp_path / "self_test_out.txt"
    run_self_test(out_file)
    assert out_file.is_file()
    text = out_file.read_text(encoding="utf-8")
    assert text.strip()
    assert "Self-test allocation" in text
    assert "Total estimated speed gain:" in text


def test_run_self_test_fails_on_missing_regions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    missing = tmp_path / "nope" / "regions.json"
    monkeypatch.setattr("tempo_calc.self_test.REGIONS_PATH", missing)
    with pytest.raises(FileNotFoundError, match=r"regions\.json"):
        run_self_test(tmp_path / "out.txt")
