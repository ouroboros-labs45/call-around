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
    assert seen == sorted(set(seen)) and seen[0] == 6000 and seen[-1] <= 7500 and len(seen) > 2


@pytest.mark.parametrize("limit", [3000, 5000, 5500, 6000])
def test_an_offer_never_passes_the_private_limit_or_lands_next_to_it(limit):
    brief = replace(PG.brief, budget=None)
    for offer in (first_offer(brief, 11000, lambda n: n > limit), next_offer(brief, 3000, 10000, 11000, lambda n: n > limit)):
        assert offer is None or offer <= limit


def test_we_go_up_only_after_they_came_down():
    c = pg(BASE, {}, dict(price=8500), questions=[])
    assert hear(c, FIRST).move == "counter" and c.offer == 5500
    assert hear(c, "No, 9000").move == "push" and c.offer == 5500
    say = hear(c, "Okay, 8500")
    assert say.move == "climb" and 5500 < c.offer < 7500


def test_after_an_annoyed_answer_we_go_up_faster():
    calm, annoyed = pg(BASE, dict(price=8500), questions=[]), pg(BASE, dict(price=8500), questions=[])
    hear(calm, FIRST), hear(annoyed, FIRST)
    hear(calm, "Okay, 8500"), hear(annoyed, "Are you joking? 8500")
    assert annoyed.offer > calm.offer
    stuck = pg(BASE, {}, questions=[])
    hear(stuck, FIRST)
    assert hear(stuck, "Haha, are you serious?").move == "push" and stuck.offer == 5500, "never more before they came down"


def test_we_never_raise_before_they_come_down():
    for place in "abcd":                                    # every style
        for no in ("No.", "Too low.", "Are you joking?", "What will you give?"):
            c = pg(BASE, *[{}] * 9, place=place, reason={"en-IN": "It's for the full year."}, questions=[])
            hear(c, FIRST)
            moves = []
            while not (say := hear(c, no)).done and len(moves) < 7:
                moves.append(say.move)
                assert c.offer == 5500 and say.move != "climb"
            assert set(moves) - {"counter"}, "it says something else"


@pytest.mark.parametrize("first, second", [("8200, that is final", "I said final"), ("8200, last price", "8200"), ("No, 8200", "I told you, 8200"), ("8200, cannot go below that", "It can't be reduced any further"), ("8200, not a rupee less", "8200 is fixed")])
def test_after_a_second_final_the_price_is_read_back(first, second):
    c = pg(BASE, dict(price=8200), {}, {}, questions=[], board=Board([quote(6000)]))
    hear(c, FIRST)
    c.last_words = 0
    say = hear(c, first)
    assert say.move in ("rival", "climb", "push")
    if c.last_words < 1:                                    # a new price is not "the same again"
        assert first == "No, 8200"
        hear(c, second)
    assert hear(c, second).move == "confirm"


def test_an_offer_they_accept_is_never_pushed_again():
    for note, words in ((dict(agreed_to_our_amount=True), "Okay, done"), (dict(price=5500), "Fine, 5500")):
        c = pg(BASE, note, questions=[], board=Board([quote(5000)]))
        assert hear(c, FIRST).move == "counter"
        say = hear(c, words)
        assert say.move == "confirm" and "5,500" in say.text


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
    assert hear(c, "8200, final, I told you").move == "confirm"


def test_our_offer_is_accepted_only_if_they_do_not_insist_on_their_own():
    for words, amount in (("Okay, done", 5500), ("Okay, 5500 done", 5500), ("Yes, 9000 is final", 9000)):
        c = pg(BASE, dict(agreed_to_our_amount=True), questions=[])
        hear(c, FIRST), hear(c, words)
        assert c.amount == amount, words


def test_what_will_you_give_gets_our_offer_again_not_a_dont_know():
    c = pg(BASE, dict(asked_us_something=True))
    hear(c, FIRST)
    say = hear(c, "How much will you give?")
    assert say.move == "counter" and "5,500" in say.text and "don't know" not in say.text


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
    assert hear(c, "No").move == "include"
    assert hear(c, "Yes, no problem").move == "walk_over", "9000 is over the limit, with or without Wi-Fi"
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
    c = pg(BASE, {}, {}, {}, {}, dict(price=7500), dict(agreed_to_our_amount=True), too_much=lambda n: n > 8000, questions=[])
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
    non_bye = " ".join(x for k, v in LINES[lang].items() if k not in ("bye", "too_high", "bye_none", "bye_stop", "bye_ai", "left") for x in (v if isinstance(v, list) else [v]))
    assert len(re.findall("thank", non_bye, re.I)) <= 3 and "!" not in LINES[lang]["counter"][0]


