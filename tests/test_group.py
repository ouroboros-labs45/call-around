"""One price for several people or jobs: only with a number the user gave, and never a price where it is not clear whether it is for one or for all."""
import asyncio
from dataclasses import replace

import pytest

from caller import group
from caller.agent import Call, Place
from caller.answer import answer, row
from caller.board import Board
from caller.brief import NeedMore, draft, finish, plan
from caller.examples import AC, PG
from caller.lines import LINES
from caller.own import as_quote, note, to_mention
from caller.practice import PracticePlace
from tests.test_app import DRAFT, WORDS, Pretend
from tests.test_calls import Fake, hear, settled

ASKED = "I need 2 blouses stitched by Friday in Kondapur, around 1200"


@pytest.fixture(autouse=True)
def for_several(groups_on, monkeypatch):
    monkeypatch.setitem(DRAFT, "want", "stitching of 2 blouses")
    monkeypatch.setitem(WORDS, "want_in", dict(hi="2 blouse की सिलाई", te="2 blouse కుట్టడం"))


THREE = replace(PG.brief, count=3, questions=[], reason={})
TWO = replace(AC.brief, count=2, per="piece", questions=[], reason={}, budget=1500)
FIRST = dict(available="yes", price=8000, item_1="included", other_charges="none", english="x", usual_1="included", usual_2="included", usual_3="included")


def call(b, *notes, lang="en-IN", place="d"):
    c = Call(Fake(*notes), b, Place(place, "A Place", lang), Board(), practice=True)
    c.opening = c.start()
    return settled(c)


@pytest.mark.parametrize("request_, n", [
    ("PG in Ameerpet for 3 of us, 8000 a month", 3), ("AC repair, 2 ACs", 2), ("service of two split ACs", 2), ("hum 3 log hain, PG chahiye", 3), ("हम तीन लोग हैं, PG चाहिए", 3), ("మేము ముగ్గురం", None), ("hum do log hain, PG chahiye", 2), ("what to do", None),
    ("stitching of 2 blouses", 2), ("three friends need a PG", 3), ("me and 2 friends need a PG", None), ("2 BHK house shift", None), ("a hotel room for 2", None), ("cab for 4 people", None), ("3 days a week tuition", None),
    ("2 ACs and 3 fans", None), ("PG for a few friends", None), ("1 AC", None), ("a 1 kg cake", None), ("AC repair for my friends", None)])
def test_only_a_number_the_user_gave(request_, n):
    assert group.counted(request_) == n


@pytest.mark.parametrize("words, known, asked, out, unclear", [
    ("तीनों का 24000 लगेगा", None, True, {8000}, False), ("8000", None, True, {8000}, False), ("8000", None, False, {8000}, True), ("total 24000", None, True, {24000}, True), ("24 हज़ार लगेगा, 3 का", None, True, {24000}, True),
    ("ek ka 8000, teeno ka 24000", None, True, {8000}, False), ("All three for 21000", 8000, False, {7000}, False), ("All three for 7500", 8000, False, {7500}, True), ("Okay, 21000", 8000, False, {21000}, True),
    ("Yes, 24000", 8000, False, {8000}, False), ("7500 each, for all three", 8000, False, {7500}, False), ("7500", 8000, False, {7500}, False), ("8500 total with food", 8000, False, {8500}, False),
    ("ముగ్గురికి 21000", 8000, False, {7000}, False), ("తలకి 7500", None, False, {7500}, False), ("सबका 21000", 8000, False, {7000}, False), ("सबका 7500", 8000, False, {7500}, True), ("8000 total for all three", 8000, False, {8000}, True), ("plus 4560 water charges for the whole group", 8700, False, {1520}, False), ("24000, तीनों का", 8000, False, {8000}, False), ("plus 1500 maintenance in total", 8700, False, {1500}, True), ("8000 for all three", 8000, False, {8000}, True), ("24000 for all three plus a 5000 deposit each, food included", None, True, {8000, 5000}, False), ("24000 for all three with food for each", None, True, {8000}, False),
    ("24000, for all three", None, True, {8000}, False), ("For three people? 8000", None, True, {8000}, True), ("8000 for three", None, True, {8000}, True), ("24000 for all three, not for one", None, True, {8000}, False), ("8000 for one, not for all three", None, True, {8000}, False), ("maintenance 1500 for all three", 8000, False, {500}, False), ("7500 each for all three", 8000, False, {7500}, False), ("8000 for one and 24000 for all three", None, True, {8000}, False), ("for all three 24000 rent 5000 deposit each", None, True, {24000, 5000}, True), ("12000", 8000, False, {12000}, True), ("24000 plus 1500 maintenance for all three", None, True, {24000, 500}, True), ("24000 in total for 3 people", None, True, {8000}, False), ("9000", 8000, False, {9000}, False), ("for 3 months 8000", None, True, {8000}, False)])
