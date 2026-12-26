"""What they say in the first lines is understood at once: an estimate by the meter, a part that is paid apart, and that they are busy."""
import pytest

from caller.agent import impatient
from caller.charges import estimates
from tests.test_asked_back import EVERYDAY
from tests.test_bargaining import pg
from tests.test_calls import hear
from tests.test_totals import FOOD, ROOM, call, end, offers

NAMES = {"electricity": ("electricity", "बिजली", "కరెంట్"), "water": ("water", "पानी", "నీళ్ళు"), "gas": ("gas", "गैस", "గ్యాస్")}
LINES = {"en-IN": "7000 with food, {} by the meter, around 900", "hi-IN": "7000 खाने के साथ, {} मीटर से, लगभग 900", "te-IN": "7000 భోజనంతో, {} మీటర్ ప్రకారం, సుమారు 900"}


@pytest.mark.parametrize("noted", ["unclear", "once", None])
@pytest.mark.parametrize("lang", list(LINES))
@pytest.mark.parametrize("name", list(NAMES))
def test_an_estimate_by_the_meter_in_the_first_line_is_explained(name, lang, noted):
    words = LINES[lang].format(NAMES[name][list(LINES).index(lang)])
    c = call(ROOM, 9900, FOOD | dict(price=7000, english=LINES["en-IN"].format(name)) | (dict(other_charges=[dict(name=name, amount=900, per=noted)]) if noted else {}), dict(agreed_to_our_amount=True, english="Okay, done"), *[dict(english="Yes, fixed")] * 9, lang=lang)
    c.facts.usual.update({k: None for k in c.facts.usual if k.lower() == name})
    hear(c, words)
    assert c.total == 7000 and not c.muddled and [x.by_use for x in c.standing] == [True] and c.history[-1]["move"] != "all_in"
    end(c, {"en-IN": "Yes, all included", "hi-IN": "हाँ, सब शामिल", "te-IN": "అవును, అన్నీ కలిపే"}[lang])
    assert offers(c) and c.outcome == "price agreed"


@pytest.mark.parametrize("words, result", [
    ("electricity by the meter, around 900", {900}), ("electricity by the meter, it comes to around 900 a month", {900}), ("water separate, as per the meter, about 300", {300}), ("electricity by the meter, 8000 for the room", set()),
    ("కరెంట్ మీటర్ ప్రకారం, నెలకు సుమారు 900 అవుతుంది", {900}), ("बिजली मीटर से, महीने का करीब 900 आता है", {900}), ("electricity by the meter, around 900 maintenance", set()), ("electricity by the meter, laundry around 500", set()), ("electricity by the meter, 900", set()), ("around 900 for the lift", set()), ("electricity by the meter, AC around 900", set())])
def test_only_an_estimate_right_after_the_meter(words, result):
    assert estimates(words) == result


def test_another_amount_beside_the_meter_still_has_to_be_explained():
    c = call(ROOM, 9900, FOOD | dict(price=7000, other_charges="electricity"), *[{}] * 9)
    hear(c, "7000 with food, electricity by the meter, 900 maintenance")
    assert c.total is None


@pytest.mark.parametrize("lang, words, name", [
    ("hi-IN", "एसी अलग, बाकी सब शामिल", "AC"), ("hi-IN", "सिर्फ एसी अलग है, बाकी सब शामिल है", "AC"), ("te-IN", "ఏసీ వేరే, మిగతావి అన్నీ కలిపే", "AC"), ("te-IN", "గీజర్ విడిగా, మిగతావి అన్నీ కలిపే", "geyser"), ("en-IN", "AC is separate, the rest is included", "AC"), ("hi-IN", "गरम पानी अलग, बाकी सब शामिल", "hot water")])
def test_a_part_paid_apart_is_asked_about_when_the_notes_miss_it(lang, words, name):
    c = pg(dict(available="yes", price=7400, item_1="included", english="7400 with food"), ready=False, lang=lang, questions=[])
    assert hear(c, "7400").move == "covers"
    say = hear(c, words)
    assert say.move == "charge_amount" and c.total is None and [x.name for x in c.standing] == [name]
    for _ in range(9):
        if c.outcome != "in progress":
            break
        hear(c, {"hi-IN": "हाँ, पक्का", "te-IN": "అవును, ఖాయం", "en-IN": "Yes, fixed"}[lang])
    assert c.outcome != "price agreed"


@pytest.mark.parametrize("lang, words", [("hi-IN", "एसी अलग नहीं है, सब शामिल है"), ("hi-IN", "एसी रूम अलग है, बाकी सब शामिल"), ("en-IN", "AC also, all included")])
def test_what_is_not_paid_apart_is_no_charge(lang, words):
    c = pg(dict(available="yes", price=7400, item_1="included", english="7400 with food"), ready=False, lang=lang, questions=[])
    hear(c, "7400"), hear(c, words)
    assert not c.standing


@pytest.mark.parametrize("words", ["I am busy, tell quickly", "Tell fast, I have work", "Quickly, I have other calls", "I'm in a hurry", "Be quick", "जल्दी बोलो", "मुझे काम है", "अभी टाइम नहीं है", "త్వరగా చెప్పండి", "నాకు పని ఉంది", "Don't waste my time"])
def test_an_owner_in_a_hurry(words):
    assert impatient(words)


@pytest.mark.parametrize("words", ["No hurry", "It is on a busy road", "Quick breakfast is there", "Only for serious people", "No joke, it is a good room", "Many calls for this room", "I am not busy", "Come quickly", "जल्दी आ जाओ", "आने का कोई टाइम नहीं", "कोई जल्दी नहीं", "త్వరగా రండి", "9000 with food"])
def test_words_that_only_sound_like_it(words):
    assert not impatient(words)


@pytest.mark.parametrize("first, move", [("7400 with food. I am busy, tell quickly", "counter"), ("7400 with food. Tell fast, I have work", "counter"), ("7400 with food, on a busy road. No hurry", "ask:Electricity")])
def test_it_is_remembered_from_the_first_line(first, move):
    c = pg(dict(available="yes", price=7400, item_1="included"), dict(item_1="included"), ready=False, **EVERYDAY)
    assert hear(c, first).move == "covers"
    assert hear(c, "Yes, all included").move == move
