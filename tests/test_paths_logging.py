"""Logging setup must not leak handles (P3#18)."""

from __future__ import annotations

import time
from pathlib import Path

from tempo_calc import paths


def test_second_setup_logging_closes_prior_faulthandler(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(paths, "LOG_DIR", tmp_path / "logs")
    paths._FAULTHANDLER_ATEXIT_REGISTERED = False
    first = paths._setup_logging(verbose=False)
    assert first is not None
    first_stream = paths._FAULTHANDLER_STREAM
    assert first_stream is not None
    assert not first_stream.closed
    time.sleep(1.05)
    paths._setup_logging(verbose=False)
    assert first_stream.closed
