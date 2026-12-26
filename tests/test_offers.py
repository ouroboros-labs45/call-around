"""No amount of ours is ever over the target or the private limit, counted with everything that is paid beside it, for one or for several, on a first call or a later one."""
import json
import random
import re
from dataclasses import asdict, replace

import pytest

from caller import group
from caller.agent import Call, Place
from caller.board import Board
from caller.examples import PG
from caller.haggle import OFFERS
from caller.money import numbers
from caller.search import load_facts
from tests.test_calls import Fake, hear, settled

ROOM = replace(PG.brief, questions=[], reason={}, limit=None)


class Ears(Fake):
    """Notes what the words say after the caller has worked out whose price it is: the first amount is the price, one beside "maintenance" is that."""

    async def chat(self, messages, schema, **more):
        if "price" in schema["required"]:
            words = json.loads(messages[1]["content"])["Their latest words"]
            fee = re.search(r"(\d+) maintenance", words)
            rest = [n for n in sorted(numbers(words.replace(fee[0], "") if fee else words)) if n >= 100]
            note = dict(available="yes", english="x", item_1="included" if "food" in words else None, agreed_to_our_amount="Okay, done" in words)
            if rest:
                note["price"] = rest[0]
            if fee:
                note["other_charges"] = [dict(name="maintenance", amount=int(fee[1]), per="month")]
            elif "nothing else" in words:
                note["other_charges"] = []
            self.notes = [note]
        note = json.loads(await super().chat(messages, schema, **more)) if "price" not in schema["required"] else dict.fromkeys(schema["required"]) | self.notes.pop(0)
        return json.dumps(note)


def ours(say):
    """The amount we named, read from the line itself."""
    return min(n for n in numbers(re.sub(r".*(?:[.?!]|^)(?=[^.?!]*₹)", "", (say.english or say.text).rstrip(".?!"))) if n >= 100)


def say_price(rnd, n, price, fee):
    """One way of telling the same price."""
    all_ = {2: "both", 3: "all three", 4: "all four"}.get(n)
    beside = f", plus {fee} maintenance each" if n and fee else f" plus {fee} maintenance" if fee else ""
    if n and rnd.random() < 0.5:
        return rnd.choice([f"{price * n} for {all_}", f"{all_} for {price * n}" if n > 2 else f"{price * n} for both", f"{price * n}, for {all_}"]) + (rnd.choice([beside, f", and {fee * n} maintenance for {all_}"]) if fee else "")
    return (f"{price} each" if n else f"{price}") + beside


@pytest.mark.parametrize("seed", range(250))
def test_whatever_happens_our_amounts_fit(seed):
    rnd = random.Random(seed)
    n, lang = rnd.choice([None, 2, 3, 4]), "en-IN"
    price, fee = rnd.randrange(6000, 14000, 100), rnd.choice([0, 0, 300, 1500, 4500])
    limit = rnd.randrange(4070, 11000, 100)
    target = rnd.randrange(3000, limit - 70 + 1, 100)
    facts, named = None, 0
    for ring in range(3):
        brief = replace(ROOM, count=n, budget=target)
        c = Call(Ears(), brief, Place(rnd.choice("abcd"), "A PG", lang), Board(), practice=True, too_much=lambda amount: amount > limit)
        if facts:
            say = c.start_again(facts, target)
        else:
            c.start()
            settled(c)
            say = hear(c, say_price(rnd, n, price, fee) + ", with food" + (", nothing else" if not fee else ""))
        for _ in range(12):
            what = f"{seed} {ring}: {say.move} {say.text!r} price {price} fee {fee} target {target} limit {limit} for {n}"
            if say.move in OFFERS:
                named += 1
                amount = ours(say)
                assert amount == c.offer == c.last_amount, what
                assert amount + fee <= min(target, limit), what
                assert not n or "each" in say.text, what
            assert not {limit, limit * (n or 1)} & numbers(say.text) - {price, price * (n or 1), price + fee, (price + fee) * (n or 1), target}, what
            if c.price_is_clear:
                assert c.so_far == price + fee, what
            if say.done or rnd.random() < 0.06:
                break
            if say.move == "for_one":
                say = hear(c, rnd.choice(["For all of them, not for one", "All together"]) if group.each(c.facts.price, n) == price else "That is each")
                continue
            kind = rnd.choice(["no", "less", "less", "more", "fee", "same", "budget", "yes"])
            if kind == "yes" and say.move in OFFERS:
                price, say = ours(say), hear(c, "Okay, done")
                continue
            if kind == "less":
                price = max(1000, price - rnd.choice([100, 300, 800]))
            elif kind == "more":
                price += rnd.choice([200, 900])
            elif kind == "fee" and not fee:
                fee = rnd.choice([400, 2050])
                say = hear(c, f"There is also {fee} maintenance" + (" each" if n else ""))
                continue
            price += 100 * (price == fee and kind not in ("no", "budget"))           # the same number twice is one number to us: then the old, higher price stands
            words = {"no": "No, not possible", "budget": "What is your budget?"}.get(kind) or say_price(rnd, n, price, fee)
            say = hear(c, words)
        if not c.facts.price or not c.price_is_clear:
            break
        facts = load_facts(json.loads(json.dumps(asdict(c.facts))))
        target = rnd.randrange(1000, max(1100, min(limit, price + fee)), 100)


def test_the_guard_is_at_the_last_place():
    """Even an amount that something else chose is not said."""
    c = Call(Fake(), replace(ROOM, budget=7000), Place("a", "A PG", "en-IN"), Board(), practice=True, too_much=lambda n: n > 7500)
    c.start()
    settled(c)
    hear_ = Ears()
    c.client = hear_
    hear(c, "8000 with food, plus 4500 maintenance")
    for move in OFFERS:
        say = c._say(move, amount=7000, covers=("food",))
        assert say.move in ("waive", "push") and "₹" not in say.text and c.offer is None and c.last_amount is None


def test_ringing_back_with_a_charge_that_stands_names_no_amount():
    one = Call(Ears(), replace(ROOM, budget=7400), Place("a", "A PG", "en-IN"), Board(), practice=True, too_much=lambda n: n > 7500)
    one.start()
    settled(one)
    hear(one, "8000 with food, plus 4500 maintenance")
    two = Call(Ears(), replace(ROOM, budget=7000), Place("a", "A PG", "en-IN"), Board(), practice=True, too_much=lambda n: n > 7500)
    say = two.start_again(load_facts(asdict(one.facts)), 7000)
    assert say.move == "push" and "₹" not in say.text and two.offer is None
