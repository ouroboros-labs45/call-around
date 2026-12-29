"""The app: details, searches kept on this computer, practice owners and real people in one search, and who can reach what. Sarvam is faked."""
import asyncio
import json
import re
import shutil
import subprocess
import time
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
from caller.board import Board, Quote
from caller.brief import NeedMore, draft, finish, same_name
from caller.examples import PG
from caller.charges import Charge, heard_charges, merged
from caller.money import numbers, reveals
from caller.private import about_money, odd_amount
from caller.search import Search, links
from tests.test_calls import Fake, hear

DRAFT = dict(refuse="no", want="stitching of a blouse", kind="service", place_type="tailor", area="Kondapur", when="by Friday", who="", budget=1200, limit=None, per="job",
             ask_price=True, bargain=True, about="", must=["lining"], to_ask=[], questions=["Is there a trial fitting?"], basics=[dict(label="Fabric", ask="Do you have the cloth already?")])
WORDS = dict(want_in=dict(hi="blouse की सिलाई", te="blouse కుట్టడం"), when_in=dict(hi="शुक्रवार तक", te="శుక్రవారం లోపు"), area_in=dict(hi="कोंडापुर", te="కొండాపూర్"),
             must=[dict(words=[], hi="lining", te="lining", en="lining")], questions=[dict(kind="yes_no", hi="क्या trial fitting होगी?", te="Trial fitting ఉంటుందా?", en="Is there a trial fitting?")])
ASKED = "I need a blouse stitched by Friday in Kondapur, around 1200"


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
        if "low" in fields:
            return json.dumps(dict(what_it_involves="cloth and stitching", low=1100, high=1400))
        if "q1" in fields:
            return json.dumps({k: ["yes"] * 5 for k in fields})
        if "available" in fields:
            words = json.loads(messages[1]["content"])["Their latest words"]
            amounts = [int(n) for n in re.findall(r"\d{3,}", words)]
            note = dict.fromkeys(fields) | {k: False for k, v in fields.items() if v == {"type": "boolean"}}
            return json.dumps(note | dict(available="yes", item_1="included", other_charges=[], answer_1="yes", english="Yes, we can") | (dict(price=amounts[0]) if amounts else {}) | dict(agreed_to_our_amount="final" in words))
        turn = len(messages) // 2
        return "Yes, we can do it" if turn == 1 else f"{max(700, 1100 - 50 * turn)}, lining included, nothing else"

    async def decide(self, state, questions):
        good = ("stated", "all_in", "gives_it", "firm", "yes", "supported")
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
        await self.queue.put(dict(event="transcript.partial" if text[0] == "~" else "transcript.final", text=text.strip("~"), words=[]))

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
            if isinstance(words, str):       # our line has been played, then they speak
                self.inbox.put_nowait(dict(type="websocket.receive", text="quiet"))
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
    s = Search(ASKED, await draft(client, ASKED) | dict(count=None))         # as one job. Prices for each have their own tests, in test_group.py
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
        assert (d["want"], d["area"], d["when"], d["budget"], d["must"]) == ("Stitching of a blouse", "Kondapur", "by Friday", 1200, ["lining"])
        d["basics"][0]["answer"] = "two metres of cotton"
        return await finish(Pretend(), d)
    brief, left_out = asyncio.run(go())
    assert "Fabric: two metres of cotton." in brief.about and not left_out and (brief.want_in["en-IN"], brief.when_in["en-IN"]) == ("stitching of a blouse", "by Friday")


@pytest.mark.parametrize("want_in", [
    dict(hi="शनिवार को 2 BHK shifting", te="శనివారం 2 BHK shifting"),             # another request altogether
    dict(hi="शुक्रवार तक 3 जेब वाले कुर्ते की सिलाई", te="శుక్రవారం లోపు 3 జేబుల కుర్తా కుట్టడం"),         # another number
    dict(hi="शुक्रवार तक कुर्ते की सिलाई", te="శుక్రవారం లోపు కుర్తా కుట్టడం"),             # the number is gone
    dict(hi="5 जनवरी से 2 जेब वाले कुर्ते की सिलाई", te="5 జనవరి నుంచి 2 జేబుల కుర్తా కుట్టడం"),       # the day has its own place
])
def test_a_translation_that_changes_the_request_is_never_spoken(want_in, monkeypatch):
    monkeypatch.setitem(DRAFT, "want", "stitching of a kurta with 2 pockets")
    monkeypatch.setitem(WORDS, "want_in", dict(hi="2 जेब वाले कुर्ते की सिलाई", te="2 జేబుల కుర్తా కుట్టడం"))
    wrong = WORDS | dict(want_in=want_in)

    async def go(client):
        return await finish(client, await draft(client, ASKED) | dict(count=None))
    assert "2 जेब" in asyncio.run(go(Pretend(wrong)))[0].want_in["hi-IN"], "a second try may be right"
    with pytest.raises(NeedMore, match="Hindi and Telugu"):
        asyncio.run(go(Pretend(wrong, wrong, wrong)))


def test_extra_must_haves_go_and_a_wrong_script_becomes_the_english_word():
    async def go():
        d = await draft(Pretend(), ASKED)
        d["when"] = "from the 5th"
        lining, room = dict(words=[], hi="లైనింగ్", te="లైనింగ్", en="lining"), dict(words=[], hi="room", te="room", en="room")
        return await finish(Pretend(WORDS | dict(when_in=dict(hi="5th से", te="5th నుండి"), must=[lining, room])), d)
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
    asyncio.run(again.delete())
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
    assert ("₹750" in said or "seven hundred fifty" in said) and s.brief.budget == 1200 and s.results()[0]["first_amount"] == first["first_amount"]


def finished(*notes, words, firm=0.95, **brief):
    """One faked call, and how it is shown."""
    c = Call(Fake(*notes, firm=firm), replace(PG.brief, questions=[], bargain=False, limit=None, **brief), Place("a", "A", "en-IN"), Board())
    c.start()
    for w in words:
        hear(c, w)
    return c, row(c)


START = [dict(available="yes"), dict(price=8800, item_1="included"), dict(other_charges="none")]
SAID = ["Yes", "8800 with food", "nothing else"]


def test_a_charge_named_at_the_end_is_read_back_before_it_counts_as_promised():
    late = dict(agreed_to_our_amount=True, other_charges="delivery 300")
    c, r = finished(*START, late, words=[*SAID, "Yes, 8800, but delivery is 300 extra"])
    assert not r["firm"] and c.history[-1]["move"] == "went_up" and "₹8,800" in c.history[-1]["text"] and "₹9,100" in c.history[-1]["text"]
    c, r = finished(*START, late, {}, words=[*SAID, "Yes, 8800, but delivery is 300 extra", "That is how it is"])
    assert not r["firm"] and "₹300 a month extra on top" in c.history[-1]["text"] and "₹8,800" in c.history[-1]["text"]
    c, r = finished(*START, late, {}, dict(agreed_to_our_amount=True), words=[*SAID, "Yes, 8800, but delivery is 300 extra", "That is how it is", "Yes, fixed"])
    assert r["firm"] and r["to_compare"] == 9100 and r["reply"]["said"] == "Yes, fixed"
    assert answer(c.brief, [r])["title"] == "A: ₹8,800 a month plus ₹300 extra."


def test_a_small_charge_can_decide_who_is_cheapest():
    rows = [finished(dict(available="yes"), dict(price=p, item_1="included"), dict(other_charges=o), words=["Yes", f"{p} with food", w])[1] for p, o, w in ((100, "delivery 40", "delivery is 40"), (120, "none", "nothing else"))]
    assert [r["to_compare"] for r in sorted(rows, key=rank)] == [120, 140]


def test_the_reply_shown_is_about_the_price_shown():
    down = [dict(price=8700), dict(price=8600)]
    c, r = finished(*START, *down, words=[*SAID, "8700", "no, 8600"])
    assert r["amount"] == 8600 and not r["firm"] and r["reply"] is None, "8,600 was never read back"
    c, r = finished(*START, dict(agreed_to_our_amount=True), words=[*SAID, "", "Yes, fixed"])
    assert r["firm"] and r["reply"]["said"] == "Yes, fixed", "a silence in between does not hide the answer"


DEAL = ("Yes, I can", "1500", "nothing else, lining is included", "no, 1500", "yes, 1500 is final", "yes, 1500 is final", "yes, 1500 is final")


@pytest.mark.parametrize("second", [(HANG_UP,), ("hello?", HANG_UP), None], ids=["hung up", "nothing new", "declined"])
def test_a_second_call_that_brings_nothing_new_keeps_the_promise(second):
    async def go():
        client = Pretend()
        s = await with_people(client, Phone(*DEAL))
        before = s.results()[0]
        assert before["firm"] and before["amount"] == 1500
        for _ in range(2):                                   # a second time too: it must not start from the empty call
            s.again(client, 800, ["link1"])
            s.hunt.real_time = False
            line = next(iter(links.values()))
            s.hunt.task = asyncio.create_task(s.run())
            talk = asyncio.create_task(line.serve(Phone(*second))) if second else asyncio.get_running_loop().call_later(0.05, line.decline)
            await asyncio.wait_for(s.hunt.task, 20)
            talk.cancel()
            assert s.results()[0]["firm"] and s.results()[0]["amount"] == 1500 and s.results()[0]["round"] == 0
        assert "said yes" in s.best()["detail"]
    asyncio.run(go())


def test_taking_the_offer_back_on_a_second_call_counts():
    async def go():
        client = Pretend()
        s = await with_people(client, Phone(*DEAL))
        s.again(client, 800, ["link1"])
        s.hunt.real_time = False
        line = next(iter(links.values()))
        s.hunt.task = asyncio.create_task(s.run())
        talk = asyncio.create_task(line.serve(Phone("1700", "1700", "no, 1700", HANG_UP)))
        await asyncio.wait_for(s.hunt.task, 20)
        talk.cancel()
        return s.results()[0]
    r = asyncio.run(go())
    assert r["amount"] == 1700 and r["round"] == 1


def test_deleting_a_running_search_leaves_nothing(tmp_path):
    async def go():
        client = Pretend()
        s = await ready(client)
        s.start(client, ["p1"], [dict(name="Meena", lang="en-IN")])
        s.hunt.task = asyncio.create_task(s.run())
        await asyncio.sleep(0.03)
        await s.delete()
        assert s.hunt.task.done() and not s.hunt.task.exception()
        return s
    s = asyncio.run(go())
    assert not s.folder.exists() and not list((tmp_path / "runs").glob("*")) and not links


