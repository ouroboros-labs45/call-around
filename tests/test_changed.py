"""A place says one thing first and another later: asked about once, and both kept with the moment each was said."""
from dataclasses import replace

import pytest

from caller import changed
from caller.agent import Call, Place
from caller.answer import answer, row
from caller.board import Board
from caller.examples import PG
from caller.search import load_facts
from tests.test_calls import Fake, hear, settled

DEPOSIT, NIGHT = PG.brief.questions[0].label, next(q.label for q in PG.brief.questions if q.kind != "amount")
QUIET = replace(PG.brief, reason={}, bargain=False, budget=None, limit=None, questions=[replace(q, less={}) for q in PG.brief.questions])
FIRST = dict(available="yes", price=8000, item_1="included", other_charges="none", answer_1="5000", english="x")
SAID = "Yes, 8000 with food, deposit 5000, nothing else"


def call(*notes, lang="en-IN", brief=QUIET, **more):
    c = Call(Fake(*notes, **more), brief, Place("a", "A PG", lang), Board(), practice=True)
    c.start()
    return settled(c)


def asks(c):
    return [m for h in c.history if h["who"] == "us" for m in h["moves"] if m.startswith("changed:")]


@pytest.mark.parametrize("lang, both", [("en-IN", ("₹5,000", "₹8,000")), ("hi-IN", ("₹5,000", "₹8,000")), ("te-IN", ("₹5,000", "₹8,000")), ("ta-IN", ("₹5,000", "₹8,000"))])
def test_a_deposit_that_moved_is_asked_about_once_and_both_are_kept(lang, both):
    b = QUIET if lang != "ta-IN" else replace(QUIET, must_include=[], questions=[replace(q, ask=q.ask | {"ta-IN": q.ask["en-IN"]}) for q in QUIET.questions])
    first = FIRST if lang != "ta-IN" else {k: v for k, v in FIRST.items() if k != "item_1"}
    c = call(first, dict(answer_1="8000", english="8000"), dict(answer_1="8000", english="8000"), *[dict(english="yes")] * 5, lang=lang, brief=b)
    hear(c, SAID)
    say = hear(c, "The deposit is 8000")
    assert say.move == f"changed:answer:{DEPOSIT}" and all(x in say.text for x in both)
    for _ in range(4):
        hear(c, "8000 is right")
    assert len(asks(c)) == 1 and c.facts.answers[DEPOSIT] == "8000" and c.facts.price == 8000 and not c.muddled
    assert [{k: x[k] for k in ("what", "before", "after", "n_before", "n_after")} for x in row(c)["changed"]] == [dict(what=DEPOSIT, before="₹5,000", after="₹8,000", n_before=1, n_after=3)]
    assert c.history[1]["text"] == SAID and c.history[3]["text"] == "The deposit is 8000", "the numbers of the lines on the page"


@pytest.mark.parametrize("words, note", [("5000, sorry", dict(answer_1="5000")), ("No no, 5000", {}), ("The first one", {}), ("5000, not 8000", dict(answer_1="5000"))])
def test_back_to_the_first_is_no_change(words, note):
    c = call(FIRST, dict(answer_1="8000", english="8000"), dict(note, english=words), *[dict(english="yes")] * 5)
    hear(c, SAID), hear(c, "The deposit is 8000"), hear(c, words)
    assert c.facts.answers[DEPOSIT] == "5000" and row(c)["changed"] == [] and not c.muddled and c.facts.price == 8000


@pytest.mark.parametrize("words", ["Food is extra", "Food is separate"])
def test_what_is_included_can_change_too(words):
    c = call(FIRST, dict(item_1="extra", english=words), dict(item_1="extra", item_1_cost=1500, english="1500"), *[dict(english="yes")] * 6)
    hear(c, SAID)
    say = hear(c, words)
    assert say.move == "changed:item:food" and "included" in say.text and "extra" in say.text
    hear(c, "It is extra, 1500")
    assert len(asks(c)) == 1 and c.amount == 9500
    assert row(c)["changed"][0] | dict(r_before=0, r_after=0) == dict(what="Food", before="included", after="extra, ₹1,500", n_before=1, n_after=3, r_before=0, r_after=0)
    assert "Food changed: first included, later extra, ₹1,500." in answer(c.brief, [row(c)])["detail"]


def test_no_other_charges_and_then_one():
    c = call(FIRST, dict(other_charges="maintenance 1000 once", english="x"), *[dict(english="yes")] * 6)
    hear(c, SAID)
    say = hear(c, "There is maintenance, 1000 once")
    assert say.move == "changed:charges" and "maintenance ₹1,000 one time" in say.text
    assert row(c)["changed"][0]["what"] == "Other charges" and row(c)["changed"][0]["before"] == "none"


