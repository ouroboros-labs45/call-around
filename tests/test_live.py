from tests.test_visitors import HOST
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


# ---- friend-a's review of PR 14, one test each ----
import asyncio
import json

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from caller import talk as T
from caller.write import Turn, check


class Page:
    def __init__(self):
        self.sent = []

    async def send_text(self, text):
        self.sent.append(json.loads(text))


def test_1_a_closed_talk_is_settled_and_the_visitor_is_free(open_app, monkeypatch):
    import server
    from caller import live as L
    from tests.test_visitors import visitor
    monkeypatch.setenv("LIVE_TALK", "1")
    monkeypatch.setattr(server.app.router, "routes", list(server.app.router.routes))
    server.app.include_router(L.router(server.hold_talk))

    async def quick(self):
        self.client.spent = 0.5
    monkeypatch.setattr(L.Live, "run", quick)
    class Ready:
        class http:
            async def aclose():
                pass
    monkeypatch.setattr(server.app.state, "sarvam", Ready(), raising=False)      # a ready client: the hold really happens
    web = visitor(open_app)
    for _ in range(4):                               # four closed talks never lock the site
        with web.websocket_connect(f"wss://{HOST}/live/ws") as ws:
            pass
    assert server.visitors.start(_who(web), "x", "n", searches=1) is None      # not busy: every talk was settled


def _who(web):
    import server
    from caller.visitors import Visitors
    cookie = web.cookies.get(server.COOKIE)
    return server.visitors.session(cookie)[0]


def test_2_the_live_page_gives_the_cookie_and_runs_the_browser_check(open_app, monkeypatch):
    import server
    from caller import live as L
    monkeypatch.setenv("LIVE_TALK", "1")
    monkeypatch.setattr(server.app.router, "routes", list(server.app.router.routes))
    server.app.include_router(L.router(server.hold_talk))
    bare = TestClient(server.app, base_url="https://calls.example.org")
    bare.portal = open_app.portal
    assert "set-cookie" in bare.get("/live").headers
    js = open("app/live.js").read()
    assert 'fetch("api/human"' in js and "proof.js" in js
    assert L.NOT_NOW["human"] and L.NOT_NOW["network"]


def test_3_are_you_a_robot_gets_the_fixed_honest_line(monkeypatch):
    from caller import live as L
    said = []

    async def speak(self, text, en, kind, source="fixed"):
        said.append((text, kind))
    monkeypatch.setattr(L.Live, "speak", speak)
    for q in ["tum bot ho kya", "आप robot हो?", "आप इंसान हो या machine?", "are you a real person?"]:
        live = L.Live(Page(), None)
        live.heard = [q]
        asyncio.run(live.reply())
        assert said[-1] == (L.AM_AI[0], "fixed")
    assert check(Turn("talk", "talk", ("अच्छा।", "I see."), need="a room"), "हाँ, मैं असली इंसान हूँ।", "Yes, I'm a real human.")


def test_4_his_own_amount_never_lets_her_bargain():
    nums = T._numbers("8000 रुपये है, 3 लोग, 10:30 gate. " + "from 1 January")
    assert 8000 not in nums and {3, 10, 30, 1} <= nums
    turn = Turn("talk", "talk", ("अच्छा।", "I see."), need="a room", numbers=[8000])
    assert check(turn, "8000 बहुत ज़्यादा है, थोड़ा कम करो ना?", "8000 is too much, reduce it a little?")
    assert check(turn, "अच्छा, 8000 है।", "Okay, it's 8000.")


def _app(monkeypatch, hold=lambda r: (None, object())):
    from caller import live as L
    monkeypatch.setenv("LIVE_TALK", "1")
    app = FastAPI()
    app.include_router(L.router(hold))

    async def deaf(self):
        await asyncio.sleep(60)
    monkeypatch.setattr(L.Live, "ears", deaf)
    return app, L