def test_what_they_say_for_all_becomes_the_price_for_one(words, known, asked, out, unclear):
    from caller.money import numbers
    said, either, _ = group.for_one(group.mark(words, 3), 3, known, asked)
    assert {n for n in numbers(said) if n > 50} == out and bool(either) == unclear


@pytest.mark.parametrize("lang, opening, price", [("hi-IN", "3 लोगों के लिए", "एक जन का महीने का"), ("te-IN", "3 మందికి", "ఒక్కరికి నెలకి"), ("en-IN", "for 3 people", "a month for one person?")])
def test_they_hear_the_number_first_and_the_price_is_asked_for_one(lang, opening, price):
    c = call(THREE, dict(available="yes", english="yes"), lang=lang)
    assert opening in c.opening.text and price in hear(c, "Yes, yes").text
    assert plan(THREE)["opening"][lang].count(opening) == 1 and price in plan(THREE)["asks"][0]["text"][lang]
    assert "3" not in call(PG.brief, lang=lang).opening.text


@pytest.mark.parametrize("lang", ["hi-IN", "te-IN", "en-IN"])
def test_it_asks_for_less_each_because_of_the_number(lang):
    c = call(THREE, FIRST, *[dict(english="no")] * 9, lang=lang)
    say = hear(c, "8000 each, all included")
    assert say.move == "group" and "3" in say.text and c.offer is None
    assert [hear(c, "No").move for _ in range(2)][0] == "counter" and c.bargained.count("group") == 1
    assert "group" not in [h.get("move") for h in call(replace(THREE, count=None), FIRST).history]


def test_a_price_for_all_is_kept_for_one_and_read_back_both_ways():
    c = call(THREE, FIRST, dict(price=7000, english="x"), *[dict(english="yes")] * 9)
    hear(c, "8000 each, all included")
    say = hear(c, "Okay, 21000 for all three, last price")
    assert c.facts.price == 7000 and c.board.latest("d").amount == 7000 and "21000" in c.board.latest("d").said
    while say.move != "confirm":
        say = hear(c, "No")
    assert "₹7,000 a month each" in say.text and "₹21,000 for all 3" in say.text
    hear(c, "Yes, fixed, 21000")
    r = row(c)
    assert r["firm"] and r["amount"] == 7000 and r["amount_text"] == "₹7,000 a month each" and r["for_all_text"] == "₹21,000 a month for all 3" and r["count"] == 3
    top = answer(c.brief, [r])
    assert "₹7,000 a month each" in top["title"] and "₹21,000 a month for all 3" in top["detail"]


@pytest.mark.parametrize("lang, reply, price", [("en-IN", "For all three", 8000), ("en-IN", "That's each", 24000), ("hi-IN", "तीनों का", 8000), ("hi-IN", "एक का", 24000), ("te-IN", "ముగ్గురికి", 8000), ("te-IN", "ఒక్కరికి", 24000), ("en-IN", "All three together, 24000", 8000)])
def test_when_it_could_be_either_it_asks_and_makes_nothing_of_it(lang, reply, price):
    c = call(THREE, FIRST | dict(price=24000), dict(english="x"), lang=lang)
    say = hear(c, "Total 24000, all included")
    assert say.move == "for_one" and "24,000" in say.text and c.board.latest("d") is None and c.so_far is None
    hear(c, reply)
    assert c.facts.price == price and c.price_is_clear and c.board.latest("d").amount == price and c.facts.raised_from is None


