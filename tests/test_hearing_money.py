"""Hearing and money on a phone link. Made-up lines only.
- An answer that cuts in over the end of her line is still an answer.
- "Your voice cut out" is said once a call at most.
- A clock number ("10 baje", "9:45") is never filled out to thousands, and "why 9000?" never names theirs.
- The owner's comment on her offer is never a charge, so a yes after it is not turned down.
- A cut-in is kept whole, as they said it; one with an amount of ours in it stays unclear.
- When unsure, everything else behaves as before."""
import asyncio

import pytest

from caller import person
from caller.agent import Place
from tests.test_bargaining import BASE, FIRST, pg
from tests.test_calls import hear

FIXED = "So that's 1500 rupees. Fixed?"


def heard(ours, words, cut_in):
    line = person.PersonLine(None, Place("you", "You", "hi-IN"))
    line.saying = ours
    if cut_in:
        line.interrupted.set()
    return line._heard(words, True)


@pytest.mark.parametrize("words", ["No no, make it 1400 and that's final", "नहीं नहीं, 1400 कर दो, last है", "లేదు, 1400 ఇవ్వండి చాలు"])
def test_an_answer_that_cuts_in_over_her_line_is_heard(words):
    assert heard(FIXED, f"Fixed? {words}", cut_in=True) == (f"Fixed? {words}", False)
    assert heard(FIXED, f"Fixed? {words}", cut_in=False)[1], "without the cut-in it may be our echo: still unclear"


@pytest.mark.parametrize("words", ["No no, 7000-8000 only, food is extra, 2000 more?", "Look brother, food is extra, 2000 more on top?"])
def test_a_cut_in_keeps_their_words_as_they_said_them(words):
    assert heard("Can it be 6000 a month?", words, cut_in=True) == (words, False)


@pytest.mark.parametrize("words", ["6000 a month? No, 7.5 thousand per month final", "Yes, 6000 is fine for sharing, single is 8000"])
def test_a_cut_in_with_an_amount_of_ours_stays_unclear(words):
    assert heard("Can it be 6000 a month?", words, cut_in=True) == (words, True)


@pytest.mark.parametrize("words", ["ok", "haan haan", "1500 rupees fixed no", "fixed 1400"])
def test_a_short_or_mostly_echo_cut_in_stays_unclear(words):
    assert heard(FIXED, words, cut_in=True)[1]


@pytest.mark.parametrize("place", ["a", "b", "c", "d"])
def test_your_voice_cut_out_is_said_once_a_call(place):
    c = pg(BASE, place=place)
    hear(c, FIRST)
    said = [asyncio.run(c.hear("some words over hers", mixed=True)).text.lower() for _ in range(3)]
    assert sum("cut out" in s for s in said) == 1


@pytest.mark.parametrize("words, kept, filled", [("Gate shuts at 10 baje, 8 kar do", "10 baje", "8000"),
                                                 ("रात 9:45 तक आना है, 8 कर दो", "9:45", "8000"),
                                                 ("రాత్రి 10 గంటలకు గేట్, 8 ఇవ్వండి", "10 గంటలకు", "8000"),
                                                 ("come by 10 pm, 8 is fine", "10 pm", "8000")])
def test_a_clock_number_is_never_filled_out_to_thousands(words, kept, filled):
    c = pg(BASE)
    hear(c, FIRST)
    out = c._in_full_but_hours(words, 9000)
    assert kept in out and filled in out and "10000" not in out and "10,000" not in out


@pytest.mark.parametrize("words, rest", [("Final is 8.00 per month", "Final is 8.00 per month"), ("Within 10, rent 8 only", "Within 10, rent 8 only"),
                                         ("10 बजे गेट बंद होता है, 8 तक हो जाएगा", " गेट बंद होता है, 8 तक हो जाएगा")])
def test_anything_but_a_clock_number_is_filled_out_as_before(words, rest):
    c = pg(BASE)
    hear(c, FIRST)
    assert c._in_full_but_hours(words, 9000).endswith(c._in_full(rest, 9000))


@pytest.mark.parametrize("words, price", [("खाना शामिल है, 8 कर दो", 8000), ("रात का खाना भी, 8 कर दो", 8000),
                                          ("night dinner included, make it 8", 8000), ("రాత్రి భోజనం కూడా, 8 ఇవ్వండి", 8000),
                                          ("7 baje ke baad aana, 7.5 kar do", 7500)])
def test_meal_words_and_a_clock_elsewhere_keep_a_short_price(words, price):
    c = pg(BASE)
    hear(c, FIRST)
    c.client.notes = [dict(price=price)]
    hear(c, words)
    assert c.facts.price == price


