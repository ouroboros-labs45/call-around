import re

import pytest

from caller.lines import LINES
from caller.spoken import HINDI, aloud, in_full
from test_bargaining import BASE, FIRST, hear, pg


@pytest.mark.parametrize("amount, spoken", [
    (6500, "साढ़े छह हज़ार"), (8000, "आठ हज़ार"), (2500, "ढाई हज़ार"), (1500, "डेढ़ हज़ार"),
    (7200, "सात हज़ार दो सौ"), (450, "साढ़े चार सौ"), (350, "साढ़े तीन सौ"), (12500, "साढ़े बारह हज़ार"), (100, "एक सौ")])
def test_an_amount_is_spoken_in_words(amount, spoken):
    assert aloud(f"₹{amount:,} कर दो।", "hi-IN", "month") == f"{spoken} कर दो।"
    assert aloud(f"₹{amount:,} कर दो।", "hi-IN", "job") == f"{spoken} कर दो।"


def test_every_amount_has_words_and_the_monthly_price_is_said_in_full():
    assert len(set(HINDI)) == len(HINDI) == 100
    said = {aloud(f"₹{n:,}", "hi-IN") for n in range(0, 100_000, 50)}
    assert len(said) == 2000 and not any(re.search(r"\d", x) for x in said)
    assert aloud("तो ₹8,000 महीना, खाना मिलाके।", "hi-IN", "month") == "तो आठ हज़ार महीना, खाना मिलाके।"
    assert aloud("₹8,000 a month", "en-IN", "month") == "eight thousand a month"
    assert aloud("deposit ₹8,000 और 1 महीना।", "hi-IN", "month") == "deposit आठ हज़ार और एक महीना।"


@pytest.mark.parametrize("lang, units", [
    ("en-IN", ("hundred", "thousand", "lakh")),
    ("hi-IN", ("सौ", "हज़ार", "लाख")),
    ("te-IN", ("వంద", "వే", "లక్ష")),
    ("ta-IN", ("ணூறு", "ாயிர", "லட்ச")),
    ("kn-IN", ("ನೂರು", "ಸಾವಿರ", "ಲಕ್ಷ")),
    ("ml-IN", ("ണൂറ്", "ായിര", "ലക്ഷ")),
    ("mr-IN", ("शे", "हजार", "लाख")),
    ("bn-IN", ("শো", "হাজার", "লাখ")),
    ("gu-IN", ("સો", "હજાર", "લાખ")),
    ("pa-IN", ("ਸੌ", "ਹਜ਼ਾਰ", "ਲੱਖ")),
    ("od-IN", ("ଶହ", "ହଜାର", "ଲକ୍ଷ")),
])
@pytest.mark.parametrize("amount, kind", [(800, 0), (5500, 1), (8000, 1), (12500, 1), (100000, 2)])
def test_every_language_speaks_amounts_with_unit(lang, units, amount, kind):
    from caller.money import rupees
    for per in ("month", "job"):
        text = aloud(f"deposit ₹{rupees(amount)} और", lang, per)
        assert not re.search(r"\d", text) and "₹" not in text
        assert units[kind] in text or (lang == "ta-IN" and kind == 0 and "நூ" in text) or (lang == "ta-IN" and kind == 1 and "ாயிர" in text) or (lang == "ml-IN" and kind == 0 and "നൂ" in text) or (lang == "ml-IN" and kind == 1 and "ായിര" in text), (lang, amount, text)


@pytest.mark.parametrize("words, amount", [("8 कर दो", 8000), ("साढ़े आठ से कम नहीं", 8500), ("सात दो सौ", 7200), ("8.5 last", 8500), ("eight final", 8000), ("आठ दे देना", 8000), ("ఎనిమిది ఇవ్వండి", 8000)])
def test_a_price_said_short_is_written_out(words, amount):
    assert str(amount) in in_full(words, 9000)


@pytest.mark.parametrize("words", [
    "8 बजे तक", "8 लोग हैं", "8 तारीख से", "deposit 8", "maintenance आठ", "8 का deposit", "8000 कर दो", "10 pm", "2 sharing", "8 days", "एक bed है", "2 कर दो", "बिजली अलग 8"])
