"""One phone call, turn by turn.

The model listens: it turns the other person's words into facts. Code checks those
facts against the words, picks the next move, and says a fixed line.
"""
import json
import re
from dataclasses import asdict, dataclass, field

from . import trust
from .board import Board, Quote
from .lines import CAN_YOU, HOW_MUCH, IDENTITY, LANGUAGES, covers_text, line, price_text, together, unsafe
from .money import has_spelled_amount, is_price_of, is_range, numbers, percents, said

FIRM_ENOUGH = 0.7
MAX_ASKS = 2


@dataclass
class Item:
    """Something the price has to cover, or we cannot compare it: food for a PG, the visit charge for a repair."""
    id: str
    label: str                                      # English, for the page
    say: dict                                       # the noun in each language
    words: list[str] = field(default_factory=list)  # other ways people say it


@dataclass
class Question:
    """One extra question. The user has seen the exact wording before any call."""
    label: str
    kind: str       # text / yes_no / amount
    ask: dict       # the whole question in each language


@dataclass
class Brief:
    """What the user told us, once."""
    want: str
    area: str
    budget: int | None = None
    per: str = "job"                                # month / day / visit / piece / job
    kind: str = "service"                           # service: "can you do that?"  thing: "do you have that?"
    about: str = ""                                 # only what the user agreed to share
    must_include: list[Item] = field(default_factory=list)
    questions: list[Question] = field(default_factory=list)
    want_in: dict = field(default_factory=dict)     # the same in each language
    area_in: dict = field(default_factory=dict)
    ask_price: bool = True
    bargain: bool = True
    place_type: str = "place"

    @property
    def for_today(self) -> bool:
        return re.search(r"\b(?:today|tonight|now)\b", self.want, re.I) is not None


@dataclass
class Place:
    id: str
    name: str
    lang: str
    phone: str = ""


@dataclass
class Cover:
    """Is one must-have item inside the price?"""
    state: str | None = None       # included / extra / none (they do not offer it) / None: not known yet
    cost: int | None = None        # rupees, if extra
    percent: float | None = None   # "18% GST", if extra


@dataclass
class Facts:
    available: bool | None = None
    instead: str | None = None      # what they offered when they cannot do it as asked: "tomorrow morning"
    price: int | None = None
    covers: dict[str, Cover] = field(default_factory=dict)
    other_charges: str | None = None  # "none", or what else would have to be paid
    answers: dict[str, str] = field(default_factory=dict)


@dataclass
class Say:
    text: str
    move: str
    done: bool = False
    rival: Quote | None = None
    english: str | None = None      # the same line in English, for the page


def _null(kind, **more):
    return {"anyOf": [{"type": kind, **more}, {"type": "null"}]}


def heard_schema(brief: Brief) -> dict:
    """The form the model fills in after each turn. Items and questions depend on the task."""
    form = {"available": _null("string", enum=["yes", "no"]), "instead": _null("string"),
            "price": _null("integer"), "total": _null("integer")}
    for i, _ in enumerate(brief.must_include, 1):
        form[f"item_{i}"] = _null("string", enum=["included", "extra", "none"])
        form[f"item_{i}_cost"] = _null("integer")
    form["other_charges"] = _null("string")
    for i, _ in enumerate(brief.questions, 1):
        form[f"answer_{i}"] = _null("string")
    form |= {k: {"type": "boolean"} for k in ("agreed_to_our_amount", "wants_no_calls", "asks_if_ai", "wants_booking_or_advance", "asked_us_something")}
    form |= {"our_answer": _null("string"), "our_answer_in_english": _null("string"), "english": _null("string")}
    return {"type": "object", "properties": form, "required": list(form), "additionalProperties": False}


