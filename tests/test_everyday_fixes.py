"""Tests for the six everyday call faults, in Hindi, Telugu, and English."""
import asyncio
import json

import pytest

from caller import answer, brief, trust
from caller.agent import Brief, Call, Item, Place, Question, _clean_answer, listen_prompt
from caller.board import Board
from caller.charges import Charge


class FakeClient:
    """Deterministic fake client matching the Sarvam interface."""

    def __init__(self, chat_replies=None, mood="firm", prism="yes"):
        self.chat_replies = list(chat_replies or [])
        self.mood = mood
        self.prism = prism
        self.calls = []

    async def chat(self, messages, schema=None, **kwargs):
        self.calls.append((messages, schema))
        if not self.chat_replies:
            return "{}"
        reply = self.chat_replies.pop(0)
        return json.dumps(reply) if isinstance(reply, dict) else reply

    async def decide(self, state, questions):
        out = {}
        for k, q in questions.items():
            opts = list(q["criteria"])
            if k == "price":
                pick = self.mood if self.mood in opts else opts[0]
            elif k == "said":
                pick = self.prism if self.prism in opts else opts[0]
            else:
                pick = opts[0]
            out[k] = {"probabilities": {o: (0.95 if o == pick else 0.05 / max(1, len(opts) - 1)) for o in opts}}
        return out


# ---- 1. Clear yes when owner restates same total or known part ----


@pytest.mark.parametrize("lang,reply,question", [
    ("en-IN", "Yes, confirmed. Total has become 8000", "So that's ₹7,500 in total, including packing, and stairs ₹500 extra on top. Fixed?"),
    ("hi-IN", "हाँ, पक्का। Total 8000 हो गया।", "तो 7,500 total, packing मिलाके, और stairs 500 अलग। पक्का?"),
    ("te-IN", "అవును, ఖాయం. మొత్తం 8000 అయింది.", "అయితే packing కలిపి 7,500, విడిగా stairs 500, ఖాయమేనా?"),
])
def test_code_check_accepts_exact_sum_restated(lang, reply, question):
    verdict, reasons = trust.code_check(7500, reply, question=question, known=(500,), exact_total=8000)
    assert verdict is None, f"{lang}: {reasons}"


@pytest.mark.parametrize("lang,reply", [
    ("en-IN", "Yes, confirmed. Total has become 8100"),
    ("hi-IN", "हाँ, पक्का। Total 7900 हो गया।"),
    ("te-IN", "అవును, ఖాయం. మొత్తం 8500 అయింది."),
])
def test_code_check_rejects_wrong_total(lang, reply):
    verdict, _ = trust.code_check(7500, reply, question="So ₹7,500 plus ₹500 stairs. Fixed?", known=(500,), exact_total=8000)
    assert verdict == "no", f"{lang} should stay not fixed for wrong total"


@pytest.mark.parametrize("lang,reply,question", [
    ("en-IN", "Yes, absolutely correct. Packing is included, just the stairs 500 separately.", "So that's ₹8,700 in total with everything, including packing. Right?"),
    ("hi-IN", "हाँ, बिल्कुल ठीक। Packing शामिल है, बस सीढ़ियों का 500 अलग से।", "तो सब मिलाके total 8,700 packing मिलाके। ठीक?"),
    ("te-IN", "అవును, ఖచ్చితంగా సరిగ్గా ఉంది. ప్యాకింగ్ కలిపే, మెట్ల ఛార్జ్ 500 విడిగా.", "అయితే అన్నీ కలిపి 8,700, packing కలిపి, ఖాయమేనా?"),
])
def test_code_check_accepts_yes_with_already_counted_part(lang, reply, question):
    verdict, reasons = trust.code_check(8700, reply, question=question, known=(500,))
    assert verdict is None, f"{lang}: {reasons}"


@pytest.mark.parametrize("lang,reply", [
    ("en-IN", "Yes, absolutely correct. Packing is included, just the stairs 600 separately."),
    ("hi-IN", "हाँ, बिल्कुल ठीक। बस सीढ़ियों का 600 अलग से।"),
    ("te-IN", "అవును, సరిగ్గా ఉంది. మెట్ల ఛార్జ్ 600 విడిగా."),
])
def test_code_check_rejects_new_unknown_part_amount(lang, reply):
    verdict, _ = trust.code_check(8700, reply, question="So that's ₹8,700 in total. Right?", known=(500,))
    assert verdict == "no"


