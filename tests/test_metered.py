"""Electricity by the meter: our amount says it is separate, the limit covers the rent and the fixed monthly charges, and the page says what is not counted."""
from dataclasses import replace

import pytest

from caller.agent import Call, Place
from caller.aloud import aloud
from caller.answer import answer, rank, row
from caller.board import Board, Quote
from caller.charges import Charge, by_the_meter
from caller.haggle import ELECTRICITY
from tests.test_calls import Fake, hear, settled
from tests.test_totals import ASKS, FOOD, ROOM, call, end, offers

SEPARATE = dict(name="electricity", amount=None, per="unclear")
RENT = "9000 with food, electricity separate as per the meter"


def metered(*more, brief=ROOM, limit=7500, words=RENT, lang="en-IN", **first):
    c = call(brief, limit, FOOD | dict(price=9000, other_charges=[SEPARATE]) | first, *more, *[{}] * 9, lang=lang)
    hear(c, words)
    return c


def bargained(c, words="No"):
    while not offers(c) and c.outcome == "in progress":
        hear(c, words)
    return offers(c)


@pytest.mark.parametrize("words, asked, result", [
    ("electricity separate, as per the meter", False, True), ("Current bill you pay yourself", False, True), ("electricity is 8 rupees a unit", False, True), ("बिजली मीटर से", False, True), ("బిజలీ కాదు, కరెంట్ బిల్ మీరే కట్టాలి", False, True), ("By the meter", True, True), ("As per units", True, True),
    ("electricity is extra", False, None), ("water is by the meter", False, None), ("electricity is included, water by the meter", False, None), ("By the meter", False, None), ("Yes", True, None), ("There is no meter for electricity", False, None),
    ("electricity is fixed, 1500", False, False), ("Fixed", True, False), ("There is no meter, it is fixed", True, False)])
def test_by_the_meter_only_when_they_say_so(words, asked, result):
    assert by_the_meter(words, asked) is result


@pytest.mark.parametrize("lang, words, said", [("en-IN", RENT, "electricity separate"), ("hi-IN", "9000 खाने के साथ, बिजली अलग, मीटर से", "current bill अलग"), ("te-IN", "9000 భోజనంతో, కరెంట్ విడిగా, మీటర్ ప్రకారం", "కరెంట్ విడిగా")])
def test_she_names_the_rent_and_says_electricity_is_separate(lang, words, said):
    c = metered(words=words, lang=lang)
    assert bargained(c, {"hi-IN": "नहीं", "te-IN": "లేదు"}.get(lang, "No")) and all(said in x for x in offers(c))
    r = end(c)
    assert not r["firm"] and c.outcome == "too high, so we left it", "9000 is still over the limit"


@pytest.mark.parametrize("lang", ["ta-IN", "bn-IN", "mr-IN"])
def test_the_other_languages_say_it_too(lang):
    c = metered(lang=lang)
    assert bargained(c) and all(ELECTRICITY.say[lang] in x for x in offers(c))


def test_the_limit_covers_the_rent_and_the_fixed_monthly_charges():
    c = metered(words=RENT + ", maintenance 900", other_charges=[SEPARATE, dict(name="maintenance", amount=900, per="month")])
    for x in bargained(c):
        assert c.last_amount + 900 <= 7000 and "electricity separate" in x
    c.client.notes.insert(0, dict(english="x", price=7000))
    hear(c, "7000 is final")
    r = end(c)
    assert c.outcome != "price agreed" and r["to_compare"] == 7900
    c = metered(dict(price=6500), words=RENT + ", maintenance 900", other_charges=[SEPARATE, dict(name="maintenance", amount=900, per="month")])
    hear(c, "6500 is final")
    r = end(c)
    assert c.outcome == "price agreed" and r["to_compare"] == 7400 and r["not_counted"] == ["electricity, by use"]


@pytest.mark.parametrize("then, words, move, agreed", [
    (dict(other_charges=[SEPARATE]), "By the meter", True, True), (dict(other_charges=[dict(name="electricity", amount=1500, per="month")]), "Fixed, 1500 a month", False, False), ({}, "It is extra", False, False)])
def test_only_extra_is_asked_about_once(then, words, move, agreed):
    c = metered(then, words="7000 with food, electricity is extra", price=7000, brief=replace(ROOM, bargain=False))
    while c.history[-1]["move"] != "meter":
        assert not offers(c)
        c.client.notes.insert(0, dict(english="x"))
        hear(c, "Hm")
    say = hear(c, words)
    r = end(c)
    assert say.move != "meter" and [h.get("move") for h in c.history].count("meter") == 1
    assert (c.outcome == "price agreed") == r["firm"] == agreed and bool(c.separate) == move
    assert ("electricity separate" in answer(c.brief, [r])["title"]) == agreed