@pytest.mark.parametrize("words", ["Why 12000?", "12000 क्यों?", "12000 ఎందుకు?"])
def test_why_an_amount_does_not_name_their_price(words):
    c = pg(BASE)
    hear(c, FIRST)
    c.client.notes = [dict(price=12000)]
    say = hear(c, words)
    assert c.facts.price == 9000 and say.move != "went_up"


@pytest.mark.parametrize("words", ["Why? 8000 is my final price.", "क्यों भाई, 8000 से कम नहीं होगा", "8000 से कम क्यों बोल रहे हो", "Why ask for less but 8000 is final"])
def test_a_why_not_touching_the_number_keeps_their_price(words):
    c = pg(BASE)
    hear(c, FIRST)
    c.client.notes = [dict(price=8000)]
    hear(c, words)
    assert c.facts.price == 8000


def test_a_comment_on_our_offer_is_not_a_charge_and_a_yes_after_it_counts():
    c = pg(BASE, questions=[])
    assert hear(c, FIRST).move == "counter"
    ours = c.offer
    c.client.notes = [dict(other_charges=[dict(name="current bill", amount=ours, per="month")])]
    say = hear(c, f"{ours} is very low")
    assert say.move != "went_up" and not c.facts.other_charges and c.so_far == 9000
    for _ in range(3):                  # until she names her amount again
        c.client.notes = [{}]
        if (say := hear(c, "Okay")).move == "counter":
            break
    assert say.move == "counter"
    c.client.notes = [dict(agreed_to_our_amount=True)]
    say = hear(c, "Okay, done")
    assert say.move not in ("walk_over", "push", "counter") and c.amount == c.offer


@pytest.mark.parametrize("words, name", [("{} is very low, {} एडवांस अलग से लगेगा, किराया 9000 है", "advance"),
                                         ("{} is too low. {} for AC is separate, rent is 9000", "AC"),
                                         ("{} is the joining fee, rent is 9000", "joining fee")])
def test_a_named_charge_equal_to_our_offer_is_kept(words, name):
    c = pg(BASE)
    hear(c, FIRST)
    ours = c.offer
    c.client.notes = [dict(price=9000, other_charges=[dict(name=name, amount=ours, per="once")])]
    hear(c, words.format(ours, ours))
    assert any(x.amount == ours for x in c.standing)


@pytest.mark.parametrize("words", [
    "Why 8000? 8000 is my final price",
    "Why 8000? It is 8,000 with food",
    "Why 8000? That is my final price, 8 thousand",
    "8000 क्यों? 8000 ही फाइनल है",
    "Why 8? 8 is final",
])
def test_a_price_repeated_after_why_is_still_their_price(words):
    c = pg(BASE)
    hear(c, FIRST)
    c.client.notes = [dict(price=8000)]
    hear(c, words)
    assert c.facts.price == 8000 and not c.muddled


@pytest.mark.parametrize("words, name", [
    ("5500 is very low, 5500 for parking is separate, rent is 9000", "parking"),
    ("5500 is too low, 5500 caution money is separate, rent is 9000", "caution money"),
    ("5500 is too low, 5.5 thousand is refundable security, rent is 9000", "security"),
])
def test_repeating_an_offer_as_a_charge_keeps_the_charge(words, name):
    c = pg(BASE, questions=[])
    hear(c, FIRST)
    assert c.offer == 5500
    c.client.notes = [dict(price=9000, other_charges=[dict(name=name, amount=5500, per="once")])]
    hear(c, words)
    assert any(x.amount == 5500 for x in c.standing)


@pytest.mark.parametrize("words", [
    "9000 rent, gate shuts at 10 pm, 8 for parking",
    "8 for parking, gate closes 10 pm, rent 9000",
    "9000 rent before 10 pm, 8 entry",
])
def test_a_clock_does_not_split_off_an_unrelated_small_number(words):
    c = pg(BASE)
    hear(c, FIRST)
    assert c._in_full_but_hours(words, 9000) == words
    c.client.notes = [dict(price=8000)]
    hear(c, words)
    assert c.facts.price == 9000


@pytest.mark.parametrize("amount", [
    "5.5 thousand", "५५००", "साढ़े पाँच हज़ार", "5,500", "5500rs", "5500/-",
    "౫౫౦౦", "five thousand five hundred",
])
def test_the_same_amount_in_another_form_is_unclear_on_a_cut_in(amount):
    words = f"No, {amount} is too low"
    assert heard("Can it be ₹5,500 a month?", words, cut_in=True) == (words, True)