@pytest.mark.parametrize("which, left", [(None, 0), ("link1", 1)])
def test_stopping_before_a_call_has_begun(which, left):
    async def go():
        client = Pretend()
        s = await ready(client)
        s.start(client, ["p5"], [dict(name="Meena", lang="en-IN")])
        s.hunt.real_time = False
        s.hunt.task = asyncio.create_task(s.run())
        await asyncio.sleep(0)
        s.stop(which)
        await asyncio.wait_for(s.hunt.task, 10)
        calls = {c["id"]: c for c in Search.load(s.folder).view()["rounds"][0]["calls"]}
        assert all(c["state"] == "ended" and not c["link"] if "link" in c else c["state"] == "ended" for c in calls.values())
        assert "stopped" in calls["link1"]["outcome"] and sum("stopped" not in c["outcome"] for c in calls.values()) == left
    asyncio.run(go())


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


OPEN = "नमस्ते जी, Rahul के लिए Ameerpet में 5th से PG room चाहिए। मैं उनकी AI assistant हूँ, call record हो रही है। आपके यहाँ मिल जाएगा?"
HIGH = "अरे, ये तो थोड़ा ज़्यादा है। उनका मन food मिलाकर ₹7,500 महीना का था। इतने में कर दीजिए ना?"
FINAL = "तो food मिलाकर ₹8,200 महीना final मान लूँ?"
FIXED = "So that's 1500 rupees. Fixed?"


def as_heard(ours, heard, over_us=True):
    line = person.PersonLine(None, Place("you", "You", "hi-IN"))
    line.saying = ours
    return line._heard(heard, over_us)


ECHOES = [      # heard on a loudspeaker without echo cancelling, 25 December
    (OPEN, "नमस्ते जी, राहुल के लिए अमीरपेट में 5th से PG room चाहिए।", "नमस्ते, अरे वाह! अब AI phone करेगा?"),
    (HIGH, "थोड़ा ज़्यादा है। उनका मन food मिलाकर ₹7500 महीना का था। इतने में कर दीजिए ना।", "अरे भाई, अभी तो शुरू किया है। चलो, ₹8200 कर देता हूँ।"),
    (FINAL, "मिलाकर ₹8200 महीना final मान लूँ?", "नहीं, ₹8200 नहीं"),
    (FINAL, "8200 रुपये महीना final", "हाँ, ₹7800 final है।"),
    (FIXED, "So that's 1500 rupees. Fixed?", "No, 1500 rupees is too much"),
    (FIXED, "1500 rupees fixed", "is too much"), (FIXED, "1500 rupees fixed", "no"), (FIXED, "Fixed", "not possible"), (FIXED, "that's 1500", "2000"),
]


@pytest.mark.parametrize("ours, echo, theirs", ECHOES)
def test_nothing_of_theirs_is_lost_in_our_echo(ours, echo, theirs):
    assert as_heard(ours, echo) == ("", False), "only our own words: nothing was said yet"
    for heard in (f"{echo} {theirs}", f"{theirs} {echo}", f"{echo}, {theirs}".upper()):
        assert as_heard(ours, heard) == (heard, True)


def test_every_order_of_their_words_around_our_echo_is_kept():
    ours = tuple(person.tokens(FIXED))
    for start in range(len(ours)):
        for end in range(start + 1, len(ours) + 1):
            for theirs in ("no", "nahi", "नहीं", "లేదు", "is too much", "1400", "ok", "wait", "40 extra", "haan", "x"):
                for at in range(end - start + 1):
                    words = [*ours[start:end][:at], theirs, *ours[start:end][at:]]
                    assert as_heard(FIXED, " ".join(words)) == (" ".join(words), True)


@pytest.mark.parametrize("theirs", ["No, 1500 rupees is too much", "1500 rupees fixed", "Yes, 1500 fixed", "1500", "Fixed"])
def test_what_they_say_after_our_line_is_theirs(theirs):
    assert as_heard(FIXED, theirs, over_us=False) == (theirs, False)


def test_our_whole_line_said_back_is_not_a_yes_even_without_an_overlap():
    assert as_heard(FIXED, FIXED, over_us=False) == (FIXED, True)


@pytest.mark.parametrize("words", ["8800 fixed yes", "8800 fixed haan", "fixed is too much", "yes 8800 final", "9000", "8500 only", "yes"])
def test_words_that_overlap_ours_never_agree_to_a_price_or_change_it(words):
    note = dict(agreed_to_our_amount=True, price=8500)
    c, _ = finished(*START, dict(agreed_to_our_amount=True), words=SAID)
    assert c.history[-1]["move"] == "confirm"
    facts = repr(c.facts)
    c.client.notes = [note] * 9
    for _ in range(3):
        say = asyncio.run(c.hear(words, mixed=True))
        assert say.move == "confirm" and "8,800" in say.text and "say that again" in say.text and repr(c.facts) == facts and c.outcome == "in progress"
    assert asyncio.run(c.hear(words, mixed=True)).done and c.outcome == "could not hear them" and not c.summary()["firm"] and not c.board.latest(c.place.id).firm


def test_a_clear_yes_after_an_overlap_counts():
    c, _ = finished(*START, dict(agreed_to_our_amount=True), words=SAID)
    asyncio.run(c.hear("fixed yes", mixed=True))
    c.client.notes = [dict(agreed_to_our_amount=True)]
    assert asyncio.run(c.hear("Yes, 8800 fixed")).done and c.outcome == "price agreed"


def test_overlapping_words_are_not_noted_anywhere():
    c, _ = finished(dict(available="yes"), words=["Yes"])
    assert asyncio.run(c.hear("8800 with food, deposit 500", mixed=True)).move == "again"
    assert c.facts.price is None and c.facts.charges is None and not c.facts.answers and not c.board.quotes


def test_a_stop_a_no_and_a_question_about_us_count_in_an_overlap():
    c, _ = finished(*START, words=SAID)
    assert asyncio.run(c.hear("fixed stop calling me", mixed=True)).move == "bye_stop"
    c, _ = finished(dict(available="yes"), words=["Yes"])
    c.start()
    assert asyncio.run(c.hear("Do you no have", mixed=True)).move == "again" and c.no_more
    for ask in ("Recorded?", "who is this", "are you a robot"):
        c, _ = finished(*START, words=SAID)
        asyncio.run(c.hear("Who is this?"))
        ours = c.history[-1]["text"]
        assert "AI" in ours
        got = as_heard(ours, f"{ours} {ask}")
        assert got[1] and "AI" in asyncio.run(c.hear(got[0], mixed=True)).text, ask
        assert as_heard(ours, ours) == ("", False), "but that line coming back asks nothing"


def test_an_echo_and_then_silence_is_asked_about_soon(monkeypatch, tmp_path):
    monkeypatch.setattr(person, "REPEAT", 0.1)

    async def go():
        line = waiting_link()
        line.hunt.folder = tmp_path
        line.here.set()
        line.unsure = True
        return await asyncio.wait_for(line.hear(), 3)
    assert asyncio.run(go())[0] == ""


WAYS = ["₹1500.00", "Rs 1,500/-", "1 500", "1500.50", "15 hundred", "fifteen hundred", "1.5k", "1k5", "one thousand five hundred", "one five zero zero", "पंद्रह सौ", "डेढ़ हज़ार", "एक हज़ार पाँच सौ", "పదిహేను వందలు", "१५००", "pandrah sau", "0.015 lakh",
        "fifteen double zero", "1.5 grand", "₹01500", "1.50 K", "₹1500.000", "fifteen hundred odd", "a grand and a half", "1400 plus 100", "15 hundreds", "three times five hundred", "15", "fifteen", "1.5", "15 or so", "1,5,0,0", "1-5-0-0", "fifteen-hundred", "१५ सौ", "derh hazaar"]
SAYING = ["They have {} set aside.", "They can do {}.", "They can go to {} if needed", "It should come under {}, all told.", "{} is fine for them.", "{}"]


def finish_with(limit=1500, client=None, **change):
    async def go():
        c = client or Pretend()
        return await finish(c, (await draft(c, ASKED)) | dict(limit=limit, count=None) | change)
    return asyncio.run(go())


@pytest.mark.parametrize("way", WAYS)
def test_a_sentence_about_money_is_never_told_and_the_user_sees_what_went(way):
    for saying in SAYING:
        text = saying.format(way)
        for about in (text, f"They live nearby. {text} They have a cat."):
            brief, left_out = finish_with(about=about)
            assert brief.about in ("", "They live nearby.", "They live nearby. They have a cat."), brief.about
            assert way in " ".join(x["text"] for x in left_out) or way in "1500.50"
        brief, left_out = finish_with(basics=[dict(label="Notes", ask="?", answer=text)])
        assert not brief.about and left_out[0]["label"] == "Notes" and left_out[0]["text"]


@pytest.mark.parametrize("text", ["They can stretch a little.", "Price is not a problem.", "They are well off.", "They would go higher for good work.", "उनका बजट ज़्यादा है।", "They got their salary today.", "They can afford it."])
def test_hints_that_they_can_pay_more_are_left_out_too(text):
    brief, left_out = finish_with(about=text)
    assert not brief.about and left_out[0]["text"] == text


def test_with_a_private_limit_facts_have_to_be_in_english():
    brief, left_out = finish_with(about="वो पन्द्रह तक जा सकते हैं। They have a cat.")
    assert brief.about == "They have a cat." and "English" in left_out[0]["why"]
    assert finish_with(limit=None, about="उनके पास एक बिल्ली है।")[0].about


def test_money_in_words_nobody_listed_is_left_to_a_model():
    class Sharp(Pretend):
        async def decide(self, state, questions):
            return {k: dict(probabilities=dict(money=0.9 if "moolah" in state[f"sentence {k[1:]}"] else 0.1, other=0.5)) for k in questions}
    brief, left_out = finish_with(client=Sharp(), about="They have plenty of moolah. They have a cat.")
    assert brief.about == "They have a cat." and left_out[0]["text"] == "They have plenty of moolah."

    class Broken(Pretend):
        async def decide(self, *_):
            raise RuntimeError("Sarvam 500")
    assert finish_with(client=Broken(), about="They have a cat.")[0].about == "", "not checked, so not told"


@pytest.mark.parametrize("way", [w for w in WAYS if w not in ("15", "fifteen", "1.5", "15 or so", "1k5", "a grand and a half", "1400 plus 100", "three times five hundred", "derh hazaar")])
def test_the_limit_in_any_other_detail_stops_before_any_call(way):
    for change in (dict(want=f"Stitching of a blouse for {way}"), dict(questions=[f"Is {way} fine?"]), dict(when=f"Friday, {way}"), dict(must=[f"lining {way}"])):
        with pytest.raises(NeedMore, match="private"):
            finish_with(**change)