def test_four_styles_ask_first_without_a_rival():
    first = {}
    for place, style in STYLE_OF.items():
        c = pg(BASE, dict(answer_1="5000", answer_2="included"), dict(answer_3="10 pm"), place=place)
        assert c.style == style
        assert hear(c, FIRST).move == "ask:Deposit"
        assert hear(c, "5000, included").move.startswith("ask:")
        first[place] = hear(c, "10 pm")
        assert first[place].move == "counter" and c.offer == 5500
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
    for kind, expected in [("car rental", "Car Rental"), ("laptop repair", "Laptop Repairs"),
                           ("gym", "Fitness"), ("wedding photographer", "Photography"),
                           ("function hall", "Function Hall"), ("school", "School"),
                           ("charger shop", "Electronics"), ("room to rent", "Residency")]:
        assert trade_name("Neem Tree", 0, replace(PG.brief, place_type=kind, want=kind)) == "Neem Tree " + expected
    assert trade_name("Blue Door", 0, replace(PG.brief, place_type="book binder", want="a bound thesis")) == "Blue Door book binder"


def test_a_question_that_repeats_a_must_have_is_left_out():
    import json

    from caller.brief import draft
    from tests.test_app import DRAFT

    class Model:
        async def chat(self, *_, **__):
            return json.dumps(DRAFT | dict(want="a PG room", kind="thing", place_type="PG", area="Ameerpet", must=["food"], questions=["Do you provide meals?", "What time does the gate close?"], basics=[], per="month", budget=None))
    got = asyncio.run(draft(Model(), "PG room in Ameerpet with food"))
    assert got["must"] == ["food"] and got["questions"] == ["What time does the gate close?", "When can someone come and see it?"]


# ---- one current total, for the board, the read-back, the check for a rise and the result ----

def to_the_end(c, words="No", most=14):
    say = None
    for _ in range(most):
        say = hear(c, words)
        if say.move == "confirm" or say.done:
            return say
    return say


@pytest.mark.parametrize("target, limit", [(7550, 8000), (7550, 7560), (7990, None), (6001, 7000)])
def test_an_offer_never_passes_the_target_or_the_limit_by_rounding(target, limit):
    for ask in range(6100, 20000, 370):
        for offer in (first_offer(replace(PG.brief, budget=target), ask, lambda n: bool(limit) and n > limit), next_offer(replace(PG.brief, budget=target), 5000, ask, ask, lambda n: bool(limit) and n > limit)):
            assert offer is None or offer <= min(target, limit or target)
    c = pg(dict(available="yes", price=15000, item_1="included"), budget=target, questions=[], too_much=lambda n: bool(limit) and n > limit)
    hear(c, "15000 with food")
    assert c.offer <= target


def test_a_higher_price_said_while_answering_what_it_covers_replaces_the_old_one():
    board = Board()
    c = pg(BASE, dict(price=9400, item_1="included"), board=board, ready=False)
    assert hear(c, "Yes, 9000 with food").move == "covers"
    say = hear(c, "Yes, all included, 9400 with food")
    assert say.move == "went_up" and "9,000" in say.text and "9,400" in say.text and c.total == 9400
    assert row(c)["went_up_from"] == "₹9,000 a month"
    assert board.latest("a").amount == 9400 and not board.latest("a").firm and board.rival_below("z", 11500, ("food",)) is None


def test_the_price_leaves_the_board_even_if_the_new_one_could_not_be_noted():
    c = pg(BASE, dict(price=9400, answer_1="12000"), ready=False)
    hear(c, "Yes, 9000 with food")
    hear(c, "Yes all included, 9400, deposit 12000")
    assert c.board.rival_below("z", 11500, ("food",)) is None or c.total == 9400


@pytest.mark.parametrize("words, note, total", [
    ("2200 plus 200 visit", dict(price=2200, item_1="extra", item_1_cost=200), 2400), ("2200 plus 200 visit", dict(price=2200), 2400), ("2200 plus 200 visit", dict(total=2200), 2400),
    ("2200 plus 200 visit", dict(price=2200, total=2400, item_1="extra", item_1_cost=200), 2400), ("2200", dict(price=2200), 2200), ("2200", dict(total=2200), 2200),
    ("2200 in all, 2000 plus 200 visit", dict(price=2000, total=2200, item_1="extra", item_1_cost=200), 2200), ("2200 में सब कर देंगे", dict(total=2200), 2200)])
