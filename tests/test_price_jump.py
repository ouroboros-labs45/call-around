"""Tests for preventing sudden, doubtful or mixed-up price jumps within a call."""
import pytest

from caller.answer import answer, row
from caller.spoken import in_full
from test_bargaining import hear, pg

BLUE = dict(available="yes", price=6100, item_1="included")


def test_real_extra_charges_shown_as_rent_plus_charges():
    c = pg(BLUE | dict(other_charges="maintenance 500 month"), dict(agreed_to_our_amount=True), bargain=False, questions=[])
    say = hear(c, "6100 with food, maintenance 500 a month")
    assert say.move == "confirm"
    assert "6,100" in say.text and "500" in say.text
    hear(c, "Yes, fixed")
    r = row(c)
    assert r["amount"] == 6100 and r["to_compare"] == 6600 and r["extra_text"] == "₹500"
    ans = answer(c.brief, [r])
    assert "₹6,100 a month plus ₹500 extra" in ans["title"]


@pytest.mark.parametrize("words", [
    "Deposit is 11800",
    "डिपॉज़िट 11800 है",
    "డిపాజిట్ 11800 అవుతుంది",
    "Advance 11800",
])
def test_deposit_never_replaces_clear_rent(words):
    c = pg(BLUE, dict(price=11800), questions=[])
    hear(c, "6100 with food")
    hear(c, words)
    assert c.facts.price == 6100 and c.amount == 6100


@pytest.mark.parametrize("words", [
    "For 2 months it is 11800",
    "Yearly 72000",
    "दो महीने का 11800 होगा",
    "साल का 72000 है",
    "రెండు నెలలకు 11800 అవుతుంది",
])
def test_yearly_or_multi_month_amount_never_replaces_monthly_rent(words):
    n = 72000 if "72000" in words else 11800
    c = pg(BLUE, dict(price=n), questions=[])
    hear(c, "6100 with food")
    hear(c, words)
    assert c.facts.price == 6100 and c.amount == 6100


def test_owner_sum_of_rent_and_deposit_never_replaces_rent():
    c = pg(BLUE, dict(total=11800), questions=[])
    hear(c, "6100 with food")
    hear(c, "Deposit 5700, so first month total 11800")
    assert c.facts.price == 6100 and c.amount == 6100


def test_owner_sum_of_rent_and_onetime_fee_never_replaces_rent():
    c = pg(BLUE | dict(other_charges="joining fee 5700 once"), dict(total=11800), bargain=False, questions=[])
    hear(c, "6100 with food, joining fee 5700 one time")
    hear(c, "So first month total 11800")
    assert c.facts.price == 6100 and c.amount == 6100


def test_time_numbers_not_expanded_to_thousands():
    assert in_full("Gate closes at 11", 7000) == "Gate closes at 11"
    assert in_full("Come before 11", 7000) == "Come before 11"
    assert in_full("Room is on floor 11", 7000) == "Room is on floor 11"


@pytest.mark.parametrize("words, note", [
    ("11800?", dict(price=11800)),
    ("Around 11800", dict(price=11800)),
    ("11000 to 12000", dict(price=11800)),
    ("Maybe 5500", dict(price=5500)),
])
def test_doubtful_number_never_replaces_clear_price_silently_or_becomes_rival_quote(words, note):
    c = pg(BLUE, note, questions=[])
    hear(c, "6100 with food")
    say = hear(c, words)
    assert c.facts.price == 6100
    if not words.endswith("?"):
        assert say.move == "all_in"
        assert c.board.rival_below("other", 20000, ("food",)) is None


def test_raised_price_is_questioned_and_not_firm_on_board_for_other_calls():
    c = pg(BLUE, dict(price=11800), bargain=False, questions=[])
    hear(c, "6100 with food")
    say = hear(c, "11800")
    assert say.move == "went_up"
    latest = c.board.latest("a")
    assert latest is not None and not latest.firm
    assert c.board.rival_below("other", 20000, ("food",)) is None


def test_sudden_misheard_drop_is_not_firm_on_board_for_other_calls():
    c = pg(BLUE, dict(price=1800), bargain=False, questions=[])
    hear(c, "6100 with food")
    hear(c, "1800")
    latest = c.board.latest("a")
    assert latest is not None and not latest.firm
    assert c.board.rival_below("other", 20000, ("food",)) is None