def test_other_small_numbers_stay_small(words):
    assert in_full(words, 9000) == words


def test_short_prices_mean_nothing_where_prices_are_small():
    assert in_full("8 कर दो", 800) == "8 कर दो" and in_full("8 कर दो", None) == "8 कर दो"


def test_in_a_call_eight_is_8000_and_is_read_back_in_full():
    c = pg(BASE, dict(price=8000), dict(), dict(), dict(), dict(), questions=[])
    hear(c, FIRST)
    hear(c, "ठीक है, 8 कर दो")
    assert c.so_far == 8000
    for _ in range(6):
        if (say := hear(c, "नहीं, इतना ही")).move.startswith("confirm"):
            break
    assert "8,000" in say.text


def test_hindi_lines_are_spoken_not_written():
    text = " ".join(x for v in LINES["hi-IN"].values() for x in (v if isinstance(v, list) else [v]))
    assert not re.search(r"अच्छा जी|के लिए चाहिए|कृपया|₹|\d", text)


def test_the_first_reaction_names_their_price_even_before_we_know_what_it_covers():
    c = pg(dict(available="yes", price=11000), questions=[])
    say = hear(c, "11000 महीना है")
    assert "11,000" in say.text and "₹0" not in say.text


def test_we_do_not_ask_for_more_and_settle_in_one_breath():
    c = pg(BASE, dict(price=8500), questions=[])
    hear(c, FIRST)
    c.stopped_haggling = True
    c.reacted_at = 0
    say = hear(c, "Okay, 8500")
    assert say.move == "confirm" and "bit more" not in say.text and "No, no" not in say.text


def test_an_offer_at_the_end_of_a_clause_is_said_in_full():
    assert "छह हज़ार" in aloud("अच्छा, ₹6,000। इतने में ठीक है ना?", "hi-IN", "month")
    assert "छह हज़ार" in aloud("ठीक है, थोड़ा मैं बढ़ती हूँ। ₹6,000?", "hi-IN", "month")
    assert "छह हज़ार" in aloud("₹6,000 कर दो।", "hi-IN", "month")


def test_a_written_call_waits_for_the_person_listening_and_only_for_them(tmp_path, monkeypatch):
    import asyncio
    import time

    from caller import hunt as hunts
    from caller.examples import PG
    monkeypatch.setattr(hunts, "RUNS", tmp_path)
    monkeypatch.setattr(hunts, "STILL_THERE", 0.4)
    h = hunts.Hunt(None, PG.brief)

    async def took(n):
        began = time.monotonic()
        await h._keep_pace("p1", n)
        return time.monotonic() - began

    async def go():
        assert await took(0) < 0.05, "nobody is listening"
        h.listened("p1", 0, 0.3)
        assert 0.25 < await took(0) < 0.5
        h.listened("p1", 1, 0.1)
        assert 0.35 < await took(5) < 0.8, "they stopped listening, so it goes on"
    asyncio.run(go())


def test_hindi_amounts_in_english_letters_come_from_the_number():
    from caller.spoken import _hindi, hindi_number_runs, roman_amount
    want = {1500: "dedh hazaar", 2500: "dhaai hazaar", 6000: "chhah hazaar", 6500: "saadhe chhah hazaar", 9500: "saadhe nau hazaar"}
    for n in range(1500, 10_000, 500):
        roman = roman_amount(n)
        assert roman == want.get(n, roman) and roman.endswith("hazaar") and roman.isascii()
        line = f"चलो, {_hindi(n)} महीना, खाना मिलाके। पक्का?"
        assert [r for *_, r in hindi_number_runs(line)] == [roman]


def test_roman_line_keeps_spaces_and_capitals():
    import asyncio
    import server

    class Fake:
        async def roman(self, text, lang="auto"):
            return {"चलो, saadhe chhah hazaar महीना। पक्का?": "Chalo, saadhe chhah hazaar mahina. Pakka?",
                    "dedh hazaar। अरे बाप रे।": "Dedh hazaar. Are baap re."}[text]

    def read(text):
        return asyncio.run(server._romanise(Fake(), [text], text, {}))["roman"][0]

    assert read("चलो, साढ़े छह हज़ार महीना। पक्का?") == "Chalo, saadhe chhah hazaar mahina. Pakka?"
    assert read("डेढ़ हज़ार। अरे बाप रे।") == "Dedh hazaar. Are baap re."


