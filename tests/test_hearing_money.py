"""Hearing and money on a phone link. Made-up lines only.
- An answer that cuts in over the end of her line is still an answer.
- "Your voice cut out" is said once a call at most.
- A time of day is never read as a price, and "why 9000?" never names theirs.
- The owner's comment on her offer is never a charge, so a yes after it is not turned down.
- What they said is kept as they said it: "7.5", "7000-8000", "food" and "?" survive a cut-in."""
import asyncio

import pytest

from caller import person
from caller.agent import Place
from tests.test_bargaining import BASE, FIRST, pg
from tests.test_calls import hear

FIXED = "So that's 1500 rupees. Fixed?"


def heard(ours, words, cut_in):
    line = person.PersonLine(None, Place("you", "You", "hi-IN"))
    line.saying = ours
    if cut_in:
        line.interrupted.set()
    return line._heard(words, True)


@pytest.mark.parametrize("words", ["No no, make it 1400 and that's final", "नहीं नहीं, 1400 कर दो, last है", "లేదు, 1400 ఇవ్వండి చాలు"])
def test_an_answer_that_cuts_in_over_her_line_is_heard(words):
    assert heard(FIXED, f"Fixed? {words}", cut_in=True) == (words, False)
    assert heard(FIXED, f"Fixed? {words}", cut_in=False)[1], "without the cut-in it may be our echo: still unclear"


@pytest.mark.parametrize("ours, words, kept", [
    ("Can it be 6000 a month?", "6000 a month? No, 7.5 thousand per month final", "No, 7.5 thousand per month final"),
    ("Can it be 6000 a month?", "No no, 7000-8000 only, food is extra, 2000 more?", "No no, 7000-8000 only, food is extra, 2000 more?"),
    ("Can it be 6000 a month?", "Look brother, food is extra, 2000 more on top?", "Look brother, food is extra, 2000 more on top?")])
def test_a_cut_in_keeps_their_words_as_they_said_them(ours, words, kept):
    assert heard(ours, words, cut_in=True) == (kept, False)


@pytest.mark.parametrize("words", ["ok", "haan haan", "1500 rupees fixed no", "fixed 1400"])
def test_a_short_or_mostly_echo_cut_in_stays_unclear(words):
    assert heard(FIXED, words, cut_in=True)[1]


@pytest.mark.parametrize("place", ["a", "b", "c", "d"])
def test_your_voice_cut_out_is_said_once_a_call(place):
    c = pg(BASE, place=place)
    hear(c, FIRST)
    said = [asyncio.run(c.hear("some words over hers", mixed=True)).text.lower() for _ in range(3)]
    assert sum("cut out" in s for s in said) == 1


@pytest.mark.parametrize("words, note", [("Gate shuts at 9:45 night, come before 10", 10000),
                                         ("रात 9:15 तक, 10 से पहले आना है", 10000),
                                         ("రాత్రి 7:45 లోపు, 8 లోపల రావాలి", 8000)])
def test_a_time_of_day_is_never_a_price(words, note):
    c = pg(BASE)
    hear(c, FIRST)
    c.client.notes = [dict(price=note, answer_1="9:45 pm")]
    say = hear(c, words)
    assert c.facts.price == 9000 and say.move != "went_up" and f"{note:,}" not in say.text


@pytest.mark.parametrize("words, price", [("खाना शामिल है, 8 कर दो", 8000), ("रात का खाना भी, 8 कर दो", 8000),
                                          ("night dinner included, make it 8", 8000), ("రాత్రి భోజనం కూడా, 8 ఇవ్వండి", 8000),
                                          ("7 baje ke baad aana, 7.5 kar do", 7500)])
def test_meal_words_and_a_clock_elsewhere_keep_a_short_price(words, price):
    c = pg(BASE)
    hear(c, FIRST)
    c.client.notes = [dict(price=price)]
    hear(c, words)
    assert c.facts.price == price


def test_why_an_amount_does_not_name_their_price():
    c = pg(BASE)
    hear(c, FIRST)
    c.client.notes = [dict(price=12000)]
    say = hear(c, "Why 12000?")
    assert c.facts.price == 9000 and say.move != "went_up"


@pytest.mark.parametrize("words", ["Why? 8000 is my final price.", "क्यों भाई, 8000 से कम नहीं होगा"])
def test_a_why_beside_their_own_price_keeps_it(words):
    c = pg(BASE)
    hear(c, FIRST)
    c.client.notes = [dict(price=8000)]
    hear(c, words)
    assert c.facts.price == 8000


def test_a_comment_on_our_offer_is_not_a_charge_and_a_yes_after_it_counts():
    c = pg(BASE)
    assert hear(c, FIRST).move == "counter"
    ours = c.offer
    c.client.notes = [dict(other_charges=[dict(name="current bill", amount=ours, per="month")])]
    say = hear(c, f"{ours} is very low")
    assert say.move != "went_up" and not c.facts.other_charges and c.so_far == 9000
    for _ in range(3):                  # until she names her amount again
        c.client.notes = [{}]
        if (say := hear(c, "Okay")).move == "counter":
            break
    assert say.move == "counter"
    c.client.notes = [dict(agreed_to_our_amount=True)]
    say = hear(c, "Okay, done")
    assert say.move not in ("walk_over", "push", "counter") and c.amount == c.offer


def test_a_named_charge_equal_to_our_offer_is_kept():
    c = pg(BASE)
    hear(c, FIRST)
    ours = c.offer
    c.client.notes = [dict(price=9000, other_charges=[dict(name="joining fee", amount=ours, per="once")])]
    hear(c, f"{ours} is the joining fee, rent is 9000")
    assert any(x.amount == ours for x in c.standing)