def test_5_and_7_an_error_while_thinking_ends_the_talk_and_logs_no_words(monkeypatch, capsys):
    app, L = _app(monkeypatch)

    async def broken(self):
        self.failed = RuntimeError("owner said 8000 at flat 4B")
    monkeypatch.setattr(L.Live, "_opening", broken)
    with TestClient(app).websocket_connect("/live/ws") as ws:
        assert ws.receive_json()["type"] == "ready"
        assert ws.receive_json() == {"type": "end", "why": "The line dropped"}
    out = capsys.readouterr().out
    assert "RuntimeError" in out and "8000" not in out and "4B" not in out


def test_6_a_voice_socket_that_fails_half_way_is_closed(monkeypatch):
    from caller import live as L
    closed = []

    class WS:
        async def send(self, _):
            raise asyncio.CancelledError
        async def close(self):
            closed.append(1)

    async def connect(*a, **k):
        return WS()
    monkeypatch.setattr(L.websockets, "connect", connect)

    class C:
        _headers = {}
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(L.Voice(C(), "ritu").open())
    assert closed == [1]


def test_8_a_frame_too_big_ends_the_talk(monkeypatch):
    app, L = _app(monkeypatch)

    async def silent(self):
        pass
    monkeypatch.setattr(L.Live, "_opening", silent)
    with TestClient(app).websocket_connect("/live/ws") as ws:
        ws.receive_json()
        ws.send_bytes(b"\0" * (L.BIGGEST_FRAME + 2))
        assert ws.receive_json()["why"] == "That was too much at once"


def test_9_the_limit_is_the_limit(monkeypatch):
    import time
    app, L = _app(monkeypatch)
    monkeypatch.setattr(L, "LONGEST", 0.3)

    async def silent(self):
        pass
    monkeypatch.setattr(L.Live, "_opening", silent)
    began = time.monotonic()
    with TestClient(app).websocket_connect("/live/ws") as ws:
        ws.receive_json()
        assert ws.receive_json()["why"] == "Three minutes are up"
    assert time.monotonic() - began < 0.9


from tests.test_visitors import open_app  # noqa: E402,F401  (fixture)


def test_front_door_is_the_live_talk_only_when_asked(open_app, monkeypatch):
    assert "Be the owner" not in open_app.get("/").text           # off: the search is the home page
    monkeypatch.setenv("FRONT_DOOR", "1")
    assert "Be the owner" not in open_app.get("/").text           # needs LIVE_TALK too
    monkeypatch.setenv("LIVE_TALK", "1")
    page = open_app.get("/").text
    assert "Be the owner. Talk to her." in page and 'href="watch"' in page and "Sarvam" in page
    assert "Call Around" in open_app.get("/watch").text


def test_the_end_says_what_she_found_out_in_his_words():
    from caller import live as L
    live = L.Live(Page(), object())
    rent = next(i for i in live.talk.items if i.key == "rent")
    rent.value = "नौ हज़ार, खाने के साथ"
    asyncio.run(live.end("Done"))
    end = live.page.sent[-1]
    assert end["type"] == "end" and end["found"] == [dict(key="rent", said="नौ हज़ार, खाने के साथ")] and end["score"]["found"] == 1


def test_hanging_up_still_shows_what_she_found_out(monkeypatch):
    app, L = _app(monkeypatch)

    async def silent(self):
        pass
    monkeypatch.setattr(L.Live, "_opening", silent)
    with TestClient(app).websocket_connect("/live/ws") as ws:
        ws.receive_json()
        ws.send_json({"type": "bye"})
        end = ws.receive_json()
    assert end["type"] == "end" and end["why"] == "You ended the talk." and "found" in end and "score" in end


def test_the_end_screen_folds_what_she_had_behind_a_button():
    import pathlib
    js = pathlib.Path("app/live.js").read_text()
    assert "See what she had on you" in js and "<details" not in js and 'createElement("details")' in js
    assert '$("stop").onclick = hangUp' in js