@pytest.mark.parametrize("lang,no_reply,yes_reply", [
    ("en-IN", "No, delivery was not included in 1000. Total will be 1170 only.", "Yes, 1170 final."),
    ("hi-IN", "नहीं, 1000 में delivery शामिल नहीं थी। Total 1170 ही होगा।", "हाँ, 1170 पक्का।"),
    ("te-IN", "కాదు, 1000 లో delivery కలవలేదు. మొత్తం 1170 మాత్రమే.", "అవును, 1170 ఫైనల్."),
])
def test_no_with_same_total_reads_back_once_more(lang, no_reply, yes_reply):
    async def run():
        b = Brief(
            want="a 2 kg eggless chocolate cake",
            area="Madhapur",
            budget=1200,
            per="job",
            kind="thing",
            place_type="cake shop",
            must_include=[Item("delivery", "delivery", {"en-IN": "delivery", "hi-IN": "delivery", "te-IN": "delivery"})],
            want_in={"en-IN": "a 2 kg eggless chocolate cake", "hi-IN": "दो kg cake", "te-IN": "2 kg కేక్"},
        )
        client = FakeClient(mood="refused")
        call = Call(client, b, Place("p1", "Station Road Bakers", lang), Board())
        call.facts.available = True
        call.facts.price = 1000
        call.facts.covers["delivery"].state = "extra"
        call.facts.covers["delivery"].cost = 120
        call.facts.note_charges([Charge("name on cake", 50, "once")], "job")
        call.asked["confirm"] = 1
        call.confirmed = call.terms
        call.history.append(dict(
            who="us", move="confirm", moves=["confirm"],
            text="So that's ₹1,000 plus ₹120 for delivery, ₹1,120 in total, and name on cake ₹50 extra on top. Fixed?",
            line="So that's ₹1,000 plus ₹120 for delivery, ₹1,120 in total, and name on cake ₹50 extra on top. Fixed?",
            price_only="₹1,120 in total", terms=[1120, call.facts.other_charges], in_parts=False,
        ))
        client.chat_replies.append({
            "available": True, "instead": "", "price": None, "total": 1170,
            "price_for_all": False, "all_in": True, "unsure": False, "item_1": None, "item_1_cost": None,
            "other_charges": None, "agreed_to_our_amount": False, "asks_who_is_calling": False,
            "asks_about_recording": False, "refuses_ai": False, "wants_no_calls": False,
            "asked_us_something": False, "our_answer": None, "our_answer_in_english": None,
            "english": no_reply,
        })
        say = await call.hear(no_reply)
        assert not say.done, f"{lang}: should read back once more instead of ending"
        assert "1,170" in say.text or "1170" in say.text or "ग्यारह सौ सत्तर" in say.text or "1,170" in (say.en or "")
        # Now confirm on the second read-back
        client.mood = "firm"
        client.prism = "yes"
        client.chat_replies.append({
            "available": True, "instead": "", "price": 1170, "total": 1170,
            "price_for_all": False, "all_in": True, "unsure": False, "item_1": None, "item_1_cost": None,
            "other_charges": None, "agreed_to_our_amount": False, "asks_who_is_calling": False,
            "asks_about_recording": False, "refuses_ai": False, "wants_no_calls": False,
            "asked_us_something": False, "our_answer": None, "our_answer_in_english": None,
            "english": yes_reply,
        })
        say2 = await call.hear(yes_reply)
        assert say2.done
        assert call.outcome == "price agreed"
    asyncio.run(run())


# ---- 2. Single total read-back for one-time job; two parts for monthly ----


@pytest.mark.parametrize("lang", ["en-IN", "hi-IN", "te-IN"])
def test_one_time_job_reads_back_single_total(lang):
    b = Brief(
        want="2 BHK house shift",
        area="Kondapur",
        budget=9000,
        per="job",
        kind="service",
        place_type="movers",
        must_include=[Item("packing", "packing", {"en-IN": "packing", "hi-IN": "packing", "te-IN": "packing"})],
        want_in={"en-IN": "2 BHK house shift", "hi-IN": "2 BHK shift", "te-IN": "2 BHK షిఫ్ట్"},
    )
    call = Call(FakeClient(), b, Place("p1", "Station Road", lang), Board())
    call.facts.available = True
    call.facts.price = 7500
    call.facts.covers["packing"].state = "included"
    call.facts.note_charges([Charge("stairs", 500, "once")], "job")
    say = call._read_back(("", ""))
    text = say.text
    assert "8,000" in text or "8000" in text or "आठ हज़ार" in text
    assert "on top" not in text and "अलग" not in text and "విడిగా" not in text


