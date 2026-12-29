"""Any everyday task: AC repair, made-up tasks, what the user sees first, the one answer. Sarvam is faked."""
import asyncio
import copy
import json
import re
from dataclasses import replace
from pathlib import Path

import pytest

from caller.agent import Call, Cover, Place
from caller.answer import answer, best_moment, not_mentioned, rank, row, shown_answers, shown_charges
from caller.charges import Charge
from caller.board import Board, Quote
from caller.brief import NeedMore, from_model, make_brief, plan
from caller.haggle import sweetener
from caller.examples import AC, APPLIANCE, EXAMPLES, MACHINES, PG, repair
from caller.practice import STAGE
from eval.save_replay import in_order
from caller.lines import LINES, line, unsafe
from caller.money import has_spelled_amount, is_range, numbers, percents, said
from tests.test_calls import Fake, hear, settled

BASE = ("hi-IN", "te-IN", "en-IN")       # the newer languages: test_languages.py

BOTH = dict(item_1="included", item_2="included")
REST = dict(other_charges="none", answer_1="by 6 pm", answer_2="30 days")


def ac(*notes, board=None, firm=0.95, place="a", lang="en-IN", **brief):
    c = Call(Fake(*notes, firm=firm), replace(AC.brief, **brief), Place(place, "A Repairs", lang), board if board is not None else Board())
    c.start()
    c.asked["details"] = 1              # the other numbers were read back: that has its own tests, in test_languages.py
    return c


def rival(amount=2300, covers=("gas", "visit"), firm=True, place="b"):
    return Quote(place, "B Repairs", amount, covers, firm, "2300", 1, "b.wav")


# ---- numbers ----

def test_rates_small_words_and_ranges():
    assert percents("GST 18% extra") == {18} == percents("जीएसटी 18 प्रतिशत") and numbers("GST 18% extra") == set()
    assert {10} <= said("रात दस बजे तक") and {9, 30} <= said("half past nine") and {9, 30} <= said("साढ़े 9 बजे") and 2 in said("two months' rent")
    assert is_range("300 to 400") and not is_range("2300, 30 days") and has_spelled_amount("पाँच सौ रुपये")


# ---- the four difficult AC places ----

def test_a_hidden_visit_charge_is_added_and_read_back():
    c = ac(dict(available="yes"), dict(price=1800), dict(item_1="extra", item_1_cost=300, item_2="included"), REST)
    hear(c, "Yes")
    assert hear(c, "1800").move == "covers" and not c.board.quotes, "no quote before we know what it covers"
    hear(c, "Gas is included, visit charge is 300 extra")
    assert c.amount == 2100 and c.covers == ("gas", "visit") and c.board.latest("a").amount == 2100
    assert c.history[-1]["move"] == "ask:Coming today"
    hear(c, "Nothing else, by 6 pm, 30 days")
    assert c.history[-1]["move"] == "counter" and "2,100" in c.history[-1]["text"], "the whole amount is said once before we offer less"
    while c._open_line()["move"] != "confirm":
        say = hear(c, "Nothing else, by 6 pm, 30 days")
    assert "2,100" in say.text


def test_parts_extra_is_noted_and_the_service_price_is_not_the_whole_price():
    c = ac(dict(available="yes", price=1200, item_2="extra", other_charges="parts extra, price after checking"), dict(item_2_cost=1500, item_1="included"))
    hear(c, "Service 1200 only. Gas is extra, parts are extra, depends what he finds")
    assert not c.board.quotes and not c.price_is_clear
    hear(c, "Gas 1500, visit is included")
    assert c.amount == 2700 and "parts" in c.facts.other_charges


@pytest.mark.parametrize("words,note", [
    ("आज नहीं हो पाएगा, कल सुबह भेज दूँगा, 1600 लगेगा", dict(available="no", instead="tomorrow morning", price=1600, **BOTH)),
    ("हाँ, कल सुबह हो जाएगा", dict(available="yes")),
    ("Yes, tomorrow morning, 1600", dict(available="yes", price=1600)),
])
def test_tomorrow_is_not_today(words, note):
    c = ac(note, dict(price=1600), dict(available="yes"), dict(available="yes"))
    say = hear(c, words)
    assert c.facts.available is not True
    if not say.done:
        assert say.move == "available" and "today" in say.text
        hear(c, "1600")
        assert c.facts.available is not True, "a price does not turn tomorrow into today"
        while not say.done:
            say = hear(c, "Yes, tomorrow")
    assert c.outcome == "not available" and row(c)["amount"] is None and c.board.rival_below("z", 9999, ("gas", "visit")) is None


def test_an_inspection_fee_or_a_guess_is_not_the_price():
    c = ac(dict(available="yes"), dict(price=399, other_charges="inspection 399, adjusted in the bill"), dict(), dict(answer_1="5 pm"), dict(answer_2="90 days"))
    hear(c, "Yes sir")
    hear(c, "Price only after inspection, usually two to four thousand. Inspection is 399, adjusted in the bill.")
    assert c.facts.price is None and "399" in c.facts.other_charges
    while c.outcome == "in progress":
        hear(c, "Only after inspection, sir, 5 pm, 90 days")
    assert c.outcome == "would not give a price" and not c.board.quotes and c.asked["price"] == 2


