import pytest

from caller import inquiry as q
from caller.inquiry import SCHOOL, SCHOOLS, Ask, FindOut, school_page


def row(pid, answers, changed=()):
    return dict(place=dict(id=pid, name=pid), answers=answers, changed=list(changed))


CLEAR = {"Admission fee": "₹25,000 once", "Tuition fee": "₹60,000 a year", "Books and uniform": "₹12,000 a year", "Transport": "₹18,000 a year",
         "Other yearly charges": "₹5,000 a year for activities", "Board": "CBSE", "Class size": "30", "Fee rise next year": "about 8 percent"}
DODGY = CLEAR | {"Transport": "Depends on the route, come to the school", "Other yearly charges": "small charges, will tell at the time of admission"}
CHANGED = CLEAR | {"Tuition fee": "₹25,000 a term"}


def test_find_out_brief_never_asks_price_or_bargains():
    b = SCHOOL.brief()
    assert (b.ask_price, b.bargain, b.place_type) == (False, False, "school")
    assert [x.label for x in b.questions] == [a.label for a in SCHOOL.asks] and len(b.questions) == 8


def test_list_is_one_to_eight_items_and_amounts_say_how_often():
    with pytest.raises(ValueError):
        FindOut("x", "y", "school", asks=SCHOOL.asks + [SCHOOL.asks[0]])
    with pytest.raises(ValueError):
        Ask("Fee", "amount", {"en-IN": "How much?"})
    with pytest.raises(ValueError):
        Ask("Fee", "price", {"en-IN": "How much?"}, "year")
    assert {a.per for a in SCHOOL.fees} == {"once", "year"}


def test_three_practice_schools_with_different_tricks():
    assert len({s.place.id for s in SCHOOLS}) == 3
    assert all(s.asks is None and s.lowest is None for s in SCHOOLS)          # no price to bargain over
    assert all("Never bargain" in s.prompt() for s in SCHOOLS)
    assert set(SCHOOLS[0].truth) == {a.label for a in SCHOOL.asks}
    assert "never say" in SCHOOLS[1].truth["Transport"].lower()
    assert "term" in SCHOOLS[2].truth["Tuition fee"]


def test_clear_school_gets_a_first_year_total():
    f = school_page(SCHOOL, [row("s1", CLEAR)])["files"][0]
    assert f["first_year"] == q.TRUE_FIRST_YEAR["s1"] == 120000
    assert (f["answered"], f["of"], f["missing"]) == (8, 8, [])


def test_dodged_fees_mean_no_total():
    p = school_page(SCHOOL, [row("s2", DODGY)])
    f = p["files"][0]
    states = {i["label"]: i["state"] for i in f["items"]}
    assert states["Transport"] == states["Other yearly charges"] == "dodged"
    assert f["first_year"] is None and p["no_total"] == [dict(id="s2", missing=["Transport", "Other yearly charges"])]
    assert p["totals"] == []


def test_a_changed_fee_is_shown_both_ways_and_not_totalled():
    ch = [dict(what="Tuition fee", before="₹70,000 a year", after="₹25,000 a term")]
    f = school_page(SCHOOL, [row("s3", CHANGED, ch)])["files"][0]
    t = next(i for i in f["items"] if i["label"] == "Tuition fee")
    assert (t["state"], t["before"], t["after"]) == ("changed", "₹70,000 a year", "₹25,000 a term")
    assert f["first_year"] is None and f["missing"] == ["Tuition fee"]


def test_term_fee_counts_three_times_and_none_is_zero():
    f = school_page(SCHOOL, [row("s3", CHANGED | {"Admission fee": "₹30,000 one-time", "Books and uniform": "₹15,000 a year",
                                                     "Transport": "₹20,000 a year", "Other yearly charges": "none"})])["files"][0]
    assert f["first_year"] == q.TRUE_FIRST_YEAR["s3"] == 140000


def test_a_fee_not_said_is_never_guessed():
    f = school_page(SCHOOL, [row("s1", {k: v for k, v in CLEAR.items() if k != "Books and uniform"})])["files"][0]
    assert next(i for i in f["items"] if i["label"] == "Books and uniform")["state"] == "not said"
    assert f["first_year"] is None


def test_two_numbers_in_one_answer_is_not_clear():
    f = school_page(SCHOOL, [row("s1", CLEAR | {"Transport": "₹15,000 to ₹22,000 a year"})])["files"][0]
    assert f["first_year"] is None and f["missing"] == ["Transport"]


def test_page_orders_totals_and_lines_up_each_item():
    p = school_page(SCHOOL, [row("s3", CLEAR | {"Tuition fee": "₹75,000 a year"}), row("s1", CLEAR), row("s2", DODGY)])
    assert [t["id"] for t in p["totals"]] == ["s1", "s3"]
    trans = next(s for s in p["side_by_side"] if s["label"] == "Transport")
    assert trans["by"]["s2"]["state"] == "dodged" and trans["by"]["s1"]["amount"] == 18000


def test_what_still_needs_answer_py_is_written_down():
    assert any("answer.py" in n for n in q.NEEDS_ANSWER) and any("search.py" in n for n in q.NEEDS_ANSWER)


def test_todays_no_price_path_asks_all_eight_and_never_bargains():
    """Offline, with the fake model: a school answers each question in turn. The caller asks every item and names no amount."""
    import asyncio
    import re

    from caller.agent import Call, Place
    from caller.board import Board
    from tests.test_calls import Fake

    notes = [dict(available="yes")] + [{f"answer_{i}": v, "available": "yes"} for i, v in enumerate(CLEAR.values(), 1)]
    c = Call(Fake(*notes), SCHOOL.brief(), Place("s1", "Sunrise Public School", "en-IN"), Board(), practice=True)
    said = [c.start().text]

    async def go():
        for reply in ["Yes, admissions for class 1 are open."] + list(CLEAR.values()):
            s = await c.hear(reply)
            said.append(s.text)
            if s.done:
                break
    asyncio.run(go())
    text = " ".join(said)
    assert not re.search(r"\b(?:discount|less|lower|reduce|best price|final price|kam)\b", text, re.I), text
    asked = [a.label for a in SCHOOL.asks if a.ask["en-IN"].split(",")[0].rstrip("?").lower()[:25] in text.lower()]
    assert len(asked) == 8, (asked, said)