def test_facts_without_money_can_still_be_shared():
    for t in ("Rahul will stay for a full year.", "Yes, two metres of cotton.", "It is on the 3rd floor and there is a lift.", "They are 34 years old.", "They are a student, moving in on 5 January.", "There are 2 people and 1 dog.",
              "They are free from 5 to 7 pm.", "It is a 1.5 tonne AC.", "The girl is in class 9.", "They live on floor 4.", "Moving on January 5, 2027."):
        assert not about_money(t, 1700), t
        assert finish_with(limit=1700, about=t)[0].about, t


def holds(thing, value, seen=None) -> bool:
    """Is this number anywhere in an object, however deep?"""
    seen = set() if seen is None else seen
    if id(thing) in seen or isinstance(thing, (type, bool)):
        return False
    seen.add(id(thing))
    if isinstance(thing, (str, int, float)):
        return value in numbers(str(thing))
    if isinstance(thing, dict):
        return any(holds(x, value, seen) for pair in thing.items() for x in pair)
    if isinstance(thing, (list, tuple, set, frozenset)):
        return any(holds(x, value, seen) for x in thing)
    return holds(vars(thing), value, seen) if hasattr(thing, "__dict__") else False


def test_a_call_does_not_know_the_limit_and_no_model_is_told_it():
    client = Pretend()
    asked = []
    chat, decide = client.chat, client.decide

    async def chat_(messages, **more):
        asked.append(json.dumps(messages, ensure_ascii=False))
        return await chat(messages, **more)

    async def decide_(state, questions):
        asked.append(json.dumps([state, questions], ensure_ascii=False))
        return await decide(state, questions)
    client.chat, client.decide = chat_, decide_
    brief, _ = finish_with(limit=1437, client=client, about="They have 1437 set aside. They have a cat.")
    c = Call(client, brief, Place("a", "A", "en-IN"), Board())
    said = [c.start().text]
    for words in ("Yes", "1600, lining included", "nothing else", "no", "no", "no", "1600 fixed", "who is it for?"):
        said.append(asyncio.run(c.hear(words)).text)
    assert brief.limit == 1437 and not holds(c, 1437) and holds(brief, 1437)
    assert not any(reveals(t, 1437) for t in said + asked)


def test_an_answer_about_money_is_not_given():
    c = Call(Fake(), finish_with()[0], Place("a", "A", "en-IN"), Board())
    assert not c.may_say("They have 1500 set aside.") and c.may_say("They need it by Friday.")


# ---- other charges, as a list ----

def note(name="delivery", amount=40, per="once"):
    return dict(name=name, amount=amount, per=per)


JOB = dict(per="job", want="a cupboard")
ORDERS = ["delivery 40.", "delivery 4", "10 boxes, delivery 40", "delivery is ₹40", "40 for delivery", "40 delivery, 10 boxes", "2 trips, 3rd floor, delivery Rs 40/-", "delivery चालीस नहीं, 40", "డెలివరీ 40", "forty for delivery", "delivery: 40", "40.00 delivery"]


@pytest.mark.parametrize("words", ORDERS)
def test_a_charge_is_counted_and_read_back_however_it_was_said(words):
    amount = 4 if words == "delivery 4" else 40
    charge = [note(amount=amount)]
    late = finished(*START, dict(agreed_to_our_amount=True, other_charges=charge), {}, dict(agreed_to_our_amount=True), words=[*SAID, f"Yes, 8800, {words}", "Delivery is like that", "Yes, fixed"], **JOB)
    early = finished(*START[:2], dict(other_charges=charge), dict(agreed_to_our_amount=True), words=[*SAID[:2], words, "Yes, fixed"], **JOB)
    for c, r in (late, early):
        assert r["to_compare"] == 8800 + amount and r["firm"] and r["reply"]["said"] == "Yes, fixed"
        assert f"₹{8800 + amount:,} in total" in [h for h in c.history if h.get("move") == "confirm"][-1]["text"]


@pytest.mark.parametrize("words", ORDERS)
def test_an_amount_that_was_not_heard_is_not_taken(words):
    c, r = finished(*START[:2], dict(other_charges=[note(amount=400)]), dict(), dict(agreed_to_our_amount=True), words=[*SAID[:2], words, "as I said", "Yes, fixed"], **JOB)
    assert c.dropped and r["to_compare"] == 8800 and not r["firm"] and "amount unclear" in r["other_charges"]
    assert "amount unclear" in answer(c.brief, [r])["title"]


@pytest.mark.parametrize("charge, words", [(note(amount=None), "delivery is extra"), (note(per="unclear"), "delivery 40"), (note(amount=15, per="unclear"), "15 per km"), (note("parts", None, "unclear"), "parts depend on what he finds")])
def test_an_unclear_charge_is_asked_about_once_and_never_promised(charge, words):
    c, r = finished(*START[:2], dict(other_charges=[charge]), dict(), dict(agreed_to_our_amount=True), words=[*SAID[:2], words, "it depends", "Yes, fixed"])
    moves = [h.get("move") for h in c.history]
    assert moves.count("charge_amount") == 1 and f"and {charge['name']} extra on top" in c.history[-3]["text"]
    assert c.outcome == "price not fixed" and not r["firm"] and "extra charge, amount unclear" in r["other_charges"] and r["to_compare"] == 8800
    c, r = finished(*START[:2], dict(other_charges=[charge]), dict(other_charges=[note(charge["name"], 60, "month")]), dict(agreed_to_our_amount=True), words=[*SAID[:2], words, "60 every month", "Yes, fixed"])
    assert r["firm"] and r["to_compare"] == 8860 and charge["name"] in r["other_charges"]


@pytest.mark.parametrize("price_per", ["job", "month", "day", "visit", "piece"])
@pytest.mark.parametrize("per", ["once", "month", "day", "visit", "piece"])
def test_only_charges_for_the_same_thing_are_added_and_all_are_read_back(price_per, per):
    c, r = finished(*START[:2], dict(other_charges=[note("setup", 500, per), note("bag", 20, "once" if price_per == "job" else price_per)]), dict(agreed_to_our_amount=True), words=[*SAID[:2], f"setup 500 {'one time ' * (per == 'once')}and bag 20", "Yes, fixed"], per=price_per, want="a thing")
    times = 1 if per == price_per or (per, price_per) in (("once", "job"), ("visit", "job")) else 30 if (per, price_per) == ("day", "month") else 0
    apart = per == "once" and price_per != "job"         # one payment beside a recurring or per-unit price is named as separate
    assert r["to_compare"] == 8820 + 500 * times and r["firm"] == (c.outcome == "price agreed") == bool(times or apart), "agreed only when the total is known"
    assert bool(r["separate"]) == apart and ("setup separate" in answer(c.brief, [r])["title"]) == apart
    asked = c.history[-3]["text"]
    if price_per == "job" and per == "once":
        assert "₹9,320 in total" in asked and "setup" in asked and "bag" in asked and "₹500" in r["other_charges"]
    else:
        assert "₹500" in asked and "₹20" in asked and "₹500" in r["other_charges"]


def test_a_rate_is_worked_out_from_the_price():
    c, r = finished(*START[:2], dict(other_charges=[note("GST", 18, "percent")]), dict(agreed_to_our_amount=True), words=[*SAID[:2], "18% GST extra", "Yes, fixed"])
    assert r["to_compare"] == 8800 + 1584 and "₹1,584" in c.history[-3]["text"] and r["other_charges"] == "GST 18%"


@pytest.mark.parametrize("late", [False, True])
@pytest.mark.parametrize("first, second", [("delivery", "delivery insurance"), ("delivery insurance", "delivery"), ("delivery", "insurance"), ("visit", "late visit")])
def test_two_charges_stay_two_even_if_they_share_a_word(first, second, late):
    def one(b, words):
        said, form = f"delivery 40 and {words}", dict(other_charges=[note(first, 40), b])
        turns = (dict(other_charges="none"), form | dict(agreed_to_our_amount=True)) if late else (form,)
        return finished(dict(available="yes"), dict(price=100, item_1="included"), *turns, *[dict(agreed_to_our_amount=True)] * 2,
                        words=["Yes", "100 with food", *(["nothing else", f"yes, {said}"] if late else [said]), "Yes, fixed", "Yes, fixed"], **JOB)
    c, r = one(note(second, 10), "insurance 10")
    other = finished(dict(available="yes"), dict(price=120, item_1="included"), dict(other_charges="none"), dict(agreed_to_our_amount=True), words=["Yes", "120 with food", "nothing else", "Yes, fixed"], **JOB)[1]
    assert r["firm"] and r["to_compare"] == 150 and [x["to_compare"] for x in sorted([r, other], key=rank)] == [120, 150]
    asked = [h for h in c.history if h.get("move") == "confirm"][-1]["text"]
    assert "₹150 in total" in asked and first.split()[-1] in asked and second.split()[-1] in asked
    for unclear in (note(second, None, "unclear"), note(second, None), note(second, 10, "unclear")):
        c, r = one(unclear, "insurance varies, maybe 10")
        assert not r["firm"] and c.outcome != "price agreed" and "amount unclear" in r["other_charges"] and "₹40" in r["other_charges"]


def test_a_known_charge_said_again():
    known = [Charge("delivery", 40, "once")]
    assert merged(known, heard_charges([note()], "yes with delivery", known)[0]) == known
    assert not merged(known, [Charge("delivery")])[0].clear, "now it depends"
    assert merged([Charge("delivery", None, "once")], [Charge("delivery", 40)]) == known


@pytest.mark.parametrize("token", ["1k5", "15oo", "l500", "15C", "Rs15h", "1K5", "1k6"])
def test_an_odd_word_that_could_be_the_limit_is_asked_about(token):
    for change in (dict(want=f"Stitching of a blouse {token}"), dict(questions=[f"Is {token} fine?"]), dict(when=f"Friday, {token}"), dict(must=[f"lining {token}"])):
        with pytest.raises(NeedMore) as error:
            finish_with(**change)
        assert token in str(error.value)


@pytest.mark.parametrize("limit", [1000, 1500, 2000, 3000, 5000, 10000, 15000])
def test_ordinary_words_with_digits_pass(limit):
    for text in ("by the 5th", "15th January", "a 2BHK flat", "10am to 3pm", "a 1.5 ton AC", "1.5ton", "3rd floor", "1kg cake", "5km", "class 9", "10-12 people", "2nd hand", "500ml", "1st"):
        assert odd_amount(text, limit) is None, text
    assert odd_amount("1k5", None) is None


