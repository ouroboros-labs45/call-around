"""How the caller bargains: what it offers, when it goes up, when it stops, and what it never claims."""
import asyncio
import re
from dataclasses import replace

import pytest

from caller.agent import Call, Place
from caller.answer import NOT_MENTIONED, answer, not_mentioned, row
from caller.board import Board, Quote
from caller.examples import AC, PG
from caller.haggle import STYLES, first_offer, next_offer, sweetener, usual_for
from caller.lines import LINES
from caller.practice import HANG_UP, PretendPlace
from tests.test_calls import Fake, hear, settled

STYLE_OF = {"d": 0, "a": 1, "b": 2, "c": 3}          # place ids and the style they get
BASE = dict(available="yes", price=9000, item_1="included")
FIRST = "Yes, 9000 with food"


def pg(*notes, place="a", lang="en-IN", board=None, ready=True, too_much=None, **brief):
    c = Call(Fake(*notes), replace(PG.brief, limit=None, **brief), Place(place, "A PG", lang), board or Board(), practice=True, too_much=too_much)
    c.start()
    return settled(c) if ready else c


def ac(*notes, **brief):
    c = Call(Fake(*notes), replace(AC.brief, **brief), Place("a", "A Repairs", "en-IN"), Board(), practice=True)
    c.start()
    return c


def quote(amount=7000, place="z", covers=("food",), firm=True):
    return Quote(place, "Z PG", amount, covers, firm, str(amount), 1)


# ---- the amounts ----

@pytest.mark.parametrize("ask", [6000, 7600, 8000, 9500, 11000, 20000])
@pytest.mark.parametrize("brief", [PG.brief, AC.brief, replace(PG.brief, budget=None), replace(AC.brief, budget=None)])
def test_the_first_offer_is_low_but_never_over_the_target(brief, ask):
    offer = first_offer(brief, ask)
    assert offer is None or offer < ask and offer <= (brief.budget or ask)
    assert offer is None or offer >= 0.45 * ask or offer >= 0.7 * brief.budget, "not so low that it is an insult"


def test_offers_go_up_step_by_step_and_stop_at_the_target():
    offer, seen = first_offer(PG.brief, 11000), []
    while offer and len(seen) < 20:
        seen.append(offer)
        offer = next_offer(PG.brief, offer, 10000, 11000)
    assert seen == sorted(set(seen)) and seen[0] == 6400 and seen[-1] <= 7500 and len(seen) > 2


@pytest.mark.parametrize("limit", [3000, 5000, 5500, 6000])
def test_an_offer_never_passes_the_private_limit_or_lands_next_to_it(limit):
    brief = replace(PG.brief, budget=None)
    for offer in (first_offer(brief, 11000, lambda n: n > limit), next_offer(brief, 3000, 10000, 11000, lambda n: n > limit)):
        assert offer is None or offer <= limit


def test_we_go_up_only_after_they_came_down():
    c = pg(BASE, {}, dict(price=8500))
    assert hear(c, FIRST).move == "counter" and c.offer == 5600
    assert hear(c, "No, 9000").move == "push" and c.offer == 5600
    say = hear(c, "Okay, 8500")
    assert say.move == "climb" and 5600 < c.offer < 7500


def test_after_an_annoyed_answer_we_go_up_faster():
    calm, annoyed = pg(BASE, dict(price=8500)), pg(BASE, dict(price=8500))
    hear(calm, FIRST), hear(annoyed, FIRST)
    hear(calm, "Okay, 8500"), hear(annoyed, "Are you joking? 8500")
    assert annoyed.offer > calm.offer
    stuck = pg(BASE, {})
    hear(stuck, FIRST)
    assert hear(stuck, "Haha, are you serious?").move == "climb", "the same low number again would only annoy them more"


def test_we_never_offer_more_than_they_or_another_place_ask():
    c = pg(dict(available="yes", price=7000, item_1="extra", item_1_cost=1500), dict(price=6000, item_1="extra"))
    c.offer = 6900
    c.bargained = ["counter"]
    hear(c, "7000 and the food is 1500 extra")
    assert c.offer < 7000
    c = pg(BASE, dict(price=8500), dict(price=8400), dict(price=8300), board=Board([quote(6000)]))
    for words in (FIRST, "8500", "8400", "8300"):
        hear(c, words)
    assert c.offer < 6000


def test_it_stops_when_they_say_twice_that_this_is_the_last_price():
    c = pg(BASE, dict(price=8500), dict(price=8200), {}, {}, questions=[])
    hear(c, FIRST), hear(c, "8500, that is my last price")
    assert hear(c, "8200, final, I told you").move == "include"
    assert hear(c, "No").move == "confirm"