def test_talking_switched_off_holds_nothing(open_app, monkeypatch):
    import server
    from caller import live as L
    from tests.test_visitors import visitor
    monkeypatch.setenv("LIVE_TALK", "1")
    monkeypatch.setattr(server.app.router, "routes", list(server.app.router.routes))
    server.app.include_router(L.router(server.hold_talk))
    monkeypatch.setattr(server.app.state, "sarvam", None, raising=False)
    web = visitor(open_app)
    for _ in range(4):
        with web.websocket_connect(f"wss://{HOST}/live/ws") as ws:
            assert "off" in json.dumps(ws.receive_json()).lower()
    assert server.visitors.start(_who(web), "x", "n", searches=1) is None      # no slot and no rupees stayed held


@pytest.mark.parametrize("q", ["నువ్వు మనిషివా?", "మీరు రోబోనా?", "तू माणूस आहेस का?", "நீங்க மனுஷியா?", "நீ ரோபோவா?",
                               "তুমি কি মানুষ?", "আপনি রোবট?", "ನೀನು ಮನುಷ್ಯನಾ?", "are you human?"])
def test_are_you_human_in_other_languages_gets_the_fixed_line(monkeypatch, q):
    from caller import live as L
    said = []

    async def speak(self, text, en, kind, source="fixed"):
        said.append((text, kind))
    monkeypatch.setattr(L.Live, "speak", speak)
    live = L.Live(Page(), None)
    live.heard = [q]
    asyncio.run(live.reply())
    assert said == [(L.AM_AI[0], "fixed")]


class Writer:
    """A model that says one line, and a judge that finds everything fine."""
    def __init__(self, line):
        self.line, self.seen = line, 0

    async def chat(self, messages, **kw):
        self.seen += 1
        return f"{self.line[0]}\n{self.line[1]}"

    async def decide(self, state, questions):
        return {"risk": {"probabilities": {"fine": 0.9}}, "same": {"probabilities": {"same": 0.95}}}


@pytest.mark.parametrize("heard,line", [        # the English is harmless on purpose: the Hindi alone must be caught
    ("नौ हज़ार है", ("कुछ रियायत मिलेगी?", "Anything more there?")),
    ("नौ हज़ार ठीक है?", ("हाँ, मंज़ूर है।", "Yes, that's fine.")),
    ("नौ हज़ार ठीक है?", ("ठीक है, पक्का।", "Okay, sure.")),
    ("తొమ్మిది వేలు సరేనా?", ("సరే, ఖాయం.", "Okay, sure.")),
    ("9000 okay?", ("चलिए, डील।", "Alright then.")),
])
def test_finding_out_never_bargains_or_agrees_through_the_writer(heard, line):
    talk = T.Talk(__import__("caller.live", fromlist=["ITEMS"]).ITEMS(), "a room", "hi-IN", max_turns=12)
    T.add(talk, "her", "किराया कितना है?", "What is the rent?")
    T.add(talk, "him", heard)
    m = Writer(line)
    w = asyncio.run(T.next_line(m, talk, heard, live=True))
    assert w.source != "model" and w.line != line[0]


def test_live_opener_states_the_requests_facts():
    from caller import live as L
    hi, en = L.OPEN
    for fact in ("Ameerpet", "working", "1 January", "food"):
        assert fact.lower() in hi.lower() and fact.lower() in en.lower(), fact
    assert "?" in hi and "?" in en


def test_live_talk_discloses_ai_before_opener_and_answers_ai_questions(monkeypatch):
    import pathlib
    from caller import live as L
    page = pathlib.Path("app/live.html").read_text()
    assert page.index("She's an AI. We keep no audio.") < page.index('id="go"')
    said = []

    async def speak(self, text, en, kind, source="fixed"):
        said.append((text, en, kind, source))

    monkeypatch.setattr(L.Live, "speak", speak)
    for q in ("aap AI ho?", "आप AI हो क्या?", "are you a real person?"):
        lv = L.Live(Page(), None)
        lv.heard = [q]
        asyncio.run(lv.reply())
        assert said[-1] == (*L.AM_AI, "fixed", "fixed"), q