def test_a_charge_stays_until_they_say_it_is_dropped():
    first = [Charge("delivery", 40, "once")]
    assert merged(first, [Charge("delivery fee", 50, "once")]) == [Charge("delivery fee", 50, "once")]
    assert merged(first, [Charge("bag", 5, "once")]) == [*first, Charge("bag", 5, "once")] and merged(first, [Charge("delivery", 0, "once")]) == []
    c, r = finished(*START[:2], dict(other_charges=[note()]), dict(agreed_to_our_amount=True, other_charges=[]), words=[*SAID[:2], "delivery 40", "Yes, fixed, nothing else"], **JOB)
    assert r["to_compare"] == 8840, "nothing else means nothing besides that"


def test_the_price_itself_is_not_an_extra_charge():
    c, r = finished(*START[:2], dict(other_charges=[note(amount=8800)]), words=[*SAID[:2], "8800, delivery extra"], **JOB)
    assert r["to_compare"] == 8800 and "amount unclear" in r["other_charges"]


def test_a_number_the_notes_missed_at_the_end_is_not_a_promise():
    c, r = finished(*START, dict(agreed_to_our_amount=True), dict(agreed_to_our_amount=True), words=[*SAID, "Yes, fixed, and 40 for delivery"], **JOB)
    assert not r["firm"] and c.outcome != "price agreed"


def test_ordinary_numbers_are_not_mistaken_for_the_limit():
    assert not any(reveals(t, 1500) for t in ("by the 15th", "15 January at 5 pm", "a 1.5 tonne AC", "150 people", "₹1,200", "15000", "2 blouses", "class 9, 3 days a week", None or ""))


def test_ringing_back_never_says_the_limit():
    async def go():
        client = Pretend()
        s = await with_people(client, Phone("Yes, I can", "1500", "nothing else, lining is included", "no, 1500", "yes, 1500 is final", "yes", "yes"))
        s.brief = replace(s.brief, limit=1300)
        for target in (1300, 1400):
            with pytest.raises(NeedMore, match="private") as error:
                s.again(client, target, ["link1"])
            assert "1,300" not in str(error.value)
        assert len(s.rounds) == 1 and "1,300" not in s.summary() and "limit" in s.best()["detail"]
        s.again(client, 1250, ["link1"])
        assert s.hunt.brief.limit == 1300
        with pytest.raises(NeedMore, match="private"):
            s.start(client, [], [dict(name="Meena 1300", lang="en-IN")])
    asyncio.run(go())


def waiting_link(client=None):
    line = person.PersonLine(type("H", (), {"client": client or Pretend(), "tell": lambda *_, **__: None})(), Place("you", "You", "en-IN"))
    line.taken, line.seat = True, "aaaaaaaa"
    return line


def test_a_second_drop_gets_its_own_time_to_come_back(monkeypatch):
    monkeypatch.setattr(person, "COME_BACK", 0.2)

    async def go():
        line = waiting_link()
        for _ in range(2):
            phone = Phone()
            phone.inbox.put_nowait(DROP)
            await line.serve(phone)
            await asyncio.sleep(0.12)
            assert not line.gone.is_set()
        await asyncio.sleep(0.15)
        assert line.why_gone == "The connection dropped" and line.gone.is_set()
    asyncio.run(go())


def test_hanging_up_works_while_the_connection_is_down():
    async def go():
        line = waiting_link()
        phone = Phone()
        phone.inbox.put_nowait(DROP)
        await line.serve(phone)
        line.hang_up("bbbbbbbb")
        assert not line.gone.is_set(), "only the page that took the call may end it"
        line.hang_up("aaaaaaaa")
        assert line.why_gone == "They hung up"
        late = Phone()
        await asyncio.wait_for(line.serve(late), 1)
        assert late.closed and not line.here.is_set(), "a late reconnect starts nothing"
    asyncio.run(go())


class Slow(Pretend):
    async def chat(self, messages, schema=None, **more):
        if "available" in (schema or {}).get("properties", {}):
            await asyncio.sleep(30)
        return await super().chat(messages, schema, **more)


@pytest.mark.parametrize("client, answers", [(Pretend, ()), (Slow, ("Yes, I can",))], ids=["they talk without a pause", "a model is thinking"])
def test_the_longest_call_ends_on_time(monkeypatch, client, answers):
    monkeypatch.setattr(person, "LONGEST", 0.5)
    phone = Phone(*answers)

    async def talk():
        while not answers:
            phone.inbox.put_nowait(dict(type="websocket.receive", bytes=b"~and then I told them"))
            await asyncio.sleep(0.02)

    async def go():
        talking, began = asyncio.create_task(talk()), asyncio.get_running_loop().time()
        s = await with_people(client(), phone)
        talking.cancel()
        assert asyncio.get_running_loop().time() - began < 3
        return s
    s = asyncio.run(go())
    assert "time limit" in s.rounds[0]["calls"]["link1"]["outcome"] and phone.closed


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


def test_only_the_current_recording_is_served(web):
    for name in ("config.json", "replays/pg/replay.json", "replays/pg/green-01-us.mp3"):
        assert web.get("/example/" + name).status_code == 404
    assert web.get("/example/replays/latest/replay.json").status_code == 200
    assert web.get("/example/replays/latest/" + sorted(p.name for p in (server.APP.parent / "web/replays/latest").glob("p*.mp3"))[0]).status_code == 200


def test_model_errors_do_not_print_private_words(web, monkeypatch, capsys):
    async def fail(*args):
        raise RuntimeError("Sarvam /v2/chat/completions 500: private words")

    monkeypatch.setattr(server, "draft", fail)
    assert web.post("/api/searches", json=dict(request=ASKED)).status_code == 502
    assert "private words" not in capsys.readouterr().out


def test_an_older_edit_cannot_replace_a_newer_one(web, monkeypatch):
    made = web.post("/api/searches", json=dict(request=ASKED)).json()
    url = f"/api/searches/{made['id']}/details"
    real = server.finish

    async def slow(client, details):
        if details["area"] == "Old":
            newer = server.Details(**(made["details"] | dict(area="New")))
            await server.details(made["id"], newer)
        return await real(client, details)

    monkeypatch.setattr(server, "finish", slow)
    assert web.put(url, json=made["details"] | dict(area="Old")).status_code == 409
    assert web.get(url.removesuffix("/details")).json()["details"]["area"] == "New"


def test_an_unknown_owner_does_not_use_up_the_first_call(web):
    made = web.post("/api/searches", json=dict(request=ASKED)).json()
    url = f"/api/searches/{made['id']}"
    web.put(url + "/details", json=made["details"])
    assert web.post(url + "/calls", json=dict(practice=["missing"])).status_code == 422
    assert web.get(url).json()["rounds"] == []
    assert web.post(url + "/calls", json=dict(practice=["p1"])).status_code == 200


def test_from_request_to_calls_over_http(web):
    s = web.post("/api/searches", json=dict(request=ASKED)).json()
    assert s["step"] == "details" and s["details"]["want"] == "Stitching of a blouse"
    url = f"/api/searches/{s['id']}"
    assert web.post(url + "/calls", json=dict(practice=["p1"])).status_code == 409, "details first"
    s = web.put(url + "/details", json=s["details"] | dict(limit=1500, count=None, who="Radha")).json()
    assert s["step"] == "who" and len(s["practice"]) == 5 and "1,500" in s["plan"]["limit_text"]
    assert web.post(url + "/calls", json={}).status_code == 422
    s = web.post(url + "/calls", json=dict(practice=["p5"], people=[dict(name="Meena", lang="te-IN")])).json()
    call = next(c for c in s["rounds"][0]["calls"] if c["kind"] == "person")
    token = call["link"].split("/c/")[1]
    assert len(token) >= 32
    with TestClient(server.door) as door:
        info = door.get(f"/c/{token}/info")
        assert info.json()["want"] == "stitching of a blouse" and "1500" not in info.text and "1200" not in info.text
        assert "who" not in info.json() and "Radha" not in info.text
    assert web.delete(url).json() == dict(ok=True) and web.get(url).status_code == 404


def called(web, count=1):
    """A finished practice search, and one line said by each side."""
    made = web.post("/api/searches", json=dict(request=ASKED)).json()
    ready_ = web.put(f"/api/searches/{made['id']}/details", json={k: v for k, v in made["details"].items() if k != "kind"}).json()
    s = server.open_searches[made["id"]]
    who = ready_["practice"][0]["id"]
    line = dict(clip=None, rival=None, move=None, en=None)
    s.rounds.append(dict(id="round1", target=None, at=0, done=True, results=[], facts={}, quotes={}, calls={
        who: dict(id=who, name="A", lang="hi-IN", language="Hindi", kind="practice", state="ended", outcome="answered", partial="", facts={}, lines=[line | dict(n=0, who="us", text="नमस्ते"), line | dict(n=1, who="them", text="हाँ जी")]),
        "link1": dict(id="link1", name="B", lang="hi-IN", language="Hindi", kind="person", state="ended", outcome="answered", partial="", facts={}, lines=[line | dict(n=0, who="us", text="hi", clip="/clips/round1/a.wav"), line | dict(n=1, who="them", text="yes")])}))
    return s, who


def test_a_practice_line_is_spoken_only_when_asked_for_and_paid_for_once(web, monkeypatch):
    said = []

    async def speak_all(self, text, lang, voice):
        said.append((text, voice))
        return bytes(640)
    monkeypatch.setattr(Pretend, "speak_all", speak_all, raising=False)
    monkeypatch.setattr(server, "RUNS", hunts.RUNS)
    s, who = called(web)
    base = f"/api/searches/{s.id}/speech/0"
    clip = web.post(f"{base}/{who}/1").json()["clip"]
    assert web.post(f"{base}/{who}/1").json()["clip"] == clip and len(said) == 1
    assert web.get(clip).headers["content-type"] == "audio/wav"
    web.post(f"{base}/{who}/0")
    assert said[0][1] != said[1][1]                             # the two sides have different voices
    assert web.post(f"{base}/link1/0").json()["clip"] == "/clips/round1/a.wav"
    assert web.post(f"{base}/link1/1").status_code == 404       # a real person is never given a made-up voice
    assert web.post(f"{base}/{who}/9").status_code == web.post(f"/api/searches/{s.id}/speech/4/{who}/0").status_code == 404
    assert len(said) == 2


def test_a_call_waits_for_whoever_listens(web, monkeypatch):
    async def speak_all(self, text, lang, voice):
        return bytes(2 * server.RATE * 3)                       # three seconds
    monkeypatch.setattr(Pretend, "speak_all", speak_all, raising=False)
    monkeypatch.setattr(server, "RUNS", hunts.RUNS)
    s, who = called(web)
    told = []
    monkeypatch.setattr(Search, "listened", lambda self, *a: told.append(a))
    for _ in range(2):                                          # made now, and then the kept one
        web.post(f"/api/searches/{s.id}/speech/0/{who}/1")
    assert told == [(0, who, 1, 3.0)] * 2


