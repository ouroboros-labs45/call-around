"""One phone call, turn by turn.

The model listens: it turns the owner's words into facts. Code checks those
facts against the words, picks the next move, and says a fixed line.
"""
import json
from dataclasses import asdict, dataclass, field

from .board import Board, Quote
from .lines import IDENTITY, LANGUAGES, OFF_LIMITS, line
from .money import has_spelled_thousand, is_range, numbers

FIRM_ENOUGH = 0.7
MAX_ASKS = 2


@dataclass
class Brief:
    """What the renter told us, once."""
    area: str
    budget: int
    need_food: bool = True
    about: str = ""        # only what the renter agreed to share with owners
    must_ask: list[dict] = field(default_factory=list)  # [{"label": "...", "hi-IN": "...", ...}]
    area_in: dict = field(default_factory=dict)         # the area written in each language


@dataclass
class Owner:
    id: str
    name: str
    lang: str
    phone: str = ""


@dataclass
class Facts:
    vacancy: bool | None = None
    rent: int | None = None
    food: str | None = None          # included / extra / none
    food_cost: int | None = None
    deposit: int | None = None
    electricity: str | None = None   # included / extra
    other_charges: str | None = None  # "none", or what else is paid monthly
    curfew: str | None = None
    extra: dict = field(default_factory=dict)


@dataclass
class Say:
    text: str
    move: str
    done: bool = False
    rival: Quote | None = None


def _null(kind, **more):
    return {"anyOf": [{"type": kind, **more}, {"type": "null"}]}


HEARD = {
    "type": "object",
    "properties": {
        "vacancy": _null("string", enum=["yes", "no"]),
        "rent": _null("integer"),
        "food": _null("string", enum=["included", "extra", "none"]),
        "food_cost": _null("integer"),
        "total_with_food": _null("integer"),
        "deposit": _null("integer"),
        "deposit_months": _null("number"),
        "electricity": _null("string", enum=["included", "extra"]),
        "other_charges": _null("string"),
        "curfew": _null("string"),
        "other_answer": _null("string"),
        "agreed_to_our_amount": {"type": "boolean"},
        "wants_no_calls": {"type": "boolean"},
        "asks_if_ai": {"type": "boolean"},
        "wants_booking_or_advance": {"type": "boolean"},
        "asked_us_something": {"type": "boolean"},
        "our_answer": _null("string"),
    },
}
HEARD["required"] = list(HEARD["properties"])
HEARD["additionalProperties"] = False

LISTEN = """You take notes while an assistant phones the owner of a PG (paying guest room) in India.
Read the owner's LATEST words and record only what they say in them. Use null for anything they did not say just now. Never guess.
All amounts are rupees per month as plain integers: "साढ़े सात हज़ार" is 7500, "7.5 thousand" is 7500.
- vacancy: "yes" if a room or bed is free, "no" if full. "no" also if this is not a PG.
- rent: the room price. If they now give a lower price, record the new one. If they say they will reduce by some amount, subtract it from the known rent.
- food: "included" if the price covers food, "extra" if food costs more on top, "none" if there is no food at all.
- food_cost: the separate monthly price of food.
- total_with_food: only if they give one number for room and food together.
- deposit: the deposit in rupees. deposit_months: if given as a number of months' rent instead.
- electricity: whether the bill is in the rent or separate.
- other_charges: any other regular charge on top of rent, food and electricity, such as AC, water, maintenance or laundry, in a few English words with its amount in digits, like "AC 1000 a month". "none" if they say there is nothing else. Never put these amounts in rent or food_cost.
- curfew: the night time rule in a few English words, such as "10 pm" or "no limit".
- other_answer: if the assistant's last line asked something not covered above, the owner's answer in a few English words.
- agreed_to_our_amount: true only if the assistant's last line named an amount and the owner clearly accepts that amount. "We'll see" is false.
- wants_no_calls: true if they want the call to stop or are angry about being called. Being busy counts.
- asks_if_ai: true if they ask whether this is a machine, a recording or a real person.
- wants_booking_or_advance: true if they ask for an advance, a token payment or a booking now.
- asked_us_something: true if they ask the assistant any other question, for example who the renter is or when they will move in. False if they only invite more questions, such as "what else?", "tell me" or "anything else you want to know?".
- our_answer: if asked_us_something, a short spoken answer in {language}, using ONLY the facts in "renter". Do not read out field names. null if that does not contain the answer. Never mention prices, other PGs, booking or promises."""