def test_our_offer_is_accepted_only_if_they_do_not_insist_on_their_own():
    for words, amount in (("Okay, done", 5600), ("Okay, 5600 done", 5600), ("Yes, 9000 is final", 9000)):
        c = pg(BASE, dict(agreed_to_our_amount=True))
        hear(c, FIRST), hear(c, words)
        assert c.amount == amount, words


def test_what_will_you_give_gets_our_offer_again_not_a_dont_know():
    c = pg(BASE, dict(asked_us_something=True))
    hear(c, FIRST)
    say = hear(c, "How much will you give?")
    assert say.move == "counter" and "5,600" in say.text and "don't know" not in say.text


# ---- the read-back is with everything our offer had, unless they say otherwise ----

@pytest.mark.parametrize("words, note, total", [
    ("2200 कर देते हैं", dict(price=2200), 2200), ("2200, visit charge अलग से", dict(price=2200, item_1="extra"), 2400), ("2200, और 200 visit charge अलग से", dict(price=2200, item_1="extra", item_1_cost=200), 2400),
    ("2200 में सब कर देंगे", dict(price=2200), 2200), ("2200 plus 200 visit, total 2400", dict(price=2200, total=2400), 2400)])
def test_a_number_after_our_all_in_offer(words, note, total):
    c = ac(dict(available="yes", price=2800, item_1="extra", item_1_cost=200, item_2="included"), note, {}, {}, questions=[])
    assert "including the visit charge and the gas refill" in hear(c, "2800, और 200 visit charge अलग से, gas included").text
    say = hear(c, words)
    assert c.amount == total
    while say.move != "confirm" and not say.done:
        say = hear(c, "No less")
    assert f"₹{total:,}" in say.text


# ---- up again ----

def test_a_price_that_goes_up_is_questioned_and_shown():
    c = pg(dict(available="yes", price=7000, item_1="included"), dict(price=7600), {}, dict(agreed_to_our_amount=True), bargain=False, questions=[])
    assert hear(c, "7000 with food").move == "confirm"
    say = hear(c, "Yes, 7600")
    assert say.move == "went_up" and "₹7,000" in say.text and "₹7,600" in say.text and not say.done
    say = hear(c, "Rates have changed")
    assert say.move == "confirm" and "₹7,600" in say.text
    assert hear(c, "Yes, fixed").done and c.outcome == "price agreed"
    r = row(c)
    assert r["went_up_from"] == "₹7,000 a month" and "went up during the call" in answer(c.brief, [r])["detail"]


def test_a_price_that_comes_back_down_did_not_go_up():
    c = pg(dict(available="yes", price=7000, item_1="included"), dict(price=7600), dict(price=7000), bargain=False, questions=[])
    hear(c, "7000 with food"), hear(c, "Yes, 7600")
    assert "7,000" in hear(c, "Sorry, 7000").text and row(c)["went_up_from"] is None


def test_adding_it_all_up_is_not_a_rise():
    c = ac(dict(available="yes", price=2600, item_1="included", item_2="included", other_charges="copper pipe 400"), dict(total=3000, agreed_to_our_amount=True), bargain=False, questions=[])
    assert hear(c, "2600 with visit and gas, copper pipe 400").move == "confirm"
    assert hear(c, "Yes. 2600 and 400 for the pipe, total 3000").done
    assert c.amount == 2600 and c.extra == 400 and c.outcome == "price agreed" and row(c)["went_up_from"] is None


# ---- what is settled, and what nobody said ----

def test_what_the_price_usually_covers_is_spoken_of_as_settled():
    c = pg(dict(available="yes", price=7000), ready=False)
    say = hear(c, "7000")
    assert say.move == "covers" and all(w in say.text for w in ("food", "water", "cleaning")) and "electricity" not in say.text, "the user asks about electricity anyway"
    assert not any("charges" in d for d in LINES["en-IN"]), "nobody is asked what else they would like to charge"


@pytest.mark.parametrize("words, usual", [
    ("Yes, food is included", {}), ("Yes, food and water", dict(Water="included")), ("Yes, everything", dict(Water="included", Cleaning="included")), ("Yes", dict(Water="included", Cleaning="included")),
    ("हाँ जी", dict(Water="included", Cleaning="included")), ("No", {}), ("Food yes, water no idea", {})])
def test_only_what_they_said_counts_as_included(words, usual):
    note = dict(item_1="included") | ({"usual_1": "included"} if "Water" in usual else {})
    c = pg(dict(available="yes", price=7000), note, ready=False)
    hear(c, "7000"), hear(c, words)
    assert {k: v for k, v in c.facts.usual.items() if v} == usual
    shown = {u["label"]: u["text"] for u in row(c)["usual"]}
    assert all(shown[k] == ("Included" if k in usual else NOT_MENTIONED) for k in shown)
    assert "other charges" in not_mentioned(c.brief, row(c))