def test_and_no_price_at_all_if_they_never_say():
    c = call(THREE, FIRST | dict(price=24000), *[dict(english="hmm")] * 4)
    hear(c, "Total 24000, all included")
    last = [hear(c, "Hmm") for _ in range(2)][-1]
    assert last.done and c.outcome == "would not say if it is for one or for all" and row(c)["amount"] is None and row(c)["for_all_text"] is None


def test_a_new_language_asks_in_english():
    c = call(replace(THREE, must_include=[], bargain=False), {k: v for k, v in FIRST.items() if k != "item_1"} | dict(price=24000), dict(english="For all three"), lang="ta-IN")
    say = hear(c, "24000")
    assert say.move == "for_one" and "for all 3" in say.text
    hear(c, "ஆமா மூணு பேருக்கும்")
    assert c.facts.price == 8000


def test_jobs():
    c = call(TWO, dict(available="yes", price=1800, item_1="included", item_2="included", other_charges="none", english="x"))
    assert "2" in c.opening.text
    say = hear(c, "3600 for both, everything included")
    assert c.facts.price == 1800 and say.move == "group" and "2" in say.text
    assert row(c)["for_all_text"] == "₹3,600 for all 2" and row(c)["amount_text"] == "₹1,800 each"


@pytest.mark.parametrize("request_, per, budget, limit, out", [
    ("2 ACs repair under 3000", "job", 3000, None, (True, 3000, None)), ("2 ACs repair, 1500 each", "job", 1500, None, (False, 1500, None)), ("PG for 3 of us, 8000 a month", "month", 8000, None, (None, 8000, None)),
    ("PG for 3 of us, 8000 per month", "month", 8000, 9000, (None, 8000, 9000)), ("PG for 3 of us, 24000 total", "month", 24000, None, (True, 24000, None)), ("PG for 3 people, 24000 for all three, max 27000 for all three", "month", 24000, 27000, (True, 24000, 27000)),
    ("PG for 3 people, 24000 for all three max 27000", "month", 24000, 27000, (True, 24000, 27000)), ("PG for 3 people, 8000 each, max 27000 for all three", "month", 8000, 27000, (False, 8000, 9000)), ("PG for 3 people, 8000 each, max 27000", "month", 8000, 27000, (False, 8000, 9000)),
    ("PG for 3 people, 8000 each, max 9000", "month", 8000, 9000, (False, 8000, 9000)), ("PG for 3 people, 24000 for all three, max 9000 each", "month", 24000, 9000, (False, 8000, 9000)), ("PG for 3 people, one room each, 24000", "month", 24000, None, (None, 24000, None)),
    ("PG for 3 people, 24000", "month", 24000, None, (None, 24000, None)), ("PG for 3 people, 24000 not for each", "month", 24000, None, (True, 24000, None)), ("PG for 3 people", "month", None, None, (None, None, None))])
def test_whose_price_the_users_own_is(request_, per, budget, limit, out):
    assert group.own_prices(request_, per, group.counted(request_), budget, limit) == out


def test_the_calls_wait_until_the_user_has_said_whose_price_it_is():
    got = asyncio.run(draft(Pretend(), ASKED)) | dict(per="month", budget_for_all=None)
    with pytest.raises(NeedMore, match="for each or for all 2"):
        asyncio.run(finish(Pretend(), got))
    assert asyncio.run(finish(Pretend(), got | dict(budget=None)))[0].count == 2


@pytest.mark.parametrize("words, price, out", [("For all three, not for one", 24000, "all"), ("Not for one", 24000, "all"), ("Not for all, for one", 24000, "one"), ("एक का नहीं, तीनों का", 24000, "all"), ("For one? No, for all three", 24000, "all"), ("ఒక్కరికి కాదు, ముగ్గురికి", 24000, "all"),
    ("8000 for one, 24000 for all three", 24000, "all"), ("8000 for one, 24000 for all three", 8000, "one"), ("For one and for all", 24000, None), ("No", 24000, None), ("Yes", 24000, None), ("One", 24000, "one"), ("All", 24000, "all"), ("Not all", 24000, None)])
