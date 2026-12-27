"""Hearing and money on a phone link. Made-up lines only.
- An answer that cuts in over the end of her line is still an answer.
- "Your voice cut out" is said once a call at most.
- A time of day is never read as a price, and "why 9000?" never names theirs.
- The owner's comment on her offer is never a charge, so a yes after it is not turned down.
- His latest correction is the amount she reads back."""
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
    got, unclear = heard(FIXED, f"Fixed {words}", cut_in=True)
    assert not unclear and "1400" in got and "Fixed" not in got
    assert heard(FIXED, f"Fixed {words}", cut_in=False)[1], "without the cut-in it may be our echo: still unclear"


@pytest.mark.parametrize("words", ["ok", "haan haan", "1500 rupees fixed no", "fixed 1400"])
def test_a_short_or_mostly_echo_cut_in_stays_unclear(words):
    assert heard(FIXED, words, cut_in=True)[1]


def test_your_voice_cut_out_is_said_once_a_call():
    c = pg(BASE)
    hear(c, FIRST)
    said = [asyncio.run(c.hear("some words over hers", mixed=True)).text.lower() for _ in range(3)]
    assert sum("cut out" in s for s in said) == 1


@pytest.mark.parametrize("words, note", [("Gate closes at 10:30 night, be in before 11", 11000),
                                         ("रात 10:30 तक, 11 बजे से पहले आना है", 11000),
                                         ("రాత్రి 9:30 లోపు, 10 లోపల రావాలి", 10000)])
def test_a_time_of_day_is_never_a_price(words, note):
    c = pg(BASE)
    hear(c, FIRST)
    c.client.notes = [dict(price=note, answer_1="10:30 pm")]
    say = hear(c, words)
    assert c.facts.price == 9000 and say.move != "went_up" and f"{note:,}" not in say.text


def test_why_an_amount_does_not_name_their_price():
    c = pg(BASE)
    hear(c, FIRST)
    c.client.notes = [dict(price=12000)]
    say = hear(c, "Why 12000?")
    assert c.facts.price == 9000 and say.move != "went_up"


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


def test_his_latest_correction_is_read_back_first_time():
    c = pg(BASE)
    hear(c, FIRST)
    c.client.notes = [dict(price=8000)]
    hear(c, "No, 8000")
    c.client.notes = [dict(price=7000)]
    say = hear(c, "Not 8000. 7000, last")
    assert c.amount == c.facts.price == 7000 and "8,000" not in say.text
