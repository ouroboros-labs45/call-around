"""The place answers our question with one of its own. That is never written down as the answer."""
from dataclasses import replace

import pytest

from caller.agent import Question
from caller.asked_back import is_theirs, only_asks
from caller.examples import PG
from caller.lines import COME_AND_SEE
from tests.test_bargaining import hear, pg

VISIT = Question("Visit time", "text", COME_AND_SEE)
QUESTIONS = dict(questions=[VISIT, PG.brief.questions[0]])


@pytest.mark.parametrize("words", [
    "When do you want to come?", "When do you want to come", "So, what time will you come?", "Do you want to see it today?", "Yes, but when will you come?", "Which day",
    "आप कब आना चाहते हैं?", "कब आओगे", "जी, कितने बजे आना है", "किसके लिए चाहिए?", "మీరు ఎప్పుడు వస్తారు?", "ఎప్పుడు రావాలి అనుకుంటున్నారు", "ఏ రోజు వస్తారు", "You will come tomorrow, no?", "आप कब आओगे ना?", "आप आओगे ना?", "మీరు వస్తారు కదా?",
])
def test_only_a_question(words):
    assert only_asks(words)


@pytest.mark.parametrize("words", [
    "Any day after 5", "Come tomorrow, okay?", "5 pm, okay?", "Is 5 pm fine?", "Whenever you like", "When you want", "Come when you are free", "Anytime. When do you want to come?",
    "Deposit? 5000.", "कभी भी आ जाओ", "जब चाहो आ जाओ", "कल आ जाओ, ठीक है?", "कितने बजे भी आओ", "ఎప్పుడైనా రావచ్చు", "ఎప్పుడు కావాలంటే అప్పుడు రండి", "సాయంత్రం రండి", "ఎన్ని గంటలకైనా రండి", "Yes", "", "हाँ, सब शामिल है ना?", "Sab included hai na?", "అన్నీ కలిపే కదా?", "Any day is fine, right?", "शाम को ठीक है ना?", "సాయంత్రం కదా?",
])
def test_an_answer_stays_an_answer(words):
    assert not only_asks(words)


@pytest.mark.parametrize("answer, words, english, theirs", [
    ("when you want to come", "Deposit is 5000. When do you want to come?", None, True),
    ("asks when they want to come", "Deposit is 5000. When do you want to come?", None, True),
    ("When do you want to come?", "Come and see. When do you want to come?", None, True),
    ("tomorrow", "Tomorrow. When do you want to come?", None, False),
    ("when you want to come", "डिपॉज़िट 5000। आप कब आना चाहते हैं?", "Deposit is 5000. When do you want to come?", True),
    ("evening", "शाम को। आप कब आओगे?", "In the evening. When will you come?", False),
    ("5 pm", "5 pm, okay?", None, False),
])
def test_the_notes_took_the_question_for_the_answer(answer, words, english, theirs):
    assert is_theirs(answer, words, english) is theirs


@pytest.mark.parametrize("lang, words, english, answer", [
    ("en-IN", "When do you want to come?", None, "When do you want to come?"),
    ("en-IN", "When do you want to come?", None, "when they want to come"),
    ("hi-IN", "आप कब आना चाहते हैं?", "When do you want to come?", "आप कब आना चाहते हैं"),
    ("te-IN", "మీరు ఎప్పుడు వస్తారు?", "When will you come?", "when will you come"),
])
def test_it_is_not_stored_and_we_ask_once_more(lang, words, english, answer):
    c = pg(dict(available="yes", price=7400, item_1="included", english="Yes, 7400 with food"), dict(answer_1=answer, english=english), dict(answer_1="after 5 pm", answer_2="5000", english="After 5 pm. Deposit 5000"), lang=lang, **QUESTIONS)
    del c.asked["everyday"]                 # not over yet
    say = hear(c, {"en-IN": "Yes, 7400 with food", "hi-IN": "हाँ, 7400 खाने के साथ", "te-IN": "అవును, భోజనంతో 7400"}[lang])
    assert "ask:Visit time" in c._open_line()["moves"], say.move
    hear(c, words)
    assert "Visit time" not in c.facts.answers
    assert "ask:Visit time" in c._open_line()["moves"]
    hear(c, "After 5 pm. Deposit 5000")
    assert c.facts.answers["Visit time"] == "after 5 pm"


def test_a_question_about_water_does_not_settle_the_water():
    c = pg(dict(available="yes", price=7400, item_1="included"), dict(usual_1="included", usual_2="included", item_1="included"), ready=False)
    hear(c, "7400 with food")
    hear(c, "Do you need hot water?")
    assert set(c.facts.usual.values()) == {None}


EVERYDAY = dict(questions=[*PG.brief.questions, VISIT])          # deposit, electricity, night timing, visit


def test_electricity_and_the_visit_come_before_the_bargaining():
    c = pg(dict(available="yes", price=9000), dict(item_1="included"), dict(answer_2="included", answer_4="after 5 pm"), ready=False, **EVERYDAY)
    assert hear(c, "9000").move == "covers"
    hear(c, "Yes, all included")
    assert c._open_line()["moves"] == ["ask:Electricity", "ask:Visit time"]
    assert hear(c, "Electricity is included. Come after 5 pm").move == "ask:Deposit"
    assert hear(c, "I will tell you").move == "ask:Deposit"
    assert hear(c, "I will tell you").move == "counter"


def test_what_they_told_us_already_is_not_asked():
    c = pg(dict(available="yes", price=9000, item_1="included", answer_2="included", answer_4="after 5 pm"), {}, ready=False, **EVERYDAY)
    hear(c, "9000 with food and electricity, come after 5 pm")
    assert hear(c, "Yes, all included").move == "ask:Deposit"
    assert hear(c, "I will tell you").move == "ask:Deposit"
    assert hear(c, "I will tell you").move == "counter"


def test_unanswered_questions_are_tried_before_bargaining():
    c = pg(dict(available="yes", price=9000, item_1="included"), *[{}] * 6, ready=False, **EVERYDAY)
    hear(c, "9000 with food"), hear(c, "Yes, all included")
    moves = [hear(c, "I will tell you").move for _ in range(4)]
    assert moves[0].startswith("ask:") and moves[1:] == ["ask:Deposit", "ask:Deposit", "counter"]


def test_their_wish_for_an_offer_comes_first():
    c = pg(dict(available="yes", price=9000, item_1="included"), {}, ready=False, **EVERYDAY)
    c.facts.usual = dict.fromkeys(c.facts.usual, "included")
    assert hear(c, "9000 with food. How much will you give?").move in ("counter", "climb")


@pytest.mark.parametrize("words", ["9000 with food. Quickly, I have other calls", "9000 with food, I am busy"])
def test_an_owner_in_a_hurry_hears_the_offer_first(words):
    c = pg(dict(available="yes", price=9000, item_1="included"), {}, ready=False, **EVERYDAY)
    c.facts.usual = dict.fromkeys(c.facts.usual, "included")
    assert hear(c, words).move == "counter"


def test_hindi_questions_ending_in_matra_plus_na_stay_questions():
    from caller.asked_back import only_asks
    assert only_asks("आज ही देना?") and only_asks("किराया हर महीना?")
    assert not only_asks("सब कुछ शामिल है ना?")