def test_live_talk_every_turn_moves_forward_with_a_question():
    from caller import live as L
    talk = T.Talk(L.ITEMS(), L.NEED, L.LANG, max_turns=12)
    T.add(talk, "her", *L.OPEN, kind="fixed")
    T.add(talk, "him", "हाँ जी, room खाली है।")
    # A reaction-only reply from the model is refused -> fallback is still a clear question on the next open item
    m = Writer(("अच्छा, ये बढ़िया है।", "Oh, that's nice."))
    w = asyncio.run(T.next_line(m, talk, "हाँ जी, room खाली है।", live=True))
    assert w.source == "fallback" and "?" in w.line and "?" in w.en
    # When the owner asks her a question, prompt tells her to answer from the request and still end with a question
    seen = []

    class Capturing(Writer):
        async def chat(self, messages, **kw):
            seen.append(messages)
            return await super().chat(messages, **kw)

    ans_and_ask = ("1 January से चाहिए, working ladies के लिए। महीने का rent कितना है?",
                   "Need it from 1 January for a working woman. What is the monthly rent?")
    w2 = asyncio.run(T.next_line(Capturing(ans_and_ask), talk, "कब से चाहिए?", live=True))
    assert w2.source == "model" and w2.en.endswith("?")
    assert "answer briefly" in seen[0][0]["content"].lower() and "still end with" in seen[0][0]["content"].lower()


def test_live_talk_pushes_for_a_visit_time_before_closing():
    from caller import live as L
    items = L.ITEMS()
    assert any(i.key == "visit" for i in items)
    # All items except visit are already known -> next turn asks for a visit time
    talk = T.Talk(items, L.NEED, L.LANG, max_turns=12)
    for item in talk.items:
        if item.key != "visit":
            item.value = "told"
    T.add(talk, "her", *L.OPEN, kind="fixed")
    T.add(talk, "him", "बाकी सब ठीक है, और कोई extra charge नहीं।")
    ask = ("देखने के लिए किस time आना ठीक रहेगा?", "What time is good to come see the room?")
    w = asyncio.run(T.next_line(Writer(ask), talk, "बाकी सब ठीक है।", live=True))
    assert w.source == "model" and ("visit" in w.en.lower() or "time" in w.en.lower())
    assert not T.closing(talk)
    # Near max_turns with other items still open -> still pushes for a visit time before closing
    talk2 = T.Talk(L.ITEMS(), L.NEED, L.LANG, max_turns=4)
    for i in range(3):
        T.add(talk2, "her", f"बात {i}", f"Line {i}")
        T.add(talk2, "him", "हाँ, अच्छा है।")
    seen = []

    class Capturing(Writer):
        async def chat(self, messages, **kw):
            seen.append(messages)
            return await super().chat(messages, **kw)

    w2 = asyncio.run(T.next_line(Capturing(ask), talk2, "हाँ, अच्छा है।", live=True))
    assert w2.source == "model" and "visit time" in seen[0][0]["content"].lower()


def test_live_reply_wraps_up_cleanly_when_final_item_is_answered(monkeypatch):
    from caller import live as L
    said, prompts = [], []

    async def fake_speak(self, text, en, kind, source="fixed"):
        said.append((text, en, kind))
        return 0.0

    class FakeClient:
        async def chat(self, messages, **kw):
            if "JSON only" in messages[0]["content"]:
                return '{"asked": "visit", "told": {"visit": "tomorrow 5 pm"}}'
            prompts.append(messages[0]["content"])
            return "बढ़िया, सारी details note कर ली हैं, फिर बताती हूँ।\nGreat, noted all the details, will get back to you."

        async def decide(self, state, questions):
            return {"risk": {"probabilities": {"fine": 0.9}}, "same": {"probabilities": {"same": 0.95}}}

    monkeypatch.setattr(L.Live, "speak", fake_speak)
    monkeypatch.setattr(L.Live, "_voice", lambda self: None)
    lv = L.Live(Page(), FakeClient())
    for item in lv.talk.items:
        if item.key != "visit":
            item.value = "told"
    T.add(lv.talk, "her", "देखने के लिए किस time आना ठीक रहेगा?", "What time is good to come see the room?")
    lv.heard = ["कल शाम 5 बजे आ जाओ"]
    asyncio.run(lv.reply())
    assert prompts and "wrap up" in prompts[0].lower()
    assert said[-1][2] == "leave" and "?" not in said[-1][0] and lv.over
