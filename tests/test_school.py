"""The fixed school example, from the first button to the saved page."""
import asyncio
import json
import time
from pathlib import Path

import pytest

import server
from caller import hunt
from caller.inquiry import SCHOOL, SCHOOLS, school_page
from caller.search import Search
from tests.test_app import Pretend, folders, web  # noqa: F401
from tests.test_inquiry import CLEAR


def test_first_two_examples_still_send_the_same_requests():
    source = Path("app/app.js").read_text()
    examples = json.loads("[" + source.split("const TRY = [")[1].split("];")[0].strip().rstrip(",") + "]")
    assert examples[:3] == [
        ["A PG room", " in Ameerpet with food from 5 January, around ₹7,500 a month. Ask about the deposit and night timing."],
        ["Geyser repair", " in Kukatpally today. It heats very slowly. Around ₹800, visit charge included."],
        ["School fees", " for class 1 in Kukatpally. Three AI practice schools with made-up fees.", "school"],
    ]


class Schools(Pretend):
    """Each practice school must reach its first reply before any can carry on."""
    def __init__(self):
        super().__init__()
        self.first = asyncio.Barrier(3)

    async def chat(self, messages, schema=None, **kw):
        if schema:
            state = json.loads(messages[1]["content"])
            words = state["Their latest words"]
            note = dict.fromkeys(schema["required"]) | dict(available="yes", price=9000)
            for i, question in enumerate(SCHOOL.asks, 1):
                if state["Assistant's last line"] in question.ask.values():
                    note[f"answer_{i}"] = words
            if "later" in words:
                note["answer_2"] = "25000 a term"
                note["answer_3"] = "12000 a year"
            return json.dumps(note)
        assert "You never give a price on the phone." not in messages[0]["content"]
        school = next(s for s in SCHOOLS if s.place.name in messages[0]["content"])
        turn = len(messages) // 2
        if turn == 1:
            await asyncio.wait_for(self.first.wait(), 3)
            return "Yes, admissions are open"
        reply = list(CLEAR.values())[turn - 2]
        if school.place.id == "s2" and turn == 5:
            return "It depends on the route"
        if school.place.id == "s3":
            if turn == 3:
                return "70000 a year"
            if turn == 4:
                return "12000 a year, later tuition is 25000 a term"
        return reply


def test_school_calls_and_reload(web, monkeypatch):
    monkeypatch.setattr(server.app.state, "sarvam", Schools())
    monkeypatch.setattr(hunt.TextLine, "say", quick_say)
    first = web.post("/api/searches/school").json()
    url = "/api/searches/" + first["id"]
    assert first["find_out"] and len(first["plan"]["asks"]) == 8
    ids = [s.place.id for s in SCHOOLS]
    assert [s["id"] for s in first["practice"]] == ids
    assert "25000 once" not in json.dumps(first)
    assert web.put(url + "/saved", json={"places": []}).status_code == 409
    assert web.post(url + "/calls", json=dict(practice=ids, people=[dict(name="A", lang="en-IN")])).status_code == 422
    assert web.post(url + "/calls", json=dict(practice=ids[:1])).status_code == 422
    assert web.post(url + "/calls", json=dict(practice=ids, spoken=True)).status_code == 422
    assert web.post(url + "/calls", json=dict(practice=ids)).json()["busy"]
    assert web.post(url + "/nudge", json=dict(text="Ask for less")).status_code == 422
    end = time.monotonic() + 6
    while (result := web.get(url).json())["busy"] and time.monotonic() < end:
        time.sleep(.02)
    assert result["step"] == "result"
    assert not result["best"] and not result["summary"]
    for card in result["rounds"][0]["calls"]:
        assert card["outcome"] == "answered" and not card["link"]
        ours = [l for l in card["lines"] if l["who"] == "us"]
        assert [l["move"] for l in ours] == ["open_practice", *["ask:" + q.label for q in SCHOOL.asks], "bye"]
        assert all(not l["rival"] and not l["offer"] for l in ours)
        assert [l["text"] for l in ours[1:-1]] == [q.ask[l["lang"]] for q, l in zip(SCHOOL.asks, ours[1:-1])]
    page = result["before"]
    assert page["mode"] == "find_out"
    assert [f["first_year"] for f in page["files"]] == [120000, None, None]
    assert page["files"][1]["items"][3]["state"] == "dodged"
    tuition = page["files"][2]["items"][1]
    assert tuition["state"] == "changed" and tuition["before"] == "70000 a year" and tuition["after"] == "25000 a term"
    server.open_searches[first["id"]] = Search.load(server.open_searches[first["id"]].folder)
    assert web.get(url).json() == result
    assert web.post(url + "/again", json=dict(target=500, places=ids)).status_code == 422


async def quick_say(self, text):
    self._last = text


def test_browser_cannot_switch_a_normal_search(web):
    s = web.post("/api/searches", json=dict(request="School fees", find_out=True, mode="find_out")).json()
    assert not s["find_out"] and s["step"] == "details"
    url = "/api/searches/" + s["id"]
    ready = web.put(url + "/details", json=s["details"] | dict(find_out=True, place_type="school")).json()
    assert not ready["find_out"] and ready["plan"]["bargains"]


@pytest.mark.parametrize("words", ["about 15000", "15000 to 22000", "no, 5000", "25000 a term", "5000 plus 100", "5000 per trip", "10,20", "लगभग 5000", "25000 प्रति टर्म", ""])
def test_unclear_fee_keeps_the_words_without_a_total(words):
    row = dict(place=dict(id="s1"), answers=CLEAR | {"Transport": words})
    f = school_page(SCHOOL, [row], terms_per_year=None)["files"][0]
    assert f["first_year"] is None and f["items"][3]["state"] == "not said" and f["items"][3]["text"] == words


def test_restart_while_ringing_keeps_all_three_schools():
    s = Search.school()
    s.start(Pretend(), [p.place.id for p in s.practice], [])
    s.save()
    result = Search.load(s.folder).view()
    assert result["step"] == "result" and len(result["before"]["files"]) == 3
    assert all("closed" in f["outcome"] and f["first_year"] is None for f in result["before"]["files"])

def test_a_broken_call_still_has_a_page(monkeypatch):
    class Broken(Schools):
        async def chat(self, messages, schema=None, **kw):
            if not schema and len(messages) == 4 and SCHOOLS[1].place.name in messages[0]["content"]:
                raise ConnectionError("the call broke")
            return await super().chat(messages, schema, **kw)

    async def go():
        s = Search.school()
        s.start(Broken(), [p.place.id for p in s.practice], [])
        s.hunt.real_time = False
        await s.run()
        files = Search.load(s.folder).view()["before"]["files"]
        assert files[1]["outcome"] == "the call broke" and files[1]["first_year"] is None
        assert files[0]["first_year"] == 120000 and files[2]["items"][1]["state"] == "changed"
    asyncio.run(go())
