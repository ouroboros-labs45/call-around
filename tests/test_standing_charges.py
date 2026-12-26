"""An amount of ours is named only when every charge that stands is known in the unit of the price. And plain words about a charge, a count or a change are taken as they were said."""
from dataclasses import asdict, replace

import pytest

from caller import group
from caller.agent import Call, Place
from caller.board import Board
from caller.examples import AC, PG
from caller.haggle import OFFERS
from caller.search import load_facts
from tests.test_calls import Fake, hear, settled

ROOM = replace(PG.brief, questions=[], reason={}, limit=None)
JOB = replace(AC.brief, questions=[], reason={}, limit=None, must_include=[])


def call(brief, *notes, limit=10 ** 6, facts=None):
    c = Call(Fake(*(dict(english="x") | n for n in notes)), brief, Place("a", "A Place", "en-IN"), Board(), practice=True, too_much=lambda n: n > limit)
    if facts:
        c.again = c.start_again(load_facts(asdict(facts)), brief.budget)
        return c
    c.start()
    return settled(c)


def named(c):
    return [h["text"] for h in c.history if h["who"] == "us" and h["move"] in OFFERS]


def of(c):
    return {x.name: (x.amount, x.per) for x in c.facts.charges or ()}


@pytest.mark.parametrize("brief, limit, words, note", [
    (replace(JOB, count=2, budget=1500, per="piece"), 1600, "2600 each, all included, plus 600 travel each", dict(price=2600, other_charges="travel 600 once")),
    (replace(JOB, budget=2000), 2100, "3000, all included, plus 700 travel for the visit", dict(price=3000, other_charges="travel 700 visit")),
    (replace(JOB, budget=2000), 2100, "3000, all included, plus 700 for a new capacitor", dict(price=3000, other_charges="capacitor 700 piece")),
    (replace(JOB, count=4, budget=1250, per="piece"), 1300, "1600 per person, all included, plus copper pipe is 920 each, plus 3600 parts for all four", dict(price=1600, other_charges="copper pipe 920 once; parts 900 once")),
    (replace(ROOM, budget=7000), 7500, "9000 with food, and laundry, 100 a day", dict(price=9000, item_1="included", other_charges="laundry 100 day")),
    (replace(ROOM, budget=7000), 7500, "9000 with food, plus 1000 room cleaning a visit", dict(price=9000, item_1="included", other_charges="room cleaning 1000 visit"))])
def test_a_charge_in_another_unit_leaves_no_room_for_an_amount_of_ours(brief, limit, words, note):
    one = call(brief, dict(note, available="yes"), {}, {}, limit=limit)
    hear(one, words), hear(one, "What is your budget?"), hear(one, "No, not possible")
    two = call(brief, {}, {}, limit=limit, facts=one.facts)
    hear(two, "What is your budget?"), hear(two, "No")
    for c in (one, two):
        for line in named(c):               # only where it is known in the unit of the price, and fits with it
            assert c._fits(min(n for n in map(int, "".join(x if x.isdigit() or x == " " else "" for x in line).split()) if n >= 100))
    if not brief.count and "a day" not in words and "for the visit" not in words:         # one visit is counted: 1300 and 700
        assert not named(one) and not named(two) and two.again.move in ("push", "all_in")


def test_laundry_by_the_day_counts_for_the_whole_month():
    b = replace(ROOM, budget=7000)
    one = call(b, dict(available="yes", price=9000, item_1="included", other_charges="none"), dict(other_charges="laundry 100 day"), dict(price=8500), dict(price=8000), limit=7500)
    hear(one, "9000 with food, nothing else")
    for words in ("Also laundry, 100 a day", "8500", "8000"):
        say = hear(one, words)
        assert one._beside(4000) in (3000, None) and (say.move not in OFFERS or one.last_amount + 3000 <= 7000)
    two = call(b, facts=one.facts, limit=7500)
    assert "₹6,900" not in two.again.text and "₹7,000" not in two.again.text