@pytest.mark.parametrize("lang", ["en-IN", "hi-IN", "te-IN"])
def test_monthly_with_one_time_fee_stays_two_parts(lang):
    b = Brief(
        want="gym membership",
        area="Kukatpally",
        budget=1500,
        per="month",
        kind="service",
        place_type="gym",
        want_in={"en-IN": "gym membership", "hi-IN": "gym", "te-IN": "జిమ్"},
    )
    call = Call(FakeClient(), b, Place("p1", "Neem Tree Gym", lang), Board())
    call.facts.available = True
    call.facts.price = 1300
    call.facts.note_charges([Charge("joining fee", 2000, "once")], "month")
    say = call._read_back(("", ""))
    assert say.move == "confirm"
    assert ("1,300" in say.text or "तेरह सौ" in say.text)
    assert ("2,000" in say.text or "दो हज़ार" in say.text)
    assert ("on top" in say.text or "अलग" in say.text or "విడిగా" in say.text)


# ---- 3. Clock time never becomes days; "only" never becomes invented condition ----


def test_listen_prompt_has_no_copyable_hallucination_examples():
    b = Brief(
        want="gym membership", area="Kukatpally", budget=1500, per="month", kind="service", place_type="gym",
        questions=[
            Question("Morning slots", "yes_no", {"en-IN": "Do you have morning slots?"}),
            Question("Joining fee", "amount", {"en-IN": "What is the joining fee?"}),
            Question("Warranty", "text", {"en-IN": "What is the warranty?"}),
        ],
    )
    prompt = listen_prompt(b, "en-IN")
    assert "yes, 30 days" not in prompt
    assert "only for students" not in prompt
    assert "only on the gas" not in prompt


@pytest.mark.parametrize("lang,words,english", [
    ("en-IN", "Yes, we have morning batches starting at 6:30 AM. Joining fee is 2500 only.", "Yes, we have morning batches starting at 6:30 AM. Joining fee is 2500 only."),
    ("hi-IN", "हाँ, सुबह 6:30 बजे से batch है। Joining fee सिर्फ 2500 है।", "Yes, morning batches start at 6:30 AM. Joining fee is 2500 only."),
    ("te-IN", "అవును, ఉదయం 6:30 కి batches ఉన్నాయి. జాయినింగ్ ఫీజు 2500 మాత్రమే.", "Yes, morning batches start at 6:30 AM. Joining fee is 2500 only."),
])
def test_clean_answer_strips_clock_time_days_and_invented_only_condition(lang, words, english):
    cleaned_slots, changed_slots = _clean_answer("yes, 30 days", words, english)
    assert cleaned_slots == "yes" and changed_slots
    cleaned_fee, changed_fee = _clean_answer("2500, only for students", words, english)
    assert cleaned_fee == "2500" and changed_fee


@pytest.mark.parametrize("lang,words,english", [
    ("en-IN", "Yes, 30 days warranty on the gas. 2500, only for students.", "Yes, 30 days warranty on the gas. 2500, only for students."),
    ("hi-IN", "हाँ, gas पर 30 दिन की warranty है। 2500 सिर्फ students के लिए।", "Yes, 30 days warranty on the gas. 2500, only for students."),
    ("te-IN", "అవును, గ్యాస్ మీద 30 రోజుల వారంటీ. స్టూడెంట్స్ కి మాత్రమే 2500.", "Yes, 30 days warranty on the gas. 2500, only for students."),
])
def test_clean_answer_keeps_real_duration_and_real_condition(lang, words, english):
    cleaned_w, changed_w = _clean_answer("yes, 30 days", words, english)
    assert cleaned_w == "yes, 30 days" and not changed_w
    cleaned_f, changed_f = _clean_answer("2500, only for students", words, english)
    assert cleaned_f == "2500, only for students" and not changed_f


# ---- 4. Facts not used elsewhere stay in `about` ----


def test_brief_prompt_requires_keeping_all_unused_facts():
    assert "number of people" in brief.PROMPT
    assert "model" in brief.PROMPT
    assert "colour" in brief.PROMPT
    assert "occasion" in brief.PROMPT
    assert "floor" in brief.PROMPT


