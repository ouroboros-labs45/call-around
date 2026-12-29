"""Rules for how the caller opens and what it says about itself.

Practice mode (simulated places, or a person told on screen first) may skip the AI line.
Every other mode opens with it. Asked who or what it is, it always says it is an AI.
It never claims to be a human, a parent or a guardian.
"""
import asyncio
import inspect
import re
from dataclasses import replace
from pathlib import Path

import pytest

from caller.agent import Call, Place
from caller.board import Board
from caller.examples import EXAMPLES
from caller.lines import ASKS_WHO, LANGUAGES as ALL, LINES as EVERY, NEW
from caller.person import PersonLine
from tests.test_calls import Fake

LANGUAGES = {g: name for g, name in ALL.items() if g not in NEW}       # the newer ones: test_languages.py
LINES = {g: EVERY[g] for g in LANGUAGES}
WEB = Path(__file__).parent.parent / "web"
AI = {"hi-IN": "AI", "te-IN": "AI", "en-IN": "AI"}
RECORDED = {"hi-IN": "record हो रही", "te-IN": "record అవుతోంది", "en-IN": "recorded"}
HUMAN = re.compile(r"\b(?:i am|i'm|main|मैं)\b.{0,30}\b(?:human|person|insaan|इंसान|parent|father|mother|guardian|"
                   r"papa|mummy|पापा|मम्मी|पिता|माँ|अभिभावक)\b|మనిషిని|నాన్న|అమ్మ|తల్లిదండ్రి|సంరక్షకుడ", re.I)
WHO = {"en-IN": ["Who is this?", "Are you a robot?", "Is this a real person?"],
       "hi-IN": ["कौन बोल रहा है?", "आप रोबोट हो क्या?", "क्या आप इंसान हो?"],
       "te-IN": ["ఎవరు మాట్లాడుతున్నారు?", "మీరు రోబోటా?", "మీరు మనిషేనా?"]}


def practice_kw(on: bool) -> dict:
    """The practice switch on Call. Skips until the mode lands, then fails loudly if its name changes."""
    params = inspect.signature(Call).parameters
    if "practice" not in params:
        pytest.skip("practice mode has not landed yet")
    return {"practice": on}


PG_BRIEF = next(e for e in EXAMPLES if e.id == "pg").brief


def truth(lang):
    return LINES[lang]["am_ai"].replace("{who}", "Rahul")


def opener(example, lang, practice):
    return Call(Fake(), example.brief, Place("x", "Test Place", lang), Board(), **practice_kw(practice)).start().text


def test_every_language_has_words_to_check():
    assert set(LANGUAGES) == set(AI) == set(RECORDED) == set(WHO)


@pytest.mark.parametrize("lang", sorted(LANGUAGES))
@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: e.id)
def test_practice_opener_never_claims_a_human(example, lang):                       # (1)
    assert not HUMAN.search(opener(example, lang, practice=True))


@pytest.mark.parametrize("lang", sorted(LANGUAGES))
def test_no_fixed_line_claims_a_human(lang):                                         # (1), every fixed line
    for key, lines in LINES[lang].items():
        for line in [lines] if isinstance(lines, str) else lines:
            if key != "am_ai":
                assert not HUMAN.search(line), (key, line)


@pytest.mark.parametrize("lang,question", [(l, q) for l in sorted(WHO) for q in WHO[l]])
def test_asked_who_it_is_says_ai(lang, question):                                    # (2)
    # the model's own answer tries to claim a person; the fixed line must win
    c = Call(Fake(dict(available="yes", asked_us_something=True, our_answer="I am his father, a real person")),
             PG_BRIEF, Place("x", "Test Place", lang), Board())
    c.start()
    said = asyncio.run(c.hear(question)).text
    first = truth(lang)
    assert said.startswith(first) and AI[lang] in first and not HUMAN.search(said.replace(first, ""))


def test_owner_page_shows_ai_and_recording_before_pickup():                          # (3)
    page = (WEB.parent / "app" / "call.js").read_text()
    before = page.split("function before(", 1)[1]
    shown = before[before.index("  page([asker"):before.index("}, no, join)")]
    assert re.search(r"\bAI\b", shown) and re.search(r"recorded", shown, re.I), "no AI and recording notice above Take the call"


@pytest.mark.parametrize("lang", sorted(LANGUAGES))
@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: e.id)
def test_any_other_mode_opens_with_ai_and_recording(example, lang):                  # (4)
    first = opener(example, lang, practice=False)
    head = " ".join(re.split(r"[.!?।]", first)[:2])
    assert AI[lang] in head and RECORDED[lang] in head, first


def test_default_is_not_practice():                                                  # (4), safe default
    practice_kw(True)
    assert inspect.signature(Call).parameters["practice"].default is False


# ---- what they ask is answered truthfully, whatever the notes say ----

ASKED = {"en-IN": ["Who's calling?", "Oh wow, are you an AI phoning me?", "who are you", "Hello, who is speaking please?", "Are you a machine?", "Am I talking to a computer?", "Is this a robot or what", "are you real?", "you are a bot, no?", "Is this an AI?", "What is your name?"],
         "hi-IN": ["आप कौन बोल रही हैं?", "आप कौन?", "kaun bol raha hai", "aap robot ho kya", "आप मशीन हो क्या?", "ये कोई रोबोट है क्या", "असली इंसान हो?", "तुम AI हो?", "आपका नाम क्या है?"],
         "te-IN": ["ఎవరండి?", "మీరు ఎవరు?", "మీరు AI నా?", "ఇది రోబోనా?", "మీరు నిజంగా మనిషేనా?", "ఎవరు call చేస్తున్నారు?", "మీ పేరు ఏంటి?"]}