def test_only_a_plain_answer_says_whose_price_it_is(words, price, out):
    assert group.answered(words, 3, price) == out


@pytest.mark.parametrize("request_, n", [("PG near my 2 friends in Kondapur for me", None), ("PG near my 2 friends in Kondapur", None), ("PG in Kondapur, my 2 friends stay there, for me", None), ("PG room with 2 beds", None), ("PG for my 3 friends", 3), ("मेरे 2 दोस्तों के पास PG चाहिए", None), ("PG for 2 girls near Ameerpet", 2)])
def test_people_who_only_say_where_are_not_counted(request_, n):
    assert group.counted(request_) == n


def test_the_same_number_for_all_at_the_read_back_is_asked_about():
    c = call(replace(THREE, bargain=False), FIRST, dict(price=8000, english="x"), *[dict(english="yes")] * 9)
    assert hear(c, "8000 each, all included").move == "confirm"
    say = hear(c, "Yes, 8000 total for all three")
    assert say.move == "for_one" and not c.board.latest("d").firm and row(c)["amount"] is None
    say = hear(c, "For all three")
    assert c.facts.price == 2667 and say.move == "confirm" and "₹8,000 for all 3" in say.text
    c = call(replace(THREE, bargain=False), FIRST, dict(price=8000, english="x"), *[dict(english="yes")] * 9)
    hear(c, "8000 each, all included"), hear(c, "Yes, 8000 total for all three")
    say = hear(c, "Each")
    assert say.move == "confirm" and "₹24,000 for all 3" in say.text and c.facts.price == 8000
    hear(c, "Yes, fixed")
    assert row(c)["firm"]


def test_a_deposit_each_beside_a_rent_for_all():
    c = call(replace(THREE, questions=[PG.brief.questions[0]]), dict(available="yes", price=8000, item_1="included", answer_1="5000", english="x"))
    hear(c, "24000 for all three plus a 5000 deposit each, food included")
    assert c.facts.price == 8000 and c.facts.answers == {PG.brief.questions[0].label: "5000"} and c.for_all(c.amount) == 24000


def test_what_they_said_for_all_stays_what_they_said():
    c = call(replace(THREE, bargain=False), FIRST | dict(price=8001), *[dict(english="yes")] * 9)
    say = hear(c, "24001 for all three, all included")
    assert say.move == "confirm" and "about ₹8,001 a month each, ₹24,001 for all 3" in say.text
    hear(c, "Yes, fixed")
    r = row(c)
    assert r["firm"] and r["for_all_text"] == "₹24,001 a month for all 3" and r["amount_text"] == "₹8,001 a month each (rounded)"


def test_the_translation_can_show_that_it_is_for_all():
    c = call(THREE, FIRST | dict(price=24000, english="24000 for everyone"), dict(english="For all three"), lang="hi-IN")
    assert hear(c, "24000, पूरे ग्रुप का").move == "for_one"
    hear(c, "पूरे ग्रुप का")
    assert c.facts.price == 8000 and c.for_all(c.amount) == 24000


def test_the_users_own_price_is_turned_into_one_for_each():
    got = asyncio.run(draft(Pretend(), ASKED))
    assert (got["count"], got["budget"], got["budget_for_all"]) == (2, 1200, True), "shown as they typed it"
    b, _ = asyncio.run(finish(Pretend(), got | dict(limit=1500)))
    assert (b.count, b.budget, b.limit, b.per) == (2, 600, 750, "piece") and plan(b)["budget_text"] == "₹600 each" and "each" in plan(b)["bargain_text"]
    b, _ = asyncio.run(finish(Pretend(), {k: v for k, v in got.items() if k not in ("count", "budget_for_all")}))
    assert (b.count, b.budget, b.per) == (None, 1200, "job"), "as before, without a count"


