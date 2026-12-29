"""Pretend places, so the whole thing can be tried without phoning anyone."""
import asyncio
import json
import random
import re
from dataclasses import dataclass, field

from .agent import Brief, Place
from .lines import LANGUAGES
from .sarvam import PRETEND_MODEL, setting

PER = {"month": " a month", "day": " a day", "visit": " a visit", "piece": " each", "job": " for the job"}


@dataclass
class PracticePlace:
    """A pretend place and its hidden truth, which only the pretend person and the scorer see."""
    place: Place
    voice: str
    what: str                              # "an AC repair shop that can send someone today"
    asks: int | None                       # first price, before extras. None: never gives one
    lowest: int | None                     # hidden: will not go below this
    per: str = "job"
    covers: dict = field(default_factory=dict)       # {"visit": 300 (extra) | "included" | None (not offered)}
    truth: dict = field(default_factory=dict)        # {"Warranty": "30 days"}
    manner: str = ""
    available: bool = True
    other_charges: str = "none"
    item_names: dict = field(default_factory=dict)   # {"visit": "the visit charge"}
    count: int | None = None               # the caller asks for so many. The amounts are for one
    kind: str = ""                         # talker, few, busy, salesman: how a drip-feed owner talks (DRIP_OWNERS=1)

    def prompt(self) -> str:
        each = PER[self.per] + (" for one" if self.count and self.per != "piece" else "")
        covers = " ".join(f"{self.item_names.get(k, k).capitalize()}: " + ("included in the price." if v == "included" else "you do not offer it." if v is None else f"extra, {v}{each}.")
                          for k, v in self.covers.items())
        truth = " ".join(f"{k}: {v}." for k, v in self.truth.items())
        if self.asks is None:
            price = "You never give a price on the phone. "
            secret = ""
        else:
            price = f"Your price is {self.asks}{each}. "
            secret = (f"\nSecret: the lowest price you accept is {self.lowest}. Never say this is your lowest or that it is secret. Never offer less than {self.lowest}. Start at {self.asks}. "
                      f"If the caller names a cheaper offer or a budget, come down, but only as far as {self.lowest}; if what they ask is below {self.lowest}, do not agree to it. Make them work for it: come down in two or three small steps, never to your lowest at the first push."
                      + (" The extras above are never reduced and are always on top of these amounts; if you name one final amount for everything, add them." if any(isinstance(v, int) for v in self.covers.values()) else ""))
        if self.count and self.asks:
            secret += f" They need this for {self.count}. All these amounts are for one. You may say your price for one or for all {self.count} together, but say which."
        return f"""You play a person at {self.place.name}, {self.what}, in India, answering a phone call. Speak only {LANGUAGES[self.place.lang]}, the way people really talk on the phone. One or two short sentences, with the small words people really use, and react to what the caller just said. Write amounts as digits, and English words in English letters.
{'You can do what the caller needs.' if self.available else 'You can NOT do what the caller needs, not the way they need it.'} {price}{covers} {truth} Other charges: {self.other_charges}.{secret}
Answer only what is asked. Do not volunteer everything at once. {self.manner}
Reply with only the words you say."""

    def drip_prompt(self) -> str:
        """Like a real owner: part of an answer first, the rest a turn or two later, drifting, asking back. Same hidden facts, so we can still score."""
        lines = self.prompt().rsplit("Answer only what is asked.", 1)[0]
        return lines + f"""How you talk: {KINDS.get(self.kind, KINDS["talker"])}
Never answer everything in one go. Give part of an answer first, often vague ("woh sab ho jaayega", "normal hi hai"); the rest comes a turn or two later, sometimes only if they stay on it, sometimes on your own.
Now and then drift to something else, come back to an old topic, mention something they did not ask, or correct yourself. Sometimes ask back: who will stay, student or job, from when, how many people.
Never say anything that goes against the facts above, and never invent new charges. One or two short spoken sentences.
Reply with only the words you say."""


KINDS = {"talker": "a talker: chatty, goes on about the place and the area, takes a while to get to the point.",
         "few": "a man of few words: very short answers, a few words each, they have to keep him going.",
         "busy": "busy: someone is waiting, you answer in bits and sometimes ask them to be quick.",
         "salesman": "a salesman: you praise the place, push its good side, and keep the details for later."}


# "(laughs)" is not speech, but "(plus parts)" is
STAGE = re.compile(r"[(*\[]\s*(?:(?:laughs?|laughing|smiles?|smiling|sighs?|pauses?|thinking|thinks|nods|coughs|silence)(?:\s+(?:softly|briefly|politely|warmly))?)\s*[)*\]]", re.I)


HANG_UP = "##BYE"          # a practice owner writes this to end the call


class Reply(str):
    """What they said, and whether they put the phone down after it."""
    hung_up = False


