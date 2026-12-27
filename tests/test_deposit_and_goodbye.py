"""A deposit comes back, so it is no charge on top. The read-back lets them hear their own price. A goodbye over the price says so."""
import re

import pytest

from caller.lines import LANGUAGES, LINES
from caller.money import numbers
from tests.test_calls import hear
from tests.test_totals import FOOD, JOB, ROOM, call, end

DEPOSIT = dict(other_charges=[dict(name="Deposit", amount=None, per="unclear")])


def ours(c):
    return [h for h in c.history if h["who"] == "us"]


@pytest.mark.parametrize("words, note, told", [
    ("9000 with food. Deposit is one month", DEPOSIT, "one month"), ("9000 with food, deposit 2 months extra", DEPOSIT, "2 months"), ("9000 with food. There is a deposit", DEPOSIT, None),
    ("9000 with food, deposit 5000", dict(other_charges=[dict(name="security deposit", amount=5000, per="unclear")]), None), ("9000 with food, deposit 5000", dict(other_charges=[dict(name="deposit", amount=5000, per="once")]), None)])
def test_she_never_asks_if_a_deposit_is_monthly_or_wants_it_dropped(words, note, told):
    c = call(ROOM, 7500, FOOD | dict(price=9000) | note, *[{}] * 12)
    hear(c, words)
    end(c, "9000 is final")
    moves = [h["move"] for h in ours(c)]
    assert c.total == 9000 and not {"charge_amount", "all_in", "waive"} & {*moves} and c.facts.answers.get("Deposit") == told
    assert not any("extra on top" in h["text"] for h in ours(c))


def test_a_deposit_with_an_amount_is_read_back_as_a_deposit():
    c = call(ROOM, 9500, FOOD | dict(price=9000, other_charges=[dict(name="deposit", amount=5000, per="once")]), *[{}] * 12)
    c.asked.pop("details")
    hear(c, "9000 with food, deposit 5000")
    end(c)
    assert "deposit ₹5,000" in next(h["text"] for h in ours(c) if h["move"] == "details") and c.outcome == "price agreed"


@pytest.mark.parametrize("lang, said", [("en-IN", "₹8,800 plus ₹1,500 for food, ₹10,300 a month"), ("hi-IN", "₹8,800 और food ₹1,500, मिलाके ₹10,300 महीना"), ("te-IN", "₹8,800, భోజనం ₹1,500, కలిపి నెలకు ₹10,300")])
def test_the_read_back_has_their_own_price_in_it(lang, said):
    c = call(ROOM, 20000, dict(available="yes", price=8800, item_1="extra", item_1_cost=1500, english="8800, food 1500 extra, deposit one month") | DEPOSIT, *[{}] * 12, lang=lang)
    c.stopped_haggling = True
    hear(c, "8800, food 1500 extra, deposit one month")
    last = ours(c)[-1]["text"]
    assert said in last and "eposit" not in last
    c.client.notes = [dict(english="Yes, fixed")]
    hear(c, {"en-IN": "Yes, 8800", "hi-IN": "हाँ, पक्का", "te-IN": "అవును, ఖాయం"}[lang])
    assert c.total == 10300 and c.outcome == "price agreed"


@pytest.mark.parametrize("lang", list(LANGUAGES))
def test_the_reason_for_leaving_names_no_amount(lang):
    assert not numbers(LINES[lang]["too_high"]) and not re.search(r"limit|budget|maximum", LINES[lang]["too_high"], re.I)


def test_leaving_over_the_price_says_so_once():
    c = call(ROOM, 7500, FOOD | dict(price=9000), *[{}] * 12)
    hear(c, "9000 with food")
    c.left = True
    assert hear(c, "9000 is final").move == "too_high" and c.outcome == "too high, so we left it"
    c = call(ROOM, 7500, FOOD | dict(price=9000), *[{}] * 12)
    hear(c, "9000 with food")
    end(c, "9000 is final")
    last = [h["move"] for h in ours(c)][-2:]
    assert last[0].startswith("walk") and last[1] == "left", "the reason was in the line before"


def test_a_price_within_the_limit_ends_as_before():
    c = call(ROOM, 9500, FOOD | dict(price=9000), *[{}] * 12)
    hear(c, "9000 with food")
    end(c)
    assert ours(c)[-1]["move"] == "bye"


@pytest.mark.parametrize("lang, words, more", [("en-IN", "900, parts extra if needed", "No, 1100"), ("te-IN", "900, పార్ట్స్ అవసరమైతే విడిగా", "లేదు, 1100"), ("hi-IN", "900, पार्ट्स लगे तो अलग", "नहीं, 1100")])
def test_no_total_is_named_while_parts_are_separate(lang, words, more):
    c = call(JOB, 1500, dict(available="yes", price=900, other_charges=[dict(name="parts", amount=None, per="unclear")]), dict(price=1100), lang=lang)
    hear(c, words)
    say = hear(c, more)
    assert say.move == "went_up" and "₹1,100" in say.text and not re.search("in total|మొత్తం|कुल|total ₹", say.text)


@pytest.mark.parametrize("words, note, outcome, total", [
    ("Yes, 8800", dict(price=8800), "price agreed", 10300), ("Yes, 8800 plus 1500", dict(price=8800, item_1="extra", item_1_cost=1500), "price agreed", 10300), ("Yes, 8800 plus ₹1,500", {}, "price agreed", 10300),
    ("Yes, 10300", dict(price=10300), "price agreed", 10300), ("Yes", {}, "price agreed", 10300), ("Yes, 8800 plus something", dict(price=8800), "price not fixed", 10300),
    ("Yes, 8800 with food", dict(price=8800, item_1="included"), "in progress", 8800), ("No, 8800", dict(price=8800), "in progress", 8800), ("Yes, 8800 plus 2000", dict(price=8800, item_1="extra", item_1_cost=2000), "in progress", None)])
def test_their_own_price_back_is_a_yes_to_all_the_parts(words, note, outcome, total):
    c = call(ROOM, 20000, dict(available="yes", price=8800, item_1="extra", item_1_cost=1500), note, *[{}] * 5)
    c.stopped_haggling = True
    assert hear(c, "8800, food 1500 extra").move == "confirm"
    hear(c, words)
    assert (c.outcome, c.total) == (outcome, total)


@pytest.mark.parametrize("words", ["Maybe 8800", "8800?", "8800, food may be more", "Around 8800", "8800, let me check", "शायद 8800", "8800 అనుకుంటా"])
def test_a_reply_that_is_not_sure_is_no_yes_to_the_parts(words):
    c = call(ROOM, 20000, dict(available="yes", price=8800, item_1="extra", item_1_cost=1500), dict(price=8800), dict(price=8800), *[{}] * 5)
    c.stopped_haggling = True
    hear(c, "8800, food 1500 extra")
    say = hear(c, words)
    assert say.move == "confirm" and "₹10,300" in say.text and not c._firm_now(), "read back once more, with the total"
    hear(c, words)
    assert c.outcome == "price not fixed"


def test_the_last_check_is_about_the_whole_total():
    seen, c = [], call(ROOM, 20000, dict(available="yes", price=8800, item_1="extra", item_1_cost=1500), dict(price=8800), *[{}] * 5)
    c.stopped_haggling, real = True, c.client.decide

    async def decide(state, questions):
        seen.extend([str(state), str(questions)] if "said" in questions else [])
        return await real(state, questions)
    c.client.decide = decide
    hear(c, "8800, food 1500 extra"), hear(c, "Yes, 8800")
    assert c.outcome == "price agreed" and "10,300" in seen[0] and "10300 rupees in all" in seen[1]
