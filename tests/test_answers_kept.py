"""Answers she already got are kept. Cases come from saved practice transcripts (26 Dec), where the owner said it and the call stored "not mentioned"."""
import pytest

from tests.test_bargaining import ac, hear, pg



@pytest.mark.parametrize("words", [
    "No, food is extra, 800 per month. The rest is included.",
    "Food is separate. Everything else is included.",
    "खाना अलग है, 800 महीना। बाकी सब शामिल है।",
])
def test_the_rest_is_included_after_we_named_them(words):
    c = pg(dict(available="yes", price=7400), ready=False)
    hear(c, "7400"), hear(c, words)
    assert c.facts.usual and all(v == "included" for v in c.facts.usual.values()), c.facts.usual


def test_nothing_else_to_pay_is_a_yes_to_all():
    c = pg(dict(available="yes", price=6500), ready=False)
    hear(c, "6500"), hear(c, "Yes, confirmed. Food and stay are all included in this and nothing else has to be paid.")
    assert all(v == "included" for v in c.facts.usual.values()), c.facts.usual


@pytest.mark.parametrize("words", ["Food is extra. The rest I'll tell you when you come.", "Food is extra, rest you ask the warden."])
def test_the_rest_not_settled_stays_not_mentioned(words):
    c = pg(dict(available="yes", price=7400), ready=False)
    hear(c, "7400"), hear(c, words)
    assert not any(c.facts.usual.values()), c.facts.usual


@pytest.mark.parametrize("words", [
    "భోజనం వేరే, నెలకు 800. మిగతావి అన్నీ కలిపే.",
    "Food is extra, 800. The others are in it.",
    "Laundry is extra. The rest is included.",
    "खाना 800 अलग से। बाकी इसी में है।",
])
def test_the_rest_in_other_words(words):
    c = pg(dict(available="yes", price=7400), ready=False)
    hear(c, "7400")
    hear(c, words)
    assert c.facts.usual and set(c.facts.usual.values()) == {"included"}


@pytest.mark.parametrize("words", [
    "Food is extra. The rest is not included.", "Food is extra. The rest is also extra.", "Food is extra. Is the rest included?", "Food is extra, the rest maybe included.",
    "खाना अलग है। बाकी सब आके देख लो।", "भोजन अलग है, बाकी सब शामिल नहीं है।", "భోజనం వేరే. మిగతావి వచ్చాక చెప్తాను.",
])
def test_the_rest_without_a_plain_yes_settles_nothing(words):
    c = pg(dict(available="yes", price=7400), ready=False)
    hear(c, "7400")
    hear(c, words)
    assert set(c.facts.usual.values()) == {None}


def test_what_they_set_apart_stays_apart():
    c = pg(dict(available="yes", price=7400), dict(usual_1="extra", item_1="included"), ready=False)
    hear(c, "7400")
    hear(c, "Water is extra. The rest is included.")
    assert c.facts.usual == {"Water": "extra", "Cleaning": "included"}


def test_the_rest_also_settles_the_things_the_user_named():
    c = ac(dict(available="yes", price=2000), dict(item_1="extra", item_1_cost=300))
    hear(c, "2000")
    assert c._open_line()["move"] == "covers"
    hear(c, "Visit charge is extra, 300. The rest is included.")
    assert (c.facts.covers["gas"].state, c.facts.covers["visit"].cost) == ("included", 300)