LISTEN = """You take notes while an assistant phones a {place_type} in India for someone who needs: {want}.
Read their LATEST words and record only what they say in them. Use null for anything they did not say just now. Never guess.
All amounts are plain integers in rupees: "साढ़े सात हज़ार" is 7500, "7.5 thousand" is 7500.
- available: "yes" if they have it or can do it as asked, "no" if not. If it is needed today and they can only do it another day, that is "no".
- instead: only if available is "no" and they offer something else, such as another day: what, in a few English words, like "tomorrow morning".
- price: their price for the job or thing{per}, without items they charge separately. If they now give a lower price, record the new one. If they say they will reduce by some amount, subtract it from the known price. An inspection, checking or visiting fee is not the price. If they say the price is only known after inspection, use null.
- total: only if they give one number and say it is for everything together.
{items}- other_charges: anything else that would have to be paid and is not covered above, in a few English words with any amount in digits, like "{charge_example}". "none" if they say there is nothing else. Never put these amounts in price.
{questions}- agreed_to_our_amount: true only if the assistant's last line named an amount and they clearly accept that amount. "We'll see" is false.
- wants_no_calls: true if they want the call to stop or are angry about being called. Being too busy to talk counts.
- asks_if_ai: true if they ask whether this is a machine, a recording or a real person.
- wants_booking_or_advance: true if they ask for an advance, a payment or a booking now.
- asked_us_something: true if they ask the assistant any other question, for example who it is for, or for an address. False if they only invite more questions, such as "what else?", "tell me" or "anything else?".
- our_answer: if asked_us_something, a short spoken answer in {language}, using ONLY the facts in "the user". Do not read out field names. null if that does not contain the answer. Never mention prices, other places, booking or promises.
- our_answer_in_english: exactly what our_answer says, in English.
- english: a full, exact English translation of their latest words, with amounts in digits. Always fill this in, unless they spoke only English."""


def listen_prompt(brief: Brief, lang: str) -> str:
    items = "".join(f'- item_{i}: about "{x.label}": "included" if the price already covers it or there is no charge for it, "extra" if it costs more on top, "none" if they do not offer it at all. '
                    f'item_{i}_cost: what they charge for it separately, in rupees. Never a percentage.\n' for i, x in enumerate(brief.must_include, 1))
    kinds = {"yes_no": "yes or no, with any condition", "amount": "the amount in digits, or like \"2 months\", with any condition, like \"5000, only for students\"", "text": "in as few English words as possible, like \"30 days\", \"by 6 pm\" or \"separate\", but keep any limit or condition, like \"30 days, only on the gas\""}
    questions = "".join(f'- answer_{i}: their answer to "{q.ask["en-IN"]}", if they gave it: {kinds[q.kind]}.\n' for i, q in enumerate(brief.questions, 1))
    return (LISTEN.replace("{place_type}", brief.place_type).replace("{want}", brief.want)
            .replace("{per}", {"month": " per month", "day": " per day", "visit": " per visit", "piece": " for one"}.get(brief.per, ""))
            .replace("{items}", items).replace("{questions}", questions).replace("{language}", LANGUAGES[lang])
            .replace("{charge_example}", "AC 1000 a month" if brief.per == "month" else "parts extra, price after checking"))


# Words that make a late "no" really mean "not available", even when we did not just ask.
GONE = re.compile(r"\bfull\b|no room|sold out|out of stock|finished|\bclosed\b|not available|फुल|भर ग|खाली नहीं|ख़त्म|खत्म|ఫుల్|నిండ|ఖాళీ లే|ఖాళీగా లే|అయిపో", re.I)
CANNOT = re.compile(r"\b(?:can't|cannot|can not|won't|unable)\b|नहीं (?:हो पा|कर पा|आ पा|हो सक|कर सक|आ सक)|కుదరదు|చేయలే|రాలే", re.I)
CANNOT_COME = re.compile(r"\b(?:can't|cannot|can not|won't|not able to|unable to) (?:come|send|make it|visit)\b|no ?one (?:can|to) (?:come|send)|नहीं (?:आ|भेज) (?:पा|सक)|రాలే|పంపలే", re.I)
TAKES_BACK = re.compile(r"no longer|not valid|any ?more|\bmistake\b|forget (?:that|the) price|अब नहीं|गलती|ग़लती|పొరపాటు|ఇప్పుడు లేదు", re.I)
BASE_ONLY = re.compile(r"\brent\b|\broom\b|\bservice\b|\brepair\b|\bonly the\b|किराय|रूम|कमर|सर्विस|रिपेयर|అద్దె|రూమ్|సర్వీస్|రిపేర్", re.I)
OTHER_DAY = re.compile(r"\btomorrow\b|day after|next week|\bkal\b|(?<!\w)कल(?!\w)|परसों|रविवार|सोमवार|రేపు|ఎల్లుండి", re.I)
TODAY = re.compile(r"\btoday\b|\btonight\b|\baaj\b|आज|ఈరోజు|ఈ రోజు|ఇవాళ|ఇవ్వాళ", re.I)
AFTER_LOOKING = re.compile(r"(?:only |tell |know |say |price )?after (?:the |an? |we |i |he |our )?(?:man |technician )?(?:inspect|check|see|look|visit)|on inspection|depends on (?:the )?(?:inspection|problem|fault)|"
                           r"देख(?:ने|कर|के)|चेक (?:करने|करके)|जाँच|जांच|చూసిన|చూసి\b|చూశాక|చూస్తే|చెక్ చేస", re.I)