def test_a_price_that_went_up_is_asked_about_the_way_it_was_and_kept_with_both_moments():
    c = call(FIRST, dict(price=9000, english="9000"), *[dict(english="yes")] * 6)
    hear(c, SAID)
    assert hear(c, "It is 9000 with food").move == "went_up"
    assert [{k: x[k] for k in ("what", "before", "after", "n_before", "n_after")} for x in row(c)["changed"]] == [dict(what="Price", before="₹8,000 a month", after="₹9,000 a month", n_before=1, n_after=3)] and not asks(c)


@pytest.mark.parametrize("words, note", [
    ("7000, but without food", dict(price=7000, item_1="extra")), ("7500", dict(price=7500)), ("Deposit is 5000", dict(answer_1="5000")), ("5000, only for students", dict(answer_1="5000, only for students")),
    ("Deposit 2 months", dict(answer_1="2 months")), ("Electricity by meter", dict(other_charges="electricity")), ("Okay", {})])
def test_an_offer_or_more_detail_is_no_clash(words, note):
    c = call(FIRST, dict(note, english=words), *[dict(english="yes")] * 6)
    hear(c, SAID)
    assert not hear(c, words).move.startswith("changed") and row(c)["changed"] == []


def test_a_smaller_deposit_after_we_asked_for_less_is_what_we_wanted():
    assert changed.lower(("5000",), ("4000",)) and not changed.lower(("5000",), ("8000",)) and not changed.lower(("yes",), ("no",))
    assert changed.clash("answer:x", ("yes",), ("no, not here",)) and not changed.clash("answer:x", ("yes",), ("yes, 30 days",)) and not changed.clash("answer:x", ("1 month",), ("5000",)) and changed.clash("answer:x", ("10 pm",), ("9 pm",))


def test_an_earlier_call_counts_too():
    from dataclasses import asdict
    one = call(FIRST, *[dict(english="yes")] * 4)
    hear(one, SAID)
    for m in one.facts.moments.values():
        m.setdefault("round", 0)
    two = Call(Fake(dict(answer_1="8000", english="x"), dict(english="x")), replace(QUIET, bargain=True), Place("a", "A PG", "en-IN"), Board(), practice=True)
    two.start_again(load_facts(asdict(one.facts)), 7000)
    say = hear(two, "The deposit is 8000 now")
    assert say.move == f"changed:answer:{DEPOSIT}"
    c = row(two)["changed"][0]
    assert (c["n_before"], c["r_before"], c["n_after"], c["r_after"]) == (1, 0, 1, None)


def test_the_words_are_neutral_and_the_model_does_not_see_the_list():
    from caller.lines import LINES
    assert not any(w in str([LINES[g]["changed"] for g in LINES if "changed" in LINES[g]]).lower() for w in (" lie", "lied", "झूठ", "అబద్ధ", "cheat", "wrong"))
    c = call(FIRST)
    hear(c, SAID)
    assert "moments" not in str(c._form("x", c.history)["messages"][1])


def test_a_yes_does_not_replace_an_amount():
    c = call(FIRST, dict(answer_1="yes", english="yes"), *[dict(english="yes")] * 3)
    hear(c, SAID), hear(c, "Yes")
    assert c.facts.answers[DEPOSIT] == "5000" and not c.facts.changed


def test_a_deposit_that_changes_at_the_read_back_is_settled_and_the_price_is_read_back_again():
    c = call(FIRST, dict(english="x"), dict(english="x"), *[{}] * 9)
    hear(c, SAID)
    say = hear(c, "Okay")
    while say.move != "confirm":
        say = hear(c, "Okay")
    c.client.notes, c.client.mood = [dict(answer_1="10000")], "vague"
    assert hear(c, "Yes, but the deposit is 10000").move == f"changed:answer:{DEPOSIT}"
    assert hear(c, "It is 10000").move == "confirm"
    c.client.mood = None
    hear(c, "Yes, fixed")
    assert c.outcome == "price agreed" and row(c)["changed"][0]["after"] == "₹10,000"


@pytest.mark.parametrize("before, after, yes", [("included", "extra", True), ("Included.", "separate", True), ("extra", "included", False), ("included", "included, with a fan", False)])
def test_included_and_extra_as_answers(before, after, yes):
    assert changed.clash("answer:Electricity", (before,), (after,)) == yes
    if yes:
        assert changed._said("answer:Electricity", (after,), "hi-IN", "month") == "अलग से"


@pytest.mark.parametrize("words", ["The first one was wrong", "Not the first one", "The first one? No", "Maybe the first one", "The second one", "The first one, no, the second one", "5000 was wrong", "Not 5000", "Forget the first one", "Leave the first one", "That earlier one was a slip", "I changed the first one", "Ignore the first one", "The first one was before Diwali", "पहला वाला गलत था", "మొదటిది తప్పు"])
def test_an_answer_that_is_not_plainly_the_first_changes_nothing(words):
    c = call(FIRST, dict(answer_1="8000", english="8000"), dict(answer_1="5000" if "5000" in words else None, english=words), *[dict(english="yes")] * 5)
    hear(c, SAID), hear(c, "The deposit is 8000"), hear(c, words)
    assert c.facts.answers[DEPOSIT] == "8000" and row(c)["changed"][0]["after"] == "₹8,000" and len(asks(c)) == 1