@pytest.mark.parametrize("request_text,model_draft,expected_in_about", [
    (
        "A car with driver from Hyderabad to Warangal and back on Sunday, 4 people, around 4000 with fuel and tolls.",
        dict(refuse="no", want="Car with driver for a trip from Hyderabad to Warangal and back", kind="service",
             place_type="car rental", area="Hyderabad", when="on Sunday", who="", budget=4000, limit=None,
             per="job", ask_price=True, bargain=True, about="", must=["fuel", "tolls"], to_ask=[], questions=[],
             basics=[{"label": "group size", "ask": "How many people will be traveling?"}]),
        "4 people",
    ),
    (
        "2 kg chocolate cake in Madhapur tomorrow for a birthday, around 1200",
        dict(refuse="no", want="2 kg chocolate cake", kind="thing",
             place_type="cake shop", area="Madhapur", when="tomorrow", who="", budget=1200, limit=None,
             per="job", ask_price=True, bargain=True, about="", must=[], to_ask=[], questions=[], basics=[]),
        "birthday",
    ),
    (
        "2 BHK shifting from Kondapur to Miyapur on Saturday, 3rd floor, no lift, around 9000",
        dict(refuse="no", want="2 BHK house shift from Kondapur to Miyapur", kind="service",
             place_type="movers", area="Kondapur", when="on Saturday", who="", budget=9000, limit=None,
             per="job", ask_price=True, bargain=True, about="", must=[], to_ask=[], questions=[], basics=[]),
        "3rd floor",
    ),
    (
        "हैदराबाद से वारंगल कार चाहिए रविवार को, 4 लोग हैं, 4000 के आसपास।",
        dict(refuse="no", want="Car with driver for a trip from Hyderabad to Warangal", kind="service",
             place_type="car rental", area="Hyderabad", when="on Sunday", who="", budget=4000, limit=None,
             per="job", ask_price=True, bargain=True, about="They are 4 people.", must=[], to_ask=[], questions=[], basics=[]),
        "4 people",
    ),
    (
        "హైదరాబాద్ నుండి వరంగల్ కారు కావాలి ఆదివారం, 4 మంది, 4000 లోపు.",
        dict(refuse="no", want="Car with driver for a trip from Hyderabad to Warangal", kind="service",
             place_type="car rental", area="Hyderabad", when="on Sunday", who="", budget=4000, limit=None,
             per="job", ask_price=True, bargain=True, about="They are 4 people.", must=[], to_ask=[], questions=[], basics=[]),
        "4 people",
    ),
])
def test_draft_keeps_unused_facts_in_about(request_text, model_draft, expected_in_about):
    client = FakeClient([model_draft])
    got = asyncio.run(brief.draft(client, request_text))
    assert expected_in_about.lower() in got["about"].lower()


# ---- 5. Rank by whole cost over stated period ----


def _gym_row(pid, name, monthly, joining, firm=True, extra_sep=()):
    separate = list(extra_sep)
    if joining is not None:
        separate.append(dict(name="joining fee", amount=joining, per="once", text=f"joining fee ₹{joining} one time"))
    return dict(
        place=dict(id=pid, name=name),
        kind="practice",
        available=True,
        suits=True,
        clear=True,
        covers_all=True,
        firm=firm,
        outcome="price agreed" if firm else "price not fixed",
        amount=monthly,
        amount_text=f"₹{monthly:,} a month",
        first_amount=monthly + 300,
        first_text=f"₹{monthly + 300:,} a month",
        came_down=True,
        total_text=f"₹{monthly:,} a month",
        to_compare=monthly,
        covers=(),
        covers_text="",
        extra_text="",
        not_counted=[x["text"] for x in separate],
        charges_clear=True,
        separate=separate,
        other_charges=f"joining fee ₹{joining:,} one time" if joining else ("none" if joining == 0 else None),
        answers={"Joining fee": f"₹{joining:,}"} if joining is not None else {},
        usual=[],
        changed=[],
    )