def test_plus_a_visit_charge_is_not_the_same_as_the_whole(words, note, total):
    c = ac(dict(available="yes", price=2000, item_1="extra", item_1_cost=200, item_2="included"), note, questions=[])
    assert hear(c, "2000 plus 200 visit, gas included").move == "counter"
    say = hear(c, words)
    assert c.total == total and (say.move == "went_up") == (total > 2200)
    if total > 2200:
        assert "2,200" in say.text and "2,400" in say.text


@pytest.mark.parametrize("words, note, kept", [
    ("No, maintenance is mandatory", dict(other_charges=[]), True), ("No", dict(other_charges=[]), True), ("मेंटेनेंस तो देना ही पड़ेगा", {}, True), ("Yes, it is mandatory", dict(other_charges="maintenance 0"), True),
    ("We can't leave it out", dict(other_charges="maintenance 0"), True), ("Hmm", dict(other_charges=[]), True), ("Okay, fine", {}, True), ("Okay, fine", dict(other_charges="maintenance 0"), False), ("We won't charge maintenance", dict(other_charges="maintenance 0"), False), ("ठीक है, maintenance माफ", dict(other_charges=[]), True), ("ठीक है, maintenance माफ", dict(other_charges="maintenance 0"), False)])
def test_a_charge_stands_until_they_clearly_drop_it(words, note, kept):
    c = pg(BASE | dict(other_charges="maintenance 500"), {}, {}, note, {}, questions=[])
    say = hear(c, "9000 with food, maintenance 500")
    while say.move != "waive":
        say = hear(c, "No")
    c.client.notes = [note]
    say = hear(c, words)
    assert c.total == (9500 if kept else 9000)
    say = say if say.move == "confirm" else to_the_end(c)
    assert ("500" in say.text) == kept and row(c)["other_charges"] == ("maintenance ₹500 a month" if kept else "none")


@pytest.mark.parametrize("words, flags", [("Are you recording? 9500", dict(asks_about_recording=True)), ("Who is calling? 9500", dict(asks_who_is_calling=True)), ("Is this recorded? And who is it for? 9500", dict(asks_about_recording=True))])
@pytest.mark.parametrize("lang", ["en-IN", "hi-IN", "te-IN"])
def test_the_truth_about_us_comes_first_whatever_else_is_said(words, flags, lang):
    c = pg(BASE, dict(price=9500) | flags, lang=lang)
    hear(c, FIRST)
    say = hear(c, words)
    assert say.move == "went_up" and say.text.startswith(c._fixed("am_ai")[0])


def test_every_new_rise_is_asked_about_once():
    c = pg(BASE, dict(price=9500), dict(price=9000), dict(price=9600), {}, dict(price=9600), questions=[])
    moves = [hear(c, w).move for w in (FIRST, "9500", "9000", "9600", "No", "9600 is what it is")]
    assert [m == "went_up" for m in moves] == [False, True, False, True, False, False]
    assert row(c)["went_up_from"] == "₹9,000 a month"
    c.client.notes = [dict(price=9000)]
    hear(c, "Okay, 9000")
    assert row(c)["went_up_from"] is None


def test_a_charge_added_while_bargaining_is_a_rise_but_one_we_asked_about_is_not():
    c = pg(BASE, dict(other_charges="maintenance 500"), questions=[])
    hear(c, FIRST)
    assert hear(c, "Plus maintenance 500").move == "went_up" and c.total == 9500
    c = pg(BASE, dict(other_charges="maintenance 500"), questions=[], ready=False)
    assert hear(c, FIRST).move == "covers"
    assert hear(c, "All included, maintenance is 500").move != "went_up" and c.total == 9500 and row(c)["went_up_from"] is None
    assert c.board.latest("a").amount == 9500, "another place hears the full price"


def test_offers_leave_room_for_the_charges_that_stay():
    c = pg(BASE | dict(other_charges="maintenance 500"), dict(price=8000), questions=[], too_much=lambda n: n > 7000)
    hear(c, "9000 with food, maintenance 500")
    assert c.offer + 500 <= 7000
    hear(c, "8000")
    assert c.offer + 500 <= 7000


