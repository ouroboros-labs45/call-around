"""When a single reply contradicts itself: ask once right then naming both, never twice, never when hurried."""
from dataclasses import replace

import pytest

from caller import before, changed
from caller.agent import Call, Place
from caller.answer import row
from caller.board import Board
from caller.examples import PG
from caller.lines import LINES, line
from caller.tongues import CAPTIONS
from tests.test_calls import Fake, hear, settled

DEPOSIT, NIGHT = PG.brief.questions[0].label, PG.brief.questions[2].label
QUIET = replace(
    PG.brief,
    reason={},
    bargain=False,
    budget=None,
    limit=None,
    questions=[replace(q, less={}) for q in PG.brief.questions],
)
FIRST = dict(available="yes", price=8000, item_1="included", other_charges="none", english="Yes, 8000 with food, nothing else")
SAID = "Yes, 8000 with food, nothing else"


def make_call(*notes, lang="en-IN", brief=QUIET, **more):
    c = Call(Fake(*notes, **more), brief, Place("a", "Neem Tree", lang), Board(), practice=True)
    c.start()
    return settled(c)


def clash_asks(c):
    return [h for h in c.history if h["who"] == "us" and any(m.startswith("changed:") for m in h["moves"])]


def test_every_supported_language_has_short_either_line():
    for lang, lines in LINES.items():
        assert "either" in lines, lang
        text = line(lang, "either", before="11 PM", after="1 AM")
        assert "11 PM" in text and "1 AM" in text and text.endswith("?"), (lang, text)
    cap = line("ta-IN", "either", caption_of="ta-IN", before="11 PM", after="1 AM")
    assert "either" in CAPTIONS and "11 PM" in cap and "1 AM" in cap


def test_neem_tree_asks_right_then_and_takes_the_reply():
    reply = "Deposit oka 6500 untundi andi. Ika night entry 1:00 AM varaku allowed, kaani 11:00 PM lopu andaru undaali."
    gloss = "Deposit will be around 6500. And night entry is allowed until 1:00 AM, but everyone must be back by 11:00 PM."
    c = make_call(
        FIRST,
        dict(answer_1="6500", answer_3="by 11:00 PM, until 1:00 AM", english=gloss),
        dict(answer_3="11 PM", english="11 PM"),
        *[dict(english="yes")] * 5,
        lang="te-IN",
    )
    hear(c, SAID)
    say = hear(c, reply)
    assert say.move == f"changed:answer:{NIGHT}"
    assert "11 PM" in say.text and "1 AM" in say.text
    assert "Is it 11 PM or 1 AM?" in (say.english or "")

    hear(c, "11 గంటలకు అండి" if False else "11 PM")
    assert c.facts.answers[NIGHT] == "11 PM"
    assert row(c)["changed"] == []
    assert len(clash_asks(c)) == 1


def test_still_unclear_keeps_both_for_check_yourself_and_never_asks_twice():
    reply = "Night entry is allowed until 1:00 AM, but everyone must be back by 11:00 PM."
    c = make_call(
        FIRST,
        dict(answer_3="by 11:00 PM, until 1:00 AM", english=reply),
        dict(answer_3="maybe 11 or 1", english="Maybe 11 or 1, depends"),
        *[dict(english="yes")] * 6,
    )
    hear(c, SAID)
    say = hear(c, reply)
    assert say.move == f"changed:answer:{NIGHT}" and say.text == "Is it 11 PM or 1 AM?"

    next_say = hear(c, "Maybe 11 or 1, depends")
    assert not next_say.move.startswith("changed:")
    assert len(clash_asks(c)) == 1
    assert c.asked.get(f"ask:{NIGHT}", 0) >= 2

    r = row(c)
    assert len(r["changed"]) == 1
    assert r["changed"][0]["before"] == "11 PM" and r["changed"][0]["after"] == "1 AM"
    leaves = before.place(c.brief, r, [r])["leaves"]
    assert any(l["rule"] == "changed" and l["label"] == NIGHT for l in leaves)


