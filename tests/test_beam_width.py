"""Beam width clamp (P3#11)."""

from __future__ import annotations

from tempo_calc.beam import BEAM_MAX, BEAM_MIN, BEAM_WARN_ABOVE, clamp_beam_width


def test_clamp_beam_width():
    assert clamp_beam_width(10) == BEAM_MIN
    assert clamp_beam_width(99_999) == BEAM_MAX
    assert clamp_beam_width(500) == 500
    assert BEAM_WARN_ABOVE < BEAM_MAX
