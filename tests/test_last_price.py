"""After one total for everything, a lower price without a word about the rest settles nothing: we ask if it is with everything."""
import pytest

from tests.test_calls import hear
from tests.test_totals import FOOD, ROOM, call

EXTRAS = [dict(name=n, amount=None, per="unclear") for n in ("laundry", "parking")]
KNOWN = [dict(name="laundry", amount=500, per="month"), dict(name="parking", amount=300, per="month")]
START = {"en-IN": ("8000 with food, laundry extra, parking extra", "Total 10,700"),
         "hi-IN": ("8000 खाने के साथ, लॉन्ड्री अलग, पार्किंग अलग", "टोटल 10,700"),
         "te-IN": ("8000 భోజనంతో, లాండ్రీ వేరే, పార్కింగ్ వేరే", "టోటల్ 10,700")}
BARE = [("en-IN", "Last 5,500", "Last 5,500"), ("en-IN", "5500 final, take it or leave it", ""), ("en-IN", "Okay, 5500 for you", ""), ("en-IN", "5500, that's all", ""), ("en-IN", "5500 with laundry", ""), ("en-IN", "5500 with food", ""),
        ("hi-IN", "लास्ट 5,500", "Last 5,500"), ("hi-IN", "चलो 5500 दे देना", "Okay, give 5500"), ("hi-IN", "सबसे कम 5500", "The lowest is 5500"),
        ("te-IN", "లాస్ట్ 5,500", "Last 5,500"), ("te-IN", "సరే 5500 ఇవ్వండి", "Okay, give 5500")]
YES = {"en-IN": ("Yes, fixed", "Yes, with everything", "5500 with everything", "5500, no less"), "hi-IN": ("हाँ जी", "हाँ, सब मिलाके", "5500 सब मिलाके"), "te-IN": ("అవును అండి", "అవును, అన్నీ కలిపి", "అన్నీ కలిపి 5500")}
ASKED = {"en-IN": "Is that ₹5,500 a month with everything?", "hi-IN": "सब मिलाके ₹5,500 महीना?", "te-IN": "అన్నీ కలిపి నెలకు ₹5,500 అండి?"}


def told(lang, extras=EXTRAS):
    c = call(ROOM, 9000, lang=lang)
    first, total = START[lang]
    if extras is KNOWN:
        first = "8000 with food, laundry 500 a month, parking 300 a month"
    say(c, first, dict(FOOD, price=8000, other_charges=extras), START["en-IN"][0])
    say(c, total, dict(total=10700), "Total 10,700")
    assert c.facts.price == 10700 and c.facts.folded == ["laundry", "parking"]
    return c


def say(c, words, note=None, english=""):
    c.client.notes = [(note or {}) | (dict(english=english or words) if c.place.lang != "en-IN" else {})]
    return hear(c, words)


@pytest.mark.parametrize("lang, words, english, extras", [(*b, EXTRAS) for b in BARE] + [(*b, KNOWN) for b in BARE if b[0] == "en-IN"])
def test_a_bare_price_after_a_total_is_asked_about_and_not_agreed(lang, words, english, extras):
    c = told(lang, extras)
    s = say(c, words, dict(price=5500), english)
    assert s.move == "all_in" and s.text.endswith(ASKED[lang]) and c.total is None
    latest = c.board.latest(c.place.id)
    assert not (latest and latest.firm), "no other place hears of it"


@pytest.mark.parametrize("lang, yes", [(g, y) for g in YES for y in YES[g]])
def test_their_yes_settles_it_and_it_is_still_read_back(lang, yes):
    c = told(lang)
    say(c, {"en-IN": "Last 5,500", "hi-IN": "लास्ट 5,500", "te-IN": "లాస్ట్ 5,500"}[lang], dict(price=5500), "Last 5,500")
    s = say(c, yes, dict(price=5500) if "5500" in yes else {}, "5500 with everything" if "5500" in yes else "Yes")
    assert s.move == "confirm" and c.total == 5500 and "5,500" in s.text
    assert say(c, YES[lang][0], {}, "Yes, fixed").done and c.outcome == "price agreed"