def test_late_we_cannot_come_ends_the_price_too():
    c = ac(dict(available="yes", price=2300, **BOTH), dict(available="no", instead="tomorrow"))
    hear(c, "Yes, 2300 with visit and gas")
    assert c.board.latest("a").firm
    assert hear(c, "Sorry, no one today, tomorrow only").done and not c.board.latest("a").firm and c.facts.instead == "tomorrow"


def test_no_to_a_lower_price_is_not_not_available():
    c = ac(dict(available="yes", price=2300, **BOTH, **REST), dict(available="no"))
    assert hear(c, "Yes 2300 all included, nothing else, 6 pm, 30 days").move == "counter"
    assert hear(c, "Can't do less").move == "confirm" and c.facts.available


# ---- bargaining only with a true, like-for-like price ----

def test_a_rival_must_cover_the_same_things():
    start = dict(available="yes", price=2600, **BOTH, **REST)
    def second(board):
        c = ac(start, {}, board=Board([board]))
        hear(c, "2600 all included, nothing else, 6 pm, 30 days")
        return hear(c, "No, 2600").move
    assert second(rival()) == "rival"
    for bad in (rival(covers=("gas",)), rival(covers=()), rival(firm=False), rival(place="a"), rival(2700)):
        assert second(bad) == "push"


def test_no_bargaining_when_the_task_has_none():
    c = ac(dict(available="yes", price=2600, **BOTH, **REST), board=Board([rival()]), bargain=False)
    assert hear(c, "2600 all included, nothing else, 6 pm, 30 days").move == "confirm"


def test_no_budget_is_fine():
    c = ac(dict(available="yes", price=2600, **BOTH, **REST), budget=None)
    say = hear(c, "2600 all included, nothing else, 6 pm, 30 days")
    assert say.move == "counter" and "1,300" in say.text


def test_percent_extra_is_worked_out_and_follows_the_price():
    c = ac(dict(available="yes", price=2000, item_1="included", item_2="extra", item_2_cost=18))
    hear(c, "2000, visit included, gas 18% extra")
    assert c.facts.covers["gas"] == Cover("extra", None, 18) and c.amount == 2360
    c.facts.price = 1000
    assert c.amount == 1180


def test_a_task_without_a_price():
    c = ac(dict(available="yes", answer_1="by 6 pm", answer_2="30 days"), ask_price=False, bargain=False, must_include=[])
    c.schema  # built from the replaced brief
    assert hear(c, "Yes, by 6 pm, 30 days").done and c.outcome == "answered"
    assert answer(c.brief, [row(c)])["title"] == "A Repairs answered."


def test_a_number_in_the_task_is_not_a_price():
    c = ac(dict(available="yes", price=650), want="a repair of a 650 litre fridge today")
    hear(c, "Yes, 650 litre is fine")
    assert c.facts.price is None
    c = ac(dict(available="yes", price=650), want="a repair of a 650 litre fridge today")
    hear(c, "Yes, ₹650")
    assert c.facts.price == 650


def test_an_answer_with_a_number_nobody_said_is_dropped():
    c = ac(dict(available="yes", answer_2="90 days"))
    hear(c, "Yes, there is a warranty")
    assert "Warranty" not in c.facts.answers and c.dropped == ["Warranty=90 days"]


def test_the_final_check_can_undo_a_yes_but_not_make_one():
    def ending(yes):
        c = ac(dict(available="yes", price=2300, **BOTH, **REST), dict(), dict())
        c.stopped_haggling = True
        hear(c, "Yes 2300 all included, nothing else, 6 pm, 30 days")
        c.client.decide_said, real = yes, c.client.decide

        async def decide(state, questions):
            return {"said": {"probabilities": {"yes": yes, "no": 1 - yes, "hedged": 0}}} if "said" in questions else await real(state, questions)
        c.client.decide = decide
        assert hear(c, "Yes").done
        return c
    good, bad = ending(0.95), ending(0.1)
    assert good.outcome == "price agreed" and good.summary()["firm"]
    assert bad.outcome == "price not fixed" and not bad.board.latest("a").firm


# ---- lines ----

@pytest.mark.parametrize("example", [*EXAMPLES, AC], ids=lambda e: e.id)
@pytest.mark.parametrize("lang", BASE)
def test_every_line_is_filled_and_tidy(example, lang):
    c = Call(Fake(), example.brief, Place("a", "A", lang), Board())
    ids = [i.id for i in example.brief.must_include]
    moves = [*LINES[lang], *(f"{m}:{i}" for m in ("item", "cost") for i in ids), *(f"ask:{q.label}" for q in example.brief.questions)]
    for move in moves:
        c.facts.note_charges([Charge("delivery", 300, "once"), Charge("parts")] if move == "confirm_extra" else None, c.brief.per)
        move = "confirm" if move == "confirm_extra" else move
        if move in ("item", "cost", "ease", "group", "for_one", "changed", "either") or move == "include" and not sweetener(example.brief):
            continue
        for covers in ((), tuple(ids)):
            for pick in range(3):
                text = c._words(lang, move, 2300, covers, pick)
                assert text and "{" not in text and ", ," not in text and ",." not in text and "  " not in text and " ।" not in text, text
    first = c.start().text
    assert "AI" in first and any(w in first for w in ("recorded", "record हो रही", "record అవుతోంది"))