@pytest.mark.parametrize("lang, hurry, reply, gloss, expected", [
    ("en-IN", "Be quick, I have other calls.", "Night entry is allowed until 1:00 AM, but everyone must be back by 11:00 PM.",
     "Night entry is allowed until 1:00 AM, but everyone must be back by 11:00 PM.", ("11 PM", "1 AM")),
    ("hi-IN", "जल्दी बताओ, दूसरे calls आ रहे हैं।", "रात में 1:00 AM तक entry है, पर सबको 11:00 PM तक वापस आना होगा।",
     "Night entry is allowed until 1:00 AM, but everyone must be back by 11:00 PM.", ("11 PM", "1 AM")),
    ("te-IN", "త్వరగా చెప్పండి, వేరే calls ఉన్నాయి.", "రాత్రి 1:00 AM వరకు entry, కానీ 11:00 PM లోపు అందరూ ఉండాలి.",
     "Night entry is allowed until 1:00 AM, but everyone must be back by 11:00 PM.", ("11 PM", "1 AM")),
])
def test_never_asks_when_owner_is_in_a_hurry(lang, hurry, reply, gloss, expected):
    c = make_call(
        FIRST,
        dict(english=hurry),
        dict(answer_3="by 11:00 PM, until 1:00 AM", english=gloss),
        *[dict(english="yes")] * 5,
        lang=lang,
    )
    hear(c, SAID)
    hear(c, hurry)
    say = hear(c, reply)
    assert not say.move.startswith("changed:")
    assert not clash_asks(c)
    assert len(row(c)["changed"]) == 1
    assert (row(c)["changed"][0]["before"], row(c)["changed"][0]["after"]) == expected


@pytest.mark.parametrize("lang, words, gloss, ans", [
    ("en-IN", "Deposit is 5000, advance is 8000", "Deposit is 5000, advance is 8000", "5000, 8000"),
    ("hi-IN", "डिपॉजिट 5000 है, एडवांस 8000 है", "Deposit is 5000, advance is 8000", "5000, 8000"),
    ("te-IN", "డిపాజిట్ 5000, అడ్వాన్స్ 8000", "Deposit is 5000, advance is 8000", "5000, 8000"),
])
def test_deposit_two_amounts_asks_once_and_resolves(lang, words, gloss, ans):
    c = make_call(
        FIRST,
        dict(answer_1=ans, english=gloss),
        dict(answer_1="5000", english="5000"),
        *[dict(english="yes")] * 5,
        lang=lang,
    )
    hear(c, SAID)
    say = hear(c, words)
    assert say.move == f"changed:answer:{DEPOSIT}"
    assert "₹5,000" in say.text and "₹8,000" in say.text
    hear(c, "5000")
    assert c.facts.answers[DEPOSIT] == "5000"
    assert row(c)["changed"] == []


@pytest.mark.parametrize("lang, words, gloss", [
    ("en-IN", "Food is included, food is extra", "Food is included, food is extra"),
    ("hi-IN", "खाना शामिल है, खाना अलग से है", "Food is included, food is extra"),
    ("te-IN", "భోజనం ఇందులోనే ఉంది, భోజనం విడిగా", "Food is included, food is extra"),
])
def test_included_and_extra_for_same_item_asks_once(lang, words, gloss):
    c = make_call(
        dict(available="yes", price=8000, other_charges="none", english="Yes, 8000, nothing else"),
        dict(item_1="included", english=gloss),
        dict(item_1="extra", english="extra"),
        *[dict(english="yes")] * 5,
        lang=lang,
    )
    hear(c, "Yes, 8000, nothing else")
    say = hear(c, words)
    assert say.move == "changed:item:food"
    assert "?" in say.text
    hear(c, "extra")
    assert c.facts.covers["food"].state == "extra"
    assert row(c)["changed"] == []


