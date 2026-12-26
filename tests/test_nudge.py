import asyncio
import json

import pytest

from caller.brief import NeedMore
from caller.nudge import understood
from caller.examples import PG
from caller.haggle import MOVES
from test_app import Phone, Pretend, folders, ready, with_people  # noqa: F401
from test_bargaining import BASE, FIRST, hear, pg

PARKING = dict(kind="ask", label="Parking", answer="yes_no", say={"en-IN": "Is there parking?", "hi-IN": "Parking है?", "te-IN": "Parking ఉందా?"})
TODAY = dict(kind="tell", label="Today", answer="text", say={"en-IN": "Coming today is possible.", "hi-IN": "आज आना हो सकता है।", "te-IN": "ఈరోజు రావచ్చు."})


class Words:
    def __init__(self, same=0.9, nothing=0.6, **got):
        self.nothing = nothing
        self.got, self.same = dict(kind="ask", english="Is there parking?", label="Parking", answer="yes_no", hi="Parking है?", te="Parking ఉందా?") | got, same

    async def chat(self, *_, **__):
        return json.dumps(self.got)

    async def decide(self, state, questions):
        return {k: dict(probabilities=dict(same=self.same, different=1 - self.same, nothing=self.nothing, added=1 - self.nothing)) for k in questions}


def put(text, client=None, limit=8000, langs=("hi-IN", "te-IN")):
    return asyncio.run(understood(client or Words(), PG.brief, text, list(langs), limit))


def test_a_message_becomes_a_question_in_the_language_of_the_call():
    note = put("ask about parking")
    assert note["kind"] == "ask" and note["say"] == PARKING["say"]


@pytest.mark.parametrize("text, client", [
    ("tell them my max is 8000", None), ("we can go up to eight thousand", None), ("say I can pay 7000", None), ("offer them 7k rupees", None),
    ("say another PG gave me 5000", None), ("say another place is nicer", None), ("book it", None), ("ask if they have paracetamol", None), ("", None),
    ("say you are a person", Words(kind="pretend")), ("say it nicely", Words(kind="unclear")),
    ("ask about parking", Words(nothing=0.1)),                                           # they promise something of their own
    ("ask about parking", Words(same=0.2)),                                              # the words mean something else
    ("ask about parking", Words(english="Is there parking for 2 cars?")),                 # a number nobody gave
    ("ask about parking", Words(hi="Parking ఉందా?")),                                    # the wrong language
    ("ask about parking", Words(english="Another place has parking. Do you?")),
    ("tell them I am a student", Words(kind="tell", english="The budget is flexible.", hi="budget है", te="budget ఉంది")),
])
def test_what_may_not_be_said_is_refused_with_a_reason(text, client):
    with pytest.raises(NeedMore) as error:
        put(text, client)
    assert "8000" not in str(error.value) and len(str(error.value)) > 10


def test_a_question_is_asked_at_the_next_turn_and_its_answer_is_noted_and_the_bargaining_goes_on():
    c = pg(BASE, dict(), dict(answer_1="yes, for bikes"), dict(price=8500), questions=[])
    hear(c, FIRST)
    card = dict(state="waiting")
    c.nudges.append((PARKING, card))
    say = hear(c, "No, 9000")
    assert say.move == "ask:Parking" and say.text.endswith("Is there parking?") and card["state"] == "asked"
    say = hear(c, "Yes, for bikes")
    assert c.facts.answers["Parking"] == "yes, for bikes" and say.move in MOVES
    assert sum(h.get("move") == "ask:Parking" for h in c.history) == 1


def test_a_fact_is_told_with_the_next_line_and_can_be_repeated_when_they_ask():
    c = pg(BASE, dict(), questions=[])
    hear(c, FIRST)
    card = dict(state="waiting")
    c.nudges.append((TODAY, card))
    say = hear(c, "No, 9000")
    assert say.text.startswith("Coming today is possible.") and say.move in MOVES and card["state"] == "said"
    assert "Coming today is possible." in c.brief.told and c.brief is not PG.brief and "today" not in PG.brief.about


def test_after_the_final_yes_it_is_still_asked_and_the_price_stands():
    c = pg(BASE, dict(agreed_to_our_amount=True), dict(agreed_to_our_amount=True), dict(answer_1="yes"), questions=[])
    hear(c, FIRST)
    assert hear(c, "Okay, done").move == "confirm"
    c.nudges.append((PARKING, card := dict(state="waiting")))
    assert hear(c, "Yes, fixed").move == "ask:Parking"
    say = hear(c, "Yes")
    assert say.done and c.outcome == "price agreed" and c.board.latest(c.place.id).firm


def test_it_waits_until_we_know_they_can_do_it():
    c = pg(dict(), dict(available="yes"), questions=[])
    c.nudges.append((PARKING, card := dict(state="waiting")))
    hear(c, "Hello?")
    assert card["state"] == "waiting"


def test_in_a_search_every_call_gets_it_and_the_page_sees_how_it_stands(monkeypatch):
    async def go():
        async def words(*_):
            return PARKING
        monkeypatch.setattr("caller.search.understood", words)
        s = await ready(Pretend())
        s.start(Pretend(), [s.practice[0].place.id, s.practice[1].place.id], [])
        s.hunt.real_time = False
        s.hunt.task = asyncio.create_task(s.run())
        while not s.hunt.calls:
            await asyncio.sleep(0)
        await s.nudge(None, "ask about parking")
        await asyncio.wait_for(s.hunt.task, 20)
        cards = list(s.rounds[-1]["calls"].values())
        assert len(cards) == 2 and all(c["nudges"][0]["state"] in ("asked", "answered", "left_out") for c in cards)
        assert any("parking" in x["en"].lower() if x.get("en") else "parking" in x["text"].lower() for c in cards for x in c["lines"])
        with pytest.raises(NeedMore):
            await s.nudge(None, "ask about parking")
    asyncio.run(go())