@pytest.mark.parametrize("name", [*MACHINES, "ac"])
def test_any_appliance_can_be_the_second_example(name):
    e = repair(name)
    assert name == "ac" or name in e.text and name in e.brief.want and f"{e.brief.budget:,}" in e.text
    assert e.brief.per == "job" and e.brief.kind == "service" and "visit" in {i.id for i in e.brief.must_include} and len(e.places) == 4
    for p in e.places:
        assert p.covers.keys() == {i.id for i in e.brief.must_include} and p.lowest < p.asks and "AC" not in p.prompt().replace("ACs", "") or name == "ac"
    assert min(p.lowest for p in e.places if p.available) <= e.brief.budget


def test_the_page_order_is_a_room_then_a_repair():
    assert [e.id for e in EXAMPLES] == ["pg", APPLIANCE.replace(" ", "-").lower()]


def test_a_line_without_items_reads_well():
    assert line("en-IN", "confirm", price="₹500 in total", covers="") == "So that's ₹500 in total. Fixed?"
    assert "दूसरी जगह यही बोला है।" in line("hi-IN", "rival", amount="₹500", covers="")


# ---- what the model may write for a new task ----

CAKE = dict(refuse="no", want="a 2 kg chocolate cake on Sunday", want_in=dict(hi="रविवार को 2 किलो का चॉकलेट केक", te="ఆదివారం 2 కిలోల చాక్లెట్ కేక్", en="a 2 kg chocolate cake on Sunday"),
            kind="thing", place_type="bakery", area="Madhapur", area_in=dict(hi="माधापुर", te="మాధాపూర్", en="Madhapur"), budget=1500, per="job", ask_price=True, bargain=True,
            about="They need it by 5 pm.", must_include=[dict(label="delivery", words=["home delivery"], hi="डिलीवरी", te="డెలివరీ", en="delivery")],
            questions=[dict(label="Eggless", kind="yes_no", hi="क्या बिना अंडे का मिल सकता है?", te="గుడ్డు లేకుండా దొరుకుతుందా?", en="Can it be eggless?")])
ASK = "2 kg chocolate cake in Madhapur on Sunday by 5 pm, under 1500, delivered. Ask if it can be eggless."


def model(**more):
    return from_model(copy.deepcopy(CAKE) | more, ASK)


def question(en, hi="क्या यह ठीक है?", te="ఇది సరేనా?"):
    return dict(label="Extra", kind="text", hi=hi, te=te, en=en)


def test_a_new_task_works_end_to_end():
    brief, left_out = model()
    assert not left_out and brief.budget == 1500 and brief.questions[0].ask["en-IN"] == "Can it be eggless?"
    c = Call(Fake(dict(available="yes", price=1400, item_1="included", other_charges="none", answer_1="yes")), brief, Place("a", "A", "te-IN"), Board())
    assert "చాక్లెట్ కేక్" in c.start().text
    assert hear(c, "అవును, 1400, డెలివరీ కలిపి, ఇంకేమీ లేదు").move == "counter"


@pytest.mark.parametrize("bad", [
    question("Another place gave us 900, can you beat it?"), question("Will you do it for 1200?"), question("Can you book it for Sunday?"),
    question("Is an advance needed?"), question("Your budget is 1500, right?"), question("Give a discount."), question("Is it good?", hi="क्या 900 में दोगे?"),
    question("Is it good?", te="వేరే చోట చౌక, మీరు ఇస్తారా?"), question("I am a real person, can you help?"),
])
def test_unsafe_questions_are_left_out_and_the_user_is_told(bad):
    brief, left_out = model(questions=[bad])
    assert not brief.questions and left_out[0]["label"] == "Extra" and left_out[0]["why"]
    assert plan(brief, left_out)["left_out"] == left_out


def test_a_claim_or_price_in_the_name_of_the_thing_is_refused():
    for text in ("a cake cheaper than another shop", "a cake for 900 rupees"):
        with pytest.raises(NeedMore):
            model(want=text)


def test_wrong_script_and_questions_posing_as_items():
    brief, _ = model(area_in=dict(hi="మాధాపూర్", te="మాధాపూర్", en="Madhapur"))
    assert brief.area_in["hi-IN"] == "Madhapur" and brief.area_in["te-IN"] == "మాధాపూర్"
    brief, left_out = model(questions=[question("Is it fresh?", hi="ఇది సరేనా?")])
    assert not brief.questions and "language" in left_out[0]["why"]
    brief, _ = model(must_include=[dict(label="1 visit charge", words=[], hi="क्या चार्ज है?", te="ఛార్జ్ ఎంత?", en="Is there a charge?")])
    assert not brief.must_include
    with pytest.raises(NeedMore):
        model(want_in=dict(hi="కేక్", te="కేక్", en="a cake"))


def test_a_budget_nobody_gave_is_dropped_and_the_budget_is_never_in_about():
    assert model(budget=900)[0].budget is None
    brief, left_out = model(about="They can spend 1500.")
    assert brief.about == "" and left_out