def test_a_charge_they_name_is_never_lost():
    c = pg(dict(available="yes", price=7000), dict(item_1="included", other_charges="maintenance 500"), ready=False, bargain=False, questions=[])
    hear(c, "7000")
    say = hear(c, "Food yes, and 500 maintenance")
    assert "500" in say.text and row(c)["to_compare"] == 7500 and "maintenance" in row(c)["other_charges"]


def test_the_answer_says_what_was_not_mentioned():
    c = pg(dict(available="yes", price=7000, item_1="included"), {}, {}, {}, dict(agreed_to_our_amount=True), ready=False, bargain=False, questions=PG.brief.questions[:1])
    say = hear(c, "7000 with food")
    while not say.done:
        say = hear(c, "It is a good room")
    said = answer(c.brief, [row(c)])["detail"]
    assert NOT_MENTIONED in said and all(w in said for w in ("water", "cleaning", "deposit", "other charges"))
    assert c.asked["ask:Deposit"] == 3


# ---- something extra, and leaving ----

def test_when_they_give_something_extra_that_is_the_end_of_it():
    c = pg(BASE, {}, {}, {}, too_much=lambda n: n > 8000, questions=[])
    hear(c, FIRST), hear(c, "No, 9000")
    assert hear(c, "No, 9000").move == "include"
    assert hear(c, "Yes, no problem").move == "confirm"
    assert dict(label="Wi-Fi", state="included", text="Included") in row(c)["usual"]


def test_we_do_not_ask_for_what_they_already_gave():
    c = pg(BASE, {}, {}, questions=[])
    hear(c, "9000 with food and wifi"), hear(c, "No, 9000")
    assert hear(c, "No, 9000").move != "include"


@pytest.mark.parametrize("board, too_much, move", [([], 8000, "walk_over"), ([quote(8500)], None, "walk_less"), ([quote(9000)], None, "walk_same"), ([], None, "confirm"), ([quote(8500, firm=False)], None, "confirm"), ([quote(8500, covers=())], None, "confirm"), ([quote(9500)], None, "confirm")])
def test_it_leaves_once_and_only_for_a_true_reason(board, too_much, move):
    c = pg(BASE, *[{}] * 8, board=Board(board), too_much=lambda n: bool(too_much and n > too_much), questions=[])
    say, moves = hear(c, FIRST), []
    while not say.done and say.move != "confirm":
        say = hear(c, "No")
        moves.append(say.move)
    assert move in moves and sum(m.startswith("walk") for m in moves) == (move != "confirm")
    assert (c.outcome == "too high, so we left it") == (move != "confirm")
    assert not any("8,000" in h["text"] for h in c.history if h["who"] == "us"), "the limit is not given away"


def test_a_lower_price_while_leaving_keeps_us():
    c = pg(BASE, {}, {}, {}, dict(price=7500), dict(agreed_to_our_amount=True), too_much=lambda n: n > 8000, questions=[])
    say = hear(c, FIRST)
    while not say.move.startswith("walk"):
        say = hear(c, "No")
    assert hear(c, "Okay okay, 7500").move == "confirm"
    assert hear(c, "Yes").done and c.outcome == "price agreed"


def test_two_places_are_not_both_left_because_of_each_other():
    board = Board([quote(9000, place="a"), quote(9000, place="z")])
    first, second = pg(BASE, board=board, questions=[]), pg(BASE, place="z", board=board, questions=[])
    hear(first, FIRST), hear(second, FIRST)
    assert first._why_leave() == "walk_same" and second._why_leave() is None


# ---- the way of speaking ----

@pytest.mark.parametrize("lang", list(LINES))
def test_no_line_is_a_caricature(lang):
    said = " ".join(t for v in LINES[lang].values() for t in (v if isinstance(v, list) else [v]))
    assert not re.search(r"\bbeta\b|बेटा|అబ్బా|అరే|अरे|ये हुई ना|now we're talking", said, re.I)
    assert len(re.findall("thank", said, re.I)) <= 2 and "!" not in LINES[lang]["counter"][0]


def test_four_styles_change_the_order_and_the_words_only():
    first = {}
    for place, style in STYLE_OF.items():
        c = pg(BASE, {}, dict(answer_1="5000", answer_2="included"), {}, place=place)
        assert c.style == style
        first[place] = hear(c, FIRST)
        assert c.offer in (None, 5600)
    assert {p: s.move for p, s in first.items()} == dict(d="counter", a="counter", b="ask:Deposit", c="counter")
    assert len({s.text for s in first.values()}) == 4 and len(STYLES) == 4