@pytest.mark.parametrize("lang, words, english, note", [
    ("en-IN", "No", "", {}), ("en-IN", "No, 5500", "", dict(price=5500)), ("en-IN", "5500 is only the rent", "", dict(price=5500)), ("en-IN", "Yes, but laundry is extra", "", dict(other_charges=EXTRAS[:1])), ("en-IN", "Yes, but laundry is extra", "", {}),
    ("en-IN", "Yes, everything except parking", "", {}), ("en-IN", "What do you mean, everything?", "", {}), ("en-IN", "Not everything", "", {}), ("en-IN", "Hmm", "", {}),
    ("hi-IN", "नहीं", "No", {}), ("hi-IN", "हाँ, लॉन्ड्री अलग", "Yes, laundry separate", {}), ("hi-IN", "नहीं जी, सिर्फ़ कमरा", "No, only the room", {}),
    ("te-IN", "కాదు అండి", "No", {}), ("te-IN", "అవును, లాండ్రీ వేరే", "Yes, laundry is separate", {}), ("te-IN", "రూమ్ మాత్రమే", "Only the room", {})])
def test_anything_else_agrees_nothing_until_they_give_a_total(lang, words, english, note):
    c = told(lang)
    say(c, {"en-IN": "Last 5,500", "hi-IN": "लास्ट 5,500", "te-IN": "లాస్ట్ 5,500"}[lang], dict(price=5500), "Last 5,500")
    s = say(c, words, note, english)
    assert s.move == "all_in" and c.total is None and "5,500" not in s.text
    s = say(c, {"en-IN": "7000 all together", "hi-IN": "सब मिलाके 7000", "te-IN": "అన్నీ కలిపి 7000"}[lang], dict(total=7000), "7000 all together")
    assert c.total == 7000 and s.move != "all_in"


def test_with_no_answer_it_is_never_agreed():
    c = told("en-IN")
    s = say(c, "Last 5,500", dict(price=5500))
    while not s.done:
        s = say(c, "5500 is the rent", dict(price=5500))
        assert s.move != "confirm" and c.total is None
    assert c.outcome != "price agreed" and len(c.history) < 30


@pytest.mark.parametrize("lang, words, english", [
    ("en-IN", "Last 6,500 with everything", ""), ("en-IN", "Last 6500 total", ""), ("en-IN", "6500, no extra charges", ""), ("en-IN", "6500 with laundry and parking", ""),
    ("hi-IN", "लास्ट 6500 सब मिलाके", "Last 6500 with everything"), ("hi-IN", "टोटल 6500", "Total 6500"), ("te-IN", "లాస్ట్ 6500 అన్నీ కలిపి", "Last 6500 with everything"), ("te-IN", "టోటల్ 6500", "Total 6500")])
def test_a_price_said_with_everything_still_agrees_at_once(lang, words, english):
    c = told(lang)
    assert say(c, words, dict(price=6500), english).move == "confirm" and c.total == 6500
    assert say(c, YES[lang][0], {}, "Yes, fixed").done and c.outcome == "price agreed"


def test_our_own_offer_with_everything_needs_no_second_question():
    c = told("en-IN")
    assert c.last_amount == 6000 and "with everything" in c.history[-1]["text"]
    assert say(c, "Okay, 6000", dict(price=6000)).move == "confirm" and c.total == 6000


def test_every_new_bare_price_is_asked_about():
    c = told("en-IN")
    for n in (9800, 9400, 9100):
        assert say(c, f"Okay {n}", dict(price=n)).text.endswith(f"Is that ₹{n:,} a month with everything?")
        assert say(c, "Yes").move != "all_in" and c.total == n


def test_in_a_newer_language_we_ask_for_the_whole_amount():
    c = call(ROOM, 9000, lang="mr-IN")
    say(c, "8000", dict(FOOD, price=8000, other_charges=EXTRAS), START["en-IN"][0])
    say(c, "10700", dict(total=10700), "Total 10,700")
    assert say(c, "5500", dict(price=5500), "Last 5500").move == "all_in" and c.total is None


def test_the_lowest_of_all_is_not_everything_in_hindi():
    c = told("hi-IN")
    say(c, "नहीं, लॉन्ड्री अलग", dict(other_charges=EXTRAS[:1]), "No, laundry is separate")
    say(c, "सबसे कम 5500", dict(price=5500), "The lowest is 5500")
    assert c.total is None
