"""Regression tests for no wrong yes (Call Around).

Uses whole fake calls through Call with a worst-case Fake client whose model
always reports firm=0.95 and agreed_to_our_amount=True.
"""
import asyncio
from dataclasses import replace

import pytest

from caller import brief, trust
from caller.agent import Call, Place
from caller.board import Board
from caller.examples import PG, repair
from caller.money import is_range, numbers
from caller.spoken import in_full
from caller.switch import Switch
from tests.test_calls import Fake, hear, settled


def _confirm_call(lang: str, amount: int, reply_notes: list[dict], *, kind: str = "pg"):
    """Start a fake call that reaches the `confirm` read-back for `amount`, ready for the owner's reply."""
    if kind == "geyser":
        b = replace(repair("geyser").brief, bargain=False, questions=[])
        first = dict(available="yes", price=amount, item_1="included", item_2="included", other_charges="none")
        opening_reply = {
            "te-IN": f"అవును, {amount} అవుతుంది, అన్నీ కలిపే.",
            "hi-IN": f"हाँ, {amount} रुपये लगेंगे, सब शामिल है।",
            "en-IN": f"Yes, {amount} rupees, everything included.",
        }[lang]
    else:
        b = replace(PG.brief, bargain=False, reason={}, limit=None, questions=[])
        first = dict(available="yes", price=amount, item_1="included", other_charges="none")
        opening_reply = {
            "te-IN": f"అవును, {amount} రూపాయలు, ఫుడ్ కలిపి.",
            "hi-IN": f"हाँ, {amount} रुपये महीना है, खाना शामिल है।",
            "en-IN": f"Yes, {amount} a month with food, nothing else.",
        }[lang]
    c = Call(Fake(first, *reply_notes, firm=0.95), b, Place("p1", "Test Place", lang), Board(), practice=True)
    c.start()
    settled(c)
    say = hear(c, opening_reply)
    assert say.move == "confirm" and not say.done
    return c


# ---- 1. Read-back answered with "after I look" never agrees ----

@pytest.mark.parametrize("lang,reply", [
    ("te-IN", "చూసి చెప్తాను"),
    ("te-IN", "అవును, గీజర్ చూసి చెప్తాను, 1300 అవుతుంది"),
    ("hi-IN", "देखकर बताऊँगा"),
    ("en-IN", "I'll tell you after seeing it"),
])
def test_after_looking_on_confirm_never_agrees(lang, reply):
    note = dict(available="yes", price=1300, agreed_to_our_amount=True)
    c = _confirm_call(lang, 1300, [note, note], kind="geyser")
    again = hear(c, reply)
    assert again.move == "confirm" and not again.done
    end = hear(c, reply)
    assert end.done and c.outcome == "price not fixed"


# ---- 2. Denial, doubt, busy-only, bare question, invitation to speak never agree ----

@pytest.mark.parametrize("lang,amount,reply", [
    ("hi-IN", 7500, "जी नहीं"),
    ("hi-IN", 7500, "जी, लेकिन पक्का नहीं"),
    ("hi-IN", 7500, "मैं अभी बिजी हूँ"),
    ("en-IN", 7500, "not sure"),
    ("en-IN", 7500, "yes, no, wait"),
    ("te-IN", 7500, "కాదు"),
    ("te-IN", 7500, "ఖచ్చితంగా చెప్పలేను"),
    ("te-IN", 7500, "నేను బిజీగా ఉన్నాను"),
    ("hi-IN", 7500, "ji nahi"),
    ("hi-IN", 7500, "pakka nahi"),
    ("hi-IN", 7500, "abhi busy hoon"),
    ("en-IN", 9000, "9000?"),
    ("hi-IN", 7500, "अच्छा?"),
    ("te-IN", 7500, "అవునా?"),
    ("hi-IN", 7500, "Haan boliye"),
    ("en-IN", 7500, "Yes, tell me"),
])
def test_not_a_yes_on_confirm_asks_once_more_then_not_fixed(lang, amount, reply):
    note = dict(agreed_to_our_amount=True)
    c = _confirm_call(lang, amount, [note, note])
    again = hear(c, reply)
    assert again.move == "confirm" and not again.done
    end = hear(c, reply)
    assert end.done and c.outcome == "price not fixed"


@pytest.mark.parametrize("lang,reply", [
    ("hi-IN", "हाँ जी"),
    ("hi-IN", "जी"),
    ("hi-IN", "हाँ"),
    ("en-IN", "yes"),
    ("en-IN", "yes, but be quick"),
    ("hi-IN", "हाँ, पक्का"),
    ("te-IN", "అవును"),
    ("te-IN", "సరే"),
    ("hi-IN", "haan ji"),
    ("en-IN", "okay done"),
    ("en-IN", "no problem"),
    ("en-IN", "yes, no problem"),
    ("hi-IN", "कोई दिक्कत नहीं, ठीक है"),
    ("hi-IN", "हाँ, इससे कम नहीं होगा"),
    ("en-IN", "yes, not less than that"),
    ("te-IN", "అవును, ఇంతకంటే తగ్గదు"),
    ("hi-IN", "हाँ, और कुछ नहीं लगेगा"),
    ("en-IN", "yes, no extra charges"),
    ("hi-IN", "हाँ जी, थोड़ा जल्दी बोलिए, मैं बिजी हूँ"),
])
def test_real_yes_on_confirm_still_agrees(lang, reply):
    note = dict(agreed_to_our_amount=True)
    c = _confirm_call(lang, 7500, [note])
    end = hear(c, reply)
    assert end.done and c.outcome == "price agreed" and c.amount == 7500