def test_a_charge_with_the_number_of_the_price_keeps_its_amount():
    c = call(replace(JOB, budget=2000), dict(available="yes", price=1800, other_charges="parts 1800"), dict(other_charges="parts 1800"), {}, limit=2100)
    hear(c, "1800, all included, plus 1800 for parts"), hear(c, "1800 for the parts, one time"), hear(c, "What is your budget?")
    assert of(c) == {"parts": (1800, "once")} and c.facts.price == 1800 and all("1,500" not in x for x in named(c))


def test_a_charge_that_is_also_the_price_less_the_food():
    c = call(replace(ROOM, budget=7000), dict(available="yes", price=6000, item_1="extra", item_1_cost=1500, other_charges="maintenance 4500"), dict(other_charges="maintenance 4500"), {}, limit=7500)
    hear(c, "6000 for the room, food 1500 extra, maintenance 4500 a month"), hear(c, "4500 a month maintenance"), hear(c, "What is your budget?")
    assert c.facts.price == 6000 and of(c) == {"maintenance": (4500, "month")} and c.total == 12000 and all("5,000" not in x for x in named(c))


@pytest.mark.parametrize("words, note", [("Deposit 6000, and damage waiver 1500 a month too", dict(other_charges="deposit 6000 once; damage waiver 1500 month")), ("Electricity is separate, and 1500 a month for the lift", dict(other_charges="electricity"))])
def test_what_was_open_when_a_call_ended_is_settled_first(words, note):
    b = replace(ROOM, budget=7000)
    one = call(b, dict(available="yes", price=8000, item_1="included", other_charges="deposit 5000 once"), limit=7600)
    hear(one, "Yes, 8000 with food, deposit 5000, nothing else")
    two = call(b, note, facts=one.facts, limit=7600)
    hear(two, words)
    three = call(b, facts=two.facts, limit=7600)
    assert "₹6,900" not in three.again.text
    if "waiver" in words:
        assert of(three)["damage waiver"] == (1500, "month") and three.offer in (None, 5500)
    else:
        assert three.again.move == "all_in"


@pytest.mark.parametrize("n, price, words", [(3, 6500, "Yes, for all three"), (4, 8500, "Yes, for all four"), (4, 8000, "Yes, for all four"), (3, 3000, "Yes, for all three")])
def test_the_number_of_people_is_never_an_amount(n, price, words):
    c = call(replace(ROOM, count=n, bargain=False, budget=None), dict(available="yes", price=price, item_1="included", other_charges="none"), {})
    say = hear(c, f"{price} each, with food, nothing else")
    assert say.move == "confirm" and c._made_plain(words)[0] == words
    hear(c, words)
    assert c.facts.price == price and not c.whose and not c.muddled


