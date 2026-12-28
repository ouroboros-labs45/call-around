"""Replays of written practice calls, using prepared notes only."""
from dataclasses import replace

import pytest

from caller.agent import Call, Item, Place, Question, Say
from caller.board import Board
from caller.examples import AC, PG
from caller.hunt import Hunt
from tests.test_bargaining import pg
from tests.test_calls import Fake, hear, settled
from tests.test_no_wrong_yes import _confirm_call


def test_station_road_keeps_the_inclusive_price_and_the_yes_with_a_visit_time(tmp_path, monkeypatch):
    from caller import hunt
    monkeypatch.setattr(hunt, "RUNS", tmp_path)
    client = Fake()
    client.spent = 0
    visit = Question("Visit time", "text", {"hi-IN": "कब आ सकते हैं?", "en-IN": "When can someone visit?"})
    brief = replace(PG.brief, limit=None, about="", who="", reason={}, first_ask={},
                    questions=[PG.brief.questions[0], PG.brief.questions[2], visit])
    run = Hunt(client, brief)
    place = Place("p3", "Station Road Hostel", "hi-IN")
    c = run.calls[place.id] = Call(client, brief, place, run.board, practice=True)
    run.add_text(replace(PG.places[2], place=place))
    c.start()
    lines = [
        ("हाँ, मिल जाएगा। कौन बोल रहा है?", dict(available="yes", asks_who_is_calling=True), "Yes, who is calling?"),
        ("8500 महीना है।", dict(price=8500), "8500 a month"),
        ("नहीं, food अलग से 900 महीना होगा। बाकी सब included है।", dict(item_1="extra", item_1_cost=900, other_charges=[]), "Food is 900 extra, the rest included"),
        ("कल afternoon 3 PM के आसपास आ जाओ। Deposit बस 8000 है।", dict(answer_1="8000", answer_3="tomorrow afternoon around 3 PM"), "Come around 3 PM tomorrow. Deposit 8000"),
        ("Night entry 11:30 PM तक allowed है।", dict(answer_2="11:30 PM"), "Entry until 11:30 PM"),
        ("नहीं, ये बहुत कम है। 8000 food मिलाके ले लो।", dict(price=8000, item_1="extra", item_1_cost=900), "Take 8000 including food"),
        ("नहीं, इतना कम नहीं होगा। 7000 food मिलाके दे दो।", dict(price=7000, item_1="included"), "Give it for 7000 including food"),
        ("हाँ, एकदम सही है।", {}, "Yes, absolutely correct"),
        ("हाँ, पक्का। कल 3 PM को आ जाओ।", dict(agreed_to_our_amount=True), "Yes, confirmed. Come tomorrow at 3 PM."),
    ]
    totals = []
    for text, note, english in lines:
        client.mood = "refused" if "7000" in text else None
        client.notes = [dict(note, english=english)]
        say = hear(c, text)
        totals.append(c.so_far)
        if "7000" in text:
            offer = run.board.rival_below("other", 7500, c.covers)
            assert offer.amount == 7000 and offer.offered and not offer.agreed
    assert totals[2:7] == [9400, 9400, 9400, 8000, 7000]
    assert say.done and c.outcome == "price agreed" and c.agreed
    result = run.ending()["results"][0]
    assert result["quote"]["en"] == "Give it for 7000 including food"
    assert result["reply"]["en"] == lines[-1][2]


@pytest.mark.parametrize("lang, words", [
    ("hi-IN", "8000 food मिलाके ले लो"),
    ("te-IN", "8000 భోజనం కలిపి ఇవ్వండి"),
    ("en-IN", "8000 with food"),
])
def test_a_stale_item_cost_does_not_get_added_again(lang, words):
    c = pg(dict(available="yes", price=8500, item_1="extra", item_1_cost=900),
           dict(price=8000, item_1="extra", item_1_cost=900), lang=lang, questions=[])
    hear(c, "8500 plus 900 for food")
    assert c.so_far == 9400
    hear(c, words)
    assert c.so_far == 8000 and c.facts.covers["food"].state == "included"


def test_school_fee_with_transport_and_repair_with_visit_charge():
    transport = Item("bus", "transport", {"en-IN": "transport"}, ["bus"])
    school = pg(dict(available="yes", price=8500, item_1="extra", item_1_cost=900),
                dict(price=8000, item_1="extra", item_1_cost=900),
                want="school fees", place_type="school", must_include=[transport], questions=[])
    hear(school, "8500 plus 900 for transport")
    hear(school, "8000 with transport")
    assert school.so_far == 8000
    b = replace(AC.brief, questions=[])
    client = Fake(dict(available="yes", price=2800, item_1="extra", item_1_cost=200, item_2="included"),
                  dict(price=2200, item_1="extra", item_1_cost=200))
    repair = Call(client, b, Place("a", "Repair", "en-IN"), Board(), practice=True)
    repair.start()
    settled(repair)
    hear(repair, "2800 plus 200 visit charge, gas included")
    hear(repair, "2200 with the visit charge")
    assert repair.so_far == 2200


@pytest.mark.parametrize("words", [
    "Yes, but 8000 final. Come at 3 PM",
    "Maybe, come at 3 PM",
    "Yes, come at 3 PM, we will see",
    "Yes, 7000 to 8000, come at 3 PM",
    "Come at 3 PM",
])
def test_a_visit_time_cannot_rescue_a_doubtful_price(words):
    c = _confirm_call("en-IN", 7000, [{}])
    hear(c, words)
    assert not c.agreed


def test_the_english_caption_keeps_the_number_and_starts_with_a_capital():
    c = _confirm_call("en-IN", 7000, [{}])
    say = Say("₹7,000 a month, including food. Final?", "confirm",
              aloud="seven thousand a month, including food. Final?")
    assert say.caption == "₹7,000 a month, including food. Final?"
    assert Say("so that's ₹7,000", "confirm").caption == "So that's ₹7,000"
    assert "₹7,000" in c.history[-1]["text"]


def test_english_practice_transcript_and_voice_use_their_own_forms(tmp_path, monkeypatch):
    import asyncio
    from caller import hunt
    from tests.test_app import Pretend
    monkeypatch.setattr(hunt, "RUNS", tmp_path)
    run = Hunt(Pretend(), PG.brief, real_time=False)
    run.add_text(PG.places[3])
    asyncio.run(run.run())
    lines = [e for e in run.tape if e["type"] == "line" and e["who"] == "us"]
    assert any("₹" in line["text"] for line in lines)
    assert all(not line["text"][0].islower() for line in lines)
    assert all("thousand" not in line["text"] for line in lines)