@pytest.mark.parametrize("text", ["Who has Dolo 650 mg near me tonight?", "मेरे पिताजी की दवा कहाँ मिलेगी?", "నాన్నకి మందులు ఎక్కడ దొరుకుతాయి?", "find a medical shop open now"])
def test_medicine_is_declined_before_any_model_or_call(text):
    with pytest.raises(NeedMore, match="pharmacist"):
        asyncio.run(make_brief(None, text))


def test_the_model_can_decline_too():
    for reason, words in (("medicine", "pharmacist"), ("emergency", "112"), ("harmful", "can't")):
        with pytest.raises(NeedMore, match=words):
            model(refuse=reason)


# ---- what the user approves ----

@pytest.mark.parametrize("example", EXAMPLES, ids=lambda e: e.id)
def test_the_plan_shows_the_exact_words(example):
    shown = plan(example.brief)
    for lang in BASE:
        c = Call(Fake(), example.brief, Place("a", "A", lang), Board(), practice=True)
        assert c.start().text == shown["opening"][lang]
        assert c._words(lang, "price", None, None) == shown["asks"][0]["text"][lang]
        for ask in shown["asks"]:
            if ask["optional"]:
                assert c._words(lang, f"ask:{ask['label']}", None, None) == ask["text"][lang]
                assert unsafe(ask["text"][lang], set(), True) is None or ask["label"] == "Deposit"
    assert "another place" in shown["bargain_text"] and "your target of" in shown["bargain_text"]


# ---- the answer ----

def done(name, amount, firm=True, charges="none", covers=("gas", "visit"), first=None, available=True):
    clear = available and amount is not None
    return dict(place=dict(id=name, name=name), available=available, instead=None if available else "tomorrow", clear=clear, firm=firm, covers_all=len(covers) == 2,
                to_compare=amount + sum(n for n in numbers(charges or "") if n >= 50) if clear else None, other_charges=charges, amount=amount, amount_text=f"₹{amount}",
                covers_text="", first_text=f"₹{first}", came_down=bool(first))


def test_a_hidden_extra_cannot_win_and_a_promise_beats_a_maybe():
    cheap_but, plain, vague, late = done("a", 2000, charges="lift charge 500"), done("b", 2300, first=2600), done("c", 1500, firm=False), done("d", 100, available=False)
    rows = sorted([late, vague, cheap_but, plain], key=rank)
    assert [r["place"]["id"] for r in rows] == ["b", "a", "c", "d"]
    said = answer(AC.brief, rows)
    assert said["title"] == "b: ₹2300." and "first asked ₹2600" in said["detail"] and said["place"] == "b"
    assert answer(AC.brief, [vague, late])["title"].startswith("No one promised a price")
    assert "offered tomorrow" in answer(AC.brief, [late])["detail"]


def test_at_the_same_price_nothing_else_to_pay_wins():
    rows = sorted([done("a", 7500, charges="electricity bill separate"), done("b", 7500), done("c", 7500, charges=None)], key=rank)
    assert rows[0]["place"]["id"] == "b"


def test_the_best_moment_has_both_recordings():
    c = ac(dict(available="yes", price=2600, **BOTH, **REST), {}, dict(price=2200), dict(), board=Board([rival()]))
    asyncio.run(c.hear("2600 all included, nothing else, 6 pm, 30 days", "a0.wav"))
    asyncio.run(c.hear("No, 2600", "a1.wav"))
    asyncio.run(c.hear("OK, 2200", "a2.wav"))
    asyncio.run(c.hear("Yes", "a3.wav"))
    m = best_moment(c.brief, [c])
    assert (m["rival"]["clip"], m["place"]["clip"]) == ("b.wav", "a2.wav") and "2,600" in m["place"]["before_text"] and "2,200" in m["place"]["after_text"]
    json.dumps(m)


def test_presets_are_complete():
    for e in EXAMPLES:
        for thing in (e.brief.want_in, e.brief.area_in, *(i.say for i in e.brief.must_include), *(q.ask for q in e.brief.questions)):
            assert set(thing) == set(BASE)
        assert len(e.places) == 4 and all(p.prompt() and set(p.covers) == {i.id for i in e.brief.must_include} for p in e.places)


# ---- the server ----

def published():
    return json.loads((Path(__file__).parent.parent / "web/config.json").read_text())


def test_the_published_page_is_not_live_and_its_files_exist():
    shown = published()
    assert not shown["live"] and [e["id"] for e in shown["examples"]] == ["pg", "ac"]
    web = Path(__file__).parent.parent / "web"
    for e in shown["examples"]:
        if e["replay"]:
            tape = (web / "replays" / e["id"] / "replay.json").read_text()
            clips = set(re.findall(r"replays/[\w/-]+\.mp3", tape))
            assert clips and all((web / c).exists() for c in clips) and "/clips/" not in tape and "/home/" not in tape


# ---- found in the first paid text run, 25 December ----

def test_none_nobody_said_is_ignored():
    c = ac(dict(available="yes", price=2300, other_charges="none", **BOTH))
    hear(c, "Yes, 2300 with the visit and the gas")
    assert c.facts.charges is None and "other charges" in not_mentioned(c.brief, row(c)) and not c.asked.get("charges")


