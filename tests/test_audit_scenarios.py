"""Audit simulations across PG, geyser repair, and school fee calls."""
import asyncio

import pytest

from caller.agent import Call, Place
from caller.board import Board
from caller.examples import PG, repair
from caller.inquiry import SCHOOL
from caller.trust import WORD_RANGE
from tests.test_calls import Fake

GEYSER = repair("geyser")


def make(kind, *notes, practice=False, lang="en-IN"):
    brief = {"pg": PG.brief, "geyser": GEYSER.brief, "school": SCHOOL.brief()}[kind]
    c = Call(Fake(*notes), brief, Place("p1", "Test Place", lang), Board(), practice=practice)
    c.start()
    return c


def hear(c, words, mixed=False):
    return asyncio.run(c.hear(words, mixed=mixed))


@pytest.mark.parametrize("kind", ["pg", "geyser", "school"])
def test_audit_interrupt_ignored_and_asks_again(kind):
    c = make(kind, dict(available="yes"))
    say = hear(c, "7000 yes", mixed=True)
    assert say.move == "again" and c.facts.price is None and c.facts.available is None


@pytest.mark.parametrize("kind", ["pg", "geyser", "school"])
def test_audit_only_yes_does_not_loop_forever(kind):
    c = make(kind, dict(available="yes"), *[{} for _ in range(12)])
    say = hear(c, "Yes")
    assert c.facts.available is True
    for _ in range(12):
        if say.done:
            break
        say = hear(c, "Yes")
    assert say.done


@pytest.mark.parametrize("kind, words, price", [
    ("pg", "7000 to 8000 with food", 7000),
    ("geyser", "800 to 1200 with visit and element", 800),
])
def test_audit_range_never_becomes_firm_rival_quote(kind, words, price):
    note = dict(available="yes", price=price, item_1="included") | (dict(item_2="included") if kind == "geyser" else {})
    c = make(kind, note)
    hear(c, words)
    latest = c.board.latest("p1")
    assert latest is not None and not latest.firm
    assert c.board.rival_below("other", 20000, c.covers) is None


@pytest.mark.parametrize("kind, w1, n1, w2, n2", [
    ("pg", "7000 with food", dict(available="yes", price=7000, item_1="included"), "8500", dict(price=8500)),
    ("geyser", "1000 with visit and element", dict(available="yes", price=1000, item_1="included", item_2="included"), "1400", dict(price=1400)),
])
def test_audit_price_change_up_is_questioned_and_not_firm(kind, w1, n1, w2, n2):
    c = make(kind, n1, n2)
    hear(c, w1)
    say = hear(c, w2)
    assert say.move == "went_up" and not c.board.latest("p1").firm


def test_audit_school_non_practice_open_notes_availability_and_refusal():
    c = make("school", dict(available="no"), practice=False)
    say = hear(c, "No, admissions are closed")
    assert say.done and say.move == "bye_none" and c.outcome == "not available"

    c2 = make("school", dict(available="yes"), dict(answer_1="25000 once"), dict(answer_1="30000 once", answer_2="60000 a year"), practice=False)
    say1 = hear(c2, "Yes, admissions are open")
    assert say1.move == "ask:Admission fee"
    hear(c2, "Admission fee is 25000 once")
    hear(c2, "Actually admission fee is 30000 once, tuition is 60000 a year")
    assert c2.facts.changed and c2.facts.changed[0]["what"] == "Admission fee"


@pytest.mark.parametrize("kind", ["pg", "geyser", "school"])
def test_audit_refuses_ai_and_asks_who_or_robot(kind):
    for q in ("Who is calling?", "Are you a robot?"):
        c = make(kind, {})
        say = hear(c, q)
        assert say.text.startswith("I'm an AI assistant") and "recorded" in say.text

    c = make(kind, dict(refuses_ai=True), dict(refuses_ai=True))
    s1 = hear(c, "I won't talk to an AI")
    s2 = hear(c, "No, let the customer call") if not s1.done else s1
    assert s2.done and s2.move == "bye_ai" and c.outcome == "did not want to talk to an AI"


@pytest.mark.parametrize("kind", ["pg", "geyser", "school"])
def test_audit_silence_ends_politely(kind):
    c = make(kind)
    moves = []
    for _ in range(4):
        s = hear(c, "")
        moves.append(s.move)
        if s.done:
            break
    assert moves == ["again", "again", "bye_none"] and c.outcome == "could not hear them"


def test_word_range_does_not_false_match_seven():
    assert not WORD_RANGE.search("I can do seven thousand")
    assert WORD_RANGE.search("seven to eight thousand")
    assert WORD_RANGE.search("सात से आठ हज़ार")
