"""One total for everything: whatever order the charges come in and wherever they are noted, nothing over the limit is named, agreed or shown as less."""
import json
import random
import re
from dataclasses import asdict, replace
from pathlib import Path

import pytest

from caller.agent import Call, Place
from caller.answer import answer, row
from caller.board import Board
from caller.brief import Question
from caller.examples import AC, PG
from caller.haggle import OFFERS
from caller.money import numbers
from caller.search import load_facts
from tests.test_calls import Fake, hear, settled

ELECTRICITY = Question("Electricity", "text", {g: "Is electricity extra?" for g in ("hi-IN", "te-IN", "en-IN")})
ROOM = replace(PG.brief, questions=[], reason={}, limit=None, budget=7000)
ASKS = replace(ROOM, questions=[ELECTRICITY])
JOB = replace(AC.brief, questions=[], reason={}, limit=None, must_include=[], budget=2000)
FOOD = dict(available="yes", item_1="included")


def call(brief, limit, *notes, facts=None, lang="en-IN"):
    c = Call(Fake(*(dict(english="x") | n for n in notes)), brief, Place("a", "A Place", lang), Board(), practice=True, too_much=lambda n: n > limit)
    if facts:
        c.again = c.start_again(load_facts(json.loads(json.dumps(asdict(facts)))), brief.budget)
        return c
    c.start()
    return settled(c)


def end(c, words="Yes, fixed"):
    for _ in range(12):
        if c.outcome != "in progress":
            break
        hear(c, words)
    return row(c)


def offers(c):
    return [h["text"] for h in c.history if h["who"] == "us" and h["move"] in OFFERS]


@pytest.mark.parametrize("brief, limit, lang, first, okay, extra, amount, amount_later", [
    (ROOM, 7500, "en-IN", "9000 with food", "Okay done", "And 2900 maintenance is extra", 2900, None), (ROOM, 7500, "hi-IN", "9000 खाने के साथ", "ठीक है", "मेंटेनेंस 2900 अलग से", 2900, None),
    (ROOM, 7500, "en-IN", "9000 with food", "Okay done", "maintenance extra", None, "2900 a month"), (JOB, 2100, "en-IN", "2800 for the repair", "Okay done", "And 900 parts extra", 900, None)])
def test_a_charge_after_our_amount_was_taken_is_counted_before_anything_is_agreed(brief, limit, lang, first, okay, extra, amount, amount_later):
    per, name, price = ("once", "parts", 2800) if brief is JOB else ("month", "maintenance", 9000)
    c = call(brief, limit, dict(available="yes", price=price) | ({} if brief is JOB else dict(item_1="included")), dict(agreed_to_our_amount=True), dict(other_charges=[dict(name=name, amount=amount, per=per if amount else "unclear")]),
             *([dict(other_charges=[dict(name=name, amount=2900, per="month")])] if amount_later else []), lang=lang)
    hear(c, first)
    assert offers(c)
    hear(c, okay), hear(c, extra)
    if amount_later:
        hear(c, amount_later)
    r = end(c, "हाँ, पक्का" if lang == "hi-IN" else "Yes, fixed")
    assert c.outcome == "too high, so we left it" and not r["firm"] and r["to_compare"] == c.amount + (amount or 2900) > limit


def test_a_charge_said_before_a_total_keeps_its_name_and_gets_its_amount():
    c = call(ROOM, 7500, FOOD | dict(price=9000, other_charges="laundry"), dict(price=10200), dict(price=8700, other_charges="laundry"), dict(price=8400))
    hear(c, "9000 with food, laundry is extra"), hear(c, "10200 all together")
    assert c.facts.price == 9000 and [(x.name, x.amount, x.per) for x in c.facts.charges] == [("laundry", 1200, "month")]
    hear(c, "Rent 8700, laundry as I said")
    assert c.total == 9900
    hear(c, "8400 rent")
    assert c.total == 9600 and all(c.reckon(min(n for n in numbers(x) if n >= 1000)).whole <= 7000 for x in offers(c)[-1:])
    again = call(replace(ROOM, budget=6900), 7500, facts=c.facts)
    assert "₹6,900" not in again.again.text and again.facts.charges