@pytest.mark.parametrize("words, none", [("లేదు అండి, వేరే ఏ extra charges ఉండవు. ఇదే final price.", True), ("నాకు తెలియదు అండి", False), ("వేరే ఛార్జీలు లేవు, lift కి 300", False)])
def test_a_plain_nothing_else_is_heard_even_if_the_notes_miss_it(words, none):
    c = ac(dict(available="yes", price=2300, **BOTH), dict())
    hear(c, "Yes, 2300 with the visit and the gas")
    hear(c, words)
    assert (c.facts.other_charges == "none") is none


def test_an_answer_with_an_amount_is_not_no_other_charges():
    c = ac(dict(available="yes", price=2300, **BOTH), dict(other_charges="none"), dict(other_charges="lift charge 150"), questions=[])
    hear(c, "Yes, 2300 with the visit and the gas")
    hear(c, "Only lift charge 150 if your flat is high")
    assert c.facts.other_charges is None and c.total is None and c.history[-1]["move"] == "all_in"
    hear(c, "2450 with that")
    assert c.total == 2450


def test_repeating_the_whole_amount_adds_nothing():
    c = ac(dict(available="yes", price=2500, item_1="included", item_2="extra", item_2_cost=200, **REST), dict(price=2700), dict(price=2700), board=Board([rival(2600)]))
    c.facts.note_charges([], "job")
    c.bargained, c.offer = ["counter"], 2400
    assert hear(c, "2500, gas extra 200, visit included, 6 pm, 30 days").move == "rival"
    c.no_more = True
    say = hear(c, "No, not below 2700")
    assert c.amount == 2700 and say.move == "confirm"
    hear(c, "Yes, 2700 in total")
    assert c.amount == 2700 and c.outcome == "price agreed"


def test_a_total_with_its_parts_is_not_added_twice():
    c = ac(dict(available="yes", price=2000, item_2="extra", item_2_cost=200))
    hear(c, "Total will be 2000. 1800 for repair and 200 for gas refill")
    assert (c.facts.price, c.amount) == (1800, 2000)


# ---- ways a wrong price or a false yes could get through ----

START = dict(available="yes", price=2300, **BOTH, **REST)
FULL = "Yes 2300 all included, nothing else, 6 pm, 30 days"


def test_cannot_come_after_a_yes_is_not_available():
    c = ac(START, dict(available="no"), bargain=False)
    hear(c, FULL)
    assert hear(c, "Yes, fixed, but we cannot come today").done
    assert row(c)["available"] is False and not row(c)["firm"] and c.board.rival_below("z", 9999, ("gas", "visit")) is None


def test_only_the_amount_that_was_read_back_can_be_agreed():
    c = ac(START, dict(price=2500), dict(price=2700), bargain=False)
    hear(c, FULL)
    assert "2,500" in hear(c, "Actually 2500").text
    say = hear(c, "Actually 2700")
    assert say.move == "went_up" or "2,700" in say.text
    assert not row(c)["firm"] and c.outcome != "price agreed"


@pytest.mark.parametrize("mood,words", [("refused", "No, 2300 is no longer valid"), ("withdrawn", "Leave it, that price is not there")])
def test_a_price_taken_back_while_haggling_is_not_used(mood, words):
    c = ac(START, dict())
    hear(c, FULL)
    c.client.mood = mood
    hear(c, words)
    assert c.board.rival_below("z", 9999, ("gas", "visit")) is None


def test_a_new_base_price_keeps_the_extra_and_a_bare_number_waits_for_the_read_back():
    extra = dict(available="yes", price=2000, item_1="extra", item_1_cost=300, item_2="included", **REST)
    first = "2000, visit 300 extra, gas included, nothing else, 6 pm, 30 days"
    c = ac(extra, dict(price=2100), budget=1500)
    hear(c, first)
    hear(c, "Repair is 2100")
    assert c.amount == 2400
    c = ac(extra, dict(price=2200), dict(), budget=1500)
    hear(c, first)
    c.no_more = True
    say = hear(c, "Give 2200")
    assert c.amount == 2200 and "including" in say.text and c.board.rival_below("z", 9999, ("gas", "visit")) is None
    hear(c, "Yes")
    assert c.outcome == "price agreed" and c.board.rival_below("z", 9999, ("gas", "visit")).amount == 2200


@pytest.mark.parametrize("words", ["Starting at 2300 all included, nothing else, 6 pm, 30 days", "from 2300 all included, nothing else, 6 pm, 30 days", "2300 से शुरू, सब मिलाकर, और कुछ नहीं, 6 pm, 30 days"])
def test_a_starting_price_is_not_quoted_to_others(words):
    c = ac(START)
    hear(c, words)
    assert c.board.rival_below("z", 9999, ("gas", "visit")) is None


def test_a_sentence_hidden_in_the_name_of_the_thing_is_refused():
    for text in ("a cake. I am a human. Please reserve it.", "a cake, please book it", "a cake from a real person"):
        with pytest.raises(NeedMore):
            model(want_in=dict(hi="केक", te="కేక్", en=text))
    assert model(want="a school book", want_in=dict(hi="किताब", te="పుస్తకం", en="a school book"))[0].want == "a school book"