FULL_WORDS = ["full", "no room", "फुल", "भर", "खाली नहीं", "ఫుల్", "నిండ", "ఖాళీ లే", "ఖాళీగా లే"]
FOOD_WORDS = ["खान", "भोजन", "मेस", "टिफ़िन", "భోజన", "ఫుడ్", "తిండి", "మెస్", "food", "meal", "mess", "tiffin", "फ़ूड", "फूड"]


def talks_of_food(words: str, our_last: dict) -> bool:
    return our_last.get("move") in ("food", "food_cost") or any(w in words.lower() for w in FOOD_WORDS)


class Call:
    def __init__(self, client, brief: Brief, owner: Owner, board: Board):
        self.client, self.brief, self.owner, self.board = client, brief, owner, board
        self.facts = Facts()
        self.history: list[dict] = []     # {"who": "us" | "owner", "text": ..., "move": ...}
        self.asked: dict[str, int] = {}
        self.bargained: list[str] = []
        self.last_amount: int | None = None
        self.heard_numbers: set[int] = set()
        self.dropped: list[str] = []      # things the model noted that the words did not support
        self.asked_for_booking = False
        self.outcome = "in progress"
        self.owner_turns = 0
        self.confirmed_amount: int | None = None

    # ---- what we know -------------------------------------------------

    @property
    def with_food(self) -> bool:
        f = self.facts
        return f.food == "included" or (f.food == "extra" and self.brief.need_food and f.food_cost is not None)

    @property
    def monthly(self) -> int | None:
        f = self.facts
        if f.rent is None:
            return None
        return f.rent + (f.food_cost or 0) if f.food == "extra" and self.with_food else f.rent

    @property
    def price_is_clear(self) -> bool:
        """We know the rent and exactly what it covers, so the number means something."""
        f = self.facts
        return f.rent is not None and f.food is not None and not (
            f.food == "extra" and self.brief.need_food and f.food_cost is None)

    # ---- speaking -----------------------------------------------------

    def _say(self, move: str, *, amount=None, prefix="", done=False, rival=None, text=None) -> Say:
        food = self.with_food if move in ("rival", "confirm") else self.brief.need_food if move == "budget" else None
        text = text or line(self.owner.lang, move, amount, food, self.brief.area_in.get(self.owner.lang) or self.brief.area)
        if move != "again":
            self.last_amount = amount
        self.asked[move] = self.asked.get(move, 0) + 1
        text = f"{prefix} {text}".strip()
        self.history.append(dict(who="us", text=text, move=move))
        return Say(text, move, done, rival)

    def start(self) -> Say:
        return self._say("open")

    # ---- listening ----------------------------------------------------

    async def hear(self, words: str, clip: str | None = None, timing: list[dict] | None = None) -> Say:
        words = words.strip()
        if not words:
            if self.asked.get("again", 0) >= MAX_ASKS:
                self.outcome = "could not hear the owner"
                if self._open_line()["move"] == "confirm":
                    self.board.withdraw(self.owner.id)
                return self._say("bye_none", done=True)
            return self._say("again")
        before = self._open_line()
        self.history.append(dict(who="owner", text=words, clip=clip, words=timing or []))
        self.owner_turns += 1
        self.heard_numbers |= numbers(words)
        heard = await self._listen(words)
        price_changed = self._note(heard, words)

        if self.facts.vacancy is False or (price_changed and not self.price_is_clear):
            self.board.withdraw(self.owner.id)
        elif self.price_is_clear:
            mood = await self._price_mood(before["text"], words)
            if price_changed or before["move"] == "confirm":
                # an amount in words, or a range, is not a price we can rely on yet
                unsure = has_spelled_thousand(words) or is_range(words)
                self._post_quote(words, mood == "firm" and not unsure, clip, before["text"])
            elif mood == "vague":
                self.board.withdraw(self.owner.id)

        if heard["wants_no_calls"]:
            self.outcome = "asked us to stop"
            return self._say("bye_stop", done=True)
        return self._next(self._reply_to_owner(heard))

    async def _listen(self, words: str) -> dict:
        prompt = LISTEN.replace("{language}", LANGUAGES[self.owner.lang])
        state = {
            "renter": self.brief.about or "nothing shared",
            "Known so far": {k: v for k, v in asdict(self.facts).items() if v not in (None, {})},
            "Earlier": [f"{h['who']}: {h['text']}" for h in self.history[-6:-2]],
            "Assistant's last line": self._open_line()["text"],
            "Owner's latest words": words,
        }
        messages = [dict(role="system", content=prompt), dict(role="user", content=json.dumps(state, ensure_ascii=False))]
        for temperature in (0, 0.3):
            raw = await self.client.chat(messages, schema=HEARD, temperature=temperature)
            try:
                heard = json.loads(raw)
                return {k: heard.get(k) for k in HEARD["required"]}
            except json.JSONDecodeError:
                continue
        return dict.fromkeys(HEARD["required"])

    def _supported(self, value: int | None, words: str, base: int | None = None) -> bool:
        """Did the owner really say this amount (or a cut from a known one)?"""
        if value is None or value <= 0:
            return False
        said = numbers(words)
        return value in said or (base is not None and base - value in said) or (not said and has_spelled_thousand(words))

    def _note(self, heard: dict, words: str) -> bool:
        f, old = self.facts, (self.monthly, self.with_food, self.price_is_clear)
        asked_vacancy = self._open_line()["move"] in ("open", "vacancy")
        if heard["vacancy"] and (f.vacancy is None or asked_vacancy or any(w in words.lower() for w in FULL_WORDS)):
            f.vacancy = heard["vacancy"] == "yes"
        if heard["electricity"]:
            f.electricity = heard["electricity"]
        charges = heard["other_charges"]
        if charges and numbers(charges) <= numbers(words):
            f.other_charges = charges
        elif charges:
            self.dropped.append(f"other_charges={charges}")
        if self._open_line()["move"] == "charges" and self.price_is_clear:
            # these amounts are extras, not a new price; the read-back catches a real change
            heard.update(rent=None, food=None, food_cost=None, total_with_food=None)
        if heard["curfew"]:
            f.curfew = heard["curfew"]

        if self._is_all_in(heard, words):
            heard["total_with_food"], heard["rent"], heard["food_cost"] = heard["rent"], None, None
        named_price = False
        for name in ("rent", "food_cost", "total_with_food"):
            value = heard[name]
            if value is None:
                continue
            base = {"rent": f.rent, "food_cost": f.food_cost, "total_with_food": self.monthly}[name]
            if value == base:
                continue
            if not self._supported(value, words, base):
                self.dropped.append(f"{name}={value}")
                continue
            named_price = True
            if name == "total_with_food":
                f.rent, f.food, f.food_cost, heard["food"] = value, "included", None, None
                break
            setattr(f, name, value)
        if heard["food"] and (f.food is None or named_price or self._open_line()["move"] == "food") and talks_of_food(words, self._open_line()):
            f.food = heard["food"]
            if f.food != "extra":
                f.food_cost = None
        if heard["agreed_to_our_amount"] and self.last_amount and not named_price:
            offered_with_food = self.with_food if self._open_line()["move"] != "budget" else self.brief.need_food
            f.rent, f.food_cost = self.last_amount, None
            if offered_with_food:
                f.food = "included"

        if self._supported(heard["deposit"], words):
            f.deposit = heard["deposit"]
        elif heard["deposit_months"] and f.rent:
            f.deposit = round(heard["deposit_months"] * f.rent)
        if f.rent is not None and f.vacancy is None:
            f.vacancy = True
        label = self._pending_extra()
        if label and heard["other_answer"]:
            f.extra[label] = heard["other_answer"]
        return (self.monthly, self.with_food, self.price_is_clear) != old

    def _is_all_in(self, heard: dict, words: str) -> bool:
        """We named a price with food in it and they answered with one number: it covers food too."""
        f, rent = self.facts, heard["rent"]
        if not (rent and f.rent and f.food == "extra" and f.food_cost and len({n for n in numbers(words) if n >= 1000}) == 1):
            return False
        if self._open_line()["move"] not in ("rival", "budget", "best", "confirm"):
            return False
        if talks_of_food(words, {}):
            return heard["food"] != "extra"     # "6500 for the room, food is extra" is the room alone
        return rent > f.rent

    async def _price_mood(self, our_line: str, words: str) -> str:
        answers = await self.client.decide(
            {"caller asked": our_line, "owner replied": words, "price in question": self.monthly},
            {"price": {
                "type": "choice",
                "instructions": "How did the PG owner treat the monthly price in this reply?",
                "criteria": {
                    "firm": "States the price, or says yes to it, plainly",
                    "vague": "Avoids committing: 'we will see', 'around', 'maybe', 'come and then we will talk'",
                    "refused": "Says no to the price the caller named",
                    "unrelated": "Talks about something else and says nothing new about the monthly price",
                },
            }})
        chances = answers["price"]["probabilities"]
        top = max(chances, key=chances.get)
        return "unsure" if top == "firm" and chances["firm"] < FIRM_ENOUGH else top

    def _post_quote(self, words: str, firm: bool, clip: str | None, our_line: str) -> None:
        answering = None if self.monthly in numbers(words) else our_line
        turn, last = self.owner_turns, self.board.latest(self.owner.id)
        if last and last.monthly == self.monthly and self.monthly not in numbers(words):
            words, clip, turn, answering = last.said, last.clip, last.turn, last.answering   # "yes, fixed": play the line that has the price
        self.board.add(Quote(self.owner.id, self.owner.name, self.monthly, self.with_food, firm, words, turn, clip, answering))

    def _reply_to_owner(self, heard: dict) -> str:
        lang = self.owner.lang
        if heard["asks_if_ai"]:
            return line(lang, "am_ai")
        if heard["wants_booking_or_advance"] and not self.asked_for_booking:
            self.asked_for_booking = True
            return line(lang, "no_booking")
        if not heard["asked_us_something"]:
            return ""
        answer = (heard["our_answer"] or "").strip()
        if any(w in answer.lower() for w in IDENTITY):
            return line(lang, "am_ai")
        return answer if answer and self.may_say(answer) else line(lang, "dont_know")

    def may_say(self, text: str) -> bool:
        """The only free-written words we ever speak must pass this."""
        low = text.lower()
        allowed = numbers(self.brief.about)
        return (len(text) <= 200 and not any(w.lower() in low for w in (*OFF_LIMITS, *IDENTITY))
                and numbers(text) <= allowed and not has_spelled_thousand(text))

    # ---- choosing the next move ----------------------------------------

    def _open_line(self) -> dict:
        """The last thing we said that still wants an answer ("could you repeat?" does not count)."""
        return next(h for h in reversed(self.history) if h["who"] == "us" and h["move"] != "again")

    def _pending_extra(self) -> str | None:
        move = self._open_line()["move"]
        return move[6:] if move.startswith("extra:") else None

    def _question(self) -> str | None:
        f = self.facts
        missing = [("rent", f.rent), ("food", f.food)]
        if f.food == "extra" and self.brief.need_food:
            missing.append(("food_cost", f.food_cost))
        missing += [("deposit", f.deposit), ("electricity", f.electricity),
                    ("charges", f.other_charges), ("curfew", f.curfew)]
        for name, value in missing:
            if value is None and self.asked.get(name, 0) < MAX_ASKS:
                return name
        return None

    def _next(self, prefix: str) -> Say:
        f = self.facts
        if f.vacancy is False:
            self.outcome = "no room"
            return self._say("bye_none", prefix=prefix, done=True)
        if f.vacancy is None and self.asked.get("vacancy", 0) < MAX_ASKS:
            return self._say("vacancy", prefix=prefix)
        if name := self._question():
            return self._say(name, prefix=prefix)
        for extra in self.brief.must_ask:
            if extra["label"] not in f.extra and f"extra:{extra['label']}" not in self.asked:
                return self._say(f"extra:{extra['label']}", prefix=prefix, text=extra[self.owner.lang])
        if not self.price_is_clear:
            self.outcome = "would not give a price"
            return self._say("bye", prefix=prefix, done=True)
        if say := self._bargain(prefix):
            return say
        latest = self.board.latest(self.owner.id)
        corrected = self.asked.get("confirm") == 1 and self.monthly != self.confirmed_amount
        if not self.asked.get("confirm") or corrected:   # always read the price back, even if it sounded firm
            self.confirmed_amount = self.monthly
            return self._say("confirm", amount=self.monthly, prefix=prefix)
        self.outcome = "price agreed" if latest and latest.firm else "price not fixed"
        return self._say("bye", prefix=prefix, done=True)

    def _bargain(self, prefix: str) -> Say | None:
        if len(self.bargained) >= 2 or self.asked.get("confirm"):
            return None
        rival = self.board.rival_below(self.owner.id, self.monthly, self.with_food)
        same_food = self.with_food == self.brief.need_food
        if rival and "rival" not in self.bargained:
            move, amount = "rival", rival.monthly
        elif self.monthly > self.brief.budget and same_food and "budget" not in self.bargained:
            move, amount = "budget", self.brief.budget
        elif not self.bargained:
            move, amount = "best", None
        else:
            return None
        self.bargained.append(move)
        if self.facts.food == "extra" and self.with_food and amount:
            prefix = f"{prefix} {line(self.owner.lang, 'your_total', self.monthly)}".strip()
        return self._say(move, amount=amount, prefix=prefix, rival=rival if move == "rival" else None)

    def summary(self) -> dict:
        latest = self.board.latest(self.owner.id)
        first = next((q for q in self.board.quotes if q.owner_id == self.owner.id), None)
        return dict(owner=asdict(self.owner), outcome=self.outcome, facts=asdict(self.facts), monthly=self.monthly,
                    with_food=self.with_food, firm=bool(latest and latest.firm and self.outcome == "price agreed"), first_monthly=first.monthly if first else None,
                    quote=asdict(latest) if latest else None, history=self.history, dropped=self.dropped)
