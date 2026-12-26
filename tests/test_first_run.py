"""Faults seen in the first full search in the new app: a yes that was not noted, a garbled opening, a missing caption, the budget question, a question asked twice."""
import asyncio
import json
from dataclasses import replace

import pytest

from caller.agent import Call, Place
from caller.board import Board
from caller.brief import _again, _bare, _day, _one_script, _same_time, _question, draft, plan
from caller.examples import PG
from caller.haggle import known_words
from caller.lines import LANGUAGES, LINES, NEW
from caller.sounds import spelled_right
from tests.test_calls import Fake, hear
from tests.test_app import DRAFT, Pretend


def pg(*notes, lang="en-IN", place="a", **brief):
    c = Call(Fake(*notes), replace(PG.brief, questions=[], **brief), Place(place, "A PG", lang), Board(), practice=True)
    c.start()
    return c


def asked_covers(words, lang="en-IN", **note):
    c = pg(dict(available="yes", price=9000, english="It is 9000"), dict(note, english="x"), lang=lang)
    assert hear(c, "Yes, 9000").move == "covers"
    hear(c, words)
    return c.facts.usual


@pytest.mark.parametrize("words, lang", [
    ("Yes, all included.", "en-IN"), ("Yes, everything is included, no extra charges.", "en-IN"), ("Yes, yes, all included. Nothing extra.", "en-IN"), ("Yes.", "en-IN"),
    ("Yes, food is included. No other charges.", "en-IN"), ("Oh yes, everything is there! Shall I send a separate bill now?", "en-IN"), ("अरे हाँ भाई, सब कुछ है! अब क्या अलग से बिल भेजूँ?", "hi-IN"), ("Yes, all in that, there's no separate charge.", "en-IN"), ("Yes, food, electricity, water, cleaning, all included", "en-IN"),
    ("हाँ जी, सब इसी में है, अलग से कुछ नहीं।", "hi-IN"), ("हाँ, सब included है, और कोई charge नहीं", "hi-IN"), ("అవునండి, అన్నీ ఇందులోనే, వేరే ఛార్జీలు ఏమీ లేవు.", "te-IN")])
def test_a_clear_yes_covers_every_thing_we_named(words, lang):
    assert asked_covers(words, lang) == {"Electricity": "included", "Water": "included", "Cleaning": "included"}


@pytest.mark.parametrize("words, note, known", [
    ("Yes, all included, only electricity is separate.", dict(usual_1="extra"), ("extra", "included", "included")),
    ("Water is included.", dict(usual_2="included"), (None, "included", None)),
    ("Yes, water is included.", {}, (None, "included", None)),
    ("No, not all.", {}, (None, None, None)),
    ("Not everything, no.", {}, (None, None, None)),
    ("No, electricity is separate.", dict(usual_1="extra"), ("extra", None, None)),
    ("Yes, but some of it is extra.", {}, (None, None, None)),
    ("Maybe all, let me check.", {}, (None, None, None)),
    ("The gate closes at ten.", {}, (None, None, None))])
def test_and_only_those(words, note, known):
    assert tuple(asked_covers(words, **note).values()) == known


@pytest.mark.parametrize("want, must, when, area, bare", [
    ("a PG room with food from 5 January", ["food"], "from 5 January", "Ameerpet", "a PG room"), ("a PG room in Ameerpet with food", ["food"], "", "Ameerpet", "a PG room"),
    ("stitching of 2 blouses with lining by Friday", ["lining"], "by Friday", "Kondapur", "stitching of 2 blouses"), ("AC repair today", ["visit charge"], "today", "Kukatpally", "AC repair"),
    ("a 1 kg eggless chocolate cake for Sunday", [], "for Sunday", "Madhapur", "a 1 kg eggless chocolate cake"), ("a 2 BHK house shift from Gachibowli to Uppal", ["packing"], "", "Gachibowli", "a 2 BHK house shift from Gachibowli to Uppal"),
    ("a cake with foodie topper", ["food"], "", "", "a cake with foodie topper"), ("food", ["food"], "", "", "food")])
def test_the_thing_alone(want, must, when, area, bare):
    assert _bare(want, must, when, area) == bare