def test_not_every_line_begins_with_okay():
    c = pg(BASE, dict(price=8800), dict(price=8600), dict(price=8400), dict(answer_1="5000"), dict(answer_2="included"), dict(answer_3="10 pm"))
    said = [hear(c, w).text for w in (FIRST, "8800", "8600", "8400", "5000", "included", "10 pm")]
    assert sum(bool(re.match(r"(Okay|Alright|Got it|Yes)\b", t)) for t in said) <= 4


# ---- hearing a yes the notes missed ----

@pytest.mark.parametrize("words, note", [("నమస్తే అండి, చేయగలము. ఈరోజు 3 PM తర్వాత వస్తాము.", {}), ("నమస్తే అండి, చేయగలము. ఈరోజు 3 PM తర్వాత వస్తాము.", dict(available="no", instead="today after 3 PM")), ("हाँ जी, हो जाएगा", {}), ("Yes, we can do it", {})])
def test_a_plain_we_can_is_heard(words, note):
    assert hear(ac(note), words).move == "price"


@pytest.mark.parametrize("words", ["हाँ जी, बोलिए", "नहीं हो जाएगा तो बताऊँगा", "Hello?", "కుదరదు, చేస్తాము అనలేదు"])
def test_other_words_are_not_a_yes(words):
    c = ac({})
    say = hear(c, words)
    assert say.move == "available" and c.facts.available is None


def test_the_opening_is_not_said_word_for_word_again():
    c = ac({})
    opening = c.history[0]["text"]
    say = hear(c, "Hmm, AC work, sir")
    assert say.move == "available" and len(say.text) < len(opening) / 2
    assert "Kukatpally" in hear(ac({}), "What do you want?").text


# ---- putting the phone down ----

def owner(*said):
    class Client:
        async def chat(self, *_, **__):
            return said[0]
    return asyncio.run(PretendPlace(Client(), PG.places[0]).reply("Hello"))


def test_a_practice_owner_can_hang_up():
    bye, not_yet, plain = owner(f"बस, नमस्ते। {HANG_UP}"), owner(f"Yes. {HANG_UP} (wait, not yet) Yes, come."), owner("Yes")
    assert (str(bye), bye.hung_up) == ("बस, नमस्ते।", True) and (str(not_yet), not_yet.hung_up) == ("Yes.", False) and not plain.hung_up


def test_what_we_had_not_said_yet_is_not_in_the_record():
    c = pg(BASE, {}, questions=[])
    hear(c, FIRST), hear(c, "No. Bye")
    c.they_hung_up()
    assert c.history[-1]["who"] == "them" and c.outcome == "they hung up" and not c.board.latest("a").firm


def test_things_the_user_asks_about_are_not_spoken_of_as_settled():
    assert [t.label for t in usual_for(PG.brief)] == ["Water", "Cleaning"] and not usual_for(AC.brief) and sweetener(AC.brief).label == "Filter cleaning"
    assert [t.label for t in usual_for(replace(AC.brief, must_include=[], questions=[]))] == ["Visit charge"]
    assert not usual_for(replace(PG.brief, ask_price=False)) and not usual_for(replace(PG.brief, place_type="tailor", want="a kurta"))


# ---- around the calls ----

def test_a_recording_goes_with_its_search(tmp_path, monkeypatch):
    from types import SimpleNamespace

    import server
    monkeypatch.setattr(server, "RUNS", tmp_path)
    (tmp_path / "round1").mkdir()
    (tmp_path / "round1" / "p1-01-us.wav").write_bytes(b"RIFF")
    monkeypatch.setattr(server, "open_searches", {"s": SimpleNamespace(rounds=[dict(id="round1")])})
    assert asyncio.run(server.clip("round1", "p1-01-us.wav")).path == tmp_path / "round1" / "p1-01-us.wav"
    server.open_searches.clear()
    with pytest.raises(server.HTTPException):
        asyncio.run(server.clip("round1", "p1-01-us.wav"))


def test_practice_owners_have_names_that_fit_the_trade():
    from caller.practice import trade_name
    assert trade_name("Blue Door", 0, PG.brief) == "Blue Door Residency" and trade_name("Blue Door", 0, AC.brief) == "Blue Door Cooling"
    assert trade_name("Blue Door", 0, replace(PG.brief, place_type="book binder", want="a bound thesis")) == "Blue Door book binder"


def test_a_question_that_repeats_a_must_have_is_left_out():
    import json

    from caller.brief import draft
    from tests.test_app import DRAFT

    class Model:
        async def chat(self, *_, **__):
            return json.dumps(DRAFT | dict(want="a PG room", kind="thing", place_type="PG", area="Ameerpet", must=["food"], questions=["Do you provide meals?", "What time does the gate close?"], basics=[], per="month", budget=None))
    got = asyncio.run(draft(Model(), "PG room in Ameerpet with food"))
    assert got["must"] == ["food"] and got["questions"] == ["What time does the gate close?"]