# ---- 3. Ranges with a shared unit ("या", "or", "లేదా") ----

@pytest.mark.parametrize("lang,text", [
    ("hi-IN", "7 या 8 हजार"),
    ("en-IN", "7 or 8 thousand"),
    ("te-IN", "7 లేదా 8 వేలు"),
    ("hi-IN", "सात या आठ हज़ार"),
])
def test_or_range_with_shared_unit_is_flagged_and_never_firm(lang, text):
    assert numbers(text) == {7000, 8000}
    assert is_range(text)
    verdict, reasons = trust.code_check(8000, text)
    assert verdict == "unsure" and "said as a range" in reasons
    note = dict(price=8000, agreed_to_our_amount=True)
    c = _confirm_call(lang, 8000, [note, note])
    end = hear(c, text)
    if not end.done:
        end = hear(c, text)
    assert end.done and c.outcome == "price not fixed"


@pytest.mark.parametrize("lang,text", [
    ("hi-IN", "8000 या उससे कम"),
    ("hi-IN", "2 या 3 लोग, 8000"),
    ("en-IN", "single or double, 8000"),
    ("en-IN", "8000 or nothing"),
])
def test_non_range_or_phrases_stay_normal_and_agree(lang, text):
    assert not is_range(text)
    assert trust.code_check(8000, text)[0] is None
    note = dict(price=8000, agreed_to_our_amount=True)
    c = _confirm_call(lang, 8000, [note])
    end = hear(c, text)
    assert end.done and c.outcome == "price agreed" and c.amount == 8000


# ---- 4. "7 and half thousand" and "seven and half thousand" = 7500 ----

@pytest.mark.parametrize("text", ["7 and half thousand", "seven and half thousand"])
def test_and_half_thousand_parses_as_7500_including_near_8000(text):
    assert numbers(text) == {7500}
    assert in_full(text, 8000) == text
    assert in_full(text.removesuffix(" thousand"), 8000) == "7500"
    b = replace(PG.brief, bargain=False, reason={}, limit=None, questions=[])
    notes = [
        dict(available="yes", price=8000, item_1="included", other_charges="none"),
        dict(price=7500),
        dict(agreed_to_our_amount=True),
    ]
    c = Call(Fake(*notes, firm=0.95), b, Place("p1", "Test PG", "en-IN"), Board(), practice=True)
    c.start()
    settled(c)
    assert hear(c, "Yes, 8000 a month with food, nothing else.").move == "confirm"
    say = hear(c, f"Actually {text}.")
    assert say.move == "confirm" and c.amount == 7500
    end = hear(c, "Yes, fixed.")
    assert end.done and c.outcome == "price agreed" and c.amount == 7500


# ---- 5. सब in EVERYTHING matches as a whole word only ----

@pytest.mark.parametrize("reply", ["सब्जी मिलेगी", "सब्जी"])
def test_sabzi_does_not_mark_water_and_cleaning_included(reply):
    c = Call(Fake(dict(available="yes", price=7500), dict(available="yes", price=7500)),
             PG.brief, Place("p1", "Test PG", "hi-IN"), Board(), practice=True)
    c.start()
    assert hear(c, "हाँ, 7500 रुपये महीना है।").move == "covers"
    hear(c, reply)
    assert c.facts.usual == {"Water": None, "Cleaning": None}


@pytest.mark.parametrize("reply", ["सब शामिल है", "सब कुछ", "सब"])
def test_whole_word_sab_still_marks_water_and_cleaning_included(reply):
    c = Call(Fake(dict(available="yes", price=7500), dict(available="yes", price=7500)),
             PG.brief, Place("p1", "Test PG", "hi-IN"), Board(), practice=True)
    c.start()
    assert hear(c, "हाँ, 7500 रुपये महीना है।").move == "covers"
    hear(c, reply)
    assert c.facts.usual == {"Water": "included", "Cleaning": "included"}


# ---- 6. Bengali negative imperative does not switch ----

def test_bengali_negative_imperative_does_not_switch():
    sw = Switch("hi-IN")
    assert sw.hear("বাংলায় কথা বলবেন না") is None
    assert sw.hear("বাংলায় কথা বলবেন না") is None
    assert Switch("hi-IN").hear("বাংলায় বলুন না") == "bn-IN"
    assert Switch("hi-IN").hear("বাংলায় কথা বলুন না") == "bn-IN"


# ---- 7. Telugu UNTIL does not match inside Hyderabad location ----

