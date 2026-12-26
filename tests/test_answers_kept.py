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


LEFT_OUT = [("en-IN", "Lunch we don't give. The rest is included."), ("en-IN", "Dinner is separate. Everything else is included."), ("en-IN", "Breakfast only. The rest is included."), ("en-IN", "No lunch, all others included."), ("en-IN", "Non-veg is extra, the rest is included."),
            ("en-IN", "Everything is included except lunch."), ("en-IN", "All included, but lunch we don't give."), ("en-IN", "The rest is included, only dinner is extra."), ("en-IN", "Lunch you have outside. The rest is included."),
            ("hi-IN", "डिनर का अलग से है। बाकी सब शामिल है।"), ("hi-IN", "दोपहर का नहीं देते। बाकी सब शामिल है।"), ("hi-IN", "नाश्ता नहीं मिलता, बाकी सब इसी में है।"),
            ("te-IN", "డిన్నర్ వేరే. మిగతావి అన్నీ కలిపే."), ("te-IN", "లంచ్ ఇవ్వము. మిగతావి అన్నీ కలిపే."), ("te-IN", "టిఫిన్ బయట తినాలి. మిగతావి అన్నీ కలిపే.")]


@pytest.mark.parametrize("noted", [{}, dict(item_1="included")])
@pytest.mark.parametrize("lang, words", LEFT_OUT)
def test_a_meal_left_out_is_no_yes_to_the_food(lang, words, noted):
    c = pg(dict(available="yes", price=7400, english="7400"), noted, {}, ready=False, lang=lang, questions=[])
    assert hear(c, "7400").move == "covers"
    say = hear(c, words)
    assert c.facts.covers["food"].state is None and say.move == "item:food" and c.total is None


@pytest.mark.parametrize("words, open_", [("AC is separate. The rest is included.", "Electricity"), ("Hot water is extra. The rest is included.", "Water"), ("Bathroom cleaning you do yourself. The rest is included.", "Cleaning")])
def test_a_part_of_the_usual_things_left_out_is_no_yes_to_them(words, open_):
    c = pg(dict(available="yes", price=7400), ready=False, questions=[])
    hear(c, "7400"), hear(c, words)
    assert c.facts.covers["food"].state == "included"
    assert c.facts.usual[open_] is None and {v for k, v in c.facts.usual.items() if k != open_} == {"included"}


@pytest.mark.parametrize("words", ["Yes, lunch and dinner both, all included.", "All meals included. The rest is included too.", "Food is included, breakfast and dinner. The rest is included.", "Laundry is extra. The rest is included.", "Yes, all included."])
def test_meals_that_are_in_it_stay_in_it(words):
    c = pg(dict(available="yes", price=7400), dict(item_1="included"), ready=False, questions=[])
    hear(c, "7400"), hear(c, words)
    assert c.facts.covers["food"].state == "included" and set(c.facts.usual.values()) == {"included"}


@pytest.mark.parametrize("noted", [{}, dict(item_1="included")])
@pytest.mark.parametrize("lang, words", [("en-IN", "Thali we don't give. The rest is included."), ("en-IN", "Curd rice is separate. The rest is included."), ("hi-IN", "थाली नहीं मिलती, बाकी सब शामिल है।"), ("te-IN", "పెరుగు ఇవ్వము. మిగతావి అన్నీ కలిపే.")])
def test_something_we_do_not_know_is_left_out(lang, words, noted):
    c = pg(dict(available="yes", price=7400, english="7400"), noted, {}, ready=False, lang=lang, questions=[])
    hear(c, "7400")
    assert hear(c, words).move == "item:food" and c.facts.covers["food"].state is None


@pytest.mark.parametrize("lang, words", [("hi-IN", "हाँ, सब शामिल है ना?"), ("en-IN", "Sab included hai na?"), ("te-IN", "అన్నీ కలిపే కదా?"), ("en-IN", "It is all included, right?"), ("hi-IN", "खाना अलग है। बाकी सब शामिल है ना?")])
def test_a_yes_with_a_tag_is_a_yes(lang, words):
    apart = "अलग" in words
    c = pg(dict(available="yes", price=7400, english="7400"), dict(usual_1="included", usual_2="included", usual_3="included", item_1="extra" if apart else "included", english=None), ready=False, lang=lang, questions=[])
    hear(c, "7400"), hear(c, words)
    assert set(c.facts.usual.values()) == {"included"} and c.facts.covers["food"].state == ("extra" if apart else "included")
