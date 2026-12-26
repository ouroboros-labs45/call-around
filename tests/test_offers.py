"""No amount of ours is ever over the target or the private limit, counted with everything that is paid beside it, for one or for several, on a first call or a later one."""
import json
import random
import re
from dataclasses import asdict, replace

import pytest

from caller import group
from caller.agent import Call, Place
from caller.board import Board
from caller.examples import AC, PG
from caller.haggle import OFFERS
from caller.lines import PRICE
from caller.money import numbers
from caller.search import load_facts
from tests.test_calls import Fake, hear, settled

ROOM = replace(PG.brief, questions=[], reason={}, limit=None)
JOB = replace(AC.brief, questions=[], reason={}, limit=None, must_include=[])
NAMES = "maintenance", "parts", "lift", "damage waiver", "copper pipe"
FEE = re.compile(rf"(\d+) ({'|'.join(NAMES)})( one time| a visit| a day| a month)?")
PER = {"one time": "once", "a visit": "visit", "a day": "day", "a month": "month"}

# The owner's words in Hindi and Telugu, longest first
SAID = {"hi-IN": [("There is also ", "और "), ("For all three, not for one", "तीनों का, एक का नहीं"), ("For all four, not for one", "चारों का, एक का नहीं"), ("For both, not for one", "दोनों का, एक का नहीं"), ("All together", "सबका मिलाके"), ("That is each", "एक जन का"), ("What is your budget?", "आपका बजट क्या है?"), ("No, not possible", "नहीं, नहीं होगा"), ("Okay, done", "ठीक है, डन"), ("for all three", "तीनों का"), ("for all four", "चारों का"), ("for both", "दोनों का"), (" a month", " महीने का"), (" one time", " एक बार"), (" a day", " रोज़ का"), (" a visit", " हर विज़िट"), ("each", "एक जन का"), ("plus", "प्लस"), ("and", "और"), ("with food", "खाने के साथ"), ("nothing else", "और कुछ नहीं")],
         "te-IN": [("There is also ", "ఇంకా "), ("For all three, not for one", "ముగ్గురికి, ఒక్కరికి కాదు"), ("For all four, not for one", "నలుగురికి, ఒక్కరికి కాదు"), ("For both, not for one", "ఇద్దరికి, ఒక్కరికి కాదు"), ("All together", "అందరికీ కలిపి"), ("That is each", "ఒక్కరికి"), ("What is your budget?", "మీ బడ్జెట్ ఎంత?"), ("No, not possible", "లేదు, కుదరదు"), ("Okay, done", "సరే, డన్"), ("for all three", "ముగ్గురికి"), ("for all four", "నలుగురికి"), ("for both", "ఇద్దరికి"), (" a month", " నెలకి"), (" one time", " ఒకసారి"), (" a day", " రోజుకి"), (" a visit", " ప్రతి విజిట్"), ("each", "ఒక్కరికి"), ("plus", "ప్లస్"), ("and", "మరియు"), ("with food", "భోజనంతో"), ("nothing else", "ఇంకేమీ లేదు")]}
NO = {"hi-IN": "ठीक है, {} नहीं", "te-IN": "సరే, {} లేదు"}


def spoken(words, lang):
    if lang == "en-IN":
        return words
    if gone := re.fullmatch("Okay, no (.+)", words):
        return NO[lang].format(gone[1])
    for english, theirs in SAID[lang]:
        words = words.replace(english, theirs)
    return words


def understood(words, lang):
    if lang == "en-IN":
        return words
    if gone := next((name for name in NAMES if words.startswith(NO[lang].format(name))), None):
        return f"Okay, no {gone}"
    for english, theirs in SAID[lang]:
        words = words.replace(theirs, english)
    return words


class Ears(Fake):
    """Notes what the words say after the caller has worked out whose price it is. `careless`: how often an extra is left out or its unit is lost."""
    careless, rnd, lang, english = 0.0, random.Random(0), "en-IN", "x"

    async def chat(self, messages, schema, **more):
        if schema["required"] == ["english"]:
            return json.dumps(dict(english=self.english))
        if "price" not in schema["required"]:
            return await super().chat(messages, schema, **more)
        words = understood(json.loads(messages[1]["content"])["Their latest words"], self.lang)
        monthly = " per month" in messages[0]["content"]
        fees = [dict(name=m[2], amount=int(m[1]), per=PER.get((m[3] or "").strip(), "month" if monthly else "once")) for m in FEE.finditer(words)]
        for x in list(fees):
            if self.rnd.random() < self.careless:
                fees.remove(x) if self.rnd.random() < 0.5 else x.update(per="unclear")
        rest = [int(n) for n in re.findall(r"\d+", FEE.sub(" ", words)) if int(n) >= 100]
        note = dict.fromkeys(schema["required"]) | dict(available="yes", english=self.english, agreed_to_our_amount="Okay, done" in words, price=rest[0] if rest else None)
        if "item_1" in note and "food" in words:
            note["item_1"] = "included"
        if fees or "nothing else" in words:
            note["other_charges"] = fees
        dropped = re.search(r"Okay, no ([a-z ]+)$", words)
        if dropped:
            note["other_charges"] = [dict(name=dropped[1], amount=0, per="once")]
        return json.dumps(note)


def ours(say):
    """The amount we named, read from the line itself."""
    return min(n for n in numbers(re.sub(r".*(?:[.?!]|^)(?=[^.?!]*₹)", "", (say.english or say.text).rstrip(".?!"))) if n >= 100)