def test_telugu_until_ignores_location_and_matches_time_phrases():
    assert not brief.UNTIL.search("హైదరాబాద్‌లో")
    assert not brief.UNTIL.search("హైదరాబాద్లో")
    for phrase in ("శుక్రవారం లోపు", "5 గంటల లో", "శుక్రవారం వరకు", "by Friday", "शुक्रवार तक"):
        assert brief.UNTIL.search(phrase), phrase


# ---- The same rule in both directions: a clear yes beside a "no" is still a yes ----

def _lang(reply):
    return "te-IN" if any("\u0c00" <= ch <= "\u0c7f" for ch in reply) else "hi-IN" if any("\u0900" <= ch <= "\u097f" for ch in reply) else "en-IN"


@pytest.mark.parametrize("reply", [
    "no problem, final", "नहीं नहीं, पक्का है", "nahi nahi pakka hai", "No, no, that is final", "No, no, that's correct", "हाँ, और कुछ नहीं",
    "no extra, 7500 final", "जी, busy हूँ पर final है", "busy but final", "busy unna kani final", "avunu, busy ga unna", "అవును, ఇంకేమీ లేదు", "అవును, ఇంకేం లేదు",
    "అవును, అదనపు ఖర్చు లేదు", "Yes, no change", "Final, no increase", "Yes, not a penny more", "हाँ, बढ़ेगा नहीं", "जी, दाम नहीं बदलेगा",
    "haan aur kuch nahi", "ठीक है ना", "पक्का है ना", "no, that's all", "नहीं, बस इतना ही", "లేదు, అంతే", "नहीं, 7500 ही है", "no, nothing else, 7500 only",
    "इससे कम नहीं होगा", "isse kam nahi hoga", "it can't be less than that", "it won't change", "और कुछ नहीं", "ఇంకేమీ లేదు", "हाँ, जाँच भी शामिल है", "जी, देख के भी यही रहेगा"])
def test_a_clear_yes_beside_a_no_still_agrees(reply):
    note = dict(available="yes", agreed_to_our_amount=True)
    c = _confirm_call(_lang(reply), 7500, [note, note])
    end = hear(c, reply)
    assert end.done and c.outcome == "price agreed" and c.amount == 7500


@pytest.mark.parametrize("reply", [
    "ji nahi", "kaadu", "जी नहीं, नहीं", "okay, no", "yes, but no", "हाँ, पर पक्का नहीं", "no, it's not final", "haan, final nahi hai",
    "Is it fixed for a month?", "Would that be right?", "I must inspect first", "chusi chepta", "nenu chusi cheptha", "सोचूँगा",
    "abhi dekhta hu", "phir bataunga", "ఇంకా నిర్ణయించలేదు", "I am tied up"])
def test_a_no_a_doubt_or_a_question_never_agrees(reply):
    note = dict(available="yes", agreed_to_our_amount=True)
    c = _confirm_call(_lang(reply), 7500, [note, note])
    assert hear(c, reply).move == "confirm"
    assert hear(c, reply).done and c.outcome == "price not fixed"


@pytest.mark.parametrize("text", ["7से8 हजार", "7నుంచి8 వేలు", "7to8 thousand", "7000to8000"])
def test_a_range_without_spaces_is_still_a_range(text):
    assert is_range(text) and numbers(text) == {7000, 8000}


def test_short_forms_beside_a_count_or_hundreds_stay_as_they_are():
    for text in ("7 and half kg", "7 and half weeks"):
        assert in_full(text, 7500) == text
    assert "7000" not in in_full("7 or 8 hundred", 7500)


def test_a_place_is_no_deadline_but_a_day_is():
    assert brief.UNTIL.search("శుక్రవారంలో") and brief.UNTIL.search("2 గంటల్లో") and brief.UNTIL.search("3 రోజుల్లో") and not brief.UNTIL.search("హైదరాబాద్‌లో")


def test_the_same_price_after_a_look_is_a_price():
    assert not trust.AFTER_LOOKING.search("हाँ, 1300 रुपये, देख के भी यही रहेगा")
    assert trust.AFTER_LOOKING.search("हाँ, 1300 रुपये, देख के बताऊंगा")


@pytest.mark.parametrize("words", ["ठीक है, कब आओगे?", "Okay, when are you coming?", "haan ji, kab aaoge?", "సరే అండి, ఎప్పుడు వస్తారు?", "हाँ, तो कब आ रहे हो?"])
def test_yes_and_then_when_are_you_coming_is_left_to_the_model(words):
    from caller.trust import not_a_yes
    assert not_a_yes(words) is None


@pytest.mark.parametrize("words", ["ठीक है, कितना?", "Okay, how much?", "When are you coming?", "कब आओगे?", "Okay?", "No, when are you coming?",
                                   "Okay, when are you coming, is 8000 fine?", "Is it fixed for a month?", "हाँ, ठीक है?"])
def test_other_questions_are_still_no_yes(words):
    from caller.trust import not_a_yes
    assert not_a_yes(words)
