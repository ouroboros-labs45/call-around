"""Tests for Telugu fixes and singular/plural number+unit handling across languages."""
import pytest

from caller.agent import Brief, Call, Place
from caller.board import Board
from caller.lines import detail_text, price_text
from caller.spoken import aloud
from tests.test_calls import Fake, hear


def test_telugu_one_month_is_oka_nela_not_okati_nelalu():
    text = detail_text("te-IN", "Deposit", "1 month")
    assert text == "deposit 1 నెల"
    spoken = aloud(text, "te-IN", "month")
    assert "ఒక నెల" in spoken and "ఒకటి నెలలు" not in spoken
    assert "రెండు నెలలు" in aloud(detail_text("te-IN", "Deposit", "2 months"), "te-IN", "month")


@pytest.mark.parametrize("lang, one_month, two_months", [
    ("en-IN", "1 month", "2 months"),
    ("hi-IN", "एक महीना", "दो महीने"),
    ("te-IN", "ఒక నెల", "రెండు నెలలు"),
    ("ta-IN", "ஒரு மாசம்", "இரண்டு மாசம்"),
    ("kn-IN", "ಒಂದು ತಿಂಗಳು", "ಎರಡು ತಿಂಗಳು"),
    ("ml-IN", "ഒരു മാസം", "രണ്ട് മാസം"),
    ("mr-IN", "एक महिना", "दोन महिने"),
    ("bn-IN", "এক মাস", "দুই মাস"),
    ("gu-IN", "એક મહિનો", "બે મહિના"),
    ("pa-IN", "ਇੱਕ ਮਹੀਨਾ", "ਦੋ ਮਹੀਨੇ"),
    ("od-IN", "ଏକ ମାସ", "ଦୁଇ ମାସ"),
])
def test_singular_and_plural_units_across_all_languages(lang, one_month, two_months):
    assert one_month in aloud(detail_text(lang, "Deposit", "1 month"), lang, "month")
    assert two_months in aloud(detail_text(lang, "Deposit", "2 months"), lang, "month")


def test_telugu_visit_becomes_dinner_only_when_about_dinner():
    assert price_text("te-IN", 800, "visit", about="team dinner") == "ఒక్క dinner కి ₹800"
    assert price_text("te-IN", 800, "visit", about="plumber visit") == "ఒక విజిట్‌కి ₹800"

    dinner_brief = Brief(want="team dinner", area="Madhapur", per="visit", budget=800,
                         want_in={"te-IN": "team dinner"}, area_in={"te-IN": "Madhapur"})
    c1 = Call(Fake(dict(available="yes")), dinner_brief, Place("d", "D", "te-IN"), Board(), practice=True)
    c1.start()
    say1 = hear(c1, "అవును ఉంది")
    assert "ఒక్క dinner కి" in say1.text and "ఒక విజిట్‌కి" not in say1.text

    visit_brief = Brief(want="doctor visit", area="Madhapur", per="visit", budget=800,
                        want_in={"te-IN": "doctor visit"}, area_in={"te-IN": "Madhapur"})
    c2 = Call(Fake(dict(available="yes")), visit_brief, Place("v", "V", "te-IN"), Board(), practice=True)
    c2.start()
    say2 = hear(c2, "అవును ఉంది")
    assert "ఒక విజిట్‌కి" in say2.text and "dinner" not in say2.text
