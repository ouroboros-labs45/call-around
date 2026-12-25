"""The app: details, searches kept on this computer, practice owners and real people in one search, and who can reach what. Sarvam is faked."""
import asyncio
import json
import re
from dataclasses import replace

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import server
from caller import hunt as hunts
from caller import person
from caller import search as searches
from caller.agent import Call, Place, Question
from caller.answer import answer, rank, row
from caller.board import Board
from caller.brief import NeedMore, draft, finish, same_name
from caller.examples import PG
from caller.search import Search, links
from tests.test_calls import Fake, hear

DRAFT = dict(refuse="no", want="stitching of 2 blouses", kind="service", place_type="tailor", area="Kondapur", when="by Friday", who="", budget=1200, limit=None, per="job",
             ask_price=True, bargain=True, about="", must=["lining"], questions=["Is there a trial fitting?"], basics=[dict(label="Fabric", ask="Do you have the cloth already?")])
WORDS = dict(want_in=dict(hi="शुक्रवार तक 2 blouse की सिलाई", te="శుక్రవారం లోపు 2 blouse కుట్టడం"), area_in=dict(hi="कोंडापुर", te="కొండాపూర్"),
             must=[dict(words=[], hi="lining", te="lining", en="lining")], questions=[dict(kind="yes_no", hi="क्या trial fitting होगी?", te="Trial fitting ఉంటుందా?", en="Is there a trial fitting?")])
ASKED = "I need 2 blouses stitched by Friday in Kondapur, around 1200"


class Pretend:
    """Sarvam for a whole search. `ears`: what each person says after each of our lines."""
    max_rupees, spent = 20, 0.0

    def __init__(self, *words, says=()):
        self.words, self.says, self.seen = list(words), list(says), []

    class http:
        @staticmethod
        async def aclose():
            pass

    async def chat(self, messages, schema=None, **_):
        fields = (schema or {}).get("properties", {})
        self.seen.append(json.dumps(messages, ensure_ascii=False))
        if "refuse" in fields:
            return json.dumps(DRAFT)
        if "want_in" in fields:
            return json.dumps(self.words.pop(0) if self.words else WORDS)
        if "usual_price" in fields:
            return json.dumps(dict(usual_price=1200, q1=["yes"] * 5))
        if "available" in fields:
            words = json.loads(messages[1]["content"])["Their latest words"]
            amounts = [int(n) for n in re.findall(r"\d{3,}", words)]
            note = dict.fromkeys(fields) | {k: False for k, v in fields.items() if v == {"type": "boolean"}}
            return json.dumps(note | dict(available="yes", item_1="included", other_charges="none", answer_1="yes", english="Yes, we can") | (dict(price=amounts[0]) if amounts else {}) | dict(agreed_to_our_amount="final" in words))
        turn = len(messages) // 2
        return "Yes, we can do it" if turn == 1 else f"{max(700, 1100 - 50 * turn)}, lining included, nothing else"

    async def decide(self, state, questions):
        good = ("stated", "gives_it", "firm", "yes", "supported")
        return {k: dict(probability=0.95, probabilities={c: 0.95 if c in good else 0.01 for c in q.get("criteria", {})}) for k, q in questions.items()}

    async def speak(self, *_):
        yield bytes(640)

    def listen(self, lang, silence_ms=600):
        return Ear(self)


class Ear:
    def __init__(self, client):
        self.client, self.queue = client, asyncio.Queue()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        pass

    async def feed(self, pcm):
        text = pcm.decode()
        await self.queue.put(dict(event="transcript.final", text=text, words=[]))

    async def events(self):
        while True:
            yield await self.queue.get()


