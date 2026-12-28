"""Offline tests for caller/trust.py. Prism is faked."""
import asyncio

from caller import trust
from caller.trust import NOT_SUPPORTED, NOT_SURE, SUPPORTED, check, code_check, decide, find_span

TIMING = [{"text": "हाँ,", "start": 0.1, "end": 0.3}, {"text": "8200", "start": 0.35, "end": 0.9},
          {"text": "पक्का", "start": 0.95, "end": 1.3}, {"text": "है।", "start": 1.3, "end": 1.5}]


class FakePrism:
    def __init__(self, probs):
        self.probs, self.calls = probs, 0

    async def decide(self, state, questions):
        self.calls += 1
        return {"said": {"probabilities": self.probs}}


def run(coro):
    return asyncio.run(coro)


def test_span_finds_the_amount_even_across_words():
    assert find_span(8200, TIMING) == (0.35, 0.9)
    t = [{"text": "साढ़े", "start": 1.0, "end": 1.2}, {"text": "7", "start": 1.2, "end": 1.4}, {"text": "हज़ार", "start": 1.4, "end": 1.8}]
    assert find_span(7500, t) == (1.0, 1.8)
    assert find_span(9000, TIMING) is None


def test_code_check_cases():
    assert code_check(8200, "हाँ, 8200 पक्का है।") == (None, [])
    assert code_check(7500, "हाँ, 8200 पक्का है।")[0] == "no"
    assert code_check(7000, "Rent from 7000, depends on the room")[0] == "unsure"
    assert code_check(7000, "Come from Monday, rent is 7000")[0] is None       # 'from' not before an amount
    assert code_check(8000, "7 से 8 हज़ार तक")[0] == "unsure"
    assert code_check(7500, "around 7500 only")[0] == "unsure"
    assert code_check(7500, "7500 ok", later=["sorry, it is 8500 now"])[0] == "unsure"
    assert code_check(7500, "7500 ok", later=["deposit is 7500, yes 7500"])[0] is None
    q = "So ₹7,500 a month with food, is that fixed?"
    assert code_check(7500, "Yes, fixed.", question=q)[0] is None
    assert code_check(7500, "Yeah, around that, come and see.", question=q)[0] == "unsure"
    assert code_check(8000, "Seven to eight thousand, depends.")[0] == "unsure"
    assert code_check(7500, "Yes, 8000 fixed.", question=q)[0] == "no"
    assert code_check(7500, "Yes, fixed.", question="Budget 7000, you said 7500?")[0] == "no"
    assert code_check(7500, "Yes, fixed.", later=["no wait, 8000"], question=q)[0] == "unsure"


def test_hindi_and_telugu_word_ranges_with_vowel_signs_are_flagged():
    assert code_check(3000, "दो से 3 हजार")[0] == "unsure"
    assert code_check(6000, "ఐదు నుంచి 6 వేలు")[0] == "unsure"


def test_prism_never_lifts_a_code_no():
    assert decide({"yes": 0.99, "no": 0.01, "hedged": 0.0}, "no") == (NOT_SUPPORTED, 0.99)
    assert decide({"yes": 0.99, "no": 0.01, "hedged": 0.0}, "unsure")[0] == NOT_SURE
    assert decide({"yes": 0.9, "no": 0.05, "hedged": 0.05}, None)[0] == SUPPORTED
    assert decide({"yes": 0.6, "no": 0.2, "hedged": 0.2}, None)[0] == NOT_SURE
    assert decide({"yes": 0.1, "no": 0.8, "hedged": 0.1}, None)[0] == NOT_SUPPORTED


def test_check_skips_prism_when_code_says_no_and_keeps_the_clip():
    fake = FakePrism({"yes": 0.99, "no": 0.0, "hedged": 0.01})
    c = run(check(fake, "rent is 7500 a month", 7500, "किराया?", "हाँ, 8200 पक्का है।", TIMING, "lake-06-owner.wav"))
    assert c.verdict == NOT_SUPPORTED and fake.calls == 0
    c = run(check(fake, "rent is 8200 a month", 8200, "पक्का?", "हाँ, 8200 पक्का है।", TIMING, "lake-06-owner.wav"))
    assert c.verdict == SUPPORTED and (c.start, c.end, c.clip) == (0.35, 0.9, "lake-06-owner.wav") and fake.calls == 1


def test_final_yes_with_dont_ask_more_is_allowed_and_hedges_are_blocked():
    from caller import agent, trust

    for text in (
        "हाँ, final है। अब और मत पूछना।",
        "हाँ, पक्का है। अब और मोलभाव मत करो।",
        "हाँ, ठीक है, फाइनल। नमस्ते।",
        "అవునండి, ఫైనల్. ఇంకా అడగకండి.",
        "అవునండి, పక్కా. అంతే.",
        "Yes, it is final. Don't ask anything more.",
        "Yes, fixed. That's all, thank you.",
    ):
        assert trust.not_a_yes(text) is None, text
        assert not agent.NOT_SURE_YET.search(text), text

    for text in (
        "First you come and see the room, then we will talk and see.",
        "maybe",
        "We will see.",
        "Don't tell anyone yet, I will confirm.",
    ):
        assert trust.not_a_yes(text) == "not sure", text

    assert agent.NOT_SURE_YET.search("मालिक से पूछ कर बताऊँगा।")
    assert agent.NOT_SURE_YET.search("पूछना पड़ेगा।")


def test_a_time_or_a_deposit_beside_a_yes_is_not_another_price():
    asked = "So that's ₹5,500 a month, including food. Right?"
    for said in ("సరే అండి, డీల్ ఫిక్స్! మీరు 4 PM నుండి 7 PM మధ్యలో వచ్చి చూడండి.", "हाँ, पक्का। बस 2000 deposit अलग से देना होगा।",
                 "Yes, fixed. Come after 6 PM.", "Yes, done. 5000 deposit."):
        assert trust.code_check(5500, said, question=asked)[0] is None, said
    for said in ("Yes, but 6500.", "Yes, fixed, plus 500 for maintenance.", "Yes, deposit 5000 and rent 6500.", "हाँ पक्का, food 500 अलग",
                 "First come at 4 PM and see, then we will talk.", "No, 2000 deposit first."):
        assert trust.code_check(5500, said, question=asked)[0] is not None, said
