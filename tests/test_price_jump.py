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


def test_blue_door_hindi_rent_plus_deposit_move_in_total_is_never_monthly_rent():
    c = pg(
        dict(available="yes", price=6100, item_1="included"),
        dict(price=5900),
        dict(price=5900, total=11800),
        dict(price=5900, total=11800),
        dict(price=5900, total=11800),
        lang="hi-IN", questions=[],
    )
    hear(c, "6100 महीना है, सब कुछ included.")
    hear(c, "5900 कर दूंगा, बस।")
    say1 = hear(c, "5900 rent और एक महीने का deposit, total 11800 देने होंगे।")
    assert c.facts.price == 5900 and c.amount == 5900 and say1.move != "went_up"
    assert c.board.latest("a").amount == 5900
    say2 = hear(c, "5900 किराया और 5900 deposit, total 11800.")
    assert c.facts.price == 5900 and c.amount == 5900 and say2.move != "went_up"
    say3 = hear(c, "11800 महीना नहीं, total है! किराया 5900 है।")
    assert c.facts.price == 5900 and c.amount == 5900 and say3.move != "went_up"


@pytest.mark.parametrize("lang, line1, line2, line3", [
    ("en-IN", "5900 rent and one month deposit, total 11800", "5900 rent and 5900 deposit, total 11800", "11800 is not a month, it is the total! Rent is 5900."),
    ("te-IN", "5900 అద్దె, ఒక నెల deposit, మొత్తం 11800", "5900 అద్దె, 5900 deposit, మొత్తం 11800", "11800 నెలకు కాదు, మొత్తం! అద్దె 5900."),
])
def test_rent_plus_deposit_move_in_total_in_english_and_telugu(lang, line1, line2, line3):
    c = pg(
        dict(available="yes", price=6100, item_1="included"),
        dict(price=5900, total=11800),
        dict(price=5900, total=11800),
        dict(price=5900, total=11800),
        lang=lang, questions=[],
    )
    hear(c, "6100 with food")
    for words in (line1, line2, line3):
        say = hear(c, words)
        assert c.facts.price == 5900 and c.amount == 5900 and say.move != "went_up"
        assert c.board.latest("a").amount == 5900


def test_maintenance_plus_rent_is_monthly_and_shown_as_rent_plus_charges():
    c = pg(
        dict(available="yes", price=5900, item_1="included", other_charges="maintenance 500 month"),
        dict(agreed_to_our_amount=True),
        bargain=False, questions=[],
    )
    say = hear(c, "5900 rent with food and 500 monthly maintenance, total 6400")
    assert say.move == "confirm"
    assert c.amount == 5900 and c.extra == 500 and c.total == 6400
    hear(c, "Yes, fixed")
    r = row(c)
    assert r["amount"] == 5900 and r["to_compare"] == 6400
    assert "₹5,900 a month plus ₹500 extra" in answer(c.brief, [r])["title"]



@pytest.mark.parametrize("words", ["Rent 6500, Deposit 8000. మొత్తం 14500 కడితే సరిపోతుంది అండి.", "అయ్యో, అది కాదు అండి! Rent 6500, Deposit 8000... మొత్తం కలిపి 14500 అంటున్నాను.",
                                   "Rent 6500, deposit 8000, total 14500", "किराया 6500, deposit 8000, कुल 14500 देना होगा।"])
@pytest.mark.parametrize("note", [dict(total=14500), dict(price=6500, total=14500), dict(price=14500), dict(price=6500)])
def test_a_new_rent_beside_its_deposit_and_their_sum(words, note):
    """Real run, 28 Dec: she asked how it had become 14,500 a month, and then read 14,500 back."""
    c = pg(BLUE | dict(price=7000), note, questions=[])
    hear(c, "7000 with food")
    say = hear(c, words)
    assert "14,500" not in say.text and say.move != "went_up" and c.amount in (6500, 7000) and c.total in (None, 6500, 7000)
    if note.get("price") == 6500:
        assert c.amount == 6500
