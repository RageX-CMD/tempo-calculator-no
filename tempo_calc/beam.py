"""Beam-search width limits (CLI + GUI)."""

BEAM_MIN = 50
BEAM_MAX = 5000
BEAM_WARN_ABOVE = 2000
BEAM_DEFAULT = 500


def clamp_beam_width(value: int) -> int:
    return max(BEAM_MIN, min(BEAM_MAX, int(value)))