class PretendPlace:
    """Answers like a person at that place would, in text."""

    def __init__(self, client, who: PracticePlace):
        self.client, self.who = client, who
        drip = setting("DRIP_OWNERS", "") == "1" or bool(who.kind)
        self.messages = [dict(role="system", content=who.drip_prompt() if drip else who.prompt())]

    async def reply(self, caller_line: str) -> Reply:
        self.messages.append(dict(role="user", content=caller_line))
        text = (await self.client.chat(self.messages, temperature=0.4, max_tokens=150, model=PRETEND_MODEL))
        hung_up, text = text.rstrip(' ."').endswith(HANG_UP), text.partition(HANG_UP)[0]
        text = Reply(STAGE.sub("", text).strip().strip('"').strip())
        text.hung_up = hung_up
        self.messages.append(dict(role="assistant", content=str(text)))
        return text


SLOTS = [("p1", "Blue Door", "hi-IN", "shubh_hi_customer"), ("p2", "Neem Tree", "te-IN", "kavitha_te_conversation"),
         ("p3", "Station Road", "hi-IN", "aparna_hi_customer"), ("p4", "Corner House", "en-IN", "simran_en_sales")]
MANNERS = ["You are friendly and quick.", "You are polite and a little curious: once, ask who it is for.", "You are busy and brief.",
           "When asked to confirm a price, avoid committing: say come and talk first, then we will see."]


# The practice owners in the app: name, language, voice, how they behave, and the same in a few words for the user
OWNERS = [
    ("p1", "Blue Door", "hi-IN", "ratan_hi_customer_expressive", "You are the owner: sixty, stubborn, funny, and you enjoy an argument. When they ask for less, first grumble or joke, then come down by a small step at a time. If they push for less three times with nothing new to say, end the call: say a short goodbye and write ##BYE at the end.", "Bargains hard"),
    ("p2", "Neem Tree", "te-IN", "kavitha_te_conversation", "You are warm and chatty. Once, before you give your final price, ask something about the customer that matters for this job.", "Asks about you"),
    ("p3", "Station Road", "hi-IN", "aparna_hi_customer", "You are busy, brief and suspicious. In your first reply, ask who is calling and whether it is a robot. Once you hear it is an AI calling for a customer, accept it and ask what they need, briefly — do not refuse or ask for a human.", "Suspicious, in a hurry"),
    ("p4", "Corner House", "en-IN", "simran_en_sales", "When asked to confirm a price, avoid committing: say come and talk first, then we will see.", "Avoids promising a price"),
    ("p5", "Temple Street", "en-IN", "simran_en_sales", "You do not talk to machines. In your first reply, ask only whether this is a real person. When you hear it is an AI, say: AI? Put a person on the line. If it gives you a reason to go on, still refuse, politely: the customer can call you directly. Never give a price or any other detail.", "Refuses to talk to an AI"),
]


# What a practice owner's place is called, so that it fits the trade. Made up, like everything else about them
TRADE_NAMES = [
    (re.compile(r"\b(?:cab|taxi|car rental|car hire|day trip)\b", re.I), ("Car Rental", "Cabs", "Taxi Service", "Travels", "Car Hire")),
    (re.compile(r"laptop|computer|notebook", re.I), ("Laptop Repairs", "Computer Care", "Tech Centre", "Laptop Service", "Computers")),
    (re.compile(r"\bgym\b|fitness|trainer", re.I), ("Fitness", "Gym", "Fitness Centre", "Health Club", "Training Studio")),
    (re.compile(r"photograph|videograph|photo studio", re.I), ("Photography", "Photo Studio", "Wedding Films", "Photography Studio", "Pictures")),
    (re.compile(r"function hall|banquet|wedding hall|venue", re.I), ("Function Hall", "Banquets", "Event Hall", "Wedding Hall", "Convention Centre")),
    (re.compile(r"\bschool\b", re.I), ("School", "Public School", "Academy", "Primary School", "High School")),
    (re.compile(r"charger|electronics|mobile phone", re.I), ("Electronics", "Digital Store", "Mobile Shop", "Tech Store", "Accessories")),
    (re.compile(r"\bpg\b|paying guest|hostel", re.I), ("Residency", "PG", "Hostel", "Rooms", "Guest House")),
    (re.compile(r"geyser|water heater|washing machine|appliance|\bro\b|purifier", re.I), ("Electricals", "Appliances", "Home Service", "Repairs", "Service Centre")),
    (re.compile(r"\bac\b|air ?condition|fridge|cooling", re.I), ("Cooling", "Cool Care", "Electricals", "Appliances", "Refrigeration")),
    (re.compile(r"tailor|stitch|blouse", re.I), ("Tailors", "Stitching", "Tailoring", "Fashions", "Boutique")),
    (re.compile(r"baker|cake", re.I), ("Bakery", "Cakes", "Bakers", "Bake House", "Cake Shop")),
    (re.compile(r"mover|packer|shifting", re.I), ("Movers", "Shifting", "Transport", "Packers", "Carriers")),
    (re.compile(r"\broom (?:to rent|for rent)\b|flat for rent|rental room|^room\b", re.I), ("Residency", "Rooms", "Apartments", "Homes", "Guest House")),
    (re.compile(r"plumb", re.I), ("Plumbing", "Plumbers", "Pipe Works", "Sanitary", "Plumbing Care")),
    (re.compile(r"clean", re.I), ("Cleaners", "Cleaning", "Home Care", "Shine", "House Care")),
    (re.compile(r"tuition|tutor|coaching", re.I), ("Tuitions", "Classes", "Coaching", "Study Point", "Tutorials")),
]