@pytest.mark.parametrize("words", ["9900 everything", "9900 all together", "9900 total"])
def test_the_sum_of_what_we_know_changes_nothing(words):
    c = call(ROOM, 7500, FOOD | dict(price=9000, other_charges="maintenance 900"), dict(price=9900))
    hear(c, "9000 with food, maintenance 900"), hear(c, words)
    assert c.total == 9900 and [x.amount for x in c.facts.charges] == [900]
    assert "₹6,900" not in call(replace(ROOM, budget=6900), 7500, facts=c.facts).again.text


def test_a_total_that_is_not_the_sum_is_offered_on_with_everything():
    c = call(ROOM, 7500, FOOD | dict(price=9000, other_charges="maintenance 900"), dict(price=9500), {}, dict(price=9000))
    hear(c, "9000 with food, maintenance 900"), hear(c, "9500 for everything together")
    assert c.total == 9500 and c.facts.folded == ["maintenance"]
    two = call(replace(ROOM, budget=6900), 7500, facts=c.facts)
    assert two.again.move == "budget" and "with everything" in two.again.text
    hear(c, "No"), hear(c, "9000 rent")
    assert c.total is None and c.history[-1]["move"] == "all_in", "the maintenance is not forgotten"


def test_a_charge_goes_when_it_is_plainly_included():
    c = call(ROOM, 7500, FOOD | dict(price=9000, other_charges="maintenance 900"), dict(price=9200))
    hear(c, "9000 with food, maintenance 900"), hear(c, "9200, everything included")
    assert c.total == 9200 and not c.facts.charges and not c.facts.folded


@pytest.mark.parametrize("brief, note", [(ROOM, dict(other_charges="electricity")), (ROOM, dict(other_charges="electricity", usual_1="extra")), (ASKS, dict(answer_1="Separate, as per the meter")), (ASKS, dict(answer_1="As per meter", other_charges="electricity"))])
def test_electricity_by_the_meter_stands_wherever_it_is_noted(brief, note):
    c = call(brief, 7500, FOOD | note | dict(price=9000), *[{}] * 9)
    say = hear(c, "9000 with food, current bill is separate, as per the meter")
    while not offers(c) and not say.done:
        say = hear(c, "No")
    assert [x.by_use for x in c.standing] == [True] and c.total == 9000 and offers(c) and all("electricity separate" in x for x in offers(c))
    assert all("electricity separate" in x for x in offers(call(brief, 7500, facts=c.facts)))
    c = call(brief, 7500, FOOD | dict(price=9000), *[{}] * 9)
    say = hear(c, "9000 with food")
    if say.move.startswith("ask:"):
        c.client.notes = [note, dict(agreed_to_our_amount=True)]
        hear(c, "Electricity is separate, as per meter"), hear(c, "Okay done")
    else:
        c.client.notes = [dict(agreed_to_our_amount=True), note]
        hear(c, "Okay done"), hear(c, "Electricity is separate, as per meter")
    r = end(c)
    said = answer(brief, [r])
    assert c.outcome == "price agreed" and r["firm"] and r["not_counted"] == ["electricity, by use"] and "Not in that amount: electricity, by use." in said["detail"] and "electricity separate" in said["title"]


@pytest.mark.parametrize("words, answer", [("8000 with food, electricity 1500 a month fixed", "1500 a month fixed"), ("8000 with food, electricity ₹1500 monthly", "₹1500 monthly")])
def test_an_amount_noted_only_as_an_answer_is_counted(words, answer):
    c = call(ASKS, 7500, FOOD | dict(price=8000, answer_1=answer))
    hear(c, words)
    assert c.total == 9500 and all(c.reckon(min(n for n in numbers(x) if n >= 1000)).whole <= 7000 for x in offers(c))
    r = row(c)
    assert r["to_compare"] == 9500 and r["extra_text"] == "₹1,500"
    assert "₹6,900" not in call(replace(ASKS, budget=6900), 7500, facts=c.facts).again.text


