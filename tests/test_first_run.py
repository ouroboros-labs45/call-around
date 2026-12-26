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
    ("Yes, all in that, there's no separate charge.", "en-IN"), ("Yes, food, electricity, water, cleaning, all included", "en-IN"),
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
        offer = hear(c, words)                              # before we know what the price covers
        assert offer.move == "counter", offer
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