class Phone:
    """The page of someone who opened a call link. `answers` are said one by one, each after one of our lines."""

    def __init__(self, *answers):
        self.answers, self.inbox, self.lines, self.closed = list(answers), asyncio.Queue(), [], False

    async def send_text(self, raw):
        message = json.loads(raw)
        if message["type"] == "say":
            self.lines.append(message["text"])
            asyncio.get_running_loop().call_later(0.05, self._answer)

    def _answer(self):
        if self.answers:
            words = self.answers.pop(0)
            self.inbox.put_nowait(words if isinstance(words, dict) else dict(type="websocket.receive", bytes=words.encode()))

    async def send_bytes(self, _):
        if self.closed:
            raise WebSocketDisconnect(1006)

    async def receive(self):
        return await self.inbox.get()

    async def close(self):
        self.closed = True
        self.inbox.put_nowait(dict(type="websocket.disconnect"))


HANG_UP, DROP = dict(type="websocket.receive", text="hangup"), dict(type="websocket.disconnect")


@pytest.fixture(autouse=True)
def folders(tmp_path, monkeypatch):
    monkeypatch.setattr(searches, "FOLDER", tmp_path / "searches")
    monkeypatch.setattr(hunts, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(server, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(person, "PAUSE", 0.01)
    monkeypatch.setattr(person, "QUIET", 0.6)
    monkeypatch.setattr(server, "open_searches", {})
    links.clear()


@pytest.fixture
def web(monkeypatch):
    monkeypatch.setenv("LIVE", "1")
    monkeypatch.setenv("SARVAM_API_KEY", "none")
    monkeypatch.setattr(server, "Sarvam", Pretend)
    with TestClient(server.app, base_url="http://localhost:8000") as client:
        yield client


async def ready(client) -> Search:
    s = Search(ASKED, await draft(client, ASKED))
    s.brief, s.left_out = await finish(client, s.details)
    s.practice = await server.invent_places(client, s.brief, owners=server.OWNERS)
    return s


async def with_people(client, *phones, practice=()):
    """A search where each phone takes one call link. Returns the finished search."""
    s = await ready(client)
    s.start(client, list(practice), [dict(name=f"Person {n}", lang="en-IN") for n, _ in enumerate(phones, 1)])
    s.hunt.real_time = False
    lines = list(links.values())
    s.hunt.task = asyncio.create_task(s.run())
    talks = [asyncio.create_task(line.serve(phone)) for line, phone in zip(lines, phones)]
    await asyncio.wait_for(s.hunt.task, 30)
    for t in talks:
        t.cancel()
    return s


# ---- details ----

def test_a_request_becomes_details_and_basics_are_told_to_places():
    async def go():
        d = await draft(Pretend(), ASKED)
        assert (d["want"], d["area"], d["when"], d["budget"], d["must"]) == ("Stitching of 2 blouses", "Kondapur", "by Friday", 1200, ["lining"])
        d["basics"][0]["answer"] = "two metres of cotton"
        return await finish(Pretend(), d)
    brief, left_out = asyncio.run(go())
    assert "Fabric: two metres of cotton." in brief.about and not left_out and brief.want_in["en-IN"] == "stitching of 2 blouses, by Friday"


@pytest.mark.parametrize("want_in", [
    dict(hi="शनिवार को 2 BHK shifting", te="శనివారం 2 BHK shifting"),             # another request altogether
    dict(hi="शुक्रवार तक 3 blouse की सिलाई", te="శుక్రవారం లోపు 3 blouse కుట్టడం"),         # another number
    dict(hi="शुक्रवार तक blouse की सिलाई", te="శుక్రవారం లోపు blouse కుట్టడం"),             # the number is gone
])
def test_a_translation_that_changes_the_request_is_never_spoken(want_in):
    wrong = WORDS | dict(want_in=want_in)

    async def go(client):
        return await finish(client, await draft(client, ASKED))
    assert "2 blouse" in asyncio.run(go(Pretend(wrong)))[0].want_in["hi-IN"], "a second try may be right"
    with pytest.raises(NeedMore, match="Hindi and Telugu"):
        asyncio.run(go(Pretend(wrong, wrong, wrong)))


def test_extra_must_haves_go_and_a_wrong_script_becomes_the_english_word():
    async def go():
        d = await draft(Pretend(), ASKED)
        d["when"] = "from the 5th"
        lining, room = dict(words=[], hi="లైనింగ్", te="లైనింగ్", en="lining"), dict(words=[], hi="room", te="room", en="room")
        return await finish(Pretend(WORDS | dict(want_in=dict(hi="5th से 2 blouse की सिलाई", te="5th నుండి 2 blouse కుట్టడం"), must=[lining, room])), d)
    brief, left_out = asyncio.run(go())
    assert [i.say for i in brief.must_include] == [{"hi-IN": "lining", "te-IN": "లైనింగ్", "en-IN": "lining"}] and not left_out


def test_my_becomes_their_and_a_stray_one_goes():
    d = dict(want="A cake for my mother", place_type="cake shop", area="Kondapur", when="", who="", about="", kind="thing", budget=None, limit=None, per="job", ask_price=True, bargain=True, must=[], questions=[], basics=[])
    brief, _ = asyncio.run(finish(Pretend(WORDS | dict(want_in=dict(hi="मम्मी के लिए 1 cake", te="అమ్మ కోసం 1 cake"), must=[], questions=[])), d))
    assert brief.want_in == {"hi-IN": "मम्मी के लिए cake", "te-IN": "అమ్మ కోసం cake", "en-IN": "a cake for their mother"} and not brief.reason


@pytest.mark.parametrize("plain, spelled, same", [
    ("Kondapur", "कोंडापुर", True), ("LB Nagar", "ఎల్బీ నగర్", True), ("Dilsukhnagar", "दिलसुखनगर", True), ("Secunderabad", "సికింద్రాబాద్", True), ("Himayatnagar", "హిమాయత్ నగర్", True),
    ("Tarnaka", "तार्नाका", True), ("Kukatpally", "కూకట్‌పల్లి", True), ("Jubilee Hills", "జూబ్లీ హిల్స్", True), ("Begumpet", "बेगमपेट", True), ("Miyapur", "మియాపూర్", True), ("Madhapur", "మాధాపూర్", True),
    ("Gachibowli", "गचीबोली", True), ("Alwal", "ఆల్వాల్", True), ("Uppal", "उप्पल", True), ("Gachibowli", "कोंडापुर", False), ("Gachibowli", "కొండాపూర్", False), ("Tarnaka", "मियापुर", False), ("Alwal", "ఉప్పల్", False)])
def test_an_area_is_never_swapped_for_another(plain, spelled, same):
    assert same_name(plain, spelled) is same


def test_a_plain_question_is_answered_by_the_answers():
    async def go():
        b = replace(PG.brief, ask_price=False, bargain=False, questions=[Question("Open at 5", "yes_no", {g: "Are you open at 5 am?" for g in ("hi-IN", "te-IN", "en-IN")})])
        rows = []
        for n, said in (("a", "no, from 6 am"), ("b", "yes, on weekdays"), ("c", None)):
            c = Call(Fake(), b, Place(n, f"Gym {n}", "en-IN"), Board())
            c.facts.available = True
            c.facts.answers = {"Open at 5": said} if said else {}
            rows.append(row(c))
        return answer(b, sorted(rows, key=rank)), answer(b, [rows[0]])
    got, none = asyncio.run(go())
    assert got["title"] == "Gym b said yes." and got["place"] == "b" and "Gym a: no, from 6 am." in got["detail"] and "Gym c: did not say." in got["detail"]
    assert none["title"] == "No one said yes." and none["place"] is None


@pytest.mark.parametrize("told, fits, spoken", [(1.0, 1.0, True), (0.1, 1.0, False), (1.0, 0.1, False)])
def test_an_answer_must_be_in_the_facts_and_answer_the_question(told, fits, spoken):
    c = Call(Fake(dict(available="yes", asked_us_something=True, our_answer="They are a student.", our_answer_in_english="They are a student.")), PG.brief, Place("a", "A", "en-IN"), Board())
    c.client.told, c.client.fits = told, fits
    c.start()
    say = hear(c, "Yes. Which college is it?")
    assert ("They are a student." in say.text) is spoken
    assert bool(c.unanswered) is not spoken


# ---- searches ----

def test_a_search_is_kept_opened_again_and_deleted(tmp_path):
    async def go():
        client = Pretend()
        s = await ready(client)
        s.start(client, ["p1", "p4"], [])
        s.hunt.real_time = False
        await s.run()
        return s
    s = asyncio.run(go())
    again = Search.load(s.folder)
    assert again.view()["results"] == json.loads(json.dumps(s.view()["results"])) and again.best()["title"] == s.best()["title"] and again.brief == s.brief
    assert again.can_ring_back("p1") and again.minds["p1"]
    again.delete()
    assert not s.folder.exists() and not list((tmp_path / "runs").glob("*"))


def test_an_app_closed_during_a_call_says_so():
    async def go():
        client = Pretend()
        s = await ready(client)
        s.start(client, ["p1"], [])
        s.save()
        return s
    s = Search.load(asyncio.run(go()).folder)
    call = s.rounds[0]["calls"]["p1"]
    assert call["state"] == "ended" and "closed" in call["outcome"] and not s.busy


def test_bargaining_again_asks_for_the_new_target_and_remembers():
    async def go():
        client = Pretend()
        s = await ready(client)
        s.start(client, ["p4"], [])
        s.hunt.real_time = False
        await s.run()
        first = s.results()[0]
        with pytest.raises(NeedMore, match="below"):
            s.again(client, first["to_compare"], ["p4"])
        assert len(s.rounds) == 1
        s.again(client, 750, ["p4"])
        s.hunt.real_time = False
        await s.run()
        return s, first
    s, first = asyncio.run(go())
    said = " ".join(x["text"] for x in s.rounds[1]["calls"]["p4"]["lines"] if x["who"] == "us")
    assert "₹750" in said and s.brief.budget == 1200 and s.results()[0]["first_amount"] == first["first_amount"]


# ---- real people on links ----

def test_a_person_takes_a_call_from_start_to_finish():
    phone = Phone("Yes, I can", "1100", "nothing else, lining is included", "ok 1000", "yes, 1000 is final", "yes", "yes", "yes")
    s = asyncio.run(with_people(Pretend(), phone))
    best = s.best()
    assert "AI" in phone.lines[0] and "recorded" in phone.lines[0]
    assert best["kind"] == "person" and best["title"].startswith("Person 1: ₹1,000") and not links
    assert s.rounds[0]["calls"]["link1"]["link"] is None


def test_a_person_is_never_told_a_practice_price():
    """Practice owners go lower than the person, and the person is only ever told what other people said."""
    talk = ("Yes, I can", "1150", "nothing else, lining is included", "no, 1150", "no, 1150", "no, 1150", "yes, 1150 is final", "yes", "yes", "yes")
    alone = Phone(*talk)
    s = asyncio.run(with_people(Pretend(), alone, practice=["p1", "p3", "p4"]))
    practice = {r["amount"] for r in s.results() if r["kind"] == "practice"}
    assert practice and min(practice) < 1150
    assert not any("another place" in x or "Another place" in x for x in alone.lines) and not s.rounds[0]["calls"]["link1"]["lines"][-1].get("rival")
    assert not any(f"{p:,}" in x for p in practice - {1150, 1200} for x in alone.lines)
    best = s.best()
    assert best["kind"] == "person" and best["mixed"] and "Practice owners (AI, not real offers)" in s.summary()


def test_hanging_up_declining_and_not_picking_up(monkeypatch):
    s = asyncio.run(with_people(Pretend(), Phone("Yes, I can", HANG_UP)))
    assert "hung up" in s.rounds[0]["calls"]["link1"]["outcome"].lower()

    async def alone(act):
        client = Pretend()
        s = await ready(client)
        s.start(client, [], [dict(name="Meena", lang="hi-IN")])
        s.hunt.task = asyncio.create_task(s.run())
        await asyncio.sleep(0.05)
        act(next(iter(links.values())))
        await asyncio.wait_for(s.hunt.task, 5)
        return s.rounds[0]["calls"]["link1"]["outcome"].lower()
    assert "declined" in asyncio.run(alone(lambda line: line.decline()))
    monkeypatch.setattr(person, "PICK_UP", 0.1)
    assert "nobody" in asyncio.run(alone(lambda line: None))


def test_a_dropped_connection_can_come_back(monkeypatch):
    async def go(comes_back):
        monkeypatch.setattr(person, "COME_BACK", 0.4)
        client = Pretend()
        s = await ready(client)
        s.start(client, [], [dict(name="Meena", lang="en-IN")])
        line = next(iter(links.values()))
        s.hunt.task = asyncio.create_task(s.run())
        await line.serve(Phone("Yes, I can", DROP))
        if comes_back:
            await asyncio.wait_for(line.serve(Phone("1100", "nothing else, lining is included", "ok 1000", "yes, 1000 is final", "yes", "yes", "yes")), 20)
        await asyncio.wait_for(s.hunt.task, 20)
        return s
    assert "₹1,000" in asyncio.run(go(True)).best()["title"]
    assert "dropped" in asyncio.run(go(False)).rounds[0]["calls"]["link1"]["outcome"].lower()


def test_a_connection_lost_in_the_middle_of_our_line_is_not_the_end():
    async def go():
        client = Pretend()
        s = await ready(client)
        s.start(client, [], [dict(name="Meena", lang="en-IN")])
        line = next(iter(links.values()))
        s.hunt.task = asyncio.create_task(s.run())
        first = Phone()
        first.closed = True                                  # every sound we send fails, before the page is noticed gone
        lost = asyncio.create_task(line.serve(first))
        await asyncio.sleep(0.1)
        await first.close()
        await lost
        phone = Phone("Yes, I can", "1100", "nothing else, lining is included", "ok 1000", "yes, 1000 is final", "yes", "yes", "yes")
        await asyncio.wait_for(line.serve(phone), 20)
        await asyncio.wait_for(s.hunt.task, 20)
        return s, phone
    s, phone = asyncio.run(go())
    assert "recorded" in phone.lines[0] and "₹1,000" in s.best()["title"]


BOOKING = "Booking और payment मैं नहीं कर सकती, वो ख़ुद देखेंगे। तो food मिलाकर ₹7,800 महीना, पक्का ना?"


@pytest.mark.parametrize("ours, heard, ends, theirs", [      # heard on a loudspeaker without echo cancelling, 25 December
    ("तो food मिलाकर ₹8,200 महीना final मान लूँ?", "मिलाकर ₹8200 महीना final मान लूँ? हाँ, ₹7800 final है।", 3.0, "हाँ, ₹7800 final है।"),
    ("Rahul के लिए पूछ रही हूँ। और महीने का कितना है?", "राहुल के लिए पूछ रही हूँ और महीने का कितना है? 8500 महीना है।", 5.3, "8500 महीना है।"),
    (BOOKING, "और payment मैं नहीं कर सकती हूं", 9.0, "हूं"),
    ("तो ₹8,200 महीना final मान लूँ?", "8200 महीना final मान लो", 0.0, "8200 महीना final मान लो"),                # they repeat us after we stopped
    ("How much in total?", "1100 in total", 4.0, "1100 in total"),
])
def test_our_own_voice_is_taken_out_of_what_they_said(ours, heard, ends, theirs):
    line = person.PersonLine(None, Place("you", "You", "hi-IN"))
    line.saying, line.quiet_from = ours, ends - person.TRAIL
    words = [dict(text=w, start=0.5 * n, end=0.5 * n + 0.4) for n, w in enumerate(heard.split())]
    text, left = line._theirs(heard, words)
    assert text == theirs and len(left) == len(theirs.split())


@pytest.mark.parametrize("ours, heard, theirs", [            # the same, when the word times are of no use
    ("नमस्ते जी, Rahul के लिए Ameerpet में 5th से PG room चाहिए। मैं उनकी AI assistant हूँ, call record हो रही है। आपके यहाँ मिल जाएगा?",
     "नमस्ते जी, राहुल के लिए अमीरपेट में 5th से PG room चाहिए। मैं उनकी AI assistant हूँ। Call record हो रही है, आपके यहाँ मिल जाएगा। नमस्ते, अरे वाह! अब AI phone करेगा?", "नमस्ते, अरे वाह! अब AI phone करेगा?"),
    ("जी हाँ, AI ही हूँ, Rahul की तरफ़ से। इसमें food भी आ गया ना? बाकी और कोई charge तो नहीं?",
     "जी हाँ, AIG में Rahul की तरफ से। बाकी और कोई charge तो नहीं? हाँ, खाना included है। बाकी कोई charge नहीं है।", "हाँ, खाना included है। बाकी कोई charge नहीं है।"),
    ("अरे, ये तो थोड़ा ज़्यादा है। उनका मन food मिलाकर ₹7,500 महीना का था। इतने में कर दीजिए ना?",
     "थोड़ा ज़्यादा है। उनका मन food मिलाकर ₹7500 महीना का था। इतने में कर दीजिए ना। अरे भाई, अभी तो शुरू किया है। चलो, ₹8200 कर देता हूँ।", "अरे भाई, अभी तो शुरू किया है। चलो, ₹8200 कर देता हूँ।"),
    ("तो food मिलाकर ₹8,200 महीना final मान लूँ?", "मिलाकर ₹8200 महीना final मान लूँ? हाँ, ₹8200 final है।", "हाँ, ₹8200 final है।"),
    ("तो food मिलाकर ₹8,200 महीना final मान लूँ?", "नहीं भाई, 8500 महीना", "नहीं भाई, 8500 महीना"),
])
def test_with_a_loudspeaker_our_whole_line_is_taken_out(ours, heard, theirs):
    line = person.PersonLine(None, Place("you", "You", "hi-IN"))
    line.saying, line.echoing, line.quiet_from = ours, True, 0.0
    assert line._theirs(heard, [dict(text=w, start=99, end=99) for w in heard.split()])[0] == theirs
    assert line._theirs(heard, [])[0] == theirs
    line.echoing = False
    assert line._theirs(heard, [dict(text=w, start=99, end=99) for w in heard.split()])[0] == heard, "earphones: nothing to take out"


def test_only_their_own_words_interrupt_us():
    line = person.PersonLine(None, Place("you", "You", "hi-IN"))
    line.saying = BOOKING
    assert line._new_words("बुकिंग और पेमेंट") == 0 and line._new_words("बुकिंग और") < 2
    assert line._new_words("रुको भाई, 7800 नहीं") >= 2 and line._new_words("arre bhai suno") >= 2


# ---- the server ----

def test_nothing_runs_without_the_switch(monkeypatch):
    monkeypatch.setenv("LIVE", "0")
    monkeypatch.setattr(server, "Sarvam", lambda: pytest.fail("no Sarvam client may exist when live is off"))
    with TestClient(server.app, base_url="http://localhost:8000") as web:
        assert web.get("/api/status").json()["live"] is False
        assert web.post("/api/searches", json=dict(request=ASKED)).status_code == 403
        with web.websocket_connect("ws://localhost:8000/ws/dictate/en-IN") as socket, pytest.raises(WebSocketDisconnect):
            socket.receive_text()


def test_from_request_to_calls_over_http(web):
    s = web.post("/api/searches", json=dict(request=ASKED)).json()
    assert s["step"] == "details" and s["details"]["want"] == "Stitching of 2 blouses"
    url = f"/api/searches/{s['id']}"
    assert web.post(url + "/calls", json=dict(practice=["p1"])).status_code == 409, "details first"
    s = web.put(url + "/details", json=s["details"] | dict(limit=1500)).json()
    assert s["step"] == "who" and len(s["practice"]) == 5 and "1,500" in s["plan"]["limit_text"]
    assert web.post(url + "/calls", json={}).status_code == 422
    s = web.post(url + "/calls", json=dict(practice=["p5"], people=[dict(name="Meena", lang="te-IN")])).json()
    call = next(c for c in s["rounds"][0]["calls"] if c["kind"] == "person")
    token = call["link"].split("/c/")[1]
    assert len(token) >= 32
    with TestClient(server.door) as door:
        info = door.get(f"/c/{token}/info")
        assert info.json()["want"] == "stitching of 2 blouses" and "1500" not in info.text and "1200" not in info.text
    assert web.delete(url).json() == dict(ok=True) and web.get(url).status_code == 404


def test_real_places_are_saved_but_never_called(web):
    s = web.post("/api/searches", json=dict(request=ASKED)).json()
    url = f"/api/searches/{s['id']}"
    real = dict(name="Made Up Tailors", phone="+91" + "9" * 10)
    assert web.put(url + "/saved", json=dict(places=[real])).json()["saved"][0]["name"] == "Made Up Tailors"
    s = web.put(url + "/details", json=s["details"]).json()
    assert not s["rounds"] and "Made Up Tailors" not in json.dumps(s["practice"])
    assert web.post(url + "/calls", json=dict(practice=["Made Up Tailors"])).json()["rounds"][0]["calls"] == []


def test_only_this_computer_and_its_own_page_can_use_the_app(web):
    assert web.get("/api/searches").status_code == 200
    assert web.get("/api/searches", headers=dict(host="evil.example")).status_code == 403
    assert web.get("/api/searches", headers=dict(origin="https://evil.example")).status_code == 403
    url = f"ws://localhost:8000/ws/searches/{web.post('/api/searches', json=dict(request=ASKED)).json()['id']}"
    with web.websocket_connect(url, headers=dict(origin="http://localhost:8000")) as socket:
        assert json.loads(socket.receive_text())["type"] == "search"
    with pytest.raises(WebSocketDisconnect), web.websocket_connect(url, headers=dict(origin="https://evil.example")) as socket:
        socket.receive_text()


def test_a_call_link_opens_that_call_and_nothing_else(monkeypatch):
    monkeypatch.setenv("LIVE", "1")
    monkeypatch.setenv("SARVAM_API_KEY", "none")
    with TestClient(server.door) as door:
        for path in ("/", "/api/searches", "/api/status", "/example/", "/clips/a/b.wav", "/c/nothing/info", "/app/../server.py", "/app/fonts/../../server.py"):
            assert door.get(path).status_code == 404, path
        assert door.get("/c/anything").headers["referrer-policy"] == "no-referrer"

        line = person.PersonLine(None, Place("you", "You", "en-IN"))
        served = []

        async def serve(socket):
            served.append(line.seat)
            await socket.receive()
        line.serve = serve
        links["secret"] = line
        with door.websocket_connect("/c/secret/ws?seat=aaaaaaaa"):
            for seat in ("bbbbbbbb", ""):
                with door.websocket_connect(f"/c/secret/ws?seat={seat}") as second, pytest.raises(WebSocketDisconnect):
                    second.receive_text()
        with door.websocket_connect("/c/secret/ws?seat=aaaaaaaa"):
            pass
        monkeypatch.setenv("LIVE", "0")
        with door.websocket_connect("/c/secret/ws?seat=aaaaaaaa") as off, pytest.raises(WebSocketDisconnect):
            off.receive_text()
    assert served == ["aaaaaaaa", "aaaaaaaa"]
