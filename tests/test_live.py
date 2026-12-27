from caller import live


def test_stop_words_stop_her_alone():
    assert live.over_her("रुको", "अच्छा, सुबह और रात।") == "stop"
    assert live.over_her("ek minute", "") == "stop"


def test_haan_and_her_own_words_never_stop_her():
    her = "अच्छा, सुबह और रात। दोपहर वाला भी है क्या?"
    assert live.over_her("हाँ", her) == ""
    assert live.over_her("हम्म अच्छा", her) == ""
    assert live.over_her("दोपहर वाला", her) == ""


def test_two_real_words_stop_her():
    assert live.over_her("बिजली का meter", "अच्छा, सुबह और रात।") == "talk"


def test_off_unless_asked(monkeypatch):
    monkeypatch.delenv("LIVE_TALK", raising=False)
    assert not live.router(lambda r: None).routes
    monkeypatch.setenv("LIVE_TALK", "1")
    assert {r.path for r in live.router(lambda r: None).routes} == {"/live", "/live/ws"}
