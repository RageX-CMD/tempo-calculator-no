"""App Session state (P2#9)."""

from __future__ import annotations

from tempo_calc.session import Session


def test_session_publish_legacy_models():
    session = Session()
    session.current_levels["amulette"] = 3
    session.teamarbeit_roster[(1, 0)] = 2
    session.publish_legacy_models()
    from tempo_calc import models

    assert models.current_levels["amulette"] == 3
    assert models.teamarbeit_roster[(1, 0)] == 2