def test_messages_are_in_one_place_and_none_of_them_talks_about_this_computer_on_a_server():
    kept = json.loads((server.APP / "words.json").read_text())
    for key, words in kept.items():
        assert isinstance(words, str) or len(words) == 2, key
        assert not any(x in (words if isinstance(words, str) else words[1]) for x in ("this computer", "LIVE=1", "MAX_RUPEES", ".env", "scripts/")), key
    used = set(re.findall(r'(?:message\(|WORDS\[)"(\w+)"', "".join(f.read_text() for f in [*server.APP.glob("*.js"), server.APP.parent / "server.py"])))
    assert used == set(kept)


def test_telling_the_caller_something_during_a_call(web, monkeypatch):
    s, who = called(web)
    told = []

    async def nudge(self, place, text):
        if "8000" in text:
            raise NeedMore("That is your private limit.")
        told.append((place, text))
    monkeypatch.setattr(Search, "nudge", nudge)
    url = f"/api/searches/{s.id}/nudge"
    assert web.post(url, json=dict(text="ask about parking")).status_code == 409        # nothing is running
    with monkeypatch.context() as during:
        during.setattr(Search, "busy", True)
        assert web.post(url, json=dict(text="ask about parking", place=who)).json() == dict(ok=True) and told == [(who, "ask about parking")]
        refused = web.post(url, json=dict(text="say 8000"))
        assert refused.status_code == 422 and refused.json()["detail"] == "That is your private limit."


def test_real_places_are_saved_but_never_called(web):
    s = web.post("/api/searches", json=dict(request=ASKED)).json()
    url = f"/api/searches/{s['id']}"
    real = dict(name="Made Up Tailors", phone="+91" + "9" * 10)
    assert web.put(url + "/saved", json=dict(places=[real])).json()["saved"][0]["name"] == "Made Up Tailors"
    s = web.put(url + "/details", json=s["details"]).json()
    assert not s["rounds"] and "Made Up Tailors" not in json.dumps(s["practice"])
    assert web.post(url + "/calls", json=dict(practice=["Made Up Tailors"])).status_code == 422
    assert web.get(url).json()["rounds"] == []


def test_only_this_computer_and_its_own_page_can_use_the_app(web):
    assert web.get("/api/searches").status_code == 200
    assert web.get("/api/searches", headers=dict(host="evil.example")).status_code == 403
    assert web.get("/api/searches", headers=dict(origin="https://evil.example")).status_code == 403
    url = f"ws://localhost:8000/ws/searches/{web.post('/api/searches', json=dict(request=ASKED)).json()['id']}"
    with web.websocket_connect(url, headers=dict(origin="http://localhost:8000")) as socket:
        assert json.loads(socket.receive_text())["type"] == "search"
    with pytest.raises(WebSocketDisconnect), web.websocket_connect(url, headers=dict(origin="https://evil.example")) as socket:
        socket.receive_text()


def test_no_other_site_can_frame_or_ask_the_app(web):
    page = web.get("/")
    assert "frame-ancestors 'none'" in page.headers["content-security-policy"] and page.headers["x-frame-options"] == "DENY"
    for site in ("cross-site", "same-site"):
        assert web.get("/", headers={"sec-fetch-site": site, "sec-fetch-dest": "iframe", "sec-fetch-mode": "navigate"}).status_code == 403
        assert web.get("/api/searches", headers={"sec-fetch-site": site, "sec-fetch-mode": "no-cors"}).status_code == 403
        assert web.get("/", headers={"sec-fetch-site": site, "sec-fetch-dest": "document", "sec-fetch-mode": "navigate"}).status_code == 200, "a link to the app"
    assert web.get("/api/searches", headers={"sec-fetch-site": "same-origin"}).status_code == 200


def test_details_that_arrive_after_a_delete_are_dropped(web, monkeypatch):
    s = web.post("/api/searches", json=dict(request=ASKED)).json()

    async def slow(client, details):
        server.open_searches.pop(s["id"])
        return await finish(client, details)
    monkeypatch.setattr(server, "finish", slow)
    assert web.put(f"/api/searches/{s['id']}/details", json=s["details"]).status_code == 404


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


@pytest.mark.parametrize("about, told, asked", [("They want to ask about warranty.", "", ["Is there a trial fitting?", "What about warranty?"]), ("They also want to know about the trial fitting.", "", ["Is there a trial fitting?"]),
                                                ("They know Hindi.", "They know Hindi.", ["Is there a trial fitting?"])])
def test_a_wish_to_ask_something_becomes_a_question(monkeypatch, about, told, asked):
    monkeypatch.setitem(DRAFT, "about", about)
    d = asyncio.run(draft(Pretend(), ASKED))
    assert (d["about"], d["questions"]) == (told, asked)


def test_what_the_request_says_to_ask_is_never_lost(monkeypatch):
    monkeypatch.setitem(DRAFT, "to_ask", ["warranty", "trial fitting", "price"])
    assert asyncio.run(draft(Pretend(), ASKED))["questions"] == ["What about warranty?", "Is there a trial fitting?"]


@pytest.mark.parametrize("topic, question", [("warranty", "What about warranty?"), ("is it only for girls", "Is it only for girls?"), ("if the gate closes at night", "Can you tell me if the gate closes at night?")])
def test_a_topic_is_put_as_a_question(monkeypatch, topic, question):
    monkeypatch.setitem(DRAFT, "to_ask", [topic])
    assert question in asyncio.run(draft(Pretend(), ASKED))["questions"]


READ_BACK = "हाँ जी। तो खाना मिलाकर ₹7,000 महीना final मान लूँ?"
LONG = "Got it. No other charges, right? So that's ₹7,000 a month, including food. Shall I take that as final?"


@pytest.mark.parametrize("ours, heard", [(READ_BACK, f"{READ_BACK} {READ_BACK[:-4]}लूं?"), (READ_BACK, READ_BACK * 3), (LONG, f"{LONG} {LONG}"), (LONG, "So that's 7000 rupees a month, including food"),
                                         ("अच्छा, थोड़ा महँगा नहीं है? बाकी और कोई charge तो नहीं?", "थोड़ा महंगा नहीं है? बाकी और कोई charge तो नहीं? बाकी और कोई charge तो नहीं?")])
def test_our_line_coming_back_once_or_more_is_nothing(ours, heard):
    assert as_heard(ours, heard) == ("", False)


@pytest.mark.parametrize("ours, spot, theirs", [(LONG, "₹7,000", t) for t in ("stop", "No", "yes", "ok", "eight thousand", "8000", "wait")] + [(READ_BACK, "₹7,000", t) for t in ("हाँ", "नहीं", "बस", "आठ हज़ार")])
def test_one_word_of_theirs_anywhere_in_our_line_is_not_lost(ours, spot, theirs):
    for heard in (ours.replace(spot, f"{theirs} {spot}"), f"{ours} {theirs}", f"{theirs} {ours}", f"{ours} {theirs} {ours}"):
        got = as_heard(ours, heard)
        assert got == (heard, True), heard


def test_hmm_while_we_talk_is_nothing():
    assert as_heard(LONG, "हम्म") == ("", False) and as_heard(LONG, "अच्छा") == ("", False)


@pytest.mark.parametrize("start, unclear", [(4.0, True), (5.0, True), (5.05, True), (5.2, False), (7.0, False)])
def test_only_words_that_began_after_our_line_are_clear(start, unclear):
    """Our line stopped playing on their side at second 5."""
    async def go():
        line = waiting_link()
        line.saying, line.said_from, line.said_to = "Fixed?", 3.0, 5.0

        class Said:
            async def events(self):
                yield dict(event="transcript.final", text="Yes, 7000", words=[dict(text="Yes,", start=start, end=start + 0.3), dict(text="7000", start=start + 0.4, end=start + 0.9)])
        await line._read(Said())
        return line.finals.get_nowait()
    assert asyncio.run(go()) == ("Yes, 7000", unclear)


def test_words_that_arrive_while_our_line_still_plays_there_are_unclear():
    async def go(ends):
        line = waiting_link()
        line.saying, line.loud, line.ends_at = "Fixed?", True, time.monotonic() + ends

        class Said:
            async def events(self):
                yield dict(event="transcript.final", text="Yes, 7000", words=[dict(text="Yes,", start=9.0, end=9.9)])
        await line._read(Said())
        return line.finals.get_nowait()[1]
    assert asyncio.run(go(0)) and not asyncio.run(go(-10)), "a page that never says it is quiet does not block the call"


def test_the_page_says_when_our_line_has_been_played():
    page, mic = (server.APP / "call.js").read_text(), (server.APP / "mic.js").read_text()
    assert 'socket.send("quiet")' in page and "onQuiet" in mic and "echoCancellation: true" in mic and "Please use earphones." in page


def test_the_call_address_gives_only_what_the_call_page_loads():
    outside = TestClient(server.door)
    page = outside.get("/c/none").text + "".join((server.APP / f).read_text() for f in ("call.js", "mic.js", "ui.js", "faces.js", "roman.js", "style.css"))
    wanted = set(re.findall(r"/app/([\w./-]+)", page)) | {f for f in re.findall(r"""from "\./([\w.]+)\"""", page)} | {f"fonts/{f}" for f in re.findall(r"fonts/([\w.-]+)", page)}
    assert len(wanted) >= 5 and all(outside.get(f"/app/{f}").status_code == 200 for f in wanted), wanted
    assert all(outside.get(f"/app/{f}").status_code == 404 for f in ("app.js", "index.html", "fonts/../app.js", "fonts/%2e%2e/app.js", "fonts/%2e%2e/%2e%2e/server.py", "../server.py"))


@pytest.mark.parametrize("question, kept", [("Will rent increase yearly?", True), ("Is there a cancellation charge?", True), ("Does the price go up after a year?", True), ("What is the monthly rent?", False), ("What is the price?", False),
                                            ("How much do you charge?", False), ("How much is it?", False), ("What is the total cost?", False), ("Any extra charges?", False), ("How much is the deposit?", True)])
def test_only_a_question_for_the_price_itself_is_left_out(monkeypatch, question, kept):
    monkeypatch.setitem(DRAFT, "questions", [question])
    assert (question in asyncio.run(draft(Pretend(), ASKED))["questions"]) is kept


