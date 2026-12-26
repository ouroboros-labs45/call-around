"""The quote a user already has: said as what it is, for the same things only, and never with who gave it."""
import asyncio
from dataclasses import replace
from datetime import date, timedelta

import pytest

from caller import hunt as hunts
from caller.agent import Call, Place
from caller.answer import answer, row
from caller.board import Board
from caller.examples import AC, PG
from caller.haggle import MOVES
from caller.own import OWN, as_quote, note, to_mention
from tests.test_calls import Fake, hear, settled

MINE = dict(amount=1800, what="AC repair", covers="visit and gas refill included", date="") | {"from": "Ravi Cooling"}
BASE = dict(available="yes", price=2300, item_1="included", item_2="included", other_charges="none")


def brief(**quote):
    return replace(AC.brief, own_quote=MINE | quote)


def call(b, *notes, lang="en-IN", place="d"):
    board = Board([q for q in [as_quote(b)] if q])
    c = Call(Fake(*notes), replace(b, questions=[]), Place(place, "A Repairs", lang), board, practice=True)
    c.start()
    return settled(c)


OLD = (date.today() - timedelta(days=20)).isoformat()


@pytest.mark.parametrize("quote, how", [
    ({}, "compared"), (dict(covers="everything included"), "compared"), (dict(covers="gas refill, visit charge"), "compared"), (dict(covers="visit and gas"), "compared"), (dict(what=""), "compared"),
    (dict(date=date.today().isoformat()), "compared"), (dict(covers=""), "own_price"), (dict(covers="Visit charge included."), "own_price"), (dict(date=OLD), "own_old"), (dict(date=OLD, covers=""), "own_old"),
    (dict(covers="visit included, gas extra"), None), (dict(covers="visit included but gas refill is separate"), None), (dict(covers="visit, not including gas"), None),
    (dict(covers="all, gas extra"), None), (dict(covers="all except parts"), None), (dict(covers="visit and gas included, parts extra"), None), (dict(covers="visit and gas included, no extra charges"), "compared"), (dict(what="fridge repair"), None), (dict(what="AC installation"), None), (dict(what="AC replacement"), None), (dict(what="AC demount"), None), (dict(what="AC dismounting"), None), (dict(what="AC insulation"), None), (dict(what="AC deposit"), None), (dict(what="AC service"), None), (dict(what="AC repair service"), "compared"), (dict(what="AC repair and installation"), None), (dict(what="AC"), "compared"), (dict(what="two AC repairs"), None),
    (dict(what="AC and fridge repair"), None), (dict(what="AC gas refill"), None), (dict(what="AC repair with gas refill"), "compared"), (dict(what="AC repair", covers="visit and gas refill included, for both"), None), (dict(what="AC repair for 2 days"), None), (dict(what="Washing machine service"), None)])
def test_a_quote_is_compared_only_for_the_same_things_today(quote, how):
    b = brief(**quote)
    assert (as_quote(b) is not None) == (how == "compared") == (note(b) is None)
    assert (to_mention(b) or [None])[0] == (how if how != "compared" else None)


@pytest.mark.parametrize("quote, move, words", [(dict(covers=""), "own_price", "We have a quote for ₹1,800"), (dict(date=OLD), "own_old", "Some days ago")])
@pytest.mark.parametrize("lang", ["hi-IN", "te-IN", "en-IN"])
def test_a_quote_that_cannot_be_compared_is_named_once_and_claims_nothing(quote, move, words, lang):
    c = call(brief(**quote), BASE, *[{}] * 9, lang=lang)
    hear(c, "Yes, 2300 with everything")
    said = []
    while not (say := hear(c, "No")).done and len(said) < 9:
        said.append(say)
    moves = [s.move for s in said]
    assert moves.count(move) == 1 and not {"own_quote", "own_why_not", "rival", "why_not"} & set(moves) and not any(m.startswith("walk") for m in moves)
    line = next(s for s in said if s.move == move)
    assert "1,800" in line.text and words in (line.english or line.text) and "includ" not in (line.english or line.text)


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
    assert "does not say whether it includes visit charge and gas refill" in s.view()["own_quote_note"]


def test_a_quote_for_several_is_used_only_if_the_price_itself_is_for_each():
    b = lambda **q: replace(brief(**q), count=2)
    for q in (dict(what="two AC repairs", covers="visit and gas refill included for each"), dict(covers="visit and gas refill included for each"), dict(covers="visit and gas refill included"), dict(what="two AC repairs", covers="visit and gas refill included, each"), dict(what="AC repair, each", covers="visit and gas refill, 1800 total")):
        assert as_quote(b(**q)) is None and to_mention(b(**q)) is None and "for all 2" in note(b(**q))
    for q in (dict(what="AC repair, each"), dict(what="AC repair per AC"), dict(covers="visit and gas refill included, each"), dict(covers="visit and gas refill included. Price is for each.")):
        assert as_quote(b(**q)).amount == 1800, q


def test_the_amount_is_said_the_way_each_language_needs_it():
    from caller.lines import LINES
    for name in ("own_quote", "own_why_not", "own_price", "own_old"):
        for lang, blank in (("hi-IN", "{amount}"), ("te-IN", "{price}"), ("en-IN", "{price}")):
            lines = LINES[lang][name]
            assert all(blank in x for x in ([lines] if isinstance(lines, str) else lines)), (lang, name)