def test_the_day_has_its_own_place_in_every_language():
    b = replace(PG.brief, want_in=dict.fromkeys(LANGUAGES, "PG room"), area_in=dict.fromkeys(LANGUAGES, "Ameerpet"), when="from 5 January", when_in=dict.fromkeys(LANGUAGES, "5 January"), first_ask={}, questions=[], must_include=[])
    for lang in LANGUAGES:
        for practice in (True, False):
            first = Call(Fake(), b, Place("a", "A PG", lang), Board(), practice=practice).start().text
            assert first.count("5 January") == 1 and first.index("PG room") < first.index(", 5 January"), first
        assert all("{when}" in LINES[lang][k] for k in ("open", "open_practice", "available"))
        without = Call(Fake(), replace(b, when="", when_in={}), Place("a", "A PG", lang), Board(), practice=True).start().text
        assert ", ," not in without and " ." not in without and "{" not in without and ", ." not in without
    assert plan(b)["opening"]["en-IN"] == "Hi, I'm looking for PG room in Ameerpet, from 5 January. Do you have one?".replace("from 5", "5")


def test_a_caption_is_asked_for_again_and_never_left_out_silently():
    c = pg(dict(available="yes", price=7000), lang="hi-IN")
    c.client.caption = "7000, done."
    hear(c, "7000 डन है")
    assert c.history[1]["en"] == "7000, done."
    c = pg(dict(available="yes", price=7000), lang="hi-IN")
    c.client.caption = "8000, done."                    # another number: worse than none
    hear(c, "7000 डन है")
    assert "en" not in c.history[1] and c.history[1]["untranslated"]


@pytest.mark.parametrize("words, english, lang", [("What is your budget?", None, "en-IN"), ("How much are you looking to pay?", None, "en-IN"), ("आपका बजट क्या है?", "What is your budget?", "hi-IN"),
                                                  ("కితనే?", "What is your budget?", "te-IN")])
def test_asked_for_the_budget_she_says_her_offer_and_never_the_limit(words, english, lang):
    note = dict(asked_us_something=True, english=english)
    for place in "abcd":                                   # every style
        c = pg(dict(available="yes", english="x"), note, note, lang=lang, place=place)
        assert hear(c, "Yes, there is one").move == "price"
        first = hear(c, words)
        assert LINES[lang]["you_first"] in first.text and first.move == "price"
        second = hear(c, words)
        assert second.move == "counter" and "5,500" in second.text                    # 7500 is the target, 8000 the limit
        for say in (first, second):
            assert "7,500" not in say.text and "8,000" not in say.text and LINES[lang]["dont_know"] not in say.text
        c = pg(dict(available="yes", price=9000, item_1="included", english="x"), dict(note), dict(item_1="included", english="Food is in it"), *[dict(note) for _ in range(3)], lang=lang, place=place)
        c.facts.usual = dict.fromkeys(c.facts.usual, "included")
        offer = hear(c, "9000")
        assert offer.move == "item:food"
        offer = hear(c, words)                              # before we know what the price covers: it could cost more, so no amount of ours
        assert offer.move == "item:food" and "₹" not in offer.text, offer
        hear(c, "food included")
        again = hear(c, words)
        assert again.move == "counter" and f"{c.offer:,}" in again.text and LINES[lang]["dont_know"] not in again.text and not c.unanswered


def test_the_same_question_is_not_asked_twice():
    assert _again("What about night timing?", ["What are the night timings?"]) and _again("What is the night curfew?", ["What about night timing?"]) and _again("How much is the deposit?", ["What about the security deposit?"])
    assert not _again("What about parking?", ["What are the night timings?"]) and not _again("How long is the warranty?", ["How long will it take?"])

    class Model(Pretend):
        async def chat(self, messages, schema=None, **_):
            return json.dumps(DRAFT | dict(want="a PG room with food", must=["food"], to_ask=["night timing", "deposit"], questions=["What are the night timings?", "What is the deposit amount?", "Is there parking?"]))
    got = asyncio.run(draft(Model(), "PG room with food in Kondapur, ask night timing and deposit, by Friday, 1200"))
    assert got["questions"] == ["What are the night timings?", "What is the deposit amount?", "Is there parking?"] and got["want"] == "PG room"
    assert _question("night timing") == "What about night timing?"