def test_a_question_about_a_rise_in_rent_is_kept(monkeypatch):
    for key, value in dict(to_ask=["rent increase"], questions=["Will rent increase yearly?"], want="PG", per="month", budget=7000, limit=8000).items():
        monkeypatch.setitem(DRAFT, key, value)
    assert "Will rent increase yearly?" in asyncio.run(draft(Pretend(), "PG in Kondapur, 7000 max 8000, ask whether rent increases yearly"))["questions"]


def test_a_question_in_the_wrong_script_is_asked_for_again():
    wrong = WORDS | dict(questions=[dict(kind="yes_no", hi="Trial fitting ఉంటుందా?", te="Trial fitting ఉంటుందా?", en="Is there a trial fitting?")])
    client = Pretend(wrong, WORDS)
    brief, left_out = finish_with(client=client)
    assert len(brief.questions) == 1 and not left_out and "Devanagari" in client.seen[-1]
    brief, left_out = finish_with(client=Pretend(wrong, wrong, wrong))
    assert not brief.questions and left_out[0]["why"] == "It was not in the right language."


def test_shown_in_english_letters_only_when_the_numbers_still_match():
    assert server.same_numbers("खाने के साथ 6,500 में करो", "khane ke saath 6,500 mein karo")
    assert server.same_numbers("₹९,५०० देना", "Rs. 9500 dena")
    assert not server.same_numbers("7500 फाइनल", "7000 final")
    assert not server.same_numbers("7500 फाइनल", "final")


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_only_the_tapped_line_changes_and_a_failed_line_stays_readable():
    script = (server.APP / "roman.js").read_text() + """
    const requests = [];
    globalThis.location = { hash: "#/s/mine" };
    globalThis.document = { createElement: () => ({ replaceWith(...parts) { this.parts = parts; } }) };
    globalThis.fetch = async (url, options) => {
      const body = JSON.parse(options.body);
      requests.push(body);
      return { ok: true, json: async () => ({ roman: [body.texts[0] === "नमस्ते" ? "namaste" : null] }) };
    };
    function line(text) {
      const el = { replaceChildren(button) { this.button = button; } };
      show(el, text);
      return el;
    }
    const first = line("नमस्ते"), second = line("बस");
    if (requests.length) throw Error("paid before tapping");
    await Promise.all([first.button.onclick(), first.button.onclick()]);
    if (second.button.disabled || second.button.parts) throw Error("changed the other line");
    await second.button.onclick();
    console.log(JSON.stringify([requests, first.button.parts, second.button.parts, line("नमस्ते").textContent]));
    """
    run = subprocess.run(["node", "--input-type=module"], input=script, capture_output=True, text=True, check=True)
    requests, good, bad, again = json.loads(run.stdout)
    assert requests == [dict(texts=["नमस्ते"], search="mine"), dict(texts=["बस"], search="mine")]
    assert good == ["namaste"] and again == "namaste"
    assert bad[0]["textContent"] == "बस" and "limit" not in bad[1]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_busy_line_can_be_tried_again():
    script = (server.APP / "roman.js").read_text() + """
    globalThis.location = { hash: "#/s/mine" };
    globalThis.document = { createElement: () => ({ replaceWith(...parts) { this.parts = parts; } }) };
    let calls = 0;
    globalThis.fetch = async () => ({ ok: true, json: async () => ++calls === 1 ?
      { roman: [null], retry: true } : { roman: ["namaste"] } });
    const el = { replaceChildren(...parts) { this.parts = parts; } };
    show(el, "नमस्ते");
    await el.parts[0].onclick();
    if (!el.parts.some(p => p.textContent === "नमस्ते")) throw Error("lost the line");
    const retry = el.parts.find(p => p.onclick);
    await retry.onclick();
    if (calls !== 2 || el.parts[0] !== "namaste") throw Error("could not try again");
    """
    subprocess.run(["node", "--input-type=module"], input=script, text=True, check=True)


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_second_tab_opens_the_calls_already_started():
    app = (server.APP / "app.js").read_text()
    script = """
    const state = { status: {live:true}, search: {id:"mine", practice:[], plan:{asks:[]}} };
    const problem = () => ({}), fail = () => {}, h = (tag, props, ...kids) => ({...props, kids, setAttribute() {}, removeAttribute() {}});
    const cast = () => {}, stage = {setMode() {}}, historyTool = () => {};
    let go, drawn;
    const show = (phase, view) => go = view.body.at(-1).kids[0];
    const draw = () => drawn = state.search;
    const api = async (url, method) => {
      if (method === "POST") throw Object.assign(new Error("already made"), {status:409});
      return {id:"mine", rounds:[{}], busy:true};
    };
    """ + app[app.index("const schoolNote"):app.index("function check()")] + """
    checkSchool(state.search);
    await go.onclick();
    if (!drawn?.busy) throw Error("still showing the setup");
    """
    subprocess.run(["node", "--input-type=module"], input=script, text=True, check=True)


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_going_home_clears_the_last_call_announcement():
    app = (server.APP / "app.js").read_text()
    script = """
    const news = {textContent:"A call ended"}, $ = () => news;
    const state = {search:{id:"mine"}, people:[], off:new Set()}, location = {hash:"#/"};
    let going = 0, leave;
    const hush = () => {}, ear = {stop() {}}, disconnect = () => {}, home = () => {};
    """ + app[app.index("async function route()"):app.index("const waitFor")] + """
    await route();
    if (news.textContent) throw Error("the old announcement is still here");
    """
    subprocess.run(["node", "--input-type=module"], input=script, text=True, check=True)


def test_roman_only_spends_after_waiting_to_send():
    client = server.Sarvam.__new__(server.Sarvam)
    client.spent, client.max_rupees = 0, 0.9
    sent = []

    class Pace:
        async def wait(self):
            raise asyncio.CancelledError

    class HTTP:
        async def post(self, path, json):
            sent.append(json["input"])

    client.pace, client.http = {"transliterate": Pace()}, HTTP()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(client.roman("नमस्ते"))
    assert client.spent == 0 and not sent


def test_roman_public_hold_matches_the_line_sent(monkeypatch):
    held = []

    class Fake:
        async def roman(self, text, lang):
            return "namaste"

    def hold(rupees, **counts):
        held.append(rupees)
        return "run", Fake()

    monkeypatch.setattr(server, "live", lambda: True)
    monkeypatch.setattr(server, "visitors", True)
    monkeypatch.setattr(server, "hold", hold)
    monkeypatch.setattr(server, "visit", type("Visit", (), {"get": lambda: server.Visit("me", "here", "/api/roman")}))
    text = "नमस्ते"
    assert asyncio.run(server._romanise(None, [text], text, {})) == dict(roman=["namaste"])
    assert held == [len(text) * server.ROMAN_PER_CHAR]


def test_romanised_lines_are_paid_for_once(monkeypatch):
    calls = []

    class Fake:
        async def roman(self, text, lang="auto"):
            calls.append(text)
            return text.replace("नमस्ते 500", "namaste 500").replace("बस 700", "bas 800")
    monkeypatch.setattr(server, "sarvam", lambda: Fake())
    body = server.Native(texts=["नमस्ते 500", "plain words", "बस 700", "नमस्ते 500"])
    cache = {}
    got = asyncio.run(server._romanise(None, body.texts, " ".join(body.texts), cache))["roman"]
    assert got == ["namaste 500", "plain words", None, "namaste 500"]
    asyncio.run(server._romanise(None, body.texts, " ".join(body.texts), cache))
    assert calls == ["नमस्ते 500", "बस 700", "बस 700"]      # the bad one is asked again, the good one is kept


def test_roman_shared_only_within_one_search_and_simultaneous_taps(monkeypatch):
    calls = []

    class Fake:
        async def roman(self, text, lang="auto"):
            calls.append(text)
            await asyncio.sleep(0)
            return text.replace("नमस्ते", "namaste").replace("है", "hai")

    monkeypatch.setattr(server, "sarvam", Fake)
    texts = ["नमस्ते", "सात हज़ार है", "साढ़े छह हज़ार", "Already English"]

    cache, pending = {}, {}
    hints = {t: "hi-IN" for t in texts}

    async def read():
        return await server._romanise(None, texts, " ".join(texts), cache, pending=pending, hints=hints)

    async def run():
        first, second = await asyncio.gather(read(), read())
        assert first == second == await read() == dict(roman=["namaste", "Saat hazaar hai", "Saadhe chhah hazaar", "Already English"])
        assert await server._romanise(None, texts[:1], "unrelated", {}) == dict(roman=[None])

    asyncio.run(run())
    assert calls == ["नमस्ते", "saat hazaar है"]



# The two single replies and each line of the numbered replies from the real run.
@pytest.mark.parametrize("native, reply, valid", [
    ('నమస్తే అండి, Ameerpetలో PG room కావాలి, 5 January నుంచి. ఇప్పుడు మీ దగ్గర ఉందా అండి?', 'Namaste andi, Ameerpet-lo PG room kaavali, 5 January nunchi. Ibbaalu maa daga undaa andi?', True),
    ('నమస్తే అండి, Ameerpetలో PG room కావాలి, 5 January నుంచి. ఇప్పుడు మీ దగ్గర ఉందా అండి?', 'Namaste andi, Ameerpet-lo PG room kaavali, 5 January nunchi. Ibbaalu mee dharaaka naa undaa andi?', True),
    ('నమస్తే అండి! ఉందిండి, 5 January కి ఖాళీ ఉంటుంది. మీరు ఎక్కడి నుంచి వస్తున్నారు?', 'Namaste andi! Undingi, 5 January ki khali irikkum. Tumne ekkadi nunchi aavtaraku?', False),
    ('5 January నుంచి PG గది కావాలి. నెలకి ఎంత అండి?', '5 January nundi PG gadi kaavaali. Nelaki ettha andi?', True),
    ('నెలకి 9200 అండి. ఇందులో food కూడా included.', 'nela-kku 9200 andi. Indhun-du food-kuda included.', True),
    ('₹9,200? ఇది ఎక్కువే అండి. అంటే కరెంట్, నీళ్ళు, క్లీనింగ్, అన్నీ కలిపే కదా?', '₹9,200? Etu ekku andi. Ante current, neellu, cleaning, aanni kalipe kada?', True),
    ('हैलो, अमीरपेट में PG room चाहिए, 5 January से। मिल जाएगा?', 'Hello, Amirpet mein PG room chahie, 5 January se. Mil jaayega?', True),
    ('हैलो, अमीरपेट में PG room चाहिए, 5 January से। मिल जाएगा?', 'Hello, Amirpet mein PG room chahie, 5 January se. Mil jaayega?', True),
    ('हाँ जी, मिल जाएगा। Blue Door Residency है ये, बताइए क्या जानना है?', 'haan ji, mil jaayega. Blue Door Residency hai ye, bataiye kya jaanna hai?', True),
    ('5 January से। और महीने का कितना है?', '5 January se. Aur mahine ka kitna hai?', True),
    ('9100 रुपये महीना है, सब कुछ included है।', '9100 rupaye mahina hai, sab kuch included hai.', True),
    ('₹9,100? बहुत ज़्यादा है। इसमें current bill, पानी और cleaning भी है ना?', '₹9,100? Bahut zyada hai. Issmen current bill, paani aur cleaning bhi hai na?', True),
])
def test_roman_real_replies(native, reply, valid):
    class Fake:
        async def roman(self, text, lang):
            return reply

    result = asyncio.run(server._romanise(Fake(), [native], native, {}))
    assert result == dict(roman=[reply if valid else None])