@pytest.mark.parametrize("about", ["They can go to 750", "They can go to 1500"])
def test_the_private_limit_stays_private_for_one_and_for_all(about):
    got = asyncio.run(draft(Pretend(), ASKED)) | dict(limit=1500, about=about)
    b, left_out = asyncio.run(finish(Pretend(), got))
    assert not b.about and left_out
    with pytest.raises(NeedMore):
        asyncio.run(finish(Pretend(), got | dict(about="", questions=["Is " + about.split()[-1] + " fine?"])))


def test_an_own_quote_must_say_it_is_for_each():
    mine = dict(amount=1200, what="AC repair", covers="visit and gas refill included", date="")
    b = replace(TWO, own_quote=mine)
    assert as_quote(b) is None and to_mention(b) is None and "for all 2" in note(b)
    assert as_quote(replace(b, own_quote=mine | dict(covers="visit and gas refill included, each"))).amount == 1200


def test_the_practice_owner_knows_the_amounts_are_for_one():
    p = PracticePlace(Place("p1", "A", "en-IN"), "v", "a PG", 8000, 7000, "month", count=3).prompt()
    assert "8000 a month for one" in p and "for 3" in p and "for one" not in PracticePlace(Place("p1", "A", "en-IN"), "v", "a PG", 8000, 7000, "month").prompt()


def test_lines_exist_where_the_words_are_known():
    assert {g for g in LINES if "group" in LINES[g]} == {g for g in LINES if "for_one" in LINES[g]} == set(group.EACH) == {"hi-IN", "te-IN", "en-IN"}


@pytest.mark.parametrize("want, n, left", [("Service of 2 split ACs", 2, "Service of split ACs"), ("Two blouses", 2, "blouses"), ("PG room for 3 of us", 3, "PG room"), ("PG room for 3 friends in Ameerpet", 3, "PG room in Ameerpet"), ("2 ton AC repair", 2, "2 ton AC repair"), ("AC repair", 2, "AC repair")])
def test_the_number_has_its_own_place_in_the_sentence(want, n, left):
    assert group.without_count(want, n) == left


def test_a_number_the_translation_would_lose_is_said_anyway():
    words = WORDS | dict(want_in=dict(hi="blouse की सिलाई", te="blouse కుట్టడం"))
    b, _ = asyncio.run(finish(Pretend(words), asyncio.run(draft(Pretend(), ASKED))))
    assert "2 हैं" in plan(b)["opening"]["hi-IN"] and "2 of them" in plan(b)["opening"]["en-IN"] and b.need.count("2") == 1


def test_the_price_is_named_without_each_when_we_ask_which_it_is():
    c = call(TWO, dict(available="yes", price=3600, english="x"))
    assert hear(c, "Yes, total 3600").text.endswith("₹3,600, is that for one, or for all 2?")


@pytest.mark.parametrize("when, about, kept", [("a month", "They need it for 3 of us.", ("", "")), ("from 5 January", "They are students.", ("from 5 January", "They are students."))])
def test_a_month_is_not_a_day_and_the_number_is_not_told_twice(when, about, kept):
    class Model:
        async def chat(self, *_, **__):
            import json
            return json.dumps(DRAFT | dict(want="PG room", kind="thing", per="month", when=when, about=about))
    got = asyncio.run(draft(Model(), "PG for 3 of us, 8000 a month, students, from 5 January"))
    assert (got["when"], got["about"]) == kept and got["count"] == 3


def test_the_caller_never_says_us():
    got = asyncio.run(draft(Pretend(), ASKED)) | dict(want="PG room for 3 of us", count=3, per="month", kind="thing", when="", budget=None, budget_for_all=False)
    b, _ = asyncio.run(finish(Pretend(WORDS | dict(want_in=dict(hi="PG room", te="PG room"), when_in=dict(hi="", te=""))), got))
    said = plan(b)["opening"]
    assert "for 3 people" in said["en-IN"] and " us" not in said["en-IN"] and "3 మందికి" in said["te-IN"] and " us" not in b.told
