"""Answers she already got are kept. Cases come from saved practice transcripts (26 Dec), where the owner said it and the call stored "not mentioned".
These wait for the fix in agent.py, which waits for the limit fix to land: strict xfail, so they flip to failures the moment the fix is in and the marks must go."""
import pytest

from tests.test_bargaining import hear, pg

WAITS = pytest.mark.xfail(strict=True, reason="kept-answers fix comes after the limit fix lands")


@pytest.mark.parametrize("words", [
    pytest.param("No, food is extra, 800 per month. The rest is included.", marks=WAITS),          # Station Road, Ameerpet practice, 26 Dec, line 5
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