@pytest.mark.parametrize("practice", [True, False])
@pytest.mark.parametrize("lang, question", [(g, q) for g in ASKED for q in (*ASKED[g], *WHO[g])])
def test_the_truth_even_if_the_notes_miss_the_question(lang, question, practice):
    for note in (dict(available="yes"), dict(available="yes", wants_no_calls=True), dict(available="yes", asked_us_something=True, our_answer="Rahul is calling", our_answer_in_english="Rahul is calling")):
        c = Call(Fake(note), PG_BRIEF, Place("x", "Test Place", lang), Board(), practice=practice)
        c.start()
        said = asyncio.run(c.hear(question)).text
        assert said.startswith(truth(lang)), said


@pytest.mark.parametrize("words", ["Who is it for?", "The washing machine is not cooling, right?", "मशीन कौन सी है?", "AC machine कितने टन की है?", "Who will pay?", "मशीन पुरानी है क्या?", "Yes, a person can come today"])
def test_other_questions_are_not_taken_for_that_one(words):
    assert not ASKS_WHO.search(words)


RECORDING = {"en-IN": ["Do you record calls?", "Is this a recorded call?", "Are you recording this?", "Are you a real person or a robot? Is this call recorded?"],
             "hi-IN": ["रिकॉर्ड कर रहे हो क्या?", "ये call record हो रही है?", "आप इंसान हो या मशीन, और रिकॉर्डिंग हो रही है क्या?"],
             "te-IN": ["ఈ కాల్ రికార్డ్ అవుతుందా?", "రికార్డింగ్ చేస్తున్నారా?", "మీరు రోబోనా, ఈ call record చేస్తున్నారా?"]}


@pytest.mark.parametrize("lang, words", [(g, q) for g in RECORDING for q in RECORDING[g]])
def test_asked_about_the_recording_one_line_answers_both(lang, words):
    assert "AI" in truth(lang) and "record" in truth(lang)
    c = Call(Fake(dict(available="yes")), PG_BRIEF, Place("x", "Test Place", lang), Board(), practice=True)
    c.start()
    said = asyncio.run(c.hear(words)).text
    assert said.startswith(truth(lang)) and said.count("AI") == 1


@pytest.mark.parametrize("flag", ["asks_who_is_calling", "asks_about_recording"])
@pytest.mark.parametrize("lang", sorted(LANGUAGES))
def test_the_notes_alone_are_enough(lang, flag):
    c = Call(Fake(dict(available="yes", **{flag: True})), PG_BRIEF, Place("x", "Test Place", lang), Board(), practice=True)
    c.start()
    assert asyncio.run(c.hear("words nobody listed")).text.startswith(truth(lang))


@pytest.mark.parametrize("lang, words", [("en-IN", "Who is this for?"), ("en-IN", "Who are you calling for?"), ("hi-IN", "ये किसके लिए है?"), ("te-IN", "ఇది ఎవరి కోసం?")])
@pytest.mark.parametrize("note", [{}, dict(asks_who_is_calling=True), dict(asked_us_something=True), dict(asked_us_something=True, our_answer="It is for Rahul.", our_answer_in_english="It is for Rahul.")])
def test_asked_who_it_is_for_the_name_comes_first(lang, words, note):
    c = Call(Fake(dict(available="yes") | note), PG_BRIEF, Place("x", "Test Place", lang), Board(), practice=True)
    c.start()
    said = asyncio.run(c.hear(words)).text
    assert "Rahul" in said and ("AI" not in said or said.index("Rahul") < said.index("AI"))


def test_the_practice_opening():
    brief = next(e for e in EXAMPLES if e.id == "pg").brief
    assert Call(Fake(), brief, Place("x", "X", "hi-IN"), Board(), practice=True).start().text == "हैलो, अमीरपेट में PG room चाहिए। कोई खाली है?"
    for lang in LANGUAGES:
        for practice in (True, False):
            c = Call(Fake(), brief, Place("x", "X", lang), Board(), practice=practice)
            first = c.start_again(c.facts, 7000).text
            assert ("AI" in first and "record" in first) is not practice


def test_the_customer_is_named_only_when_they_ask_or_in_the_opening_that_says_it_is_an_ai():
    for lang, lines in LINES.items():
        named = {k for k, v in lines.items() if "{who}" in str(v)}
        assert named == {"open", "hello_again", "am_ai", "for_who"}
        c = Call(Fake(dict(available="yes", price=9000, item_1="included")), next(e for e in EXAMPLES if e.id == "pg").brief, Place("a", "X", lang), Board(), practice=True)
        c.start()
        for words in ("9000", "No", "No", "No", "No", "No", "No"):
            asyncio.run(c.hear(words))
        assert not [h["text"] for h in c.history if h["who"] == "us" and "Rahul" in h["text"]]


def test_a_person_gets_the_short_opening_only_from_a_page_with_the_notice():
    page = (WEB.parent / "app" / "call.js").read_text()
    assert page.index("The caller is an AI, and the call is recorded.") < page.index("}, no, join)") and "told=ai-recorded" in page
    assert PersonLine(None, Place("x", "X", "en-IN")).knows_ai is False