NOTHING_ELSE = re.compile(r"\b(?:nothing (?:else|extra|more)|no (?:other|extra|more|additional) (?:charge|cost|fee)|that's all)|और कुछ नहीं|कुछ और नहीं|कोई (?:और|एक्स्ट्रा) (?:चार्ज )?नहीं|ఇంకేమీ లే|ఇంకేం లే|వేరే ఛార్జీ\w* (?:ఏమీ )?లే", re.I)
EVERYTHING = re.compile(r"\ball(?:[- ]in|[- ]inclusive| included)?\b|everything|both|सब|पूरा|दोनों|అన్నీ|అంతా|మొత్తం|రెండూ", re.I)


def talks_of(item: Item, words: str) -> bool:
    low = words.lower()
    return any(w.lower() in low for w in (*item.words, *item.say.values(), item.label) if w)


def is_english(text: str | None) -> bool:
    """The translation is sometimes the original sentence again."""
    return bool(text) and not re.search(r"[\u0900-\u0d7f]", text)


class Call:
    def __init__(self, client, brief: Brief, place: Place, board: Board):
        self.client, self.brief, self.place, self.board = client, brief, place, board
        self.facts = Facts(covers={i.id: Cover() for i in brief.must_include})
        self.schema = heard_schema(brief)
        self.prompt = listen_prompt(brief, place.lang)
        self.history: list[dict] = []     # {"who": "us" | "them", "text": ..., "move": ...}
        self.asked: dict[str, int] = {}
        self.bargained: list[str] = []
        self.last_amount: int | None = None
        self.offered_at: int | None = None      # what they asked when we last bargained
        self.heard_numbers: set[int] = set()
        self.dropped: list[str] = []      # things the model noted that the words did not support
        self.asked_for_booking = False
        self.price_after_looking = False
        self.said_other_day = False
        self.guessed_all_in = False             # one number in answer to a full price: say it back before relying on it
        self.outcome = "in progress"
        self.place_turns = 0
        self.confirmed: tuple | None = None      # the amount and what it covers, as last read back
        self.trust: trust.Check | None = None

    # ---- what we know -------------------------------------------------

    @property
    def covers(self) -> tuple[str, ...]:
        """The must-have items that `amount` pays for."""
        return tuple(sorted(k for k, c in self.facts.covers.items() if c.state == "included" or (c.state == "extra" and (c.cost is not None or c.percent is not None))))

    @property
    def covers_all(self) -> bool:
        return len(self.covers) == len(self.brief.must_include)

    @property
    def has_extras(self) -> bool:
        return any(c.state == "extra" for c in self.facts.covers.values())

    @property
    def amount(self) -> int | None:
        """What the user would really pay: the price plus the extras they need."""
        f = self.facts
        if f.price is None:
            return None
        extra = [c for c in f.covers.values() if c.state == "extra"]
        return f.price + sum(c.cost or 0 for c in extra) + round(sum(f.price * (c.percent or 0) / 100 for c in extra))

    @property
    def price_is_clear(self) -> bool:
        """We know the price and exactly what it covers, so the number means something."""
        return self.facts.price is not None and all(
            c.state in ("included", "none") or (c.state == "extra" and (c.cost is not None or c.percent is not None)) for c in self.facts.covers.values())

    # ---- speaking -----------------------------------------------------

    def _words(self, lang: str, move: str, amount: int | None, covers: tuple[str, ...] | None) -> str:
        """The fixed line for this move, in one language."""
        b = self.brief
        if move.startswith("ask:"):
            return next(q.ask[lang] for q in b.questions if q.label == move[4:])
        blanks = dict(want=b.want_in.get(lang) or b.want, area=b.area_in.get(lang) or b.area, how_much=HOW_MUCH[lang][b.per])
        blanks["can_you"] = CAN_YOU[lang][b.kind]
        if amount is not None:
            blanks["price"] = price_text(lang, amount, b.per)
        if covers is not None:
            blanks["covers"] = covers_text(lang, [i.say[lang] for i in b.must_include if i.id in covers], [i.say[lang] for i in b.must_include if i.id not in covers])
        name, _, item = move.partition(":")
        if name == "covers":
            blanks["item"] = together(lang, [i.say[lang] for i in b.must_include if self.facts.covers[i.id].state is None])
        elif item:
            blanks["item"] = next(i.say[lang] for i in b.must_include if i.id == item)
        return line(lang, name, **blanks)

    def _say(self, move: str, *, amount=None, covers=None, prefix=("", ""), done=False, rival=None) -> Say:
        lang = self.place.lang
        if amount is not None and covers is None:
            covers = self.covers
        text, english = self._words(lang, move, amount, covers), self._words("en-IN", move, amount, covers)
        if move != "again":
            self.last_amount = amount
        self.asked[move] = self.asked.get(move, 0) + 1
        full, english = f"{prefix[0]} {text}".strip(), f"{prefix[1]} {english}".strip()
        self.history.append(dict(who="us", text=full, move=move, line=text, **({"en": english} if lang != "en-IN" else {})))
        return Say(full, move, done, rival, english if lang != "en-IN" else None)

    def _fixed(self, name: str, **blanks) -> tuple[str, str]:
        return line(self.place.lang, name, **blanks), line("en-IN", name, **blanks)

    def start(self) -> Say:
        return self._say("open")

    # ---- listening ----------------------------------------------------

    async def hear(self, words: str, clip: str | None = None, timing: list[dict] | None = None) -> Say:
        words = words.strip()
        if not words:
            if self.asked.get("again", 0) >= MAX_ASKS:
                self.outcome = "could not hear them"
                if self._open_line()["move"] == "confirm":
                    self.board.withdraw(self.place.id)
                return self._say("bye_none", done=True)
            return self._say("again")
        before = self._open_line()
        self.history.append(dict(who="them", text=words, clip=clip, words=timing or []))
        self.place_turns += 1
        self.heard_numbers |= numbers(words)
        heard = await self._listen(words)
        if self.place.lang != "en-IN" and is_english(heard["english"]):
            self.history[-1]["en"] = heard["english"]
        price_changed = self._note(heard, words)

        if self.facts.available is False or (price_changed and not self.price_is_clear):
            self.board.withdraw(self.place.id)
        elif self.price_is_clear:
            mood = await self._price_mood(before["line"], words)
            if price_changed or before["move"] == "confirm":
                # an amount in words, or a range, is not a price we can rely on yet
                unsure = has_spelled_amount(words) or is_range(words) or self.guessed_all_in or trust.STARTING.search(words) or trust.WORD_RANGE.search(words)
                self._post_quote(words, mood == "firm" and not unsure, clip, before["line"])
            elif mood in ("vague", "withdrawn") or TAKES_BACK.search(words):
                self.board.withdraw(self.place.id)

        if heard["wants_no_calls"]:
            self.outcome = "asked us to stop"
            return self._say("bye_stop", done=True)
        prefix = self._reply(heard)
        if self._would_agree():
            await self._check_price()
        return self._next(prefix)

    async def _listen(self, words: str) -> dict:
        known = {k: v for k, v in asdict(self.facts).items() if v not in (None, {})}
        known["covers"] = {i.label: self.facts.covers[i.id].state for i in self.brief.must_include if self.facts.covers[i.id].state}
        state = {
            "the user": self.brief.about or "nothing shared",
            "Known so far": known,
            "Earlier": [f"{h['who']}: {h['text']}" for h in self.history[-6:-2]],
            "Assistant's last line": self._open_line()["text"],
            "Their latest words": words,
        }
        messages = [dict(role="system", content=self.prompt), dict(role="user", content=json.dumps(state, ensure_ascii=False))]
        for temperature in (0, 0.3):
            raw = await self.client.chat(messages, schema=self.schema, temperature=temperature, max_tokens=600)
            try:
                heard = json.loads(raw)
                return {k: heard.get(k) for k in self.schema["required"]}
            except (json.JSONDecodeError, AttributeError):
                continue
        return dict.fromkeys(self.schema["required"])

    def _supported(self, value: int | None, words: str, base: int | None = None) -> bool:
        """Did they really say this amount (or a cut from a known one)?"""
        if value is None or value <= 0:
            return False
        if value in numbers(f"{self.brief.want} {self.brief.area}") and not is_price_of(value, words):
            return False                        # "yes, 1500 watt" is not a price
        heard = numbers(words)
        return value in heard or (base is not None and base - value in heard) or (not heard and has_spelled_amount(words))

    def _note_available(self, heard: dict, words: str) -> None:
        f, move = self.facts, self._open_line()["move"]
        asked = move in ("open", "available")
        other_day = self.brief.for_today and OTHER_DAY.search(words) is not None
        self.said_other_day |= other_day
        if heard["available"] == "no":
            haggling = move in ("rival", "budget", "best", "confirm")         # "can't do that" is about the price here
            if asked or f.available is None or GONE.search(words) or CANNOT_COME.search(words) or other_day:
                f.available = False
            elif CANNOT.search(words) and (not haggling or self.brief.for_today and TODAY.search(words)) and self.asked.get("available", 0) < MAX_ASKS:
                f.available = None              # not sure what they cannot do: ask again
        elif heard["available"] == "yes" and other_day and not TODAY.search(words):
            f.available = None if self.asked.get("available", 0) < MAX_ASKS else False   # "yes, tomorrow": ask again
        elif heard["available"] == "yes" and (f.available is None or asked):
            f.available = True
        if f.available is False and heard["instead"] and numbers(heard["instead"]) <= said(words):
            f.instead = heard["instead"]

    def _deal(self) -> tuple:
        return self.amount, self.covers, self.price_is_clear

    def _note(self, heard: dict, words: str) -> bool:
        f, old, move = self.facts, self._deal(), self._open_line()["move"]
        self._note_available(heard, words)
        charges = heard["other_charges"]
        if charges and numbers(charges) <= numbers(words) and percents(charges) <= percents(words):
            if charges.lower() != "none":
                f.other_charges = charges
            elif NOTHING_ELSE.search(words) or (move == "charges" and not any(n >= 20 for n in numbers(words))):
                f.other_charges = charges       # silence about charges is not "none", nor is an answer with an amount in it
        elif charges:
            self.dropped.append(f"other_charges={charges}")
        for i, q in enumerate(self.brief.questions, 1):
            if answer := heard[f"answer_{i}"]:
                if numbers(answer) <= said(words):
                    f.answers[q.label] = answer
                else:
                    self.dropped.append(f"{q.label}={answer}")

        items = {x.id: (heard[f"item_{i}"], heard[f"item_{i}_cost"]) for i, x in enumerate(self.brief.must_include, 1)}
        price, total = heard["price"], heard["total"]
        self.guessed_all_in = False
        if move == "charges" and self.price_is_clear:
            # these amounts are extras, not a new price; the read-back catches a real change
            price = total = None
            items = {x.id: items[x.id] if talks_of(x, words) else (None, None) for x in self.brief.must_include}
        if self.brief.kind == "service" and AFTER_LOOKING.search(words):
            self.price_after_looking = price is None and total is None
            if not self.price_after_looking:
                self.dropped.append(f"price={price} (only after a look)")
            price = total = None
        elif price is not None and self.has_extras and price == self.amount != f.price:
            price = None                        # they repeated the whole amount: nothing new
        elif price is not None and self._is_all_in(price, items, words):
            total, price = price, None

            self.guessed_all_in = not (EVERYTHING.search(words) or any(talks_of(x, words) for x in self.brief.must_include))
        costs = sum(cost for state, cost in items.values() if state == "extra" and cost)
        if price and costs and price - costs in numbers(words):
            price -= costs                      # "2000 in total: 1800 for the repair and 200 for the gas"
        named_price = False
        if total is not None and total != self.amount:
            if self._supported(total, words, self.amount):
                named_price, f.price, price = True, total, None
                for x in self.brief.must_include:
                    if f.covers[x.id].state == "extra" or items[x.id][0] == "included" or (f.covers[x.id].state is None and EVERYTHING.search(words)):
                        f.covers[x.id] = Cover("included")
                items = {k: (None, None) for k in items}
            else:
                self.dropped.append(f"total={total}")
        if price is not None and price != f.price:
            if self._supported(price, words, f.price):
                named_price, f.price = True, price
            else:
                self.dropped.append(f"price={price}")
        for x in self.brief.must_include:
            named_price |= self._note_item(x, *items[x.id], words)

        if heard["agreed_to_our_amount"] and self.last_amount and not named_price and not self.price_after_looking:
            offered = [x.id for x in self.brief.must_include] if move == "budget" else self.covers
            f.price = self.last_amount
            for k in offered:
                f.covers[k] = Cover("included")
        if f.price is not None and f.available is None and not self.said_other_day:
            f.available = True
        return self._deal() != old

    def _note_item(self, item: Item, state: str | None, cost: int | None, words: str) -> bool:
        """Write down whether the price covers this item. Returns True if a new amount was named."""
        c, move = self.facts.covers[item.id], self._open_line()["move"]
        about_it = move in ("covers", f"item:{item.id}", f"cost:{item.id}") or talks_of(item, words) or (state == "included" and EVERYTHING.search(words))
        if state and about_it and state != c.state:
            c = self.facts.covers[item.id] = Cover(state)
        rates = percents(words)
        if c.state == "extra" and about_it and len(rates) == 1 and (cost is None or cost in rates):
            c.cost, c.percent = None, min(rates)      # "18% GST extra" is worked out from the price
            return False
        if cost is None or cost == c.cost or not about_it:
            return False
        if c.state == "included" or not self._supported(cost, words, c.cost):
            self.dropped.append(f"{item.id}={cost}")
            return False
        if c.state is None:
            c.state = "extra"
        c.cost, c.percent = cost, None
        return True

    def _is_all_in(self, price: int, items: dict, words: str) -> bool:
        """We named a price with everything in it and they answered with one number: it covers everything too."""
        f = self.facts
        if not (f.price and self.has_extras and self.price_is_clear) or len({n for n in numbers(words) if n >= f.price / 4}) != 1:
            return False
        if self._open_line()["move"] not in ("rival", "budget", "best", "confirm"):
            return False
        extras = [x for x in self.brief.must_include if f.covers[x.id].state == "extra"]
        if any(talks_of(x, words) for x in extras) or EVERYTHING.search(words):
            return not any(items[x.id][0] == "extra" for x in extras)     # "6500 for the room, food is extra" is the room alone
        return price > f.price and not BASE_ONLY.search(words)

    async def _price_mood(self, our_line: str, words: str) -> str:
        answers = await self.client.decide(
            {"caller asked": our_line, "they replied": words, "price in question": self.amount},
            {"price": {
                "type": "choice",
                "instructions": "How did the person treat their price in this reply?",
                "criteria": {
                    "firm": "States the price, or says yes to it, plainly",
                    "vague": "Avoids committing: 'we will see', 'around', 'maybe', 'come and then we will talk', 'after checking'",
                    "refused": "Says no to the price the caller named, or will not go lower",
                    "withdrawn": "Takes back the price they gave earlier, or says it no longer holds",
                    "unrelated": "Talks about something else and says nothing new about the price",
                },
            }})
        chances = answers["price"]["probabilities"]
        top = max(chances, key=chances.get)
        return "unsure" if top == "firm" and chances["firm"] < FIRM_ENOUGH else top

    def _post_quote(self, words: str, firm: bool, clip: str | None, our_line: str) -> None:
        answering = None if self.amount in numbers(words) else our_line
        turn, last = self.place_turns, self.board.latest(self.place.id)
        if last and last.amount == self.amount and self.amount not in numbers(words):
            words, clip, turn, answering = last.said, last.clip, last.turn, last.answering   # "yes, fixed": play the line that has the price
        self.board.add(Quote(self.place.id, self.place.name, self.amount, self.covers, firm, words, turn, clip, answering))

    async def _check_price(self) -> None:
        """Before we write "said yes", a second check: is the final price really in their own words?"""
        amount, claim = self.amount, f"the price is {self.amount} rupees"
        reply, asked = self.history[-1], self._open_line()["line"]
        tries = [(asked, reply, [])]
        quote = self.board.latest(self.place.id)
        source = next((i for i, h in enumerate(self.history) if h.get("clip") and h["clip"] == quote.clip), None)
        if source is not None and self.history[source] is not reply and amount in numbers(quote.said):
            tries.append((self.history[source - 1].get("line", ""), self.history[source], [h["text"] for h in self.history[source + 1:] if h["who"] == "them"]))
        for question, h, later in tries:
            try:
                self.trust = await trust.check(self.client, claim, amount, question, h["text"], h["words"], h["clip"], later)
            except (KeyError, RuntimeError) as error:
                self.trust = trust.Check(trust.NOT_SURE, None, reasons=[f"the check did not run: {type(error).__name__}"])
            if self.trust.verdict == trust.SUPPORTED:
                break
        if self.trust.verdict != trust.SUPPORTED:
            self.board.withdraw(self.place.id)
        elif source is not None and (span := trust.find_span(amount, self.history[source].get("words") or [])):
            self.trust.start, self.trust.end, self.trust.clip = *span, quote.clip       # where to press Play

    def _reply(self, heard: dict) -> tuple[str, str]:
        if heard["asks_if_ai"]:
            return self._fixed("am_ai")
        if heard["wants_booking_or_advance"] and not self.asked_for_booking:
            self.asked_for_booking = True
            return self._fixed("no_booking")
        if not heard["asked_us_something"]:
            return "", ""
        answer = (heard["our_answer"] or "").strip()
        if IDENTITY.search(answer):
            return self._fixed("am_ai")
        english = answer if self.place.lang == "en-IN" else (heard["our_answer_in_english"] or "").strip()
        return (answer, english) if self.may_say(answer) and self.may_say(english) else self._fixed("dont_know")

    def may_say(self, text: str) -> bool:
        """The only free-written words we speak without showing them first must pass this."""
        return bool(self.brief.about) and unsafe(text, numbers(self.brief.about)) is None

    # ---- choosing the next move ----------------------------------------

    def _open_line(self) -> dict:
        """The last thing we said that still wants an answer ("could you repeat?" does not count)."""
        return next(h for h in reversed(self.history) if h["who"] == "us" and h["move"] != "again")

    def _price_question(self) -> str | None:
        f, b = self.facts, self.brief
        moves = [("price", f.price is None and not (self.price_after_looking and self.asked.get("price")))]
        if f.price is not None:
            unknown = [i for i in b.must_include if f.covers[i.id].state is None]
            moves.append(("covers", len(unknown) > 1 and not self.asked.get("covers")))
            for i in b.must_include:
                c = f.covers[i.id]
                moves += [(f"item:{i.id}", c.state is None), (f"cost:{i.id}", c.state == "extra" and c.cost is None and c.percent is None)]
        moves.append(("charges", f.other_charges is None))
        return next((m for m, missing in moves if missing and self.asked.get(m, 0) < MAX_ASKS), None)

    def _next(self, prefix: tuple[str, str]) -> Say:
        f, b = self.facts, self.brief
        if f.available is None and self.asked.get("available", 0) < MAX_ASKS:
            return self._say("available", prefix=prefix)
        if not f.available:
            self.outcome = "not available" if f.available is False else "would not say"
            self.board.withdraw(self.place.id)
            return self._say("bye_none", prefix=prefix, done=True)
        if b.ask_price and (move := self._price_question()):
            return self._say(move, prefix=prefix)
        for q in b.questions:
            if q.label not in f.answers and f"ask:{q.label}" not in self.asked:
                return self._say(f"ask:{q.label}", prefix=prefix)
        if not b.ask_price:
            self.outcome = "answered"
            return self._say("bye", prefix=prefix, done=True)
        if not self.price_is_clear:
            self.outcome = "would not give a price" if f.price is None else "would not say what it covers"
            return self._say("bye", prefix=prefix, done=True)
        if b.bargain and (say := self._bargain(prefix)):
            return say
        if self._must_read_back():
            self.confirmed = (self.amount, self.covers)
            return self._say("confirm", amount=self.amount, prefix=prefix)
        self.outcome = "price agreed" if self._firm_now() and self.trust and self.trust.verdict == trust.SUPPORTED else "price not fixed"
        return self._say("bye", prefix=prefix, done=True)

    def _must_read_back(self) -> bool:
        """Always read the price back, even if it sounded firm. Once more if they corrected it."""
        return not self.asked.get("confirm") or (self.asked["confirm"] == 1 and (self.amount, self.covers) != self.confirmed)

    def _firm_now(self) -> bool:
        latest = self.board.latest(self.place.id)
        return bool(latest and latest.firm)

    def _would_agree(self) -> bool:
        return (self.facts.available is True and self.price_is_clear and self._firm_now()
                and self._open_line()["move"] == "confirm" and (self.amount, self.covers) == self.confirmed)

    def _bargain(self, prefix: tuple[str, str]) -> Say | None:
        if len(self.bargained) >= 2 or self.asked.get("confirm"):
            return None
        stuck = "rival" in self.bargained and self.amount == self.offered_at     # they just said no to a named amount
        rival = self.board.rival_below(self.place.id, self.amount, self.covers)
        if rival and "rival" not in self.bargained:
            move, amount = "rival", rival.amount
        elif self.brief.budget and self.amount > self.brief.budget and self.covers_all and "budget" not in self.bargained and not stuck:
            move, amount = "budget", self.brief.budget
        elif not self.bargained:
            move, amount = "best", None
        else:
            return None
        self.bargained.append(move)
        fresh, self.offered_at = self.amount != self.offered_at, self.amount
        if self.has_extras and self.covers and amount and fresh:
            ours = [self._words(lang, "your_total", self.amount, self.covers) for lang in (self.place.lang, "en-IN")]
            prefix = tuple(f"{p} {o}".strip() for p, o in zip(prefix, ours))
        say = self._say(move, amount=amount, prefix=prefix, rival=rival if move == "rival" else None)
        if say.rival:      # kept so the page can play both sides of the bargain
            self.history[-1] |= dict(rival=dict(name=rival.place_name, amount=rival.amount, said=rival.said, clip=rival.clip), ours=self.amount, turn=self.place_turns)
        return say

    def summary(self) -> dict:
        latest = self.board.latest(self.place.id)
        first = next((q for q in self.board.quotes if q.place_id == self.place.id), None)
        return dict(place=asdict(self.place), outcome=self.outcome, facts=asdict(self.facts), amount=self.amount,
                    covers=list(self.covers), covers_all=self.covers_all, clear=self.price_is_clear,
                    firm=self.outcome == "price agreed", first_amount=first.amount if first else None,
                    quote=asdict(latest) if latest else None, trust=asdict(self.trust) if self.trust else None,
                    history=self.history, dropped=self.dropped)
