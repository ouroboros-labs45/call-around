"""How she talks: the English words people use on the phone stay English, no goodbye thanks, and she never begins twice in a row with the same small word."""
import re

import pytest

from caller import aloud, changed, charges, haggle, lines
from caller.agent import STARTS, talks_of
from caller.haggle import KNOWN, heard_as
from caller.sounds import echo_of
from tests.test_calls import hear
from tests.test_last_price import EXTRAS, LAST, say, told
from tests.test_totals import FOOD, ROOM, call

BOOKISH = re.compile(r"कृपया|शामिल|धन्यवाद|शुक्रिया|जानकारी|उपलब्ध|सुविधा|सहायता|औसतन|राशि|भुगतान|प्राप्त|बिजली|भैया|क्या आप बता सकते|"
                     r"దయచేసి|ధన్యవాద|థాంక్|సమాచారం|అందుబాటు|సౌకర్య|చెల్లిం|క్షమిం|సహాయం|kripya|shamil|dhanyav|jaankari|uplabdh|suvidha|bhugtan", re.I)
THANKS = re.compile(r"thank|धन्यवाद|शुक्रिया|థాంక్|ధన్యవాద|நன்றி|ಧನ್ಯವಾದ|നന്ദി|ধন্যবাদ|આભાર|ਧੰਨਵਾਦ|ଧନ୍ୟବାଦ", re.I)


def texts(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from texts(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from texts(v)


@pytest.mark.parametrize("lang", ["hi-IN", "te-IN"])
def test_no_bookish_word_in_anything_fixed_that_she_says(lang):
    tables = [v for m in (lines, changed, charges, aloud, haggle) for v in vars(m).values() if isinstance(v, dict) and lang in v and v is not lines.VOICES]
    said = [t for v in tables for t in texts(v[lang])] + [t.say[lang] for t in KNOWN.values()]
    assert len(said) > 150 and not [t for t in said if BOOKISH.search(t)]


@pytest.mark.parametrize("lang", list(lines.LINES))
def test_no_goodbye_thanks_or_says_sorry(lang):
    for name in ("bye", "too_high", "bye_none", "bye_stop", "bye_ai", "left", "walk_over", "walk_less", "walk_same"):
        for text in texts(lines.LINES[lang][name]):
            assert not THANKS.search(text) and ("sorry" not in text.lower() or lang == "te-IN" and name == "bye_stop"), text       # the Telugu one waits for a native reader


def test_hindi_second_retry_keeps_the_original_form_of_address():
    c = call(ROOM, 9000, lang="hi-IN")
    c.style = 0
    assert hear(c, "").move == "again"
    assert hear(c, "").text == "ठीक से सुनाई नहीं दिया। फिर से बताइए?"


def test_hindi_stop_and_disclosure_on_the_same_turn():
    stop = "ठीक है, अब call नहीं आएगा।"
    c = call(ROOM, 9000, lang="hi-IN")
    assert say(c, "Stop calling", dict(wants_no_calls=True)).text == stop
    c = call(ROOM, 9000, lang="hi-IN")
    reply = say(c, "Who is calling? Stop calling", dict(wants_no_calls=True, asks_who_is_calling=True))
    assert reply.done and reply.move == "bye_stop"
    assert reply.text == f"मैं AI assistant हूँ, {c.brief.who} के लिए call कर रही हूँ, और ये call record हो रही है। {stop}"


def test_we_say_food_and_they_may_say_it_any_way():
    from caller.agent import Item
    item = Item("food", "food", KNOWN["food"].say, list(heard_as("food")))
    assert all(talks_of(item, w) for w in ("खाना इसी में है", "भोजन अलग", "భోజనం కలిపి", "food included", "फूड"))
    assert "बिजली" in heard_as("current bill") and heard_as("lining") == ()


@pytest.mark.parametrize("lang, no", [("en-IN", "No"), ("hi-IN", "नहीं"), ("te-IN", "లేదు")])
@pytest.mark.parametrize("style", range(4))
def test_she_does_not_begin_twice_in_a_row_with_the_same_small_word(lang, no, style):
    c = call(ROOM, 9000, lang=lang)
    c.style = style
    s = say(c, "9000 food", dict(FOOD, price=9000), "9000 with food")
    n = 9000
    while not s.done and len(c.history) < 30:
        n -= 200
        s = say(c, f"{no}, {n}", dict(price=n), f"No, {n}")
    ours = [h for h in c.history if h["who"] == "us"]
    for a, b in zip(ours, ours[1:]):
        x, y = STARTS.match(a["text"]), STARTS.match(b["text"])
        one_wording = isinstance(lines.LINES[lang].get(b["move"]), str)
        assert not (x and y and x[1].lower() == y[1].lower()) or one_wording or not b["text"].startswith(b["line"]), (a["text"], b["text"])


@pytest.mark.parametrize("heard, ours", [
    ("फूड इंक्लूडेड है या एक्स्ट्रा", "food included है, या extra?"), ("करंट मीटर से है या हर महीने फिक्स्ड", "Current meter से है, या हर महीने fixed?"), ("वो एक्स्ट्रा चार्ज कितना है", "वो extra charge कितना है, और एक बार का है या हर महीने का?"),
    ("क्लीनिंग इंक्लूडेड है ना", "cleaning included है ना?"), ("करंट बिल अलग", "₹7,000 महीना, current bill अलग।")])
def test_our_english_words_come_back_in_their_letters_and_are_still_ours(heard, ours):
    assert echo_of(heard, ours) == "all" and echo_of(heard + " 9000", ours) != "all"