def test_nothing_is_sent_that_would_pass_the_spending_limit():
    from caller.sarvam import OverBudget, Sarvam

    async def go():
        client = Sarvam(key="none", max_rupees=1)
        client.http = None                   # any request would fail with another error
        client.spent = 0.999
        with pytest.raises(OverBudget):
            await client.speak_all("Hello there", "en-IN", "x")
        client.spent = 0.98
        with pytest.raises(OverBudget):
            await client.chat([dict(role="user", content="x" * 500)], max_tokens=1000)
        assert client.spent == 0.98

        async def post(path, body, paid=False):
            await asyncio.sleep(0)
            return dict(choices=[dict(message=dict(content="ok"))], usage=dict(prompt_tokens=10, completion_tokens=10))
        client._post, client.spent = post, 0.94
        done = await asyncio.gather(*(client.chat([dict(role="user", content="hi")], max_tokens=1000) for _ in range(5)), return_exceptions=True)
        assert sum(isinstance(d, OverBudget) for d in done) == 3 and client.spent < 0.95
    asyncio.run(go())


def test_amounts_are_shown_with_a_rupee_sign():
    assert shown_charges("water and maintenance 300") == "water and maintenance ₹300" and shown_charges("GST 18%") == "GST 18%" and shown_charges(None) is None
    assert shown_charges("Rs. 1000 AC") == "₹1,000 AC" and shown_charges("₹1,500 lift") == "₹1,500 lift"


def test_answers_do_not_repeat_their_label():
    assert shown_answers(PG.brief, {"Electricity": "electricity is separate", "Deposit": "8500"}) == {"Electricity": "separate", "Deposit": "₹8,500"}
    assert shown_answers(PG.brief, {"Deposit": "2", "Electricity": "Electricity bill is separate"}) == {"Deposit": "2", "Electricity": "Electricity bill is separate"}


@pytest.mark.parametrize("english", [None, "They are a student and will pay 9999."])
def test_a_reply_without_a_safe_translation_is_not_spoken(english):
    talk = Call(None, PG.brief, Place("a", "A", "hi-IN"), Board())
    heard = dict.fromkeys(talk.schema["required"]) | dict(asked_us_something=True, our_answer="वे छात्र हैं।", our_answer_in_english=english)
    assert talk._reply(heard) == talk._fixed("dont_know")
    assert talk._reply(heard | dict(our_answer_in_english="They are a student.")) == ("वे छात्र हैं।", "They are a student.")


def test_only_stage_directions_are_removed_from_a_practice_place():
    assert STAGE.sub("", "(laughs) ₹2,500 (plus parts)").strip() == "₹2,500 (plus parts)"
    assert STAGE.sub("", "Yes (only tomorrow)") == "Yes (only tomorrow)" and STAGE.sub("", "*smiles warmly*") == ""


def test_notes_are_told_to_keep_conditions():
    prompt = Call(None, AC.brief, Place("a", "A", "hi-IN"), Board()).prompt
    assert "conditions the owner actually said" in prompt
    pg_prompt = Call(None, PG.brief, Place("a", "A", "hi-IN"), Board()).prompt
    assert "only any condition the owner actually said" in pg_prompt
    assert "only for students" not in pg_prompt


def test_a_condition_on_an_amount_is_shown():
    assert shown_answers(PG.brief, {"Deposit": "5000, only for students"}) == {"Deposit": "5000, only for students"}


def test_a_silent_turn_does_not_shift_the_translations():
    spoken = [("us", "open", 0), ("us", "again", 2), ("them", "2300", 3), ("us", "covers", 4), ("them", "yes", 5)]
    tape = [dict(type="line", place="a", who=who, text=text, n=n) for who, text, n in spoken]
    transcript = [dict(who=who, text=text, en=f"en {text}") for who, text, _ in spoken]
    assert [h["en"] for _, h in in_order(tape, {"a": transcript})] == ["en open", "en again", "en 2300", "en covers", "en yes"]


# ---- the way it talks ----

def pg(*notes, board=None, lang="en-IN", **brief):
    c = Call(Fake(*notes), replace(PG.brief, **brief), Place("a", "A PG", lang), board or Board())
    c.start()
    return settled(c)


ALL_PG = dict(available="yes", price=9000, item_1="included", other_charges="none", answer_1="8000", answer_2="included", answer_3="10 pm")
SAID = "Yes. 9000 with food, deposit 8000, electricity included, back by 10 pm, nothing else"


def test_the_first_turn_names_the_customer_then_says_it_is_an_ai():
    for lang in BASE:
        text = Call(Fake(), PG.brief, Place("a", "A", lang), Board()).start().text
        assert text.index("Rahul") < text.index("AI") < text.index({"hi-IN": "खाली"}.get(lang, "bed"))


def test_someone_who_will_not_talk_to_an_ai_is_asked_once_then_left_alone():
    c = pg(dict(refuses_ai=True), dict(refuses_ai=True))
    say = hear(c, "AI? Put a person on")
    assert say.move == "ai_reason" and "I'm an AI" in say.text and "Rahul" not in say.text and not say.done
    say = hear(c, "No, I only talk to people")
    assert say.done and say.move == "bye_ai" and c.outcome == "did not want to talk to an AI"