@pytest.mark.parametrize("reply", [
    "Namaste.", "Namaste. Andi? Extra.", "Namaste andi?", "Namaste. Andi? धन्यवाद",
    "Namaste. Tumne?", "Namaste. Irikkum?", "Namaste. Привет?", "Namaste. 7?",
])
def test_roman_rejects_missing_or_extra_sentences_and_wrong_letters(reply):
    assert not server.roman_ok("నమస్తే. అండి?", reply)


def test_roman_allows_words_to_join_or_split():
    assert server.roman_ok("ఉందిండి", "Undingi")
    assert server.roman_ok("Ameerpetలో", "Ameerpet lo")
    assert server.roman_ok("ఇందులో food కూడా", "Indhun-du food-kuda")


def test_roman_one_request_even_with_a_spoken_amount():
    text = "नमस्ते सात हज़ार बस 700"
    calls = []

    class Fake:
        async def roman(self, word, lang):
            calls.append(word)
            return "namaste saat hazaar bas 800"

    assert asyncio.run(server._romanise(Fake(), [text], text, {})) == dict(roman=[None])
    assert calls == ["नमस्ते saat hazaar बस 700"]


def test_roman_only_charges_for_characters_sent():
    texts = ["न" * 200, "म" * 200, "क" * 50, "ब"]
    calls = []

    class Fake:
        async def roman(self, word, lang):
            calls.append(word)
            return "good"

    got = asyncio.run(server._romanise(Fake(), texts, " ".join(texts), {}))
    assert got == dict(roman=["good", "good", "good", None], limited=True)
    assert calls == texts[:3]


def test_roman_busy_reply_costs_one_attempt():
    calls = []

    class Fake:
        async def roman(self, word, lang):
            calls.append(word)
            raise RuntimeError("Sarvam /transliterate 429: busy")

    text = "नमस्ते|1"
    assert asyncio.run(server._romanise(Fake(), [text], text, {})) == dict(roman=[None], retry=True)
    assert calls == [text]


def test_roman_five_places_and_reload(monkeypatch):
    calls = []
    texts = ["नमस्ते", "धन्यवाद", "ठीक है", "चलो", "बस"]
    translations = ["namaste", "thanks", "theek hai", "chalo", "bas"]

    class Fake:
        async def roman(self, text, lang):
            calls.append((text, lang))
            for native, roman in zip(texts, translations):
                text = text.replace(native, roman)
            return text

    class Search:
        request, details = "PG", {}
        romans, roman_pending = {}, {}

        def save(self):
            pass


        def view(self):
            calls = [dict(lang="hi-IN", lines=[dict(text=t)]) for t in texts]
            return dict(rounds=[dict(calls=calls)])

    search = Search()
    monkeypatch.setattr(server, "find", lambda i: search)
    monkeypatch.setattr(server, "sarvam", Fake)
    body = server.Native(texts=texts, search="mine")
    assert not calls
    assert asyncio.run(server.romanise(body))["roman"] == translations
    assert len(calls) == 5
    assert asyncio.run(server.romanise(body))["roman"] == translations
    assert len(calls) == 5


def test_roman_visitor_limits_and_language_are_separate():
    calls = []
    texts = ["నమస్కారం", "தமிழ்", "हॅलो"]

    class Fake:
        async def roman(self, text, lang):
            calls.append(lang)
            return "hello"

    class Limited:
        async def roman(self, text, lang):
            await asyncio.sleep(0)
            raise server.Limited("share")

    async def run():
        async def read(client):
            return await server._romanise(client, texts, " ".join(texts), {}, hints={"हॅलो": "mr-IN"})
        first, second = await asyncio.gather(read(Limited()), read(Fake()))
        assert first == dict(roman=[None] * 3, limited=True)
        assert second == dict(roman=["hello"] * 3)

    asyncio.run(run())
    assert calls == ["te-IN", "ta-IN", "mr-IN"]


def test_roman_limit_keeps_fixed_words_and_never_returns_script(monkeypatch):
    def stop():
        raise server.Limited("budget")

    monkeypatch.setattr(server, "sarvam", stop)
    texts = ["ग्यारह हज़ार", "नमस्ते 500", "Already English"]
    assert asyncio.run(server._romanise(None, texts, " ".join(texts), {})) == {
        "roman": ["Gyaarah hazaar", None, "Already English"], "limited": True}


def test_roman_only_for_lines_of_your_own_search_and_kept_with_it(monkeypatch):
    calls = []

    class Fake:
        async def roman(self, text, lang="auto"):
            calls.append(text)
            return "namaste 500"

    class S:
        request, details = "PG", {}
        romans, roman_pending = {}, {}

        def save(self):
            pass

        def view(self):
            return dict(rounds=[dict(lines=["नमस्ते 500"])])
    s = S()
    monkeypatch.setattr(server, "sarvam", lambda: Fake())
    monkeypatch.setattr(server, "find", lambda i: s if i == "mine" else (_ for _ in ()).throw(server.HTTPException(404)))
    got = asyncio.run(server.romanise(server.Native(texts=["नमस्ते 500", "कुछ भी 900"], search="mine")))["roman"]
    assert got == ["namaste 500", None] and calls == ["नमस्ते 500"]          # a line nobody said is not sent anywhere
    assert s.romans == {"नमस्ते 500": "namaste 500"}
    with pytest.raises(server.HTTPException):
        asyncio.run(server.romanise(server.Native(texts=["नमस्ते 500"], search="someone-else")))


def test_roman_kept_on_disk_after_a_bad_reply(monkeypatch, tmp_path):
    monkeypatch.setattr(searches, "FOLDER", tmp_path)
    search = Search("नमस्ते 500 और बस 700", dict(want="PG", area=""))
    monkeypatch.setitem(server.open_searches, search.id, search)
    calls = []

    class Fake:
        async def roman(self, text, lang):
            calls.append(text)
            return "namaste 500" if text == "नमस्ते 500" else "bas 800"

    monkeypatch.setattr(server, "sarvam", Fake)
    body = server.Native(texts=["नमस्ते 500", "बस 700"], search=search.id)
    assert asyncio.run(server.romanise(body)) == dict(roman=["namaste 500", None])
    restored = Search.load(search.folder)
    assert restored.view()["romans"] == {"नमस्ते 500": "namaste 500"}
    monkeypatch.setitem(server.open_searches, search.id, restored)
    assert asyncio.run(server.romanise(body)) == dict(roman=["namaste 500", None])
    assert calls == ["नमस्ते 500", "बस 700", "बस 700"]


def test_roman_call_and_search_share_one_saved_line(monkeypatch, tmp_path):
    monkeypatch.setattr(searches, "FOLDER", tmp_path)
    monkeypatch.setattr(server, "live", lambda: True)
    search = Search("नमस्ते", dict(want="PG", area=""))
    monkeypatch.setitem(server.open_searches, search.id, search)
    calls = []

    class Fake:
        async def roman(self, text, lang):
            calls.append(text)
            return "namaste"

    hunt = type("Hunt", (), dict(client=Fake(), tape=[dict(type="line", who="us", place="you", text="नमस्ते")]))
    line = person.PersonLine(hunt, Place("you", "You", "hi-IN"))
    line.search = search
    monkeypatch.setitem(links, "mine", line)
    body = server.Native(texts=["नमस्ते"], search=search.id)
    assert asyncio.run(server.call_roman("mine", body)) == dict(roman=["namaste"])
    assert asyncio.run(server.romanise(body)) == dict(roman=["namaste"])
    assert Search.load(search.folder).romans == {"नमस्ते": "namaste"}
    assert calls == ["नमस्ते"]


def test_a_link_of_a_deleted_search_pays_for_nothing(monkeypatch):
    monkeypatch.setattr(server, "live", lambda: True)
    search = Search("नमस्ते", dict(want="PG", area=""))
    hunt = type("Hunt", (), dict(client=None, tape=[dict(type="line", who="us", place="you", text="नमस्ते")]))
    line = person.PersonLine(hunt, Place("you", "You", "hi-IN"))
    monkeypatch.setitem(links, "mine", line)
    for owner in (None, search):
        if owner:
            line.search, owner.deleted = owner, True
        assert asyncio.run(server.call_roman("mine", server.Native(texts=["नमस्ते"]))) == dict(roman=[None])
    assert not search.romans


def test_refused_english_letters_cost_nothing():
    from caller.sarvam import Part, Sarvam
    whole = Sarvam.__new__(Sarvam)
    whole.spent, whole.max_rupees, whole._headers, whole.made = 0.0, 5.0, {}, {}

    class Pace:
        async def wait(self): pass

    class Http:
        status = 429

        async def post(self, *_, **__):
            return type("R", (), dict(status_code=self.status, text="busy", json=lambda _: dict(transliterated_text="namaste")))()

    whole.pace, whole.http = {"transliterate": Pace()}, Http()
    part = Part(whole, 1.0)
    with pytest.raises(RuntimeError):
        asyncio.run(part.roman("नमस्ते"))
    assert part.spent == whole.spent == 0
    Http.status = 200
    assert asyncio.run(part.roman("नमस्ते")) == "namaste" and part.spent == whole.spent > 0


def test_call_link_roman_needs_the_link(monkeypatch):
    monkeypatch.setattr(server, "live", lambda: True)
    assert asyncio.run(server.call_roman("nope", server.Native(texts=["नमस्ते"])))["roman"] == [None]


def test_same_numbers_knows_every_script():
    assert server.same_numbers("৫০০ টাকা", "500 taka") and server.same_numbers("೫೦೦", "500") and not server.same_numbers("௫௦௦", "600")