def test_roman_line_passes_the_scripts_language_and_drops_hindi_for_telugu():
    import asyncio
    import server

    seen = []

    class Fake:
        async def roman(self, text, lang="auto"):
            seen.append((text, lang))
            return "mujhe ajnat nahi andi"

    line = "అది నాకు తెలియదు అండి, అడగాలి."
    got = asyncio.run(server._romanise(Fake(), [line], server._flat(line), {}))
    assert seen == [(line, "te-IN")]
    assert got == dict(roman=[None]), "Hindi transliteration for a Telugu line is dropped so the English line shows instead"
    assert server.roman_ok(line, "adi naaku teliyadu andi, adagaali.")
    assert server.roman_ok("ये नहीं पता, पूछना पड़ेगा।", "ye nahi pata, poochna padega.")


def test_half_words_with_unit_without_unit_and_in_a_range():
    from caller.money import is_range, numbers

    # With a unit
    for text, expected in (
        ("साढ़े सात हज़ार", {7500}), ("सवा आठ हज़ार", {8250}), ("पौने नौ हज़ार", {8750}),
        ("डेढ़ हज़ार", {1500}), ("ఒకటిన్నర వేలు", {1500}), ("7న్నర వేలు", {7500}),
        ("ఏడున్నర వేలు", {7500}), ("7 and a half thousand", {7500}), ("seven and a half thousand", {7500}),
    ):
        assert numbers(text) == expected, text

    # Without a unit (short form) and never corrupting "and a half thousand"
    for text, near, expected in (
        ("साढ़े सात", 8000, "7500"), ("सवा आठ", 8000, "8250"), ("पौने नौ", 8000, "8750"),
        ("डेढ़", 3000, "1500"), ("ఒకటిన్నర", 3000, "1500"), ("7న్నర అవుతుంది", 8000, "7500 అవుతుంది"),
        ("ఏడున్నర అవుతుంది", 8000, "7500 అవుతుంది"), ("7 and a half", 8000, "7500"),
        ("seven and a half", 8000, "7500"), ("7 and a half thousand", 8000, "7 and a half thousand"),
        ("seven and a half thousand", 30000, "seven and a half thousand"),
    ):
        assert in_full(text, near) == expected, text

    # In a range
    for text, expected in (
        ("साढ़े सात से आठ हज़ार", {7500, 8000}), ("सवा सात से साढ़े सात हज़ार", {7250, 7500}),
        ("पौने आठ से आठ हज़ार", {7750, 8000}), ("डेढ़ से दो हज़ार", {1500, 2000}),
        ("ఒకటిన్నర నుంచి రెండు వేలు", {1500, 2000}), ("7న్నర నుంచి 8 వేలు", {7500, 8000}),
        ("ఏడున్నర నుంచి ఎనిమిది వేలు", {7500, 8000}), ("7 and a half to 8 thousand", {7500, 8000}),
        ("seven and a half to eight thousand", {7500, 8000}),
    ):
        assert numbers(text) == expected and is_range(text), text


@pytest.mark.parametrize("words, amounts, a_range", [
    ("दो हज़ार पाँच सौ", {2500}, False), ("आठ हज़ार आठ सौ", {8800}, False), ("ఐదు వేల ఐదు వందలు", {5500}, False), ("8 हज़ार पाँच सौ", {8500}, False),
    ("तीन चार हज़ार", {3000, 4000}, True), ("सात आठ हज़ार", {7000, 8000}, True), ("पच्चीस हज़ार पाँच सौ", set(), False),
    ("9000 and a half month deposit", {9000}, False)])
def test_thousands_and_hundreds_in_words_are_one_amount(words, amounts, a_range):
    from caller.money import is_range, numbers
    assert numbers(words) == amounts and is_range(words) == a_range