def test_a_day_keeps_its_meaning():
    for lang in NEW:
        assert all("5 January" in _day(lang, w) and _day(lang, w) != w for w in ("from 5 January", "by 5 January", "for 5 January", "on 5 January"))
        assert len({_day(lang, w) for w in ("from Friday", "by Friday", "for Friday")}) == 3 and _day(lang, "today") and _day(lang, "after my exams") is None
    assert not _same_time({"en-IN": "for Sunday", "hi-IN": "Sunday से", "te-IN": "Sunday కి"}) and _same_time({"en-IN": "from 5 January", "hi-IN": "5 January से", "te-IN": "5 January నుంచి"})


def test_mixed_letters_and_a_wrong_vowel():
    assert _one_script("2 ब्लाउజుల stitching", "te") == "2 బ్లాఉజుల stitching" and _one_script("कोंडापुर", "te") == "कोंडापुर" and _one_script("AC repair", "hi") == "AC repair"
    assert spelled_right("Madhapur", "माधापुर") and not spelled_right("Madhapur", "मधुपुर")


def test_having_just_heard_that_it_is_an_ai_they_are_not_told_again():
    c = pg(dict(available="yes", asks_who_is_calling=True, english="x"), dict(price=9900, asks_who_is_calling=True, english="AI assistant? Strange. Look, 9900"), lang="hi-IN")
    assert "AI assistant" in hear(c, "मिल जाएगा। कौन बोल रहा है?").text
    assert "AI assistant" not in hear(c, "AI assistant? अजीब है। देखो, 9900 महीना है।").text
    c = pg(dict(available="yes", asks_who_is_calling=True, english="x"), dict(price=9900, asks_who_is_calling=True, english="x"))
    hear(c, "Yes. Who is this?")
    assert "AI assistant" in hear(c, "9900. Are you a robot?").text, "asked again, it is said again"


def test_an_answer_ends_like_a_sentence():
    c = pg(dict(available="yes", asked_us_something=True, our_answer="5 January से", our_answer_in_english="from 5 January", english="When?"), lang="hi-IN", when="from 5 January")
    say = hear(c, "मिल जाएगा। कब आना है?")
    assert say.text.startswith("5 January से। ") and say.english.startswith("From 5 January. ")


def test_common_things_are_said_in_words_people_use():
    assert known_words("visit charge")["hi-IN"] == "विज़िट चार्ज" and known_words("The visit charge")["ta-IN"] and known_words("food")["te-IN"] == "భోజనం" and known_words("lining") == {}


def test_asked_for_the_address_she_does_not_speak_of_booking():
    c = pg(dict(available="yes", wants_booking_or_advance=True, asked_us_something=True, english="Okay, I will. Send the address."), lang="hi-IN")
    say = hear(c, "ठीक है, कर दूँगा। पता भेज दो।")
    assert LINES["hi-IN"]["no_address"] in say.text and LINES["hi-IN"]["no_booking"] not in say.text


def test_with_the_visit_charge_is_not_an_extra():
    from caller.examples import AC
    def ac(words, **note):
        c = Call(Fake(dict(available="yes", price=2100, english="x", **note)), replace(AC.brief, questions=[], must_include=AC.brief.must_include[:1]), Place("a", "AC", "hi-IN"), Board(), practice=True)
        c.start()
        hear(c, words)
        return c.facts.covers["visit"].state
    assert ac("Total 2100 लगेगा, visit charge के साथ।", item_1="extra") == "included"
    assert ac("2100, visit charge अलग से।", item_1="extra") == "extra"


def test_a_lower_price_beside_a_yes_and_no_other_charges():
    c = pg(dict(available="yes", price=8500, item_1="included", english="8500"), dict(price=8000, english="Yes, all together. I will do it for 8000. No other charges."), lang="te-IN")
    assert hear(c, "నెలకి 8500, food included").move == "covers"
    hear(c, "అవునండి, అన్నీ కలిపే! సరే, మీ కోసం 8000 కి చేస్తాను. ఇక వేరే charges ఏమీ ఉండవు.")
    assert c.amount == 8000 and not c.muddled


def repairs(*notes, lang="hi-IN"):
    from caller.examples import AC
    c = Call(Fake(dict(available="yes", price=2100, item_1="extra", item_1_cost=300, english="x"), *notes), replace(AC.brief, questions=[], must_include=AC.brief.must_include[:1]), Place("b", "AC", lang), Board(), practice=True)
    c.start()
    hear(c, "Repair का 2100 लगेगा, और 300 visit charge अलग से।")
    assert c.amount == 2400
    return c