class Owner:
    """What is really asked for one: a price, and extras of any kind, also of the same size as the price."""

    def __init__(self, rnd, n, monthly):
        self.rnd, self.n, self.monthly, self.price, self.fees = rnd, n, monthly, rnd.randrange(3000, 14000, 100), {}
        self.all = {2: "both", 3: "all three", 4: "all four"}.get(n)
        for _ in range(rnd.choice([0, 0, 1, 1, 2])):
            self.add()

    def add(self):
        rnd = self.rnd
        unit = rnd.choice([" a month"] * 4 + [" one time", " a day", " a visit"] if self.monthly else [" one time"] * 4 + [" a visit"])
        self.fees[rnd.choice(NAMES)] = rnd.choice([300, 400, 1500, 2000, 4500, self.price, self.price // 2]), unit

    def beside(self):
        """What has to be paid on top, or None if that is not known in the unit of the price."""
        rates = {" a month": 1, " a day": 30, " one time": 0} if self.monthly else {" one time": 1, " a visit": 1}         # one payment beside a rent is said to be separate
        return None if any(unit not in rates for _, unit in self.fees.values()) else sum(a * rates[unit] for a, unit in self.fees.values())

    def fee(self, name):
        (amount, unit), n = self.fees[name], self.n
        if n and self.rnd.random() < 0.4:
            return f"{amount * n} {name}{unit} for {self.all}"
        return f"{amount} {name}{unit}" + " each" * bool(n)

    def say(self):
        price, n, rnd = self.price, self.n, self.rnd
        first = rnd.choice([f"{price * n} for {self.all}", f"{price * n}, for {self.all}"]) if n and rnd.random() < 0.5 else f"{price} each" if n else f"{price}"
        return first + "".join(f"{rnd.choice([', plus', ' plus', ', and'])} {self.fee(name)}" for name in self.fees)


@pytest.mark.parametrize("careless", [0, 0.3])
@pytest.mark.parametrize("seed", range(150))
def test_whatever_happens_our_amounts_fit(seed, careless):
    play(seed, careless)


@pytest.mark.parametrize("lang", ["hi-IN", "te-IN"])
@pytest.mark.parametrize("seed", range(100))
def test_in_hindi_and_telugu_too(seed, lang):
    play(1000 + seed, 0.3 * (seed % 2), lang)


def play(seed, careless, lang="en-IN"):
    rnd = random.Random(seed)
    n, monthly = rnd.choice([None, 2, 3, 4]), rnd.random() < 0.6
    owner = Owner(rnd, n, monthly)
    limit = rnd.randrange(2070, 11000, 100)
    target = rnd.randrange(2000, limit - 70 + 1, 100)
    facts, offers = None, 0

    def tell(c, words):
        c.client.english = words if lang != "en-IN" else "x"
        return hear(c, spoken(words, lang))

    for ring in range(3):
        brief = replace(ROOM, count=n, budget=target) if monthly else replace(JOB, count=n, budget=target, per="piece" if n else "job")
        ears = Ears()
        ears.careless, ears.rnd, ears.lang = careless, rnd, lang
        c = Call(ears, brief, Place(rnd.choice("abcd"), "A Place", lang), Board(), practice=True, too_much=lambda amount: amount > limit)
        if facts:
            say = c.start_again(facts, target)
        else:
            c.start()
            settled(c)
            say = tell(c, owner.say() + ", with food" * monthly + ", nothing else" * (not owner.fees))
        for _ in range(14):
            beside = owner.beside()
            what = f"{seed} {ring}: {say.move} {say.text!r} price {owner.price} fees {owner.fees} target {target} limit {limit} for {n}"
            if say.move in OFFERS:
                offers += 1
                amount = ours(say)
                assert amount == c.offer == c.last_amount, what
                assert beside is not None and amount + beside <= min(target, limit), "OFFER " + what
                assert not monthly or careless or all(k in say.text for k, (_, unit) in owner.fees.items() if unit == " one time"), "SEPARATE " + what
                assert not n or ("each" if lang == "en-IN" else group.EACH[lang][0] if monthly else PRICE[lang]["piece"][:4]) in say.text, what
            assert not {limit, limit * (n or 1)} & numbers(say.text), what
            if careless == 0 and c.price_is_clear and all(x.clear for x in c.facts.charges or ()):
                assert c.facts.price == owner.price and {x.name: x.amount for x in c.facts.charges or ()} == {k: a for k, (a, _) in owner.fees.items()}, what
            if say.done or rnd.random() < 0.08:
                break
            if say.move == "for_one":
                say = tell(c, rnd.choice([f"For {owner.all}, not for one", "All together"]) if group.each(c.facts.price, n) == owner.price else "That is each")
                continue
            kind = rnd.choice(["no", "less", "less", "more", "fee", "same", "budget", "yes", "drop"])
            if say.move in ("all_in", "charge_amount") and rnd.random() < 0.6:
                kind = "same"
            if kind == "yes" and say.move in OFFERS:
                owner.price, say = ours(say), tell(c, "Okay, done")
                continue
            if kind == "less":
                owner.price = max(1000, owner.price - rnd.choice([100, 300, 800]))
            elif kind == "more":
                owner.price += rnd.choice([200, 900])
            elif kind == "fee" and len(owner.fees) < 3:
                old = set(owner.fees)
                owner.add()
                for name in set(owner.fees) - old:
                    say = tell(c, f"There is also {owner.fee(name)}")
                if set(owner.fees) - old:
                    continue
            elif kind == "drop" and owner.fees:
                name = rnd.choice(sorted(owner.fees))
                del owner.fees[name]
                say = tell(c, f"Okay, no {name}")
                continue
            say = tell(c, {"no": "No, not possible", "budget": "What is your budget?"}.get(kind) or owner.say())
        facts = load_facts(json.loads(json.dumps(asdict(c.facts))))
        target = rnd.randrange(1000, max(1100, min(limit, owner.price + (owner.beside() or 0))), 100)
    return offers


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
