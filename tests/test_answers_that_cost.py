"""An amount in an answer is a charge only when it is paid on top of the price. Everything else is shown as it was said."""
from dataclasses import replace

import pytest

from caller.answer import row
from caller.brief import Question
from tests.test_totals import FOOD, JOB, ROOM, call, hear


def asked(label, ask, answer, kind="text", brief=ROOM, words="7000 with food"):
    q = Question(label, kind, {g: ask for g in ("hi-IN", "te-IN", "en-IN")})
    c = call(replace(brief, questions=[q]), 7500, dict(FOOD if brief is ROOM else dict(available="yes"), price=7000, answer_1=answer))
    hear(c, f"{words}. {answer}")
    return c


@pytest.mark.parametrize("label, ask, answer, kind", [
    ("Electricity", "Is electricity included?", "Yes, included, up to ₹500 a month", "text"), ("Maintenance", "Is there any maintenance?", "No, 300 a month is already in it", "text"), ("Maintenance", "How much is the maintenance?", "300 a month, included", "amount"),
    ("Late fee", "Is there a late fee?", "₹50 a day after the 5th", "text"), ("Guests", "Can a guest stay?", "₹300 a day", "text"), ("Last tenant's rent", "What did the last tenant pay?", "₹7500 a month", "amount"), ("Electricity", "Is electricity included?", "Included up to 500 a month, above that extra", "text"),
    ("Sunday", "Do you come on Sunday?", "₹100 extra on Sunday", "text")])
def test_not_a_charge(label, ask, answer, kind):
    c = asked(label, ask, answer, kind)
    assert not c.standing and c.total == 7000
    r = row(c)
    assert r["to_compare"] == 7000 and r["answers"], "it is shown as it was said"


@pytest.mark.parametrize("label, ask, answer", [("Visiting fee", "Is there a visiting fee?", "₹300 only if you don't repair"), ("New part", "How much is a new part?", "₹450"), ("Sunday", "Do you come on Sunday?", "₹100 extra on Sunday")])
def test_on_a_repair_it_leaves_the_total_alone(label, ask, answer):
    assert asked(label, ask, answer, brief=JOB, words="7000 for the repair").total == 7000


@pytest.mark.parametrize("label, ask, answer, more", [
    ("Electricity", "Is electricity included?", "1500 a month fixed", 1500), ("Electricity", "Is electricity included?", "Not included, ₹1500 a month", 1500), ("Maintenance", "How much is the maintenance?", "300 a month", 300), ("Maintenance", "Is there any maintenance?", "Yes, 300 a month extra", 300),
    ("Lift", "Is there a lift?", "Yes, ₹500 a month extra", 500)])
def test_a_charge(label, ask, answer, more):
    assert asked(label, ask, answer).total == 7000 + more
