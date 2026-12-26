"""The quote a user already has: said as what it is, for the same things only, and never with who gave it."""
import asyncio
from dataclasses import replace

import pytest

from caller import hunt as hunts
from caller.agent import Call, Place
from caller.answer import answer, row
from caller.board import Board
from caller.examples import AC, PG
from caller.haggle import MOVES
from caller.own import OWN, as_quote, why_not
from tests.test_calls import Fake, hear, settled

MINE = dict(amount=1800, what="AC repair", covers="visit and gas refill included", date="2026-12-20") | {"from": "Ravi Cooling"}
BASE = dict(available="yes", price=2300, item_1="included", item_2="included", other_charges="none")


def brief(**quote):
    return replace(AC.brief, own_quote=MINE | quote)


def call(b, *notes, lang="en-IN", place="d"):
    board = Board([q for q in [as_quote(b)] if q])
    c = Call(Fake(*notes), replace(b, questions=[]), Place(place, "A Repairs", lang), board, practice=True)
    c.start()
    return settled(c)


@pytest.mark.parametrize("quote, used", [
    ({}, True), (dict(covers="everything included"), True), (dict(covers="gas refill, visit charge"), True), (dict(covers="visit and gas"), True), (dict(what=""), True),
    (dict(covers=""), False), (dict(covers="visit included"), False), (dict(covers="visit included, gas extra"), False), (dict(covers="visit included but gas refill is separate"), False),
    (dict(covers="visit, not including gas"), False), (dict(covers="all, gas extra"), False), (dict(what="fridge repair"), False), (dict(what="Washing machine service"), False)])
def test_only_a_quote_for_the_same_things_is_used(quote, used):
    b = brief(**quote)
    assert (as_quote(b) is not None) == used == (why_not(b) is None)
    assert used or "not mentioned in the calls" in why_not(b)


def test_nothing_without_a_quote_or_without_bargaining():
    assert as_quote(AC.brief) is None and as_quote(replace(brief(), bargain=False)) is None and as_quote(replace(brief(), ask_price=False)) is None


@pytest.mark.parametrize("lang, word", [("hi-IN", "हमारे पास"), ("te-IN", "మా దగ్గర"), ("en-IN", "We already have a quote")])
def test_it_is_said_in_the_first_call_and_called_what_it_is(lang, word):
    c = call(brief(), BASE, *[{}] * 9, lang=lang)
    assert hear(c, "Yes, 2300 with everything").move == "counter"
    say = hear(c, "No")
    assert say.move == "own_quote" and word in say.text and "1,800" in say.text and say.rival.place_id == OWN
    again = hear(c, "No")
    assert again.move == "own_why_not" and "1,800" in again.text
    said = " ".join(h["text"] + h.get("en", "") for h in c.history if h["who"] == "us")
    assert "Ravi" not in said and "nother place said" not in said and "दूसरी जगह" not in said and "వేరే చోట" not in said
    assert [h.get("move") for h in c.history].count("own_quote") == 1 and {"own_quote", "own_why_not"} <= set(MOVES)


def test_a_language_without_the_words_leaves_it_out():
    c = call(replace(brief(), want_in=AC.brief.want_in | {"ta-IN": "AC repair"}, area_in=AC.brief.area_in | {"ta-IN": "Kukatpally"},
                     must_include=[replace(i, say=i.say | {"ta-IN": i.label}) for i in AC.brief.must_include]), BASE, *[{}] * 5, lang="ta-IN")
    hear(c, "2300")
    for _ in range(3):
        assert not hear(c, "No").move.startswith("own")


def test_a_price_already_below_it_hears_nothing_about_it():
    c = call(brief(), BASE | dict(price=1700), *[{}] * 6)
    hear(c, "Yes, 1700 with everything")
    for _ in range(4):
        say = hear(c, "No")
        assert not say.move.startswith("own")
        if say.done:
            break


def test_both_boards_know_it_and_the_result_compares_with_it(tmp_path, monkeypatch):
    monkeypatch.setattr(hunts, "RUNS", tmp_path)
    h = hunts.Hunt(Fake(), brief())
    assert h.board.latest(OWN).amount == h.people.latest(OWN).amount == 1800
    for price, says in ((1500, "₹300 less than the quote you already have"), (2000, "The quote you already have, ₹1,800 in total, is lower"), (1800, "the same as the quote")):
        c = call(brief(), BASE | dict(price=price))
        hear(c, f"Yes, {price} with everything")
        assert says in answer(brief(), [row(c)])["detail"]
        assert "quote you" not in answer(brief(covers="visit"), [row(c)])["detail"]


def test_a_search_uses_what_the_details_hold(tmp_path, monkeypatch):
    from caller import search as searches
    monkeypatch.setattr(hunts, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(searches, "FOLDER", tmp_path / "searches")
    s = searches.Search("x", dict(want="an AC repair", area="Kukatpally", own_quote=MINE))
    s.brief, s.practice = AC.brief, AC.places
    s.start(Fake(), ["blue"], [])
    assert s.hunt.board.latest(OWN).amount == 1800 and s.brief.own_quote is None
    s.details["own_quote"] = MINE | dict(covers="")
    assert "does not say that it includes visit charge and gas refill" in s.view()["own_quote_note"]