@pytest.mark.parametrize("n, price, said, amount, name", [(3, 8700, "plus 4560 water charges in total for the three of you", 4560, "water charges"), (3, 8700, "plus 4560 water charges for the whole group", 4560, "water charges"), (4, 3200, "plus 2400 copper pipe for all four", 2400, "copper pipe"), (4, 8000, "plus 480 parking for all four", 480, "parking")])
def test_a_charge_for_the_whole_group_is_shared_out(n, price, said, amount, name):
    c = call(replace(ROOM, count=n, bargain=False, budget=None), dict(available="yes", price=price, item_1="included", other_charges=f"{name} {amount}"))
    hear(c, f"{price} each, with food, {said}")
    assert of(c)[name][0] in (amount // n, None) and c.facts.price == price, "divided or asked about, never kept as each"
    c = call(replace(ROOM, count=n, bargain=False, budget=None), dict(available="yes", price=price, item_1="included", other_charges="none"), dict(other_charges=f"{name} {amount}"))
    hear(c, f"{price} each, with food, nothing else"), hear(c, "And " + said[5:])
    assert of(c)[name][0] in (amount // n, None) and c.facts.price == price


@pytest.mark.parametrize("words", ["Okay, no maintenance", "No maintenance charge", "Okay, no maintenance then", "I won't take maintenance"])
def test_no_beside_its_name_drops_a_charge(words):
    c = call(replace(ROOM, budget=7000), dict(available="yes", price=8000, item_1="included", other_charges="maintenance 1500"), dict(other_charges="maintenance 0"), limit=7500)
    hear(c, "8000 with food, maintenance 1500 a month"), hear(c, words)
    assert not c.facts.charges and c.total == 8000


@pytest.mark.parametrize("lang, first, words", [("hi-IN", "8000 खाने के साथ, maintenance 1500 महीने का", "ठीक है, maintenance नहीं"), ("hi-IN", "8000 खाने के साथ, maintenance 1500 महीने का", "ठीक है, maintenance मत देना"),
    ("te-IN", "8000 భోజనంతో, maintenance 1500 నెలకి", "సరే, maintenance లేదు"), ("te-IN", "8000 భోజనంతో, maintenance 1500 నెలకి", "సరే, maintenance వద్దు")])
def test_in_hindi_and_telugu_too(lang, first, words):
    def after(said, english):
        c = Call(Fake(dict(available="yes", price=8000, item_1="included", other_charges="maintenance 1500", english="8000 with food, maintenance 1500 a month"), dict(other_charges="maintenance 0", english=english)), replace(ROOM, budget=7000), Place("a", "A PG", lang), Board(), practice=True)
        c.start()
        settled(c)
        hear(c, first), hear(c, said)
        return of(c)
    assert after(words, "Okay, no maintenance") == {}
    assert after({"hi-IN": "maintenance नहीं हटेगा", "te-IN": "maintenance తీసేయలేం"}[lang], "Maintenance will not be removed") == {"maintenance": (1500, "month")}


@pytest.mark.parametrize("words", ["No, maintenance is compulsory", "No, I can't leave out the maintenance"])
def test_but_a_refusal_keeps_it(words):
    c = call(replace(ROOM, budget=7000), dict(available="yes", price=8000, item_1="included", other_charges="maintenance 1500"), dict(other_charges="maintenance 0"), limit=7500)
    hear(c, "8000 with food, maintenance 1500 a month"), hear(c, words)
    assert of(c) == {"maintenance": (1500, "month")}


def test_a_seller_who_answers_every_time_is_not_given_up():
    c = call(replace(ROOM, count=3, budget=6000), dict(available="yes", price=8000, item_1="included", other_charges="none"), dict(price=7500), {}, dict(price=7000), {}, dict(price=6500), {}, limit=6100)
    say = hear(c, "8000 each, with food, nothing else")
    for words, price in (("7500 for all three", 7500), ("7000 for all three", 7000), ("6500 for all three", 6500)):
        if say.done:
            break
        assert hear(c, words).move == "for_one"
        say = hear(c, "Each")
        assert c.facts.price == price and not c.whose
    assert c.facts.price == 6500


@pytest.mark.parametrize("note", [dict(other_charges="service charge 900"), dict(item_1="extra", item_1_cost=900)])
def test_a_service_charge_on_top_adds_up(note):
    b = replace(AC.brief, questions=[], reason={}, limit=None, budget=3000)
    at = next((i for i, x in enumerate(b.must_include, 1) if "visit" in (x.id + x.label).lower()), 1)
    note = {k.replace("item_1", f"item_{at}"): v for k, v in note.items()}
    c = call(b, dict(note, available="yes", price=3500), dict(note, price=3500), limit=3200)
    hear(c, "3500, gas included, plus 900 service charge")
    if c.muddled:
        hear(c, "3500 plus 900 service charge")
    assert not c.muddled and c.amount + c.extra == 4400


@pytest.mark.parametrize("words", ["Yes, 8000 for each of the three", "Yes, final, 8000 total, each", "Yes, fixed, 8000 for everyone, each"])
def test_a_yes_with_the_price_for_each_is_a_yes(words):
    c = call(replace(ROOM, count=3, bargain=False, budget=None), dict(available="yes", price=8000, item_1="included", other_charges="none"), dict(price=8000))
    assert hear(c, "8000 each, with food, nothing else").move == "confirm"
    assert hear(c, words).done and c.facts.price == 8000 and not c.whose


def test_the_people_are_not_everything():
    c = call(replace(ROOM, count=3), dict(available="yes", price=11500, item_1="included", other_charges="copper pipe 4500"), dict(price=11700, other_charges="copper pipe 4500"))
    hear(c, "11500 each plus 4500 copper pipe a month each, with food"), hear(c, "35100, for all three, and 4500 copper pipe a month each")
    assert c.facts.price == 11700 and of(c) == {"copper pipe": (4500, "month")}