@pytest.mark.parametrize("note", [dict(price=2200, item_1="extra"), dict(price=2200, item_1="extra", item_1_cost=300), dict(price=2200), dict(total=2200)])
def test_one_price_for_everything_is_the_whole_price(note):
    c = repairs(dict(note, english="No, very little. Give 2200 for everything together."))
    hear(c, "नहीं, बहुत कम है। 2200 दे दो सब मिलाकर, हो जाएगा।")
    assert c.amount == 2200 and c.facts.covers["visit"].state == "included"


def test_a_number_against_our_sum_is_the_whole_price():
    c = repairs(dict(price=2200, english="Give 2200"), dict(price=2200, english="No, I am saying 2200"))
    c._say("went_up", amount=2500)
    c.facts.price = 2200
    hear(c, "अरे नहीं, 2200 बोल रहा हूँ")
    assert c.amount == 2200


def test_no_visit_charge_means_it_is_in_the_price():
    c = repairs(dict(item_1="none", english="There is no visit charge"))
    c.facts.covers["visit"].state = None
    c.facts.covers["visit"].cost = None
    hear(c, "visit charge कुछ नहीं है")
    assert c.facts.covers["visit"].state == "included"


def test_a_deposit_with_a_remark_is_read_back():
    from caller.lines import detail_text
    assert [detail_text("en-IN", "Deposit", x) for x in ("16000, 2 months", "10000, refundable", "₹8,000", "7000 to 10000", "depends")] == ["deposit ₹16,000", "deposit ₹10,000", "deposit ₹8,000", None, None]


def test_an_answer_never_gives_their_own_words_back():
    c = pg(dict(available="yes", asked_us_something=True, our_answer="Single or sharing room", our_answer_in_english="Single or sharing room", english="Single or sharing?"), when="from 5 January")
    assert LINES["en-IN"]["dont_know"] in hear(c, "Yes. Single room or sharing?").text


def test_nothing_asked_nothing_unknown():
    c = pg(dict(available="yes", price=9000, asked_us_something=True, english="x"))
    assert LINES["en-IN"]["dont_know"] not in hear(c, "9000. You come and talk first, then we will see.").text


def test_a_budget_the_model_left_out_is_read_from_the_request():
    class Model(Pretend):
        async def chat(self, messages, schema=None, **_):
            return json.dumps(DRAFT | dict(budget=None, must=["visit charge"], questions=["Do you include the visit charge in the price?"]))
    of = lambda request: asyncio.run(draft(Model(), request))
    got = of("AC repair in Kukatpally today. Around ₹2,500, visit charge included.")
    assert got["budget"] == 2500 and got["questions"] == []
    assert of("AC repair in Kukatpally, about 5 km away")["budget"] is None and of("AC repair, ₹2,500 or ₹3,000")["budget"] is None


def test_a_late_fee_is_told_but_is_no_part_of_the_price():
    c = pg(dict(available="yes", price=7000, item_1="included", other_charges=[], english="x"), dict(other_charges=[dict(name="late fee", amount=None, per="unclear")], english="Come by 11:30, or there is a late fee"))
    c.facts.usual = dict.fromkeys(c.facts.usual, "included")
    hear(c, "7000 with food, nothing else")
    hear(c, "Come by 11:30, or there is a late fee")
    assert not c.facts.charges and c.facts.answers["Late fee"] == "only when it applies"


def test_low_enough_and_final_is_taken():
    c = pg(dict(available="yes", price=9000, item_1="included", english="x"), dict(price=7200, english="7200 for the last time"))
    c.facts.usual = dict.fromkeys(c.facts.usual, "included")
    assert hear(c, "9000 with food").move == "counter"
    assert hear(c, "Okay, 7200, for the last time").move == "confirm"


@pytest.mark.parametrize("words", ["January 5 నుంచి ఖాళీగానే ఉంది", "जनवरी 5 से खाली है", "It is free from January 5", "5 मार्च से", "from the 5 December", "జనవరి 5 నుంచి"])
def test_a_date_is_never_a_price(words):
    from caller.spoken import in_full
    assert in_full(words, 7500) == words


