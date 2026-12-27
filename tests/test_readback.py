"""Tests for short read-backs that never drop the amount."""
import pytest

from caller.lines import LANGUAGES, LINES, covers_text, detail_text, line, price_text
from test_bargaining import hear, pg


@pytest.mark.parametrize("lang", list(LANGUAGES))
def test_price_confirm_is_under_ten_words_and_keeps_amount(lang):
    price = price_text(lang, 7000, "month")
    covers = covers_text(lang, ["food"], [])
    variants = LINES[lang]["confirm"]
    count = len(variants) if isinstance(variants, list) else 1
    for i in range(count):
        text = line(lang, "confirm", i, price=price, covers=covers)
        assert "7,000" in text
        assert len(text.split()) < 10, (lang, i, text)


@pytest.mark.parametrize("lang", list(LANGUAGES))
def test_term_details_readback_is_under_ten_words_and_keeps_amount(lang):
    detail = detail_text(lang, "Deposit", "8000")
    text = line(lang, "details", details=detail)
    assert "8,000" in text
    assert len(text.split()) < 10, (lang, text)


def test_readback_in_call_is_short_and_does_not_repeat_full_summary():
    from caller.examples import PG
    c = pg(dict(available="yes", price=7000, item_1="included", answer_1="8000"), {}, dict(agreed_to_our_amount=True), bargain=False, questions=[PG.brief.questions[0]])
    c.asked.pop("details", None)
    say1 = hear(c, "7000 with food, deposit 8000")
    assert say1.move == "details" and "8,000" in say1.text and "7,000" not in say1.text and len(say1.text.split()) < 10
    say2 = hear(c, "Yes")
    assert say2.move == "confirm" and "7,000" in say2.text and "8,000" not in say2.text and len(say2.text.split()) < 10