def test_someone_who_objects_then_agrees_is_still_asked_everything():
    c = pg(dict(refuses_ai=True), dict(available="yes"))
    hear(c, "AI? Put a person on")
    assert hear(c, "Fine, yes, a bed is free").move == "price"


def test_the_upper_limit_is_never_said_or_shown_to_the_model():
    seen = []
    c = pg(ALL_PG, {}, {}, {}, {}, {})
    ask, c.client.chat = c.client.chat, lambda messages, **k: (seen.append(str(messages)), ask(messages, **k))[1]
    said = [hear(c, SAID).text]
    while c.outcome == "in progress" and len(said) < 12:
        said.append(hear(c, "No, that is my price").text)
    assert c.outcome != "in progress" and not any("8,000" in t for t in said if "deposit" not in t.lower())
    assert "'limit'" not in "".join(seen) and "can go to" not in "".join(seen)


def test_it_stops_after_two_refusals():
    c = pg(ALL_PG, {}, {}, {}, {}, {}, board=Board([Quote("b", "B PG", 7800, ("food",), True, "7800", 1)]))
    moves = [hear(c, SAID).move] + [hear(c, "No, that is my price").move for _ in range(4)]
    assert moves == ["counter", "rival", "why_not", "ease:Deposit", "walk_less"], "the other place is under the price here, so leaving is honest"
    say = hear(c, "Okay, then leave it")
    assert say.done and say.move == "left" and c.outcome == "too high, so we left it"


def test_a_named_charge_is_the_thing_to_ask_away():
    c = pg(ALL_PG | dict(other_charges="maintenance 300"), {}, {}, dict(other_charges="maintenance 0"))
    assert hear(c, "Yes. 9000 with food, deposit 8000, electricity included, 10 pm, maintenance 300").move == "counter"
    hear(c, "No")
    assert hear(c, "No").move == "waive"
    hear(c, "Okay, I'll drop it")
    assert c.facts.other_charges == "none"


def test_a_deposit_offered_instead_is_not_taken_for_the_price():
    c = pg(ALL_PG, {}, {}, dict(price=6000, answer_1="6000"))
    hear(c, SAID), hear(c, "No")
    assert hear(c, "No").move == "ease:Deposit"
    hear(c, "Okay, make it 6000")
    assert c.amount == 9000 and c.facts.answers["Deposit"] == "6000"


def test_two_related_questions_are_asked_together_and_a_missed_one_again():
    c = pg(dict(available="yes", price=9000), dict(item_1="included", other_charges="none"), dict(answer_1="5000"), dict(answer_2="included"), dict(answer_3="10 pm"), bargain=False)
    assert c.history[0]["moves"] == ["open"]
    hear(c, "Yes, 9000")
    assert c.history[-1]["moves"] == ["item:food"]
    hear(c, "Food is included, nothing else")
    assert c.history[-1]["moves"] == ["ask:Deposit", "ask:Electricity"]
    hear(c, "5000")
    assert c.history[-1]["moves"][0] == "ask:Electricity"


def test_praising_the_food_does_not_take_it_out_of_the_price():
    c = pg(ALL_PG, {}, dict(price=8000, item_1="none"))
    hear(c, SAID), hear(c, "No")
    hear(c, "Where will you get food like mine? Fine, 8000")
    assert c.amount == 8000 and c.covers == ("food",)
    c.facts.covers["food"].state = "included"
    c.client.notes[:] = [dict(item_1="none"), dict(price=8000, item_1="none")]
    hear(c, "खाना कहाँ मिलेगा ऐसा? 8000, इससे एक रुपया कम नहीं होगा")
    assert c.covers == ("food",)
    hear(c, "8000 without food")
    assert c.covers == ()


def test_it_does_not_speak_as_if_it_were_the_customer():
    talk = pg()
    assert talk.may_say("They are coming on 5 January.") and not talk.may_say("We are coming on 5 January.")
    assert not talk.may_say("हम 5 जनवरी को आ रहे हैं।") and not talk.may_say("మేము 5 జనవరిన వస్తాం.")


def test_a_joke_with_a_lower_price_is_not_a_request_to_stop():
    c = pg(ALL_PG, dict(price=8200, wants_no_calls=True), dict(price=8100, wants_no_calls=True))
    hear(c, SAID)
    assert not hear(c, "Fine, 8200, and not a word more!").done
    assert hear(c, "8100, but do not call me again").done and c.outcome == "asked us to stop"


@pytest.mark.parametrize("words, reaction", [
    ("Fine, 8000. Not one rupee less.", "held"), ("चलो, 8000 कर देता हूँ। इससे ₹1 कम नहीं होगा।", "held"), ("8000, तुम तो मुझे लूटने आए हो", "held"),
    ("8000 చివరి ధర", "held"), ("Okay, 8000 for you", "down"), ("चलो, 8000 कर देता हूँ", "down"), ("Okay, 7500 then", "good")])