@pytest.mark.parametrize("lang,when_key,when_val", [
    ("en-IN", "en-IN", "for 3 months"),
    ("hi-IN", "hi-IN", "3 महीने के लिए"),
    ("te-IN", "te-IN", "3 నెలలకు"),
])
def test_period_ranking_chooses_lower_total_over_period(lang, when_key, when_val):
    b = Brief(
        want="Gym membership", area="Kukatpally", budget=1500, per="month", kind="service", place_type="gym",
        when_in={when_key: when_val},
        questions=[Question("Joining fee", "amount", {"en-IN": "What is the joining fee?"})],
    )
    rows = [
        _gym_row("p1", "Neem Tree gym", 1300, 2000),      # 3*1300 + 2000 = 5900
        _gym_row("p2", "Station Road gym", 1400, 1000),   # 3*1400 + 1000 = 5200
    ]
    ranked = answer.sort_rows(b, rows)
    assert ranked[0]["place"]["id"] == "p2"
    ans = answer.answer(b, ranked)
    assert "₹5,200" in ans["title"] and "3 months" in ans["title"] and "joining fee" in ans["title"]
    assert "₹5,900" in ans["detail"]


def test_period_ranking_excludes_refundable_deposit_and_shows_apart():
    b = Brief(
        want="Gym membership", area="Kukatpally", budget=1500, per="month", kind="service", place_type="gym",
        when_in={"en-IN": "for 3 months"},
        questions=[Question("Joining fee", "amount", {"en-IN": "What is the joining fee?"})],
    )
    rows = [
        _gym_row("p1", "Neem Tree gym", 1300, 2000),  # 5900
        _gym_row("p2", "Station Road gym", 1400, 1000, extra_sep=[dict(name="security deposit", amount=5000, per="once", text="security deposit ₹5,000")]),  # 5200 + 5000 deposit
    ]
    ranked = answer.sort_rows(b, rows)
    assert ranked[0]["place"]["id"] == "p2"
    ans = answer.answer(b, ranked)
    assert "₹5,200" in ans["title"]
    assert "deposit" in ans["detail"].lower() and "5,000" in ans["detail"]


def test_period_ranking_keeps_today_rank_when_fee_missing():
    b = Brief(
        want="Gym membership", area="Kukatpally", budget=1500, per="month", kind="service", place_type="gym",
        when_in={"en-IN": "for 3 months"},
        questions=[Question("Joining fee", "amount", {"en-IN": "What is the joining fee?"})],
    )
    rows = [
        _gym_row("p1", "Neem Tree gym", 1300, 2000),
        _gym_row("p2", "Station Road gym", 1400, None),  # joining fee unknown
    ]
    ranked = answer.sort_rows(b, rows)
    assert ranked[0]["place"]["id"] == "p1"
    ans = answer.answer(b, ranked)
    assert "Could not compare 3 months total" in ans["detail"]
    assert "Station Road gym" in ans["detail"]
    assert "joining fee" in ans["detail"]


# ---- 6. Enquiry with no bargaining asks only what is needed and names who has it ----


@pytest.mark.parametrize("lang", ["en-IN", "hi-IN", "te-IN"])
def test_no_bargain_enquiry_does_not_haggle_and_names_who_has_it(lang):
    b = Brief(
        want="a 65 W laptop charger",
        area="Ameerpet",
        budget=None,
        per="piece",
        kind="thing",
        place_type="computer shop",
        ask_price=False,
        bargain=False,
        when_in={"en-IN": "today", "hi-IN": "आज", "te-IN": "ఈరోజు"},
        want_in={"en-IN": "a 65 W laptop charger", "hi-IN": "65 W laptop charger", "te-IN": "65 W ల్యాప్‌టాప్ ఛార్జర్"},
        questions=[Question("In stock", "yes_no", {"en-IN": "Do you have it in stock today?", "hi-IN": "क्या आज stock में है?", "te-IN": "ఈరోజు స్టాక్ లో ఉందా?"})],
    )
    call = Call(FakeClient(), b, Place("p1", "Metro Tech", lang), Board())
    call.facts.available = True
    call.facts.answers["In stock"] = "yes"
    say = call._go_on(("", ""))
    assert say.done
    assert call.outcome == "answered"
    assert not call.bargained

    rows = [
        dict(place=dict(id="p1", name="Metro Tech"), kind="practice", available=True, suits=True, clear=False, covers_all=True, firm=False, outcome="answered", amount=None, to_compare=None, answers={"In stock": "yes, 2 left"}, other_charges=None, usual=[], changed=[]),
        dict(place=dict(id="p2", name="Star Computers"), kind="practice", available=True, suits=False, clear=False, covers_all=True, firm=False, outcome="answered", amount=None, to_compare=None, answers={"In stock": "no, out of stock"}, other_charges=None, usual=[], changed=[]),
    ]
    ans = answer.answer(b, rows)
    assert "Metro Tech" in ans["title"]
    assert "Star Computers" not in ans["title"]