@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_caption_keeps_english_and_original_when_letters_are_requested():
    ui = (server.APP / "ui.js").read_text()
    script = ui[ui.index("export function h("):ui.index("const PATHS")]
    script += ui[ui.index("export function caption"):ui.index("export function spoken")]
    script += (server.APP / "roman.js").read_text() + """
    globalThis.document = { createElement: () => ({
        append(...kids) { this.kids = kids; },
        setAttribute(k,v) { this[k] = v; },
        replaceChildren(...kids) { this.kids = kids; },
        replaceWith(value) { this.value = value; }
    }) };
    globalThis.location = { hash: "#/s/mine" };
    let count = 0;
    globalThis.fetch = async () => { count++; return { ok: true, json: async () => ({roman: ["namaste"]}) }; };
    const [meaning, original, box] = caption({ text: "नमस्ते", en: "Hello", code: "hi" }).kids;
    show(box, original.kids[0]);
    if (count || meaning.kids[0] !== "Hello" || original.kids[0] !== "नमस्ते") throw Error("caption");
    await box.kids[0].onclick();
    if (count !== 1 || meaning.kids[0] !== "Hello" || original.kids[0] !== "नमस्ते") throw Error("tap");
    """
    subprocess.run(["node", "--input-type=module"], input=script, text=True, check=True)


def test_waiting_links_leave_the_search_free_and_share_real_prices():
    async def go():
        client = Pretend()
        search = await ready(client)
        search.start(client, [], [dict(name=name, lang="en-IN") for name in ("First", "Second")])
        search.defer_links(lambda: (client, None))
        search.rounds[0]["done"] = True
        first, second = links.values()
        assert not search.busy and not search.hunt.running and not search.hunt.calls
        assert person.PICK_UP == 86400
        assert not search.hunt.tape
        for line, phone in [(first, Phone(*DEAL)), (second, Phone("Yes, I can", "1800", "nothing else, lining is included", "no, 1800", "no, 1800", "no, 1800", "yes, 1800 is final", "yes", "yes"))]:
            search.pickup(line)
            assert search.busy
            await asyncio.wait_for(line.serve(phone), 20)
            await asyncio.gather(*search.active)
            await asyncio.sleep(0)
            assert not search.busy and search.best()
        assert search.hunt.people.latest("link1").firm
        assert any(l.get("rival") for l in search.rounds[0]["calls"]["link2"]["lines"])
        assert not links
    asyncio.run(go())


def test_a_waiting_link_expires_and_a_restart_invalidates_it(monkeypatch):
    async def go():
        client = Pretend()
        search = await ready(client)
        search.start(client, [], [dict(name="A", lang="hi-IN")])
        monkeypatch.setattr(searches, "PICK_UP", 0.01)
        search.defer_links(lambda: (client, None))
        search.rounds[0]["done"] = True
        search.save()
        restored = Search.load(search.folder).rounds[0]["calls"]["link1"]
        assert restored["state"] == "ended" and not restored["link"] and "restarted" in restored["outcome"]
        await asyncio.sleep(0.03)
        assert not links and not search.busy
        assert search.rounds[0]["calls"]["link1"]["outcome"] == "Link expired"
    asyncio.run(go())


def test_whatsapp_drafts_are_localized_and_contain_only_the_notice_and_link(web):
    from caller.invites import NOTICES
    assert set(NOTICES) == set(server.LANGS)
    made = web.post("/api/searches", json=dict(request=ASKED)).json()
    url = "/api/searches/" + made["id"]
    web.put(url + "/details", json=made["details"] | dict(count=None, limit=1500, who="Radha"))
    people = [dict(name="First", lang="hi-IN", phone="+919876543210"), dict(name="Second", lang="te-IN")]
    response = web.post(url + "/calls", json=dict(people=people)).json()
    calls = response["rounds"][0]["calls"]
    assert len(calls) == 2 and not response["busy"]
    assert all(c["state"] == "waiting" for c in calls)
    assert calls == web.get(url).json()["rounds"][0]["calls"]
    assert calls[0]["link"] != calls[1]["link"]
    assert [c["notice"] for c in calls] == [NOTICES["hi-IN"], NOTICES["te-IN"]]
    with TestClient(server.door) as guest:
        for call in calls:
            info = guest.get("/c/" + call["link"].split("/c/")[1] + "/info")
            assert info.status_code == 200
            assert not any(t in info.text for t in ["Radha", "1500", "9876543210", "Second" if call == calls[0] else "First"])
    if shutil.which("node"):
        talk = (server.APP / "talk.js").read_text()
        script = talk[talk.index("export function whatsapp"):talk.index("function invite(")]
        script += "const calls = " + json.dumps(calls) + "; console.log(JSON.stringify(calls.map(whatsapp)));"
        run = subprocess.run(["node", "--input-type=module"], input=script, capture_output=True, text=True, check=True)
        from urllib.parse import quote
        for draft, call, number in zip(json.loads(run.stdout), calls, ["919876543210", ""]):
            assert draft == "https://wa.me/" + number + "?text=" + quote(call["notice"] + "\n" + call["link"], safe="!'()*")
    web.delete(url)


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_home_has_everyday_examples_and_a_quiet_owner_game_link():
    app = (server.APP / "app.js").read_text()
    examples = app[app.index("const TRY ="):app.index("async function home")]
    got = subprocess.run(["node", "--input-type=module"], input=examples + "console.log(JSON.stringify(TRY))",
                         text=True, capture_output=True, check=True)
    entries = json.loads(got.stdout)
    assert [entry[0] for entry in entries[:6]] == ["Movers", "Cake", "Cab", "Laptop repair", "Geyser repair", "In stock?"]
    assert all(len(entry[1]) > 40 for entry in entries)
    assert "no bargaining" in entries[5][1]
    assert 'href: "#/game" }, "Play the owner"' in app
    assert "What do you need?" in app


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_late_pickup_focuses_the_person_who_joined():
    app = (server.APP / "app.js").read_text()
    script = """
    const state = { focus: null };
    const round = () => ({calls: [
      {id: "second", kind: "person", state: "waiting", link: "abc"},
      {id: "first", kind: "person", state: "ringing"}
    ]});
    const open = c => c.state === "waiting";
    const drawBoard = () => {}, drawTalk = () => {};
    """ + app[app.index("function drawLive()"):app.index("function listen()")] + """
    drawLive();
    if (state.focus !== "first") throw Error("showing the waiting link");
    """
    subprocess.run(["node", "--input-type=module"], input=script, text=True, check=True)


def test_only_unclaimed_or_same_seat_may_decline():
    line = waiting_link()
    links["decl1"] = line
    line.hunt.brief, line.hunt.known = type("B", (), dict(want="a room", when=None, count=None, area=None))(), {}
    try:
        with TestClient(server.door) as guest:
            assert guest.post("/c/decl1/decline?seat=bbbbbbbb").status_code == 200
            assert not line.gone.is_set(), "another seat may not decline a claimed link"
            assert guest.get("/c/decl1/info?seat=bbbbbbbb").json()["taken"] and not guest.get("/c/decl1/info?seat=aaaaaaaa").json()["taken"], "their own page can be reloaded"
            assert guest.post("/c/decl1/decline").status_code == 200
            assert not line.gone.is_set(), "no seat may not decline a claimed link"
            assert guest.post("/c/decl1/decline?seat=aaaaaaaa").status_code == 200
            assert line.gone.is_set() and line.why_gone == "They declined the call"
        free = person.PersonLine(type("H", (), {"client": Pretend(), "tell": lambda *_, **__: None})(), Place("free", "Free", "en-IN"))
        links["decl2"] = free
        with TestClient(server.door) as guest:
            assert guest.post("/c/decl2/decline").status_code == 200
            assert free.gone.is_set() and free.why_gone == "They declined the call"
    finally:
        links.pop("decl1", None)
        links.pop("decl2", None)


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_call_page_shows_taken_when_link_is_claimed():
    call_js = (server.APP / "call.js").read_text()
    script = """
    let shown = null, calledBefore = false;
    const message = k => k;
    const closed = (title, text) => { shown = { title, text }; };
    const before = () => { calledBefore = true; };
    const base = "/c/tok", seat = "aaaaaaaa";
    let info;
    const fetch = async () => ({ ok: true, json: async () => ({ taken: true, place: "A" }) });
    """ + call_js[call_js.index("async function open()"):call_js.index("function before(")] + """
    await open();
    if (calledBefore) throw Error("should not show join button");
    if (!shown || !/already taken/i.test(shown.title)) throw Error("wrong text: " + JSON.stringify(shown));
    """
    subprocess.run(["node", "--input-type=module"], input=script, text=True, check=True)


def test_each_link_picked_up_together_gets_its_own_hold():
    async def go():
        client = Pretend()
        search = await ready(client)
        search.start(client, [], [dict(name="First", lang="en-IN"), dict(name="Second", lang="en-IN")])
        held, settled = [], []

        def reserve():
            idx = len(held) + 1
            c = Pretend()
            held.append(c)
            return c, lambda: settled.append(idx)

        search.defer_links(reserve)
        search.rounds[0]["done"] = True
        first, second = list(links.values())
        search.pickup(first)
        search.pickup(second)
        assert len(held) == 2 and first.client is held[0] and second.client is held[1]
        assert first.client is not second.client
        assert search.hunt.client is held[0]
        await asyncio.wait_for(first.serve(Phone(*DEAL)), 20)
        await asyncio.wait_for(second.serve(Phone(*DEAL)), 20)
        await asyncio.gather(*search.active)
        await asyncio.sleep(0)
        assert sorted(settled) == [1, 2]
        assert not search.busy and not links
    asyncio.run(go())


def test_person_link_gets_goodbye_english_at_turn_limit(monkeypatch):
    async def go():
        client = Pretend()
        search = await ready(client)
        search.start(client, [], [dict(name="First", lang="hi-IN")])
        search.defer_links(lambda: (client, None))
        search.rounds[0]["done"] = True
        search.hunt.real_time = False
        line = next(iter(links.values()))
        seen = []
        orig_say = line.say

        async def spy_say(text):
            seen.append((text, line.english))
            return await orig_say(text)

        monkeypatch.setattr(line, "say", spy_say)
        monkeypatch.setattr(hunts, "MAX_TURNS", 1)
        search.pickup(line)
        await asyncio.wait_for(line.serve(Phone("Yes, I can", HANG_UP)), 20)
        await asyncio.gather(*search.active)
        goodbye_lines = [e for e in search.hunt.tape if e.get("type") == "line" and e.get("who") == "us" and e.get("move", "").startswith("bye")]
        assert goodbye_lines, f"expected a turn-limit goodbye line, got {[e.get('move') for e in search.hunt.tape if e.get('type') == 'line' and e.get('who') == 'us']}"
        assert len(seen) >= 2 and seen[-1][1] == goodbye_lines[-1]["en"]
        assert seen[-1][1] != seen[-2][1]
    asyncio.run(go())