@pytest.mark.parametrize("words, english, gone", [("No, there is no maintenance", None, True), ("Sorry, no extra maintenance", None, True), ("नहीं, maintenance नहीं है", "No, there is no maintenance", True), ("maintenance లేదు", "There is no maintenance", True), ("The first one", None, True),
    ("No", None, True), ("We don't take maintenance", None, True), ("I made a mistake, no such charge", None, True), ("Nothing extra", None, True), ("No, maintenance is mandatory", None, False), ("No no, maintenance is there", None, False), ("No, maintenance is 1000", None, False)])
def test_a_charge_they_take_back_is_gone_and_so_is_the_change(words, english, gone):
    c = call(FIRST, dict(other_charges="maintenance 1000 once", english="x"), dict(other_charges="none", english=english or words), *[dict(english="yes")] * 6)
    hear(c, SAID), hear(c, "There is maintenance, 1000 once"), hear(c, words)
    assert bool(c.facts.charges) != gone and bool(row(c)["changed"]) != gone and row(c)["other_charges"] == ("none" if gone else "maintenance ₹1,000 one time")


@pytest.mark.parametrize("words, price", [("The first one", 8000), ("What I said first", 8000), ("The lower one", 8000), ("Forget the first one", 9000), ("पहले वाला", 8000), ("The first one was wrong", 9000), ("The second one", 9000), ("Now is right", 9000)])
def test_after_a_rise_the_first_one_brings_the_first_price_back(words, price):
    c = call(FIRST, dict(price=9000, english="9000"), *[dict(english=words)], *[dict(english="yes")] * 6)
    hear(c, SAID)
    assert hear(c, "It is 9000 with food").move == "went_up"
    hear(c, words)
    assert c.facts.price == price and bool(row(c)["changed"]) == (price == 9000) and (row(c)["went_up_from"] is None) == (price == 8000)
    while c.outcome == "in progress":
        say = hear(c, "Yes, fixed")
    assert f"{price:,}" in [h for h in c.history if h.get("move") == "confirm"][-1]["text"] and row(c)["amount"] == price


def test_a_corrected_rise_shows_the_corrected_price_and_its_own_line():
    c = call(FIRST, dict(price=9000, english="9000"), dict(price=8500, english="8500"), *[dict(english="yes")] * 6)
    hear(c, SAID), hear(c, "It is 9000 with food"), hear(c, "I meant 8500")
    assert [{k: x[k] for k in ("before", "after", "n_before", "n_after")} for x in row(c)["changed"]] == [dict(before="₹8,000 a month", after="₹8,500 a month", n_before=1, n_after=5)]


def test_a_new_deposit_on_a_call_that_breaks_off_is_kept_beside_the_rent(tmp_path, monkeypatch):
    from caller import hunt as hunts, search as searches
    monkeypatch.setattr(hunts, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(searches, "FOLDER", tmp_path / "searches")
    monkeypatch.setattr(Fake, "spent", 0, raising=False)
    s = searches.Search("x", dict(want="a PG", area="Ameerpet", own_quote=None))
    s.brief, s.practice = replace(QUIET, bargain=True, budget=7500), PG.places

    def play(client, *words):
        c = Call(client, s.hunt.brief, PG.places[0].place, s.hunt.board, practice=True, too_much=s.hunt._too_much)
        key = PG.places[0].place.id
        s.hunt.calls[key] = c
        c.start_again(s.hunt.known[key], s.hunt.brief.budget) if key in s.hunt.known else c.start()
        settled(c) if key not in s.hunt.known else None
        for w in words:
            hear(c, w)
        c.they_hung_up()
        s.rounds[-1]["calls"][key]["state"] = "ended"
        s._note(key)
        s.rounds[-1]["done"] = True
        return c
    key = PG.places[0].place.id
    s.start(Fake(), [key], [])
    play(Fake(FIRST, dict(answer_1="8000", english="x")), SAID, "The deposit is 8000")
    old = s.results()[0]
    s.again(Fake(), 7000, [key])
    play(Fake(dict(answer_1="9000", english="x")), "The deposit is 9000 now")
    now = s.results()[0]
    assert old["answers"][DEPOSIT] == "₹8,000" and now["answers"][DEPOSIT] == "₹9,000" and now["amount"] == old["amount"] == 8000 and now["round"] == 0
    assert (now["changed"][0]["after"], now["changed"][0]["r_after"]) == ("₹9,000", 1)
    s.again(Fake(), 6900, [key])
    assert s.hunt.known[key].answers[DEPOSIT] == "9000", "the next call begins with it"


def test_nothing_else_in_telugu():
    from caller.agent import NOTHING_ELSE
    assert NOTHING_ELSE.search("అన్నీ ఇందులోనే, వేరే ఏమీ లేదు") and not NOTHING_ELSE.search("వేరే ఛార్జీ ఉంది")
