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
    "आप कब आना चाहते हैं?", "कब आओगे", "जी, कितने बजे आना है", "किसके लिए चाहिए?", "మీరు ఎప్పుడు వస్తారు?", "ఎప్పుడు రావాలి అనుకుంటున్నారు", "ఏ రోజు వస్తారు",
])
def test_only_a_question(words):
    assert only_asks(words)


@pytest.mark.parametrize("words", [
    "Any day after 5", "Come tomorrow, okay?", "5 pm, okay?", "Is 5 pm fine?", "Whenever you like", "When you want", "Come when you are free", "Anytime. When do you want to come?",
    "Deposit? 5000.", "कभी भी आ जाओ", "जब चाहो आ जाओ", "कल आ जाओ, ठीक है?", "कितने बजे भी आओ", "ఎప్పుడైనా రావచ్చు", "ఎప్పుడు కావాలంటే అప్పుడు రండి", "సాయంత్రం రండి", "ఎన్ని గంటలకైనా రండి", "Yes", "",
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
    c.stopped_haggling = True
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
