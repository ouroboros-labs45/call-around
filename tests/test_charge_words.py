"""Every kind of charge can be said, written and shown in every language. A call never breaks on wording."""
import itertools

import pytest

from caller.charges import MORE, PER, Charge, as_text, beside_it, merged, shown_total, spoken, total
from caller.lines import LANGUAGES, PRICE
from tests.test_calls import hear
from tests.test_totals import FOOD, ROOM, call, end

KINDS = [*PER, "meter", "if", "week"]           # the last one is a unit nobody wrote words for


@pytest.mark.parametrize("lang", list(LANGUAGES))
@pytest.mark.parametrize("per", KINDS)
def test_all_kinds_in_all_languages(lang, per):
    for name, amount, price_per in itertools.product(("water", "electricity", "maintenance", "extra charge", "पार्किंग"), (None, 5, 300), PRICE["en-IN"]):
        c = Charge(name, amount, per)
        said = [c.spoken(lang, price_per, 9000), spoken([c, Charge("lift", 200, "month")], lang, price_per, 9000), beside_it("₹9,000", [c], lang), c.text(price_per), c.beside(price_per), as_text([c], price_per), shown_total([c], price_per, 9000)]
        assert all(isinstance(x, str) and "{" not in x and "None" not in x for x in said) and all(said[:6])
        total(9000, [c], price_per)


def test_a_unit_without_words_is_one_more_charge():
    assert Charge("lift", 300, "week").spoken("hi-IN", "month") == MORE["hi-IN"]


def test_an_amount_without_a_unit_after_the_meter_is_asked_about():
    assert merged([Charge("water", None, "meter")], [Charge("water", 300, "unclear")]) == [Charge("water", 300, "unclear")]
    assert merged([Charge("water", None, "meter")], [Charge("water", None, "unclear")]) == [Charge("water", None, "meter")]


@pytest.mark.parametrize("name", ["water", "gas", "electricity"])
@pytest.mark.parametrize("first, amount", [("9000 with food, {0} is separate, by the meter", None), ("9000 with food, {0} by the meter, around 300", 300), ("9000 with food, {0} 5 rupees a unit", 5), ("9000 with food, {0} by the meter, 300 a month fixed", 300)])
@pytest.mark.parametrize("then", ["{0} is 300", "around 300", "By the meter, about 300", "300 a month", "Yes, fixed"])
def test_no_reply_about_a_metered_charge_breaks_the_call(name, first, amount, then):
    note = lambda n: dict(other_charges=[dict(name=name, amount=n, per="unclear")])
    c = call(ROOM, 9900, FOOD | dict(price=9000) | note(amount), note(300 if "300" in then else None), *[{}] * 12)
    c.facts.usual.update({k: None for k in c.facts.usual if k.lower() == name})
    hear(c, first.format(name)), hear(c, then.format(name))
    r = end(c, "Yes, by the meter")
    assert c.outcome != "in progress" and (not r["firm"] or r["to_compare"] in (9000, 9300))


@pytest.mark.parametrize("words, note, then, next_note", [
    ("7000 with food, gas by meter, around 900", dict(amount=900, per="unclear"), "Yes", None), ("7000 with food, gas by meter, around 900", dict(amount=900, per="once"), "Yes", None), ("7000 with food, gas as per use, 900", dict(amount=900, per="unclear"), "Yes", None),
    ("7000 with food, gas by the meter", dict(amount=None, per="unclear"), "Gas is around 600", dict(amount=600, per="unclear"))])
def test_a_meter_charge_never_keeps_an_amount(words, note, then, next_note):
    told = lambda n: dict(other_charges=[dict(name="gas") | n]) if n else {}
    c = call(ROOM, 9900, FOOD | dict(price=7000) | told(note), told(next_note), *[{}] * 12)
    hear(c, words), hear(c, then)
    end(c, "Yes, by the meter")
    assert c.outcome != "in progress" and not any(x.per == "meter" and x.amount for x in c.standing)
    assert Charge("gas", 900, "meter").amount is None
