from tempo_calc.session import Session

def test_session_holds_levels_and_roster():
    s=Session(); s.current_levels["amulette"]=3; s.teamarbeit_roster[(1,0)]=2
    assert s.current_levels["amulette"]==3
