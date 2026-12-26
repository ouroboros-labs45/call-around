""""Food included" is about the food: it never takes another charge into the price."""
import pytest

from tests.test_totals import FOOD, ROOM, call, end, hear, offers

LIFT = dict(name="lift", amount=2900, per="month")
YES = {"en-IN": "Yes, fixed", "hi-IN": "हाँ, पक्का", "te-IN": "అవును, ఖాయం"}


@pytest.mark.parametrize("noted", [True, False])
@pytest.mark.parametrize("lang, words", [
    ("en-IN", "9000 with food included, lift 2900 extra"), ("en-IN", "Food is included in 9000, lift is 2900 more"), ("en-IN", "9000 with maintenance included, lift 2900 extra"), ("en-IN", "9000 with food, lift 2900 a month extra"),
    ("en-IN", "9000, all meals included, lift 2900 extra"), ("en-IN", "9000 everything included, only lift 2900 extra"), ("hi-IN", "9000 खाना included, लिफ्ट 2900 अलग से"), ("hi-IN", "9000 खाने के साथ, लिफ्ट 2900 महीने का अलग से"), ("te-IN", "9000 భోజనంతో, లిఫ్ట్ నెలకి 2900 విడిగా")])
def test_a_charge_beside_it_stays(lang, words, noted):
    note = FOOD | dict(price=9000) | (dict(other_charges=[LIFT]) if noted else {})
    c = call(ROOM, 7500, FOOD | dict(price=9000, other_charges=[dict(LIFT, amount=None, per="unclear")]), *[note] * 3, lang=lang)
    hear(c, "9000 with food, lift is extra")
    for _ in range(3):
        if c.history[-1]["move"] == "all_in":
            hear(c, words)
    c.client.notes = [dict(english="x")] * 12
    assert c.total == (11900 if noted else None)
    r = end(c, YES[lang])
    assert c.outcome != "price agreed" and not r["firm"] and all(c.last_amount is None or c.last_amount + 2900 <= 7000 for _ in offers(c))


def test_the_price_with_food_once_more_is_no_total():
    c = call(ROOM, 7500, FOOD | dict(price=9000, other_charges="lift"), FOOD | dict(price=9000))
    hear(c, "9000 with food, lift is extra"), hear(c, "9000 with food included")
    assert c.total is None and [x.name for x in c.facts.charges] == ["lift"]


def test_only_a_plain_everything_takes_a_charge_in():
    for words in ("9500, everything included", "9500 all together", "9500, food included"):
        c = call(ROOM, 7500, FOOD | dict(price=9000, other_charges=[LIFT]), dict(price=9500))
        hear(c, "9000 with food, lift 2900 a month"), hear(c, words)
        assert c.total in ((9500, 12400) if "food" in words else (9500,)), words


@pytest.mark.parametrize("last", ["And laundry is extra", "Yes, but laundry is extra", "Fine. Laundry will be charged separately"])
def test_a_charge_named_at_the_end_and_not_noted_stops_the_yes(last):
    c = call(ROOM, 9000, FOOD | dict(price=7000), dict(agreed_to_our_amount=True), *[{}] * 9)
    hear(c, "7000 with food"), hear(c, "Okay done"), hear(c, last)
    assert [x.name.lower() for x in c.facts.charges] == ["laundry"] and c.total is None
    r = end(c)
    assert c.outcome != "price agreed" and not r["firm"]