@pytest.mark.parametrize("words, wrong", [
    ("Gate closes at 10:30, before 11", 11000),
    ("Gate closes 10:30, 11 lopu", 11000),
    ("గేట్ 10:30, 11 లోపు క్లోజ్ అవుతుంది", 11000),
    ("రాత్రి 10:30, 11 లోపల రావాలి", 11000),
    ("రాత్రి 10:30, పదకొండు లోపు రావాలి", 11000),
    ("10:30, 11 కి గేట్ క్లోజ్", 11000),
    ("10 baje gate band hota hai", 10000),
    ("10 बजे गेट बंद होता है", 10000),
    ("10 gantalaku gate close", 10000),
    ("10 గంటలకు గేట్ మూస్తారు", 10000),
    ("raat 10 tak aa jana", 10000),
    ("raat ko 10 baje", 10000),
    ("रात 10 तक आ जाना", 10000),
    ("రాత్రి 10 వరకు రావాలి", 10000),
    ("raatri 10 varaku", 10000),
    ("night 10 curfew", 10000),
    ("Come before 11", 11000),
    ("11 se pehle aana hai", 11000),
    ("11 से पहले आना है", 11000),
    ("11 ముందు రావాలి", 11000),
    ("11 lopu vacheyali", 11000),
    ("11 లోపు వచ్చేయాలి", 11000),
    ("11 ke andar aa jao", 11000),
    ("11 के अंदर आ जाओ", 11000),
    ("Be back by 11", 11000),
    ("No entry after 9", 9000),
    ("9 ke baad gate band", 9000),
    ("9 के बाद गेट बंद", 9000),
    ("9 tarvata entry ledu", 9000),
    ("9 తర్వాత ఎంట్రీ లేదు", 9000),
    ("10:30 tak aa jana", 10000),
    ("10:30 तक आ जाना", 10000),
    ("10:30 వరకు రావాలి", 10000),
    ("10:30, 11 tak aa jana", 11000),
    ("10:30, 11 వరకు రావాలి", 11000),
])
def test_times_in_hindi_telugu_and_english_are_never_money_and_7500_holds(words, wrong):
    c = pg(dict(available="yes", price=7500, item_1="included"), questions=[])
    hear(c, "7500 with food")
    assert c.facts.price == 7500 and c.amount == 7500
    assert c._in_full_but_hours(words, 7500) == words
    c.client.notes = [dict(price=wrong)]
    say = hear(c, words)
    assert c.facts.price == 7500 and c.amount == 7500
    assert say.move != "went_up" and not c.muddled and f"{wrong:,}" not in say.text


@pytest.mark.parametrize("note", [
    dict(price=11000),
    dict(total=11000),
    dict(price=11),
    dict(price=1030),
    dict(price=10500),
    dict(other_charges=[dict(name="curfew", amount=11000, per="month")]),
])
def test_time_note_variants_never_replace_7500_rent(note):
    c = pg(dict(available="yes", price=7500, item_1="included"), questions=[])
    hear(c, "7500 with food")
    c.client.notes = [note]
    say = hear(c, "Gate closes 10:30, 11 lopu")
    assert c.facts.price == 7500 and c.amount == 7500
    assert not c.standing and say.move != "went_up" and not c.muddled


@pytest.mark.parametrize("words, price", [
    ("Rent is 7500, gate closes 10:30, 11 lopu", 7500),
    ("7,500 అద్దె, రాత్రి 10:30, 11 లోపు రావాలి", 7500),
    ("7.5 a month, gate shuts 10:30, before 11", 7500),
    ("7న్నర వేలు అద్దె, 11 లోపు రావాలి", 7500),
    ("साढ़े सात हज़ार किराया, रात 10 के अंदर आना", 7500),
    ("Gate closes at 10 baje, rent is 10000", 10000),
    ("Gate closes at 10 baje, 10 kar do", 10000),
])
def test_stated_rent_beside_a_time_still_holds(words, price):
    c = pg(dict(available="yes", price=9000, item_1="included"), questions=[])
    hear(c, "9000 with food")
    c.client.notes = [dict(price=price)]
    hear(c, words)
    assert c.facts.price == price and c.amount == price and not c.muddled


def test_decimal_half_thousand_outside_time_span_is_not_rejected_as_time():
    from caller.money import is_time_amount
    assert not is_time_amount(10500, "Gate closes at 10:30, rent is 10.5")
    assert is_time_amount(10500, "Gate closes at 10:30")