@pytest.mark.parametrize("lang, words, gloss, heard", [
    # Ranges
    ("en-IN", "Night timings are 10:30 PM to 6:30 AM", "Night timings are 10:30 PM to 6:30 AM", dict(answer_3="10:30 PM to 6:30 AM")),
    ("en-IN", "Visit between 4 PM and 7 PM", "Visit between 4 PM and 7 PM", dict(answer_3="4 PM to 7 PM")),
    ("hi-IN", "रात 10:30 बजे से सुबह 6:30 बजे तक", "10:30 PM to 6:30 AM", dict(answer_3="10:30 PM to 6:30 AM")),
    ("te-IN", "సాయంత్రం 4 గంటల నుండి 7 గంటల వరకు", "4 PM to 7 PM", dict(answer_3="4 PM to 7 PM")),
    ("en-IN", "Deposit 5000 to 8000", "Deposit 5000 to 8000", dict(answer_1="5000 to 8000")),
    # Rule with an exception
    ("en-IN", "Gate closes at 10 PM, later if you inform us", "Gate closes at 10 PM, later if you inform us", dict(answer_3="10 PM, later if you inform us")),
    ("en-IN", "10 PM, 12 AM except Friday", "10 PM, 12 AM except Friday", dict(answer_3="10 PM, 12 AM except Friday")),
    ("hi-IN", "10 बजे तक आना है, बताकर आओगे तो 12 बजे भी चलेगा", "10 PM, 12 AM if you inform us", dict(answer_3="10 PM, later if you inform")),
    ("te-IN", "10 గంటలకు, చెబితే 12 గంటల వరకు", "10 PM, 12 AM if you inform us", dict(answer_3="10 PM, later if you inform")),
    # Weekday and weekend times
    ("en-IN", "10 PM weekdays, 11 PM weekends", "10 PM weekdays, 11 PM weekends", dict(answer_3="10 PM weekdays, 11 PM weekends")),
    ("hi-IN", "सोमवार से शुक्रवार 10 बजे, रविवार 11 बजे", "10 PM weekdays, 11 PM Sunday", dict(answer_3="10 PM weekdays, 11 PM Sunday")),
    ("te-IN", "వీక్ డేస్ 10 గంటలకు, వీకెండ్ 11 గంటలకు", "10 PM weekdays, 11 PM weekends", dict(answer_3="10 PM weekdays, 11 PM weekends")),
    # Different room types
    ("en-IN", "Deposit 5000 for single, 8000 for double", "Deposit 5000 for single, 8000 for double", dict(answer_1="5000 single, 8000 double")),
    ("hi-IN", "सिंगल रूम डिपॉजिट 5000, डबल रूम 8000", "Single room deposit 5000, double room 8000", dict(answer_1="5000 single, 8000 double")),
    ("te-IN", "సింగిల్ రూమ్ డిపాజిట్ 5000, డబుల్ 8000", "Single room deposit 5000, double 8000", dict(answer_1="5000 single, 8000 double")),
    # Self-correction
    ("en-IN", "Deposit is 8000, no, 7000", "Deposit is 8000, no, 7000", dict(answer_1="7000")),
    ("en-IN", "Gate closes 10 PM, sorry, 11 PM", "Gate closes 10 PM, sorry, 11 PM", dict(answer_3="11 PM")),
    ("hi-IN", "डिपॉजिट 8000, नहीं 7000", "Deposit 8000, no, 7000", dict(answer_1="7000")),
    ("te-IN", "డిపాజిట్ 8000, కాదు 7000", "Deposit 8000, no, 7000", dict(answer_1="7000")),
    # Rent beside deposit
    ("en-IN", "Rent is 8000, deposit is 5000", "Rent is 8000, deposit is 5000", dict(price=8000, answer_1="5000")),
    ("hi-IN", "किराया 8000 है, डिपॉजिट 5000 है", "Rent is 8000, deposit is 5000", dict(price=8000, answer_1="5000")),
    ("te-IN", "అద్దె 8000, డిపాజిట్ 5000", "Rent is 8000, deposit is 5000", dict(price=8000, answer_1="5000")),
    # Different items (not a clash)
    ("en-IN", "Electricity is included, water is extra", "Electricity is included, water is extra", dict(usual_1="included")),
    # Price lowered while bargaining (not a deposit/time/item clash)
    ("en-IN", "8000, okay 7500 final", "8000, okay 7500 final", dict(price=7500)),
    # Deposit beside deposit processing fee
    ("en-IN", "4500 deposit plus 300 deposit processing fee, one time", "4500 deposit plus 300 deposit processing fee, one time", dict(answer_1="4500")),
])
def test_must_not_ask(lang, words, gloss, heard):
    assert changed.same_turn_clashes(QUIET, heard, words, gloss) == []


@pytest.mark.parametrize("words", [
    "Gate closes at 11 PM and opens at 6 AM.",
    "The gate closes at 11 PM, and morning access is from 6 AM onwards.",
    "Gate closes at 10 PM, come and see at 5 PM.",
    "Dinner at 9 PM, gate at 11 PM.",
    "मेन गेट रात 11 बजे बंद होता है, सुबह 6 बजे खुलता है।",
    "మేము main gate రాత్రి 11 PM కి lock చేస్తాం, మళ్ళీ పొద్దున్న 6 AM కి open చేస్తాం అండి.",
])
def test_two_times_for_two_things_are_no_clash(words):
    """From real runs, 28 Dec: closing and opening times were taken for a contradiction."""
    b = PG.brief
    assert not any(changed.same_turn_clashes(b, {f"answer_{i}": words}, words, words) for i in range(1, len(b.questions) + 1))
