from tempo_calc.session import Session


def test_session_holds_levels_and_roster():
    session = Session()
    session.current_levels["amulette"] = 3
    session.teamarbeit_roster[(1, 0)] = 2
    assert session.current_levels["amulette"] == 3