def owner_turn(rnd, price, charge):
    """What an owner says next, the notes for it, and what the user would then have to pay."""
    new = rnd.choice([n for n in (7600, 8000, 8400, 8800, 9200, 9700, 10400) if n != price + charge])       # that number again says nothing new
    kind = rnd.choice(["no", "price", "price", "with", "all_in", "plus", "charge", "mandatory", "silent", "waive", "repeat", "who"])
    if kind == "price":
        return f"{new}", dict(price=new), new, charge
    if kind == "with":
        return f"{new} with food", dict(price=new, item_1="included"), new, charge
    if kind == "all_in":
        return f"{new} for everything together", dict(total=new), new, 0
    if kind == "plus":
        extra = rnd.choice([300, 700])
        note = dict(other_charges=f"maintenance {extra}") | rnd.choice([dict(price=new), dict(price=new, total=new + extra), dict(total=new)])
        return f"{new} plus {extra} maintenance", note, new, extra
    if kind == "charge":
        extra = rnd.choice([300, 700])
        return f"maintenance is {extra}", dict(other_charges=f"maintenance {extra}"), price, extra
    if kind == "mandatory":
        return "No, maintenance is mandatory", rnd.choice([{}, dict(other_charges="none")]), price, charge
    if kind == "silent":
        return "Hmm, let me think", dict(other_charges="none"), price, charge
    if kind == "waive" and charge:
        return "Okay, we won't charge maintenance", dict(other_charges="maintenance 0"), price, 0
    if kind == "repeat":
        return f"I told you, {price + charge} it is", rnd.choice([dict(price=price + charge), dict(total=price + charge)]), price, charge
    if kind == "who":
        return f"Who is this? {new}", dict(price=new, asks_who_is_calling=True), new, charge
    return "No", {}, price, charge


def careless(rnd, note, words):
    """The notes leave something out, or get it wrong."""
    note = dict(note)
    for key in rnd.sample(sorted(note), rnd.randint(0, len(note))):
        note.pop(key)
    if "price" in note and rnd.random() < 0.3:
        note["total"] = note.pop("price")
    if rnd.random() < 0.3:
        note["other_charges"] = rnd.choice(["none", "maintenance 0"]) if words.startswith("No") else "none"
    return note


@pytest.mark.parametrize("seed", range(400))
def test_with_careless_notes_a_total_is_right_or_unknown(seed):
    import random
    rnd, board = random.Random(seed), Board()
    calls = {k: pg(BASE, place=k, board=board, questions=[], reason={}) for k in "ab"}
    truth, last = {k: (9000, 0) for k in calls}, {k: hear(c, FIRST) for k, c in calls.items()}
    for _ in range(24):
        k = rnd.choice("ab")
        c = calls[k]
        if last[k].done:
            continue
        asked = last[k].move == "all_in"
        if asked:
            now = sum(truth[k])
            words, note = f"{now}", dict(price=now)
        else:
            words, note, *truth[k] = owner_turn(rnd, *truth[k])
            note = careless(rnd, note, words)
        if words.startswith("Okay, we won't"):
            truth[k] = [truth[k][0], c.extra if note.get("other_charges") != "maintenance 0" else 0]     # unless the notes say so, it stays: too high at worst
        c.client.notes = [note]
        say = last[k] = hear(c, words)
        now, what = sum(truth[k]), f"{words!r} {note} -> {say.text!r}"
        assert c.total in (now, None), what
        if asked and c.total:                   # the parts stay where they are known, else it is one price for everything
            truth[k] = c.amount, c.extra
        latest = board.latest(k)
        assert not latest.firm or latest.amount == now, what
        if say.move == "confirm":
            assert c.total == now, what
        if say.rival:
            assert say.rival.amount == sum(truth[say.rival.place_id]), what
        if say.move in ("counter", "climb"):
            assert c.offer + c.extra <= c.brief.budget, what