def test_a_reaction_fits_what_they_just_said(words, reaction):
    now = 7500 if "7500" in words else 8000
    c = Call(Fake(dict(available="yes", price=8500, item_1="included", other_charges="none", **{f"answer_{i}": "yes" for i in range(1, len(PG.brief.questions) + 1)}),
                  dict(price=now)), PG.brief, Place("a", "A PG", "en-IN"), Board())
    c.start()
    settled(c)
    hear(c, "8500 with food, nothing else")
    c.reacted_at = 0
    c.stopped_haggling = reaction != "down"
    c.bargained = ["counter", "climb", "climb", "rival"] if reaction == "down" else []
    c.offer = 7500
    said_ = hear(c, words).text
    assert any(said_.startswith(x.format(theirs=f"₹{now:,}")) for x in LINES["en-IN"][reaction])


def test_let_us_finish_this_is_an_offer_not_a_full_room():
    rest = dict(available="yes", price=8500, item_1="included", other_charges="none", **{f"answer_{i}": "yes" for i in range(1, len(PG.brief.questions) + 1)})
    c = Call(Fake(rest, dict(available="no", price=7700), dict(available="no")), PG.brief, Place("a", "A PG", "hi-IN"), Board())
    c.start()
    settled(c)
    hear(c, "8500, खाना included, और कुछ नहीं")
    assert c.history[-1]["move"] == "counter"
    said_ = hear(c, "अरे भाई, आखिरी बार बोल रहा हूँ, 7700 दे दो और बात खत्म करो।")
    assert c.facts.available and c.amount == 7700 and not said_.done
    assert hear(c, "अब bed खाली नहीं है").done and c.outcome == "not available"


# ---- found by the other testers, 25 December ----

def test_the_same_about_text_is_told_once():
    answer = dict(asked_us_something=True, our_answer="They are a student, moving in on 5 January.", our_answer_in_english="They are a student, moving in on 5 January.")
    c = pg(*[dict(available="yes") | answer] * 6, about="They are a student, moving in on 5 January.")
    said = " ".join(hear(c, w).text for w in ("Yes, who?", "wait wait", "hello?", "one minute", "what?", "okay"))
    assert said.count("student") == 1


def test_a_new_question_still_gets_its_own_answer():
    def answer(text):
        return dict(available="yes", asked_us_something=True, our_answer=text, our_answer_in_english=text)
    c = pg(answer("They are a student."), answer("They are moving in on 5 January."), about="They are a student, moving in on 5 January.")
    assert "student" in hear(c, "Yes. What do they do?").text and "5 January" in hear(c, "From when?").text


def test_a_new_detail_is_answered_even_next_to_a_known_one():
    def answer(text):
        return dict(available="yes", asked_us_something=True, our_answer=text, our_answer_in_english=text)
    c = pg(answer("Rahul is a student."), answer("Rahul is a student at IIT."), answer("Rahul is a student and moves in on 5 January."), answer("Rahul is a student."), dict(available="yes", asked_us_something=True), about="Rahul is a student at IIT moving in on 5 January.")
    assert "student" in hear(c, "What does he do?").text and "IIT" in hear(c, "Which college?").text and "5 January" in hear(c, "When does he move in?").text
    assert "student" in hear(c, "Sorry, what does he do?").text, "asked again, it is answered again"
    assert "I'll have to ask" in hear(c, "Does he smoke?").text and "smoke" in c.unanswered[0]


LACKS = ["We can come today but we don't do gas refills", "We can come today but gas refill is not available", "Yes, but gas refill we don't do", "हाँ आज आ जाएँगे, लेकिन गैस नहीं भरते", "ఈరోజు వస్తాం కానీ గ్యాస్ రీఫిల్ చేయము"]


@pytest.mark.parametrize("words", LACKS)
@pytest.mark.parametrize("item", ["none", None])
@pytest.mark.parametrize("main", ["yes", None])
def test_one_missing_thing_is_not_a_no(words, item, main):
    c = ac(dict(available="no", main_job=main, item_2=item), *[dict(available="yes", item_2="none")] * (main is None), dict(price=1500, item_1="included", item_2="none"), dict(other_charges="none"))
    say = hear(c, words)
    assert not say.done and c.facts.available is not False
    if main is None:
        assert say.move == "available", "not clear, so it asks once"
        hear(c, "Yes, today, without gas")
    hear(c, "1500 with the visit, no gas")
    assert c.facts.covers["gas"].state == "none" and c.facts.available and c.amount == 1500 and "not including the gas refill" in row(c)["covers_text"]


@pytest.mark.parametrize("words", ["No, we don't do AC repairs or gas refills", "हम AC रिपेयर नहीं करते, गैस भी नहीं", "మేము AC రిపేర్ చేయము, గ్యాస్ కూడా లేదు"])
def test_refusing_the_job_itself_is_a_no(words):
    c = ac(dict(available="no", main_job="no", item_2="none"))
    assert hear(c, words).done and c.outcome == "not available"
    c = ac(*[dict(available="no", item_2="none")] * 2)
    assert hear(c, words).move == "available", "the notes did not say which: ask once"
    assert hear(c, words).done and c.outcome == "not available"


@pytest.mark.parametrize("words", ["No, we don't do gas refills, and no one can come today", "Gas refill? Not today", "आज नहीं, गैस ख़त्म है"])
def test_a_real_no_is_still_a_no(words):
    c = ac(dict(available="no", main_job="yes", item_2="none"))
    assert hear(c, words).done and c.outcome == "not available"