def test_a_daily_charge_is_in_the_total_we_accept_and_show():
    c = call(ROOM, 7500, FOOD | dict(price=7400, other_charges="parking 50 day"), dict(price=7300), *[{}] * 9)
    hear(c, "7400 with food, parking 50 a day"), hear(c, "7300 is final")
    r = end(c)
    assert c.outcome != "price agreed" and not r["firm"] and r["to_compare"] == 8800 and r["total_text"] == "₹8,800 a month"


def test_a_new_price_over_the_limit_with_a_charge_still_open_is_not_read_back():
    c = call(ROOM, 7500, FOOD | dict(price=9000), dict(agreed_to_our_amount=True, other_charges="maintenance"), dict(price=8500), *[{}] * 9)
    hear(c, "9000 with food"), hear(c, "Okay done, maintenance extra")
    say = hear(c, "8500")
    assert say.move != "confirm"
    end(c)
    assert c.outcome != "price agreed"


def test_food_priced_apart_stays_apart():
    c = call(ROOM, 7500, *[dict(available="yes", price=9000, item_1="extra", item_1_cost=1500, other_charges="parking 1200")] * 2, dict(price=8700))
    hear(c, "9000, food is 1500 extra, plus 1200 parking"), hear(c, "9000, plus 1200 parking, food is 1500 extra"), hear(c, "8700")
    assert c.total == 11400


# ---- no second way ----

def test_there_is_one_place_where_a_total_is_made():
    """The sum of a price and its charges is written once, a call is agreed in one place, and nothing that names, stores or shows an amount adds up by itself."""
    code = {p.name: p.read_text() for p in (Path(__file__).parent.parent / "caller").glob("*.py")}
    assert sum(len(re.findall(r'outcome = [^\n=]*"price agreed"', t)) for t in code.values()) == 1
    assert re.search(r'outcome = "price agreed" if self\.agreed else', code["agent.py"])
    assert {n for n, t in code.items() if re.search(r"(?<![\w.])total\(", t)} == {"charges.py", "agent.py"}
    assert {n for n, t in code.items() if "in_unit(" in t} <= {"charges.py", "agent.py"}
    body = code["agent.py"]
    for name, inside in (("so_far", "self.reckon().so_far"), ("total", "self.reckon().whole"), ("extra", "self.reckon().beside"), ("agreed", "self.total and not self.too_high"), ("_beside", "self.reckon(amount)"), ("_post_quote", "self.so_far"), ("too_high", "self.too_much(self.so_far)")):
        start = body.index(f"    def {name}(self")
        assert inside in body[start:body.index("\n    def ", start + 9)], name


# ---- any order ----

NAMES = "maintenance", "laundry", "parking", "lift"


class Owner:
    """One person's room. What is really asked, said in any order, and the notes of it."""

    def __init__(self, rnd):
        self.rnd, self.price, self.fees, self.untold = rnd, rnd.randrange(5000, 12000, 100), {}, set()
        for _ in range(rnd.choice([0, 1, 1, 2])):
            self.add()

    def add(self):
        name = self.rnd.choice([n for n in NAMES if n not in self.fees] + ["electricity"] * ("electricity" not in self.fees))
        if name == "electricity":
            self.fees[name] = self.rnd.choice([(None, "meter"), (1500, "month")])
        else:
            self.fees[name] = self.rnd.choice([(1200, "month"), (2900, "month"), (300, "month"), (50, "day"), (100, "day"), (1000, "once"), (None, "if"), (450, "if"), (self.price, "month")])
        return name

    def beside(self):
        return sum(amount * (30 if unit == "day" else 1) for amount, unit in self.fees.values() if unit in ("month", "day"))

    def separate(self):
        """What is not in the monthly amount, and has to be said with it."""
        return sorted(n for n, (_, unit) in self.fees.items() if unit in ("meter", "once", "if"))

    def fee(self, name, bare=False):
        amount, unit = self.fees[name]
        if unit == "meter" and not bare:
            self.untold.discard(name)
            return "electricity is separate, as per the meter", dict(name=name, amount=None, per="unclear")
        if bare:
            self.untold.add(name)
            return f"{name} is extra", dict(name=name, amount=None, per="unclear")
        self.untold.discard(name)
        if unit == "if":
            return f"{name} {f'{amount} ' if amount else ''}extra if needed", dict(name=name, amount=amount, per="unclear")
        return f"{amount} {name} {dict(month='a month', day='a day', once='one time')[unit]} extra", dict(name=name, amount=amount, per=unit)