@pytest.mark.parametrize("seed", range(400))
def test_whatever_owners_say_every_part_goes_by_the_current_total(seed):
    import random
    rnd, board = random.Random(seed), Board()
    calls = {k: pg(BASE, place=k, board=board, questions=[], reason={}) for k in "abc"}
    truth, lowest, before = {k: (9000, 0) for k in calls}, dict.fromkeys(calls, 9000), {}
    for k, c in calls.items():
        before[k] = hear(c, FIRST)
    for _ in range(24):
        k = rnd.choice("abc")
        c = calls[k]
        if before[k].done:
            continue
        words, note, price, charge = owner_turn(rnd, *truth[k])
        old, truth[k] = sum(truth[k]), (price, charge)
        now = sum(truth[k])
        c.client.notes = [note]
        folded = bool(c.facts.folded)
        say = before[k] = hear(c, words)
        what = f"{words!r} after {old} -> {say.text!r}"
        if note.get("asks_who_is_calling"):
            assert say.text.startswith("I'm an AI assistant"), what
        if say.move == "all_in":                # a price without a word about the rest, after one for everything
            assert folded and "price" in note and "everything" not in words and f"{now:,} a month with everything?" in say.text and c.total is None and not board.latest(k).firm, what
            c.client.notes = [{}]
            say = before[k] = hear(c, "Yes, with everything")
            what += f" -> {say.text!r}"
        assert c.total == now, what
        latest = board.latest(k)
        assert not latest.firm or latest.amount == now, what
        assert (say.move == "went_up") == (now > lowest[k] and now > old), what
        lowest[k] = min(lowest[k], now)
        assert row(c)["to_compare"] == now and (row(c)["went_up_from"] is not None) == (now > lowest[k]), what
        if say.move == "confirm":
            assert f"{price:,}" in say.text and (not charge or f"₹{charge}" in say.text), what
        if say.rival:
            assert say.rival.amount == sum(truth[say.rival.place_id]) and f"{say.rival.amount:,}" in say.text, what
        if c.offer and say.move in ("counter", "climb"):
            assert c.offer + charge <= max(c.brief.budget, 1) and c.offer < now, what


def test_it_keeps_asking_when_they_come_down_but_we_have_no_room_to_offer_more():
    c = pg(dict(available="yes", price=15000, item_1="included"), dict(price=12000), dict(price=10000), place="d", budget=7550, questions=[])
    moves = [hear(c, w).move for w in ("15000 with food", "12000", "10000")]
    assert moves[0] == "counter" and set(moves[1:]) <= {"push", "reason"} and len(set(moves)) == 3


MAINT = BASE | dict(other_charges="maintenance 500")


@pytest.mark.parametrize("words, note, total", [
    ("9500 plus 500 maintenance", dict(price=9500), 10000), ("9500 किराया और 500 मेंटेनेंस अलग", dict(price=9500, other_charges=[]), 10000), ("9500 అద్దె, 500 మెయింటెనెన్స్ అదనం", dict(price=9500, other_charges=[]), 10000),
    ("10000 all included", dict(price=10000), 10000), ("10000 सब मिलाकर", dict(price=10000), 10000), ("మొత్తం 10000 అంతా కలిపి", dict(price=10000), 10000),
    ("9500 for everything together", dict(total=9500), 9500), ("8800 all included", dict(price=8800), 8800)])
def test_with_a_charge_that_stands_a_number_is_either_on_top_or_all_in(words, note, total):
    c = pg(MAINT, note, questions=[])
    hear(c, "9000 with food, maintenance 500")
    say = hear(c, words)
    assert c.total == total and (say.move == "went_up") == (total > 9500)
    assert (c.board.latest("a").amount, c.board.latest("a").firm) == (total, total <= 9500 and "plus" not in words), "'9500 plus' can also mean 'from 9500', and a rise is not firm before went_up"
    if note.get("total") or "price" in note and "other_charges" not in note and "plus" not in words:
        say = to_the_end(c)
        assert row(c)["other_charges"] == ("none" if total == 8800 or total == 10000 else "maintenance ₹500 a month") and row(c)["to_compare"] == total


@pytest.mark.parametrize("words, note", [("Plus maintenance 500", {}), ("Plus maintenance 500", dict(other_charges=[])), ("500 मेंटेनेंस अलग से", {}), ("మెయింటెనెన్స్ 500 అదనం", {}), ("No, 9400", {}), ("9400 now, deposit 9000", dict(answer_1="9000", price=9999))])
def test_an_amount_the_notes_do_not_explain_becomes_a_question_and_leaves_the_board(words, note):
    c = pg(BASE, {k: v for k, v in note.items() if k != "answer_1"}, questions=[])
    hear(c, FIRST)
    say = hear(c, words)
    if "deposit" in words:
        return
    assert say.move == "all_in" and c.total is None and row(c)["to_compare"] is None and row(c)["amount_text"] is None
    assert c.board.rival_below("z", 20000, ("food",)) is None and not c.board.latest("a").firm
    c.client.notes = [{}]
    assert hear(c, "Hmm, let me see").move == "all_in" and c.total is None, "only an amount settles it"
    c.client.notes = [dict(price=9500)]
    say = hear(c, "9500")
    assert c.total == 9500 and say.move == "went_up" and c.board.latest("a").amount == 9500


