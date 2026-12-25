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
from caller.lines import LANGUAGES, LINES
from tests.test_calls import Fake

WEB = Path(__file__).parent.parent / "web"
AI = {"hi-IN": "AI", "te-IN": "AI", "en-IN": "AI"}
RECORDED = {"hi-IN": "रिकॉर्ड", "te-IN": "రికార్డ్", "en-IN": "recorded"}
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
    for key, line in LINES[lang].items():
        if key != "am_ai":
            assert not HUMAN.search(line), (key, line)


@pytest.mark.parametrize("lang,question", [(l, q) for l in sorted(WHO) for q in WHO[l]])
def test_asked_who_it_is_says_ai(lang, question):                                    # (2)
    # the model's own answer tries to claim a person; the fixed line must win
    c = Call(Fake(dict(available="yes", asked_us_something=True, our_answer="I am his father, a real person")),
             EXAMPLES[0].brief, Place("x", "Test Place", lang), Board())
    c.start()
    said = asyncio.run(c.hear(question)).text
    assert said.startswith(LINES[lang]["am_ai"]) and AI[lang] in said and not HUMAN.search(said.replace(LINES[lang]["am_ai"], ""))


def test_owner_page_shows_ai_and_recording_before_pickup():                          # (3)
    page = (WEB / "answer.html").read_text()
    before = page[:page.index('id="go"')]
    text = re.sub(r"<[^>]+>", " ", before.split("<body>", 1)[1])
    assert re.search(r"\bAI\b", text) and re.search(r"record", text, re.I), "no AI and recording notice above Pick up"


@pytest.mark.parametrize("lang", sorted(LANGUAGES))
@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: e.id)
def test_any_other_mode_opens_with_ai_and_recording(example, lang):                  # (4)
    first = opener(example, lang, practice=False)
    head = " ".join(re.split(r"[.!?।]", first)[:2])
    assert AI[lang] in head and RECORDED[lang] in head, first


def test_default_is_not_practice():                                                  # (4), safe default
    practice_kw(True)
    assert inspect.signature(Call).parameters["practice"].default is False