def test_so_much_a_unit_is_the_meter_and_not_an_amount():
    c = metered(words="7000 with food, electricity 9 rupees a unit extra", price=7000, other_charges=[dict(name="electricity", amount=9, per="unclear")])
    assert c.separate and c.total == 7000 and "9" not in (c.facts.other_charges or "")


@pytest.mark.parametrize("extra, words", [(dict(name="laundry", amount=None, per="unclear"), "laundry extra"), (dict(name="electrician", amount=None, per="unclear"), "electrician extra by the meter")])
def test_other_charges_that_are_not_known_keep_the_amount_unspoken(extra, words):
    c = metered(words=f"7400 with food, electricity as per the meter, {words}", price=7400, other_charges=[SEPARATE, extra])
    for _ in range(5):
        hear(c, "No")
    assert not offers(c) and c.total is None
    r = end(c)
    assert not r["firm"] and c.outcome != "price agreed"


def test_a_fixed_amount_later_is_counted_and_included_drops_it():
    c = metered(dict(other_charges=[dict(name="electricity", amount=1500, per="month")]))
    hear(c, "Electricity is 1500 a month fixed")
    assert not c.separate and c.total == 10500
    c = metered(dict(price=9000, other_charges=[dict(name="electricity", amount=0, per="unclear")], usual_1="included"))
    hear(c, "Okay, 9000 and electricity is included, no extra")
    assert not c.separate and c.total == 9000


# ---- another place's price ----

METER, FEE = ("electricity", None, "meter"), ("joining fee", 1000, "once")


def board(*separate, unknown=False):
    return Board([Quote("b", "B Place", 6500, ("food",), True, "6500", 1, separate=separate, open=unknown)])


@pytest.mark.parametrize("theirs, unknown, ours, told, leave", [((), False, (), True, True), ((), False, (METER,), True, True), ((METER,), False, (), True, False), ((METER,), False, (METER,), True, True), ((METER, FEE), False, (METER,), True, False), ((), True, (), False, False)])
def test_what_another_place_leaves_out(theirs, unknown, ours, told, leave):
    """It is told with what it leaves out. "It is cheaper elsewhere, so leave it" is only for a price that leaves out no more than this one."""
    b = board(*theirs, unknown=unknown)
    assert bool(b.rival_below("a", 9000, ("food",))) == told and bool(b.as_good("a", 9000, ("food",), [Charge(*x) for x in ours])) == leave


def test_another_places_price_says_what_it_leaves_out():
    for apart in ((METER,), (METER, FEE), ()):
        c = Call(Fake(dict(english="x") | FOOD | dict(price=9000, other_charges=[SEPARATE]), *[dict(english="x")] * 9), ROOM, Place("a", "A Place", "en-IN"), board(*apart), practice=True, too_much=lambda n: n > 7500)
        c.start()
        settled(c)
        hear(c, RENT)
        while c.outcome == "in progress" and not [h for h in c.history if h.get("move") == "rival"]:
            hear(c, "No")
        line = next(h["text"] for h in c.history if h.get("move") == "rival")
        assert "6,500" in line and ("electricity separate" in line) == (apart == (METER,)) and ("electricity and joining fee separate" in line) == (len(apart) == 2)


def test_electricity_named_after_the_price_changes_what_others_are_told():
    c = call(ROOM, 7500, FOOD | dict(price=7000, other_charges="none"), dict(other_charges=[SEPARATE]), *[{}] * 9)
    hear(c, "7000 with food, that is final")
    assert c.board.latest("a").separate == ()
    hear(c, "Electricity is separate, by the meter")
    assert [x[2] for x in c.board.latest("a").separate] == ["meter"]


# ---- the page ----

def agreed(brief=ROOM, **first):
    c = metered(brief=brief, words="7000 with food, electricity separate as per the meter, and that is final", price=7000, **first)
    r = end(c)
    assert r["firm"], c.outcome
    return c, r


@pytest.mark.parametrize("brief, note", [(ROOM, {}), (ASKS, dict(answer_1="As per the meter", other_charges=None))])
def test_the_answer_says_what_is_not_counted(brief, note):
    c, r = agreed(brief, **note)
    said = answer(brief, [r])
    assert said["title"] == "A Place: ₹7,000 a month, electricity separate." and "Not in that amount: electricity, by use." in said["detail"]
    for lang, word in (("en-IN", "electricity"), ("hi-IN", "current bill"), ("te-IN", "కరెంట్")):
        text = aloud(brief, said | dict(kind="person"), r, dict(covers={}), lang)
        assert text.lower().count(word) == 1, text


def test_a_place_with_electricity_in_its_price_is_named_beside_it():
    _, r = agreed()
    other = dict(r, place=dict(r["place"], id="b", name="B Place"), separate=[], not_counted=[], to_compare=7200, total_text="₹7,200 a month", other_charges="none", usual=[dict(label="Electricity", state="included", text="Included")])
    rows = sorted([other, r], key=rank)
    assert "B Place agreed to ₹7,200 a month, with electricity in it." in answer(ROOM, rows)["detail"]