def test_our_own_amount_or_another_quality_beside_a_new_price():
    c = pg(dict(available="yes", price=9600, item_1="included", english="x"), dict(price=9000, english="For 5500 you get tea and snacks these days. Give 9000."), dict(price=8800, english="My quality is different. 8800."), lang="hi-IN")
    c.facts.usual = dict.fromkeys(c.facts.usual, "included")
    assert hear(c, "9600, खाना included").move == "counter"
    say = hear(c, "5500 में तो आजकल चाय-नाश्ता आता है। 9000 दे दो।")
    assert c.amount == 9000 and say.move != "all_in"
    say = hear(c, "मेरी quality अलग है। चलो, 8800 दे देना।")
    assert c.amount == 8800 and say.move != "all_in"


@pytest.mark.parametrize("words, lang, yes", [("సరే అండి, కానీ మీ AC ఏ కంపెనీది?", "te-IN", True), ("ठीक है, कब आओगे?", "hi-IN", True), ("Okay, when will they come?", "en-IN", True), ("Okay, come and talk first, then we will see", "en-IN", False),
                                              ("ठीक है, देखते हैं", "hi-IN", False), ("Okay, but that is too low", "en-IN", False), ("ठीक है, रहने दो", "hi-IN", False)])
def test_okay_with_a_question_is_a_yes_to_our_offer(words, lang, yes):
    c = pg(dict(available="yes", price=9000, item_1="included", english="x"), dict(english="x"), lang=lang)
    c.facts.usual = dict.fromkeys(c.facts.usual, "included")
    c.brief = replace(c.brief, budget=7500)
    assert hear(c, "9000, food included").move == "counter"
    say = hear(c, words)
    assert (say.move == "confirm" and c.amount == 5500) if yes else (c.amount == 9000 and say.move != "confirm")


@pytest.mark.parametrize("ask, per, more", [("How much is the deposit?", "month", True), ("What is the security deposit?", "month", True), ("How much is the deposit?", "job", False),
                                            ("When do I get the deposit back?", "month", False), ("How many months of deposit?", "month", False), ("What about parking?", "month", False)])
def test_the_deposit_is_asked_with_what_is_usual(ask, per, more):
    from caller.agent import Question
    from caller.brief import _expecting
    q = _expecting(Question("Deposit", "amount", {"en-IN": ask, "hi-IN": "Deposit?"}), per)
    assert ("Not more than a month" in q.ask["en-IN"]) == ("किराए से ज़्यादा" in q.ask["hi-IN"]) == more and q.ask["en-IN"].startswith(ask)


@pytest.mark.parametrize("words, note, kept", [("Yes", "1 month", None), ("Yes, right", "not more than 1 month", None), ("Yes, 8500", "8500", "8500"), ("No, 2 months", "2 months", "2 months"), ("One month, yes", "1 month", "1 month")])
def test_what_we_expect_of_the_deposit_is_never_written_down_as_their_answer(words, note, kept):
    from caller.examples import PG
    from tests.test_calls import Fake, hear, settled
    c = settled(Call(Fake(dict(available="yes", price=7000, item_1="included"), dict(answer_1=note)), replace(PG.brief, limit=None, bargain=False), Place("a", "A PG", "en-IN"), Board(), practice=True))
    c.start()
    assert "Not more than a month" in hear(c, "Yes, 7000 with food").text
    say = hear(c, words)
    assert c.facts.answers.get("Deposit") == kept and ("How much is the deposit" in say.text or kept)


@pytest.mark.parametrize("when, wrong, right", [("tomorrow", ("कल से", "రేపు నుంచి"), ("कल", "రేపు")), ("Today", ("आज से", "ఈరోజు"), ("आज", "ఈరోజు")), ("Sunday", ("रविवार से", "ఆదివారం నుంచి"), ("रविवार", "ఆదివారం")),
    ("from 5 January", ("5 January से", "5 January నుంచి"), ("5 January से", "5 January నుంచి")), ("by Friday", ("शुक्रवार तक", "శుక్రవారం లోపు"), ("शुक्रवार तक", "శుక్రవారం లోపు"))])
def test_a_day_is_said_as_it_was_given(when, wrong, right):
    from caller.brief import _when
    assert tuple(_when(when, k, w) for k, w in zip(("hi", "te"), wrong)) == right
