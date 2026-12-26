"""Water by the meter works like electricity by the meter: named beside every amount, in no total, and nothing left to ask."""
import pytest

from caller.answer import row
from caller.charges import meter_of, own_meters
from tests.test_calls import hear
from tests.test_totals import FOOD, ROOM, end, offers
from tests.test_totals import call as settled_call



def call(*args, **more):
    c = settled_call(*args, **more)
    c.facts.usual["Water"] = None           # they have not spoken of it
    return c


WATER = dict(other_charges=[dict(name="water", amount=None, per="unclear")])


@pytest.mark.parametrize("words, result", [
    ("Water is by the meter", {"water": True}), ("water separate, as per the meter", {"water": True}), ("water is 5 rupees a unit", {"water": True}), ("पानी मीटर से", {"water": True}), ("నీళ్ళు మీటర్ ప్రకారం", {"water": True}),
    ("water is fixed, 200", {"water": False}), ("water is separate, fixed 200", {"water": False}), ("electricity by the meter", {}), ("water is included, electricity by the meter", {}), ("water is extra", {}),
    ("there is no meter for water", {}), ("gas as per the meter, water included", {"gas": True}), ("water by the meter is included", {})])
def test_what_has_a_meter_of_its_own(words, result):
    assert own_meters(words) == result


def test_names():
    assert [meter_of(x) for x in ("Water", "water charges", "पानी", "water bill", "gas refill", "electricity", "hot water geyser")] == ["water", "water", "water", "water", None, None, None]


@pytest.mark.parametrize("lang, words, note, said", [
    ("en-IN", "9000 with food, water separate as per the meter", WATER, "water separate"), ("en-IN", "9000 with food, water by the meter", {}, "water separate"), ("en-IN", "9000 with food, water by the meter", dict(usual_2="extra"), "water separate"),
    ("en-IN", "9000 with food, water 5 rupees a unit", dict(other_charges=[dict(name="water", amount=5, per="unclear")]), "water separate"),
    ("hi-IN", "9000 खाने के साथ, पानी अलग, मीटर से", WATER, "पानी अलग"), ("te-IN", "9000 భోజనంతో, నీళ్ళు విడిగా, మీటర్ ప్రకారం", WATER, "నీళ్ళు విడిగా")])
def test_she_bargains_and_names_the_water_beside_it(lang, words, note, said):
    c = call(ROOM, 7500, FOOD | dict(price=9000, english="9000 with food, water separate by the meter") | note, dict(agreed_to_our_amount=True), *[{}] * 9, lang=lang)
    hear(c, words)
    assert c.total == 9000 and offers(c) and all(said in x for x in offers(c))
    r = end(c, {"en-IN": "Yes, fixed", "hi-IN": "हाँ, पक्का", "te-IN": "అవును, ఖాయం"}[lang])
    assert c.outcome == "price agreed" and r["not_counted"] == ["water, by use"]


def test_by_the_meter_as_the_answer_to_how_much():
    c = call(ROOM, 7500, FOOD | dict(price=9000) | WATER, *[{}] * 9)
    assert hear(c, "9000 with food, water is extra").move == "charge_amount"
    hear(c, "By the meter")
    assert c.total == 9000 and [x.by_use for x in c.standing] == [True]


def test_a_fixed_amount_after_all_is_counted():
    c = call(ROOM, 9500, FOOD | dict(price=9000) | WATER, dict(other_charges=[dict(name="water", amount=300, per="month")]), *[{}] * 9)
    hear(c, "9000 with food, water by the meter"), hear(c, "No, water is fixed, 300 a month")
    assert c.total == 9300 and not c.separate


def test_both_meters_are_named():
    c = call(ROOM, 7500, FOOD | dict(price=9000, other_charges=[dict(name=n, amount=None, per="unclear") for n in ("electricity", "water")]), *[{}] * 9)
    c.facts.usual["Electricity"] = None
    hear(c, "9000 with food, electricity by the meter, water by the meter")
    assert c.total == 9000 and "electricity" in offers(c)[0] and "water" in offers(c)[0] and row(c)["not_counted"] == ["electricity, by use", "water, by use"]


@pytest.mark.parametrize("name", ["maintainance", "maintanance", "maintenence"])
def test_a_misspelled_charge_is_counted_once(name):
    c = call(ROOM, 9900, FOOD | dict(price=9000, other_charges="maintenance 300 a month"), dict(other_charges=f"{name} 300 a month"), dict(other_charges=f"{name} 400 a month"), *[{}] * 3)
    hear(c, "9000 with food, maintenance 300 a month"), hear(c, "9000, and maintenance 300 a month")
    assert c.total == 9300
    hear(c, "No, maintenance is 400 a month")
    assert c.total == 9400