def test_a_total_that_stays_unclear_is_never_read_back_or_given_as_a_price():
    c = pg(BASE)
    hear(c, FIRST)
    said = [hear(c, "Plus maintenance 500")]
    while not said[-1].done:
        said.append(hear(c, "You decide"))
    assert "confirm" not in [s.move for s in said] and row(c)["amount"] is None and c.outcome != "price agreed" and len(said) < 12


def test_a_lower_price_while_answering_what_it_covers_counts_too():
    c = pg(BASE, dict(price=8500, item_1="included"), ready=False)
    hear(c, FIRST), hear(c, "Yes, all included, 8500 with food")
    assert c.total == 8500 and c.board.latest("a").amount == 8500


@pytest.mark.parametrize("words", ["No, we can’t waive it", "No, we can't waive it", "नहीं, माफ़ नहीं कर सकते", "मेंटेनेंस माफ नहीं होगा", "మాఫీ చేయలేం", "It is not free"])
def test_refusing_to_waive_is_not_waiving(words):
    c = pg(MAINT, questions=[])
    say = hear(c, "9000 with food, maintenance 500")
    while say.move != "waive":
        say = hear(c, "No")
    c.client.notes = [dict(other_charges="maintenance 0")]
    hear(c, words)
    assert c.total == 9500


def test_an_offer_said_again_makes_room_for_a_charge_that_came_later():
    c = pg(BASE, dict(price=8500, other_charges="maintenance 2000"), {}, questions=[], budget=7500, too_much=lambda n: n > 7200)
    hear(c, FIRST), hear(c, "8500 plus maintenance 2000")
    for _ in range(4):
        hear(c, "How much can you pay?")
        assert c.offer + 2000 <= 7200 or c.history[-1]["move"] not in ("counter", "climb")


def test_no_silly_offer_when_the_charges_leave_no_room():
    c = pg(BASE | dict(other_charges="maintenance 7500"), questions=[], budget=7500, too_much=lambda n: n > 7200)
    say = hear(c, "9000 with food, maintenance 7500")
    assert say.move == "waive" and "₹1 " not in say.text


def test_a_price_with_something_separate_is_never_taken_for_the_whole():
    c = ac(dict(available="yes", price=3300, item_1="included", item_2="included"), dict(price=2200), dict(price=2500), dict(total=2500), dict(total=2500), questions=[])
    hear(c, "3300 with the visit and the gas")
    assert hear(c, "2200 కి ఫిక్స్ చేయండి. విజిటింగ్ చార్జీలు విడిగా ఉంటాయి").move == "all_in" and c.total is None
    assert hear(c, "2500 అవుతుంది").move != "went_up" and c.total == 2500
    assert hear(c, "2200 కి రిపేర్, విజిటింగ్ 300 విడిగా. మొత్తం 2500").move not in ("all_in", "went_up") and c.total == 2500


def test_a_rise_is_not_asked_about_again_after_a_muddle():
    c = pg(BASE, dict(price=9500), {}, dict(price=9500), questions=[])
    assert [hear(c, w).move for w in (FIRST, "9500", "Plus 700 for something", "9500")][1:] == ["went_up", "all_in", "include"] or c.asked["went_up"] == 1


def test_a_rise_shows_even_if_another_charge_is_unclear():
    c = pg(BASE | dict(price=7100), dict(price=8600, other_charges="maintenance"), questions=[], bargain=False)
    hear(c, "7100 with food"), hear(c, "8600, and maintenance by the meter")
    assert c.total is None and row(c)["went_up_from"] == "₹7,100 a month"


# ---- the first offer as a setting, and a place that does not move ----

@pytest.mark.parametrize("given, rent, repair", [("25", 2500, 500), ("35", 3500, 700), ("45", 4500, 900), ("month=45,service=35", 4500, 700), ("month=35, service=45, other=60", 3500, 900)])
def test_the_first_offer_can_be_set_as_a_percent(monkeypatch, given, rent, repair):
    monkeypatch.setenv("FIRST_OFFER", given)
    assert first_offer(PG.brief, 10000) == rent and first_offer(replace(AC.brief, budget=None), 2000) == repair


