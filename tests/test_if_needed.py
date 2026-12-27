""""Parts extra if needed" depends on what turns up: it is named beside the price and is no part of it."""
from dataclasses import replace

import pytest

from caller.answer import answer
from caller.charges import WAITS
from tests.test_totals import JOB, call, end, hear, offers

FIX = replace(JOB, want="a geyser repair", want_in={}, budget=1000)
PARTS = dict(name="parts", amount=None, per="unclear")


@pytest.mark.parametrize("words, waits", [("parts extra if needed", True), ("parts are extra, if any", True), ("if a part is needed that is extra", True), ("पार्ट लगा तो अलग", True), ("ज़रूरत पड़ी तो पार्ट अलग", True), ("పార్ట్స్ అవసరమైతే విడిగా", True),
    ("maintenance 2900 extra", False), ("2900 extra if you take the room", False), ("parts extra", False), ("if you come today, 200 extra", False), ("मेंटेनेंस अलग लगेगा", False)])
def test_a_condition(words, waits):
    assert bool(WAITS.search(words)) == waits


@pytest.mark.parametrize("noted", [True, False])
@pytest.mark.parametrize("lang, words, said", [("en-IN", "1300 for the work, parts extra if needed", "parts extra if needed"), ("hi-IN", "1300 लगेगा, पार्ट लगा तो अलग", "लगे तो अलग"), ("te-IN", "1300 అవుతుంది, పార్ట్స్ అవసరమైతే విడిగా", "అవసరమైతే విడిగా")])
def test_she_bargains_on_the_work_and_says_parts_are_beside_it(lang, words, said, noted):
    c = call(FIX, 1200, dict(available="yes", price=1300) | (dict(other_charges=[PARTS]) if noted else {}), dict(price=1000), *[{}] * 9, lang=lang)
    hear(c, words)
    assert offers(c) and all(said in x for x in offers(c))
    hear(c, "1000")
    r = end(c, {"hi-IN": "हाँ, पक्का", "te-IN": "అవును, ఖాయం"}.get(lang, "Yes, fixed"))
    assert c.outcome == "price agreed" and r["to_compare"] == 1000 and [x["per"] for x in r["separate"]] == ["if"]
    page = answer(FIX, [r])
    assert "parts extra if needed" in page["title"] and "Not in that amount: parts, only if needed" in page["detail"] and "total" not in page["title"] + page["detail"] and "₹1,000 for the work, parts" in page["title"]
    assert not any(w in h["text"] for h in c.history[2:] if h["who"] == "us" for w in ("in total", "कुल", "మొత్తం", "total ₹"))
    assert any(x in next(h["text"] for h in c.history if h.get("move") == "confirm") for x in ("if needed", "लगे तो", "అవసరమైతే"))


def test_an_amount_for_it_is_shown_and_not_added():
    c = call(FIX, 1200, dict(available="yes", price=1000, other_charges=[dict(name="capacitor", amount=450, per="once")]), *[{}] * 9)
    hear(c, "1000 for the work, capacitor 450 extra if needed")
    r = end(c)
    assert c.outcome == "price agreed" and r["to_compare"] == 1000 and "capacitor ₹450, only if needed" in answer(FIX, [r])["detail"]


def test_once_it_is_needed_it_counts():
    c = call(FIX, 1200, dict(available="yes", price=1000, other_charges=[PARTS]), dict(other_charges=[dict(name="parts", amount=900, per="once")]), *[{}] * 9)
    hear(c, "1000 for the work, parts extra if needed"), hear(c, "The parts will be 900")
    r = end(c)
    assert c.outcome != "price agreed" and r["to_compare"] == 1900


def test_parts_extra_without_a_condition_is_asked_about():
    c = call(FIX, 1200, dict(available="yes", price=1000, other_charges=[PARTS]), *[{}] * 9)
    say = hear(c, "1000 for the work, parts extra")
    assert say.move in ("charge_amount", "all_in") and not offers(c) and c.total is None


def test_each_visit_is_counted_once_and_named():
    c = call(FIX, 1200, dict(available="yes", price=900, other_charges=[dict(name="visit charge", amount=200, per="visit")]), *[{}] * 9)
    hear(c, "900, plus 200 visit charge for every visit")
    r = end(c)
    assert r["to_compare"] == 1100 and "₹200" in answer(FIX, [r])["detail"] and "visit" in r["other_charges"]


def test_the_same_condition_again_is_no_second_charge():
    c = call(FIX, 1200, dict(available="yes", price=1100, other_charges=[dict(name="capacitor", amount=450, per="once")]), dict(price=1000), *[{}] * 9)
    hear(c, "1100, capacitor 450 extra if needed"), hear(c, "1000 final, capacitor extra if needed")
    assert [(x.name, x.amount, x.per) for x in c.facts.charges] == [("capacitor", 450, "if")]