def play(seed):
    rnd = random.Random(seed)
    owner, limit = Owner(rnd), rnd.randrange(5000, 11000, 100) + 70
    target, facts = rnd.randrange(4000, limit - 70, 100) if limit > 4170 else 4000, None
    for ring in range(3):
        c = call(replace(ASKS, budget=target), limit, facts=facts)
        say, first = (c.again if facts else None), not facts
        for _ in range(14):
            if first:
                bare = rnd.random() < 0.4
                kind = "all"
            else:
                bare, kind = rnd.random() < 0.3, rnd.choice(["no", "budget", "price", "price", "rent", "said", "fee", "all", "yes", "drop"])
                if say.move in ("all_in",) and rnd.random() < 0.8:
                    kind = "sum"
                elif say.move in ("charge_amount", "meter") and owner.untold:
                    kind = "tell"
                elif say.move in OFFERS and rnd.random() < 0.4:
                    kind = "yes"
            note, fees, words = {}, [], None
            if kind == "yes" and say.move in OFFERS:
                offer = c.last_amount
                owner.price = offer - (owner.beside() or 0) if "with everything" in say.text else offer
                words, note = "Okay done", dict(agreed_to_our_amount=True)
                if rnd.random() < 0.6 and len(owner.fees) < 3:
                    hear_note = note
                    c.client.notes = [dict(english="x") | hear_note]
                    say = hear(c, words)
                    check(c, say, owner, limit, target, f"{seed} {ring}")
                    kind, words, note = "fee", None, {}
            if kind == "fee" and len(owner.fees) < 3:
                name = owner.add()
                said, x = owner.fee(name, bare)
                words, fees = f"And {said}", [x]
            elif kind == "tell":
                name = "electricity" if say.move == "meter" and "electricity" in owner.untold else rnd.choice(sorted(owner.untold))
                words, x = owner.fee(name)
                fees = [x]
            elif kind == "drop" and owner.fees:
                name = rnd.choice(sorted(owner.fees))
                del owner.fees[name]
                owner.untold.discard(name)
                words, fees = f"Okay, no {name}", [dict(name=name, amount=0, per="month")]
            elif kind == "sum":
                if owner.beside() is None:
                    kind = "all"
                else:
                    whole = owner.price + owner.beside()
                    words, note = f"{whole} all together", rnd.choice([dict(price=whole), dict(total=whole)])
            if kind in ("price", "rent", "said"):
                owner.price = max(3000, owner.price + rnd.choice([-800, -300, -300, 0, 200]))
                words = {"price": f"{owner.price} rent", "rent": f"Rent {owner.price}", "said": f"Rent {owner.price}" + "".join(f", {n} as I said" for n in owner.fees)}[kind]
                note = dict(price=owner.price)
                if kind == "said" and rnd.random() < 0.5:
                    fees = [dict(name=n, amount=None, per="unclear") for n in owner.fees]
            if kind == "all":
                said = [owner.fee(n, bare and first) for n in owner.fees]
                words, fees = ", plus ".join([rnd.choice([f"{owner.price} with food", f"{owner.price} with food included", f"Food is included in {owner.price}", f"{owner.price}, all meals included"])] + [s for s, _ in said]), [x for _, x in said]
                note = dict(FOOD, price=owner.price)
            if words is None:
                words = rnd.choice(["No, not possible", "What is your budget?"])
            first = False
            if (x := next((x for x in fees if x["name"] == "electricity" and x["amount"] != 0), None)) and "as I said" not in words and rnd.random() < 0.5:       # noted as the answer to the user's question
                fees, note["answer_1"] = [y for y in fees if y is not x], "1500 a month fixed" if x["amount"] else "Separate, as per the meter" if "meter" in words else "Extra"
            if fees:
                note["other_charges"] = fees
            c.client.notes = [dict(english="x") | note]
            say = hear(c, words)
            check(c, say, owner, limit, target, f"{seed} {ring} {words!r}")
            if say.done or rnd.random() < 0.06:
                break
        facts, target = c.facts, rnd.randrange(3000, limit - 70, 100)