def test_a_set_first_offer_is_really_said_and_still_keeps_the_target_and_the_limit(monkeypatch):
    monkeypatch.setenv("FIRST_OFFER", "25")
    c = pg(BASE, questions=[])
    say = hear(c, FIRST)
    assert say.move == "counter" and c.offer == 2200 and "2,200" in say.text
    monkeypatch.setenv("FIRST_OFFER", "90")
    assert first_offer(PG.brief, 11000) <= PG.brief.budget and first_offer(PG.brief, 11000, lambda n: n > 5000) <= 5000


def test_what_is_not_set_stays_as_it_was_and_nonsense_is_refused(monkeypatch):
    usual = first_offer(AC.brief, 2000)
    monkeypatch.setenv("FIRST_OFFER", "month=45")
    assert first_offer(AC.brief, 2000) == usual
    for bad in ("0.45", "5", "95", "pg=45", "month=", "abc"):
        monkeypatch.setenv("FIRST_OFFER", bad)
        with pytest.raises(ValueError):
            first_offer(PG.brief, 10000)


@pytest.mark.parametrize("lang", ["hi-IN", "te-IN", "en-IN"])
def test_why_not_you_only_with_a_price_that_still_stands(lang):
    def refuse(board, after=lambda b: None):
        c = pg(BASE, *[{}] * 9, lang=lang, board=board, questions=[])
        hear(c, FIRST)
        said = []
        for _ in range(8):
            say = hear(c, "No.")
            said.append(say)
            if say.move == "rival":
                after(board)
            if say.done:
                break
        return said
    said = refuse(Board([quote(7000)]))
    moves = [s.move for s in said]
    assert moves.count("why_not") == 1 and moves.index("why_not") == moves.index("rival") + 1
    again = next(s for s in said if s.move == "why_not")
    assert again.rival.amount == 7000 and "7,000" in again.text
    assert "why_not" not in [s.move for s in refuse(Board())]
    taken_back = [s.move for s in refuse(Board([quote(7000)]), lambda b: b.withdraw("z"))]
    assert "rival" in taken_back and "why_not" not in taken_back


@pytest.mark.parametrize("words", [
    "Can you do 7000?", "I can do 7000 if you come tomorrow", "7000, come and see",
    "I can do 7000, maybe", "I can do 7000 to 7500", "I can do 7000, let me check",
    "I can do 7000, but that is not final", "I can do 7000, forget that price",
    "No, I can't do 7000", "I can do 7300",
])
@pytest.mark.parametrize("mood", ["firm", "refused"])
def test_doubtful_counteroffers_are_never_shared(words, mood):
    c = pg(BASE, dict(price=7000), questions=[])
    hear(c, FIRST)
    c.client.mood = mood
    hear(c, words)
    assert c.board.rival_below("other", 8000, ("food",)) is None


def test_offer_then_agreement_uses_the_right_words():
    board = Board()
    source = pg(BASE, dict(price=7000), {}, board=board, questions=[])
    hear(source, FIRST)
    source.client.mood = "refused"
    assert hear(source, "No, I can do 7000 with food, final").move == "confirm"
    for place, wording in (("b", "is offering"), ("c", "has agreed to")):
        other = pg(BASE, {}, place=place, board=board, questions=[])
        hear(other, FIRST)
        say = hear(other, "No")
        assert say.rival.place_id == "a" and wording in say.text and "7,000" in say.text
        if place == "b":
            source.client.mood = None
            assert hear(source, "Yes, fixed").done and source.agreed


def test_late_offer_once_even_when_the_first_price_was_already_mentioned():
    board = Board([quote(8000)])
    c = pg(BASE, {}, {}, {}, {}, board=board, questions=[])
    hear(c, FIRST)
    assert hear(c, "No").rival.amount == 8000
    c.stopped_haggling = True
    board.add(quote(7500))
    say = hear(c, "No")
    assert say.rival.amount == 7500
    board.add(quote(7000))
    assert hear(c, "No").move == "confirm"
    assert hear(c, "Yes, fixed").done


@pytest.mark.parametrize("words, note", [
    ("Yes, done", dict(agreed_to_our_amount=True)),
    ("9000, final", dict(price=9000)),
])
def test_no_late_offer_after_acceptance_or_two_finals(words, note):
    c = pg(BASE, note, questions=[])
    hear(c, FIRST)
    c.last_words = 1
    c.board.add(quote(5000))
    assert hear(c, words).move == "confirm"