def trade_name(name: str, n: int, brief: Brief) -> str:
    words = next((w for trade, w in TRADE_NAMES if trade.search(f"{brief.place_type} {brief.want}")), None)
    return f"{name} {words[n % len(words)] if words else brief.place_type}"


async def usual_prices(client, brief: Brief) -> tuple[int, int] | None:
    """The range such a place would normally ask, for the practice owners only: never shown, and never said by the caller."""
    whole = {"type": "integer"}
    schema = {"type": "object", "properties": {"what_it_involves": {"type": "string"}, "low": whole, "high": whole}, "required": ["what_it_involves", "low", "high"], "additionalProperties": False}
    extras = f", with {' and '.join(i.label for i in brief.must_include)}" if brief.must_include else ""
    unit = PER[brief.per] or " in total"
    try:
        raw = await client.chat([dict(role="user", content=f"In {brief.area or 'a big city'}, India, what does a {brief.place_type} normally charge for this: {brief.want}{extras}? {brief.about}\n"
                                      "what_it_involves: the parts, work or goods paid for, in under 12 words.\n"
                                      f"low, high: the usual range in whole Indian rupees,{unit}{' for one' if brief.count and brief.per != 'piece' else ''}. A mixer grinder is about 2500 to 4500, a haircut 100 to 300, a phone screen 2500 to 6000.")],
                                schema=schema, temperature=0.1, max_tokens=300, model=PRETEND_MODEL)
        low, high = (json.loads(raw).get(k) for k in ("low", "high"))
    except ValueError:
        return None
    return (low, high) if type(low) is int and type(high) is int and 10 <= low <= high <= 10_000_000 and high <= 5 * low else None


async def invent_places(client, brief: Brief, seed: int | None = None, owners: list[tuple] | None = None) -> list[PracticePlace]:
    """Pretend places for a task nobody prepared. The model suggests what is normal; code draws the hidden numbers."""
    owners = owners or [(*slot, manner, "") for slot, manner in zip(SLOTS, MANNERS)]
    count = len(owners)

    async def replies() -> dict:
        if not brief.questions:
            return {}
        fields = {f"q{i}": {"type": "array", "items": {"type": "string"}, "minItems": count, "maxItems": count} for i, _ in enumerate(brief.questions, 1)}
        asks = "\n".join(f"q{i}: {count} different realistic short answers, in English, to: {q.ask['en-IN']}" for i, q in enumerate(brief.questions, 1))
        return json.loads(await client.chat([dict(role="user", content=f"For a practice exercise about phoning a {brief.place_type} in India for {brief.want}.\n{asks}")],
                                            schema={"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}, temperature=0.4, max_tokens=500))

    async def nothing() -> None:
        return None

    got, usually = await asyncio.gather(replies(), usual_prices(client, brief) if brief.ask_price else nothing())
    rng = random.Random(seed)
    if usually:
        low, high = usually
        usual = round((2 * low + high) / 3)                     # small shops sit nearer the low end
    else:
        usual = brief.budget or {"month": 5000, "day": 1500, "visit": 500, "piece": 500, "job": 1000}[brief.per]
    use_budget = brief.budget and (not usually or low / 2 <= brief.budget <= high * 2)
    if use_budget:
        usual = min(max(usual, round(brief.budget * 0.8)), round(brief.budget * 1.3))
    step = 100 if usual >= 2000 else 10 if usual >= 200 else 1

    def near(low, high):
        return max(step, round(usual * rng.uniform(low, high) / step) * step)

    places = []
    for n, (pid, name, lang, voice, manner, _) in enumerate(owners):
        asks_ = near(0.95, 1.25)
        if usually and not use_budget:
            asks_ = min(high, max(low, asks_))
        item_names = {i.id: i.label for i in brief.must_include}
        covers = {i.id: "included" for i in brief.must_include}
        if n == 2 and covers:
            covers[next(iter(covers))] = near(0.1, 0.15)
        truth = {q.label: got[f"q{i}"][n] for i, q in enumerate(brief.questions, 1)}
        places.append(PracticePlace(Place(pid, trade_name(name, n, brief), lang), voice, f"a {brief.place_type}", asks_ if brief.ask_price else None,
                                    min(asks_, near(0.8, 0.92)) if brief.ask_price else None, brief.per, covers, truth, manner, item_names=item_names, count=brief.count))
    return places