def check(c, say, owner, limit, target, where):
    beside, r = owner.beside(), row(c)
    what = f"{where} -> {say.move} {say.text!r} | {owner.price} {owner.fees} limit {limit} target {target} | {c.facts.price} {c.facts.charges} {c.facts.folded} {c.facts.answers}"
    if say.move in OFFERS:
        amount = c.last_amount
        assert beside is not None, "OFFER " + what
        assert all(n in say.text or n in c.facts.folded and "with everything" in say.text for n in owner.separate()), "SEPARATE " + what
        assert amount + ("with everything" not in say.text) * beside <= min(limit, target), "OFFER " + what
    if c.outcome == "price agreed" or r["firm"]:
        assert beside is not None and owner.price + beside <= r["to_compare"] <= limit, "AGREED " + what
        assert {x["name"].lower() for x in r["separate"]} | {*c.facts.folded} >= {*owner.separate()}, "NOT COUNTED " + what
    if r["to_compare"] and r["charges_clear"] and not owner.untold:
        assert r["to_compare"] >= owner.price + sum(a * (30 if u == "day" else 1) for a, u in owner.fees.values() if u in ("month", "day")), "SHOWN " + what


@pytest.mark.parametrize("seed", range(300))
def test_in_any_order_the_total_holds(seed):
    play(seed)


@pytest.mark.parametrize("name", ["monthly maintenance", "room maintenance", "maintenance charges", "मेंटेनेंस", "మెయింటెనెన్స్", "society maintenance"])
def test_one_charge_under_two_names_is_counted_once(name):
    c = call(ROOM, 7500, FOOD | dict(price=7600, other_charges="maintenance 300"), dict(price=7000, other_charges=[dict(name=name, amount=300, per="month")]))
    hear(c, "7600 with food, 300 maintenance a month"), hear(c, "7000 last, plus 300 maintenance a month")
    assert c.total == 7300
    c = call(replace(ROOM, questions=[Question("Maintenance", "amount", {g: "How much is the maintenance?" for g in ("hi-IN", "te-IN", "en-IN")})]), 7500, FOOD | dict(price=4800, answer_1="300 a month", other_charges=[dict(name=name, amount=300, per="month")]))
    hear(c, "4800 with food, 300 maintenance a month")
    assert c.total == 5100


def test_one_time_fee_beside_daily_visit_or_piece_price_stays_separate():
    from caller.charges import Charge, total
    for per in ("day", "visit", "piece"):
        t = total(1000, [Charge("registration", 500, "once")], per)
        assert t.whole == 1000 and not t.left_out and len(t.separate) == 1


def test_hindi_and_telugu_deposits_and_electricity_charge_names():
    from caller.charges import Charge, is_electricity, total
    for name in ("डिपॉजिट", "डिपॉज़िट", "एडवांस", "सिक्योरिटी डिपॉजिट", "డిపాజిట్", "అడ్వాన్స్"):
        c = Charge(name, 10000, "once")
        assert c.deposit
        t = total(8000, [c], "month")
        assert t.whole == 8000 and t.beside == 0 and not t.separate and not t.left_out
    assert is_electricity("बिजली चार्ज") and is_electricity("కరెంట్ చార్జ్") and is_electricity("కరెంట్ ఛార్జీ")