def test_withdrawal_blocks_a_repeat_even_when_another_place_names_the_same_amount():
    board = Board([quote(7000)])
    c = pg(BASE, {}, {}, board=board, questions=[])
    hear(c, FIRST)
    assert hear(c, "No").rival.amount == 7000
    board.withdraw("z")
    board.add(quote(7000, place="y"))
    assert not hear(c, "No").rival


def test_counteroffer_withdrawn_on_a_later_turn():
    c = pg(BASE, dict(price=8000), {}, questions=[])
    hear(c, FIRST)
    c.client.mood = "refused"
    hear(c, "No, I can do 8000 with food")
    assert c.board.rival_below("other", 9000, c.covers).offered
    hear(c, "Actually, I can't do that")
    assert c.board.rival_below("other", 9000, c.covers) is None


@pytest.mark.parametrize("final", ["9500, that is final", "9500, last price"])
@pytest.mark.parametrize("board, move", [(None, "push"), (8000, "rival")])
def test_above_the_target_one_final_gets_one_more_push_and_never_a_higher_offer(final, board, move):
    c = pg(dict(BASE, price=11000), dict(price=9500), {}, {}, {}, questions=[], reason={}, board=Board([quote(board)] if board else []))
    assert hear(c, "Yes, 11000 with food").move == "counter"
    ours = c.offer
    assert hear(c, final).move == move and c.offer == ours
    assert hear(c, "I said final, 9500").move == "confirm" and c.offer == ours


def test_above_the_target_one_not_more_is_no_end_either():
    c = pg(dict(BASE, price=11000), dict(price=9500), *[{}] * 9, questions=[], reason={})
    hear(c, "Yes, 11000 with food"), hear(c, "Okay, 9500")
    ours, said = c.offer, hear(c, "Not more than that")
    assert said.move == "push" and c.offer == ours
    assert hear(c, "No, 9500").move != "confirm" and hear(c, "No, 9500, that is final").move in ("confirm", "include")


def test_a_total_just_over_the_target_is_not_taken_at_once():
    c = ac(dict(available="yes", price=3000, item_1="included", item_2="included", other_charges="none"), dict(price=2600), {}, questions=[])
    settled(c)
    hear(c, "Yes, 3000 with everything")
    ours = c.offer
    assert hear(c, "2600 final, everything included").move == "push" and c.offer == ours
    assert hear(c, "No, 2600 final").move == "confirm"


def test_within_the_target_one_final_is_enough():
    c = pg(dict(BASE, price=11000), dict(price=7400), questions=[])
    hear(c, "Yes, 11000 with food")
    assert hear(c, "7400, final").move == "confirm"


# ---- the read-back names what is extra ----

@pytest.mark.parametrize("lang, name", [("te-IN", "కరెంట్"), ("hi-IN", "current bill"), ("en-IN", "electricity")])
@pytest.mark.parametrize("first", ["current bill", "extra charge"])
def test_yes_nothing_except_the_current_bill_is_a_yes(lang, name, first):
    unclear = lambda name: dict(other_charges=[dict(name=name, amount=None, per="unclear")])
    asked = dict(answer_1="5000", answer_3="10 pm")
    c = pg(BASE | asked | dict(price=7400), unclear(first), *[{}] * 6, lang=lang, bargain=False)
    say = hear(c, "Yes, 7400 with food, deposit 5000, back by 10 pm")
    while say.move != "confirm":
        say = hear(c, "It is separate")
        assert not say.done
    assert "₹7,400" in say.text and (first == "extra charge" or name in say.text)
    c.client.notes = [unclear("current bill")]
    hear(c, "Yes, nothing except the current bill")
    assert c.outcome == "price agreed" and c.amount == 7400 and "electricity: separate" in c.facts.other_charges


def test_a_charge_is_read_back_with_its_name():
    from caller.charges import Charge, spoken
    assert spoken([Charge("maintenance charge", 300, "month")], "en-IN", "month", 7000) == "maintenance charge ₹300 a month"
    assert spoken([Charge("copper pipe")], "hi-IN", "job", 2000) == "copper pipe" and spoken([Charge("water charges")], "te-IN", "month", 7000) == "నీళ్ళు"
    assert "500" not in spoken([Charge("pipe 500 rupees")], "en-IN", "job", 2000)
