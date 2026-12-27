"""What a place charges on top of its price: a list with a name, an amount and what the amount is for.

The model that takes notes fills in the list. An amount counts only if it was heard in their words, and is added
to the price only if it is for the same thing: a monthly charge on a monthly rent, a one-time charge on a one-time job.
"""
import re
from dataclasses import dataclass

from .haggle import known_words
from .lines import BESIDE, EXTRA_IF_NEEDED, IF_NEEDED, PRICE, SEPARATE, WITHOUT, not_total, together
from .money import numbers, percents, rupees, said
from .tongues import TONGUES

PER = ("once", "month", "day", "visit", "piece", "percent", "unclear")
SAME = {"job": ("once", "percent"), "month": ("month", "percent"), "day": ("day", "percent"), "visit": ("visit", "percent"), "piece": ("piece", "percent")}
ONCE = {"hi-IN": "₹{0} एक बार", "te-IN": "₹{0} ఒకసారి", "en-IN": "₹{0} one time"}
MORE = {"hi-IN": "एक और charge", "te-IN": "ఇంకో charge", "en-IN": "one more charge"}
ONCE |= {g: t["once"] for g, t in TONGUES.items()}
MORE |= {g: t["more"] for g, t in TONGUES.items()}
BY_USE = re.compile(r"electric|\bcurrent\b|\bbijli\b|light bill|power bill|बिजली|करंट|లైట్ బిల్|కరెంట్|కరెంటు|విద్యుత్", re.I)
# "As per the meter", "8 rupees a unit", "you pay the current bill"
METER = re.compile(r"\bmeter|\bunits?\b|\busage\b|\b(?:by|per|on|your) use\b|\bwhat(?:ever)? you use\b|\b(?:electricity|electric|current|bijli|light|power) bill\b|मीटर|यूनिट|(?:बिजली|लाइट|करंट)(?: का)? बिल|మీటర్|యూనిట్|(?:కరెంట్|కరెంటు|లైట్|విద్యుత్) బిల్", re.I)
OTHER_METER = re.compile(r"\bwater|\bgas\b|पानी|गैस|నీళ్|నీటి|గ్యాస్", re.I)
NOT_SO = re.compile(r"\b(?:no|not|without)\b|n't\b|नहीं|బిల్లు లేదు|లేదు|కాదు", re.I)
FLAT = re.compile(r"\bfixed\b|\bflat\b|फिक्स|फ़िक्स|ఫిక్స్", re.I)
# What may stand in the name of plain electricity: "electrician" and "electric geyser" are charges like any other
ITS_NAME = re.compile(r"\b(?:electric(?:ity)?|current|bijli|light|power|room|ac|bills?|charges?|costs?|amount|meter(?:ed)?|units?|usage|use|as|per|by|the|of|for|extra|separate(?:ly)?|included?|other|additional)\b|बिजली|बिल|मीटर|लाइट|का|करंट|चार्ज|లైట్|బిల్లు|బిల్|కరెంటు|కరెంట్|విద్యుత్|మీటర్|ఛార్జ్|చార్జ్|ఛార్జీ|చార్జీ|\W", re.I)
EMPTY = {"charge", "charges", "fee", "fees", "extra", "cost", "costs", "other", "additional", "separate", "the", "a", "an", "of", "for", "and"}


@dataclass(frozen=True)
class Charge:
    name: str
    amount: int | None = None       # rupees, or a rate if per is "percent"
    per: str = "unclear"            # or "meter": electricity by the meter. "if": only if something is needed, like parts in a repair

    def __post_init__(self):
        if self.per == "meter" and self.amount is not None:
            object.__setattr__(self, "amount", None)        # nobody can name that amount beforehand, wherever it came from

    @property
    def clear(self) -> bool:
        return self.amount is not None and self.per not in ("unclear", "if")

    @property
    def settled(self) -> bool:
        """There is nothing left to ask about it."""
        return self.clear or self.per in ("meter", "if") or self.deposit

    @property
    def deposit(self) -> bool:
        """It comes back, so it is no charge on top of anything, and never one we ask "once or every month?" about."""
        return THE_DEPOSIT.fullmatch(self.name) is not None

    @property
    def by_use(self) -> bool:
        """Electricity, when they said it goes by the meter. Nobody can name that amount beforehand, so it leaves nothing open."""
        return self.per == "meter"

    @property
    def _used(self) -> str:
        return "electricity" if is_electricity(self.name) else self.name.lower()

    @property
    def power(self) -> bool:
        """Electricity without an amount, by the meter or not said how. No price "for everything" takes it in, unless they say so."""
        return self.amount is None and is_electricity(self.name)

    def rupees(self, price: int | None) -> int:
        return round((price or 0) * self.amount / 100) if self.per == "percent" else self.amount

    def text(self, per: str) -> str:
        """In English, for the page."""
        if self.by_use:
            return f"{self._used}: separate, by use"
        if self.per == "if":
            return f"{self.name}{f' ₹{rupees(self.amount)}' if self.amount else ''}: extra, only if needed"
        if not self.clear and self.deposit:
            return f"{self.name}{f' ₹{rupees(self.amount)}' if self.amount else ': amount not said'}"
        if not self.clear:
            return f"{self.name}: extra charge, amount unclear" if _key(self.name) else "extra charge, amount unclear"
        if self.per == "percent":
            return self.name if percents(self.name) else f"{self.name} {self.amount}%"
        return f"{self.name} {self.spoken('en-IN', per)}"

    def beside(self, per: str) -> str:
        """The same after "not in this price:"."""
        amount = f" ₹{rupees(self.amount)}" if self.amount else ""
        return f"{self._used}, by use" if self.by_use else f"{self.name}{amount}, only if needed" if self.per == "if" else self.text(per)

    def spoken(self, lang: str, per: str, price: int | None = None) -> str:
        if not self.clear:
            return MORE[lang]
        if self.per == "percent" or (self.per == "once" and per == "job"):
            return f"₹{rupees(self.rupees(price))}"
        words = ONCE.get(lang) if self.per == "once" else PRICE.get(lang, {}).get(self.per)
        return words.format(rupees(self.amount)) if words else MORE[lang]           # a unit we have no words for is still one more charge


JOINING = re.compile(r"\bjoining\b|\bregistration\b|\badmission\b|\bbrokerage\b|\bnon-?refundable\b", re.I)       # nobody pays these twice
# The same charge in another script, and the words that do not make it another charge
SPELLED = {"maintenance": "maintainance maintanance maintenence maintainence maintainance maintenace maintance mentenance maintnance मेंटेनेंस मेंटेनेन्स मेन्टेनेंस मेंटनेंस మెయింటెనెన్స్ మెయింటనెన్స్ మేంటెనెన్స్", "lift": "लिफ्ट लिफ़्ट లిఫ్ట్", "parking": "पार्किंग పార్కింగ్", "laundry": "लॉन्ड्री लांड्री लॉन्ड्रि లాండ్రీ", "parts": "part पार्ट पार्ट्स పార్ట్ పార్ట్స్", "visit": "visiting विज़िट विजिट విజిట్", "gst": "जीएसटी జీఎస్టీ"}
SPELLED = {w: name for name, ws in SPELLED.items() for w in ws.split()}
SAME_ONE = {"monthly", "daily", "yearly", "annual", "room", "building", "common", "fixed", "charge", "चार्ज", "ఛార్జ్", "ఛార్జీ", "చార్జీ"}


def _key(name: str) -> tuple:
    """The whole name, without words like "charge": "delivery charge" is "delivery", but "delivery insurance" is something else."""
    if is_electricity(name):
        return ("electricity",)
    words = [w for w in re.split(r"[\W\d_]*\s+[\W\d_]*|[^\w\u0900-\u097f\u0c00-\u0c7f]+|\d+", name.lower()) if w and w not in EMPTY]
    return tuple(SPELLED.get(w, w) for w in words if w not in SAME_ONE or len(words) == 1)


def same_charge(a: Charge, b: Charge) -> bool:
    """One charge under two names: "maintenance" and "monthly maintenance", or one name inside the other with the same amount for the same thing."""
    x, y = set(_key(a.name)), set(_key(b.name))
    return _key(a.name) == _key(b.name) or bool(x and y) and a.amount is not None and (a.amount, a.per) == (b.amount, b.per) and (x <= y or y <= x)


def is_electricity(name: str) -> bool:
    return BY_USE.search(name) is not None and not ITS_NAME.sub("", name)


def by_the_meter(words: str, asked: bool = False) -> bool | None:
    """Do they say that electricity goes by the meter? False: it is a fixed amount. `asked`: we had asked just that."""
    parts = [p for p in re.split(r"[;!?।]+|[.,](?!\d)|\b(?:and|but|plus)\b|और|लेकिन|మరియు|కానీ", words) if p.strip()]
    about = [p for i, p in enumerate(parts) if BY_USE.search(p) or (asked or i and BY_USE.search(parts[i - 1])) and not OTHER_METER.search(p)]      # "electricity separate, as per the meter"
    said = [None if NOT_SO.search(p) else True for p in about if METER.search(p) and not FLAT.search(p)]
    return True if True in said else False if any(FLAT.search(p) for p in about) else None


# What else can have a meter of its own. These come from what they say about it by name
OWN_METER = {"water": re.compile(r"\bwater|\bpaani\b|पानी|वॉटर|वाटर|నీళ్|నీటి|నీరు|వాటర్", re.I), "gas": re.compile(r"\bgas\b|गैस|గ్యాస్", re.I)}


def own_meters(words: str, asked: str | None = None) -> dict[str, bool]:
    """"Water by the meter", "water is 5 rupees a unit": True. "Water is fixed, 200": False. `asked`: we had just asked about that one."""
    out, last = {}, asked
    for p in re.split(r"[;!?।]+|[.,](?!\d)|\b(?:and|but|plus)\b|और|लेकिन|మరియు|కానీ", words):
        named = [k for k, x in OWN_METER.items() if x.search(p)]
        last = None if BY_USE.search(p) or len(named) > 1 else named[0] if named else last
        about = named or [last] * bool(last)
        if FLAT.search(p):
            out |= dict.fromkeys(about, False)
        elif METER.search(p) and not NOT_SO.search(p) and not re.search(r"\bincluded\b|शामिल|కలిపే", p, re.I):
            out |= dict.fromkeys(about, True)
    return out


A_GUESS = re.compile(r"\b(?:around|about|approx\w*|roughly|nearly|almost|usually|normally|maybe|some)\b|लगभग|करीब|क़रीब|तकरीबन|आसपास|దాదాపు|సుమారు|అటూ ?ఇటూ|మామూలుగా", re.I)

NOTHING_NEW = re.compile(r"\b(?:it|its|it's|that|is|will|be|comes?|coming|gets?|goes|to|of|a|per|every|each|month(?:ly)?|rupees|rs|bucks|or|so|only|the|bill)\b|महीने|महीना|रुपये|रुपए|रुपया|आता|आती|होता|होगा|पड़ता|है|का|के|बिल|में|నెలకు|నెలకి|రూపాయలు|వస్తుంది|అవుతుంది|ఉంటుంది|బిల్లు|\W", re.I)


def estimates(words: str, asked: bool = False) -> set[int]:
    """"Electricity by the meter, around 900": that 900 is no charge of its own and no part of the price. It has to follow the meter at once."""
    out, after = set(), False
    for p in re.split(r"[;!?।]+|[.,](?!\d)|\b(?:and|but|plus)\b|और|लेकिन|మరియు|కానీ", words):
        if not p.strip():
            continue
        metered = by_the_meter(p, asked) or any(own_meters(p).values()) or (after is None and METER.search(p) and not NOT_SO.search(p))
        if (metered or after) and A_GUESS.search(p) and not JOINING.search(p):
            if metered or not NOTHING_NEW.sub("", re.sub(r"[\d,₹]+", " ", A_GUESS.sub(" ", p))).strip():
                out |= numbers(p)
        named = BY_USE.search(p) or any(x.search(p) for x in OWN_METER.values())
        after = True if metered else None if named else False         # None: "electricity separate", and the meter may come next
    return out


def meter_of(name: str) -> str | None:
    """"water" for "Water charges". "Gas refill" and "hot water geyser" are something else."""
    return next((k for k, x in OWN_METER.items() if x.search(name) and all(x.search(w) or w in ("bill", "bills", "meter", "usage", "बिल", "బిల్లు") for w in _key(name))), None)


def metered(charge: Charge, power: bool = True, others: list[str] = ()) -> Charge:
    """`power`: electricity goes by the meter. `others`: so do these."""
    by_use = power and is_electricity(charge.name) or meter_of(charge.name) in others
    return Charge(charge.name, None, "meter") if charge.amount is None and by_use else charge


# "1500 one time", "when joining". A monthly charge can be noted as a single payment, and then it would be in no total
ONE_TIME = re.compile(r"\bonce\b|\b(?:one|1|single)[- ]?(?:time|payment)\b|\bonly (?:the )?first (?:time|month)\b|\b(?:at|when|while|on|for) (?:the )?(?:joining|move|moving|shifting|entry|start|beginning)\b|\bjoining\b|\bnon-?refundable\b|"
                      r"एक ?(?:ही )?बार|वन टाइम|(?:शुरू|शुरुआत) में|जॉइन|ज्वाइन|ఒక్క ?సారి|ఒకసారి|ఒకే ?సారి|వన్ టైమ్|మొదట్లో|జాయిన్", re.I)


def heard_charges(form: list, words: str, known: list[Charge] | None = None, english: str | None = None, rent: bool = False) -> tuple[list[Charge], list[str]]:
    """The model's list, with every amount that is not in their words taken out. Also what was taken out.
    An amount we already had for the same charge was heard earlier. `rent`: the price is for a month."""
    found, dropped, rates = [], [], percents(words)
    sums = numbers(words) | {n for n in said(words) if n not in rates}
    for x in form:
        name = " ".join(str(x.get("name") or "").split())[:40] or "extra charge"
        amount, per = x.get("amount"), x.get("per") if x.get("per") in (*PER, "if") else "unclear"
        if amount and per == "unclear" and JOINING.search(name):
            per = "once"
        had = any(_key(k.name) == _key(name) and k.amount == amount and k.per == per for k in known or ())
        if rent and amount and per == "once" and not had and not any(ONE_TIME.search(t) for t in (name, words, english or "")) and not JOINING.search(name):
            per = "unclear"                     # beside a rent it may well be for every month: we ask
        if amount and amount <= 30 and (is_electricity(name) and by_the_meter(words) or own_meters(words).get(meter_of(name))):       # "8 rupees a unit"
            amount, per = None, "unclear"
        if amount is not None and amount != 0 and not any(_key(k.name) == _key(name) and k.amount == amount for k in known or ()) and (amount < 0 or amount not in (rates if per == "percent" else sums)):
            dropped.append(f"{name}={amount}")
            amount = None
        found.append(Charge(name, amount, per))
    return found, dropped


def merged(known: list[Charge] | None, new: list[Charge], naming: bool = False) -> list[Charge]:
    """What we knew, with what they said now. Only charges with the same name are one charge.
    An amount of 0 means they will not charge it after all. `naming`: we had just asked about a charge without a name, so this is its name."""
    out = list(known or [])
    for c in new:
        at = next((i for i, old in enumerate(out) if _key(c.name) == _key(old.name)), None)
        if at is None:
            at = next((i for i, old in enumerate(out) if same_charge(c, old)), None)
        if at is None and naming:
            at = next((i for i, old in enumerate(out) if not _key(old.name) and not old.clear), None)
        if at is None:
            out += [c] if c.amount != 0 else []
        elif c.amount == 0:
            out.pop(at)
        elif out[at].by_use and c.amount is not None and c.per == "unclear":
            out[at] = c                                      # "by the meter", then "300": for a month, or what? We ask
        elif not c.clear and not out[at].clear:              # "delivery is extra", then "40"
            out[at] = Charge(c.name, c.amount if c.amount is not None else out[at].amount, c.per if c.per != "unclear" else out[at].per)
        elif c.per == "if" and c.amount is None:
            pass                                             # "parts 900", then "other parts extra if needed": the 900 stands
        elif c.clear or c.amount != out[at].amount or c.per == "if":          # a clear amount can become unclear again
            out[at] = c
    return out


# The deposit itself, which comes back. "Deposit processing fee" and "non-refundable deposit" are charges like any other
THE_DEPOSIT = re.compile(r"\W*(?:(?:refundable )?(?:security )?deposit|advance|(?:सिक्योरिटी )?डिपॉ(?:ज|ज़)िट|एडवांस|(?:సెక్యూరిటీ )?డిపాజిట్|అడ్వాన్స్)\W*", re.I)


@dataclass(frozen=True)
class Total:
    """What a price comes to with every charge they named. This is the only place where that is worked out."""
    price: int
    beside: int = 0                 # rupees on top, for the same thing as the price
    left_out: tuple = ()            # charges that should be in it and have no amount for that
    separate: tuple = ()            # not a part of it: electricity or water by the meter, one payment beside a rent, parts if they are needed. Said wherever the amount is named or shown

    @property
    def so_far(self) -> int:
        return self.price + self.beside

    @property
    def whole(self) -> int | None:
        """None while anything is left out: then nobody knows the total. What is separate is never in it, and is named beside it."""
        return None if self.left_out else self.so_far


def total(price: int, charges: list[Charge] | None, per: str) -> Total:
    apart = lambda c: c.per in ("meter", "if") or c.clear and c.per == "once" and per != "job"
    counted = [(c, in_unit(c, per, price)) for c in charges or () if not THE_DEPOSIT.fullmatch(c.name)]
    return Total(price, sum(n for _, n in counted if n), tuple(c for c, n in counted if n is None and not apart(c)), tuple(c for c, _ in counted if apart(c)))


def in_unit(charge: Charge, per: str, price: int | None) -> int | None:
    """The charge as rupees for the same thing as the price, or None if that can't be worked out: one payment beside a rent."""
    if not charge.clear:
        return None
    if charge.per in SAME[per]:
        return charge.rupees(price)
    if (charge.per, per) == ("visit", "job"):
        return charge.amount                    # they have to come at least once. That it is for each visit is said beside it
    return 30 * charge.amount if (charge.per, per) == ("day", "month") else None


def all_clear(charges: list[Charge] | None) -> bool:
    return all(c.settled for c in charges or [])


def as_text(charges: list[Charge] | None, per: str) -> str | None:
    return None if charges is None else "; ".join(c.text(per) for c in charges) or "none"


def _name(c: Charge, lang: str) -> str | None:
    """How the charge is called in a line of ours, or None if we can't say its name."""
    name = "electricity" if is_electricity(c.name) else " ".join(w for w in c.name.split() if w.lower() not in ("extra", "separate", "additional", "other"))
    name = known_words(name).get(lang) or name
    if not _key(name) or len(name) > 30 or re.search(r"\d", name) or c.per == "percent" or lang == "en-IN" and not name.isascii():
        return None
    return name.removeprefix("the ")


def beside_it(amount: str, charges: list[Charge], lang: str) -> str:
    """"₹7,000 a month, electricity separate": the amount, and what it leaves out."""
    amount = not_total(lang, amount)
    names = lambda per: list(dict.fromkeys(_name(c, lang) or MORE[lang] for c in charges if (c.per == "if") == per))
    if lang not in SEPARATE:
        return f"{amount}, {WITHOUT[lang].format(together(lang, [*names(False), *names(True)]))}"
    parts = [words[lang].format(together(lang, names(per))) for words, per in ((SEPARATE, False), (EXTRA_IF_NEEDED, True)) if names(per)]
    return BESIDE[lang].format(amount, ", ".join(parts)) if parts else amount


def by_name(names: list[str], lang: str) -> str | None:
    """"Laundry and parking", as we say it. None if we have no words for one of them."""
    told = [_name(Charge(n), lang) for n in names]
    return together(lang, told) if told and all(told) else None


def spoken(charges: list[Charge], lang: str, per: str, price: int | None) -> str:
    """Every charge we know of, for the read-back."""
    def named(c: Charge) -> str:
        name = _name(c, lang)
        if c.per == "if":
            return IF_NEEDED.get(lang, IF_NEEDED["en-IN"]).format(f"{name or MORE[lang]}{f' ₹{rupees(c.amount)}' if c.amount else ''}")
        return c.spoken(lang, per, price) if name is None else f"{name} {c.spoken(lang, per, price)}" if c.clear else name
    return together(lang, [named(c) for c in charges])


def shown_total(charges: list[Charge] | None, per: str, price: int | None) -> str:
    """"₹300", "₹300 and ₹500 one time", or "" if nothing with a clear amount."""
    t = total(price or 0, charges, per)
    return together("en-IN", [f"₹{rupees(t.beside)}"] * bool(t.beside) + [c.spoken("en-IN", per) for c in t.left_out if c.clear])


# "Parts extra if needed": it depends on what turns up, so it is no part of the price. "2900 extra if you take the room" is
WAITS = re.compile(r"\b(?:only )?if (?:(?:it(?:'s| is)|they(?:'re| are)|that(?:'s| is)) )?(?:needed|required|necessary|any|used|replaced|changed|applicable)\b|\b(?:if|when) (?:any|some|a|an|the|something|anything|parts?|spares?|it)\b[^.,;]{0,25}\b(?:needed|required|needs?|replaced|replacing|changed|changing|used|fitted|gone|damaged|broken|faulty|burnt|burned|bad|goes)\b|\bas needed\b|"
                   r"लग(?:ा|े|ी|ता है|ते हैं) तो|(?:ज़रूरत|जरूरत) (?:हो|हुई|पड़ी|पड़े) तो|(?:ज़रूरत|जरूरत) (?:पड़ने|होने) पर|(?:ज़रूरी|जरूरी) हुआ तो|बदल(?:ना|नी|ने|ा|ी|े)(?: पड़ा| पड़ी| पड़े)? तो|डल(?:ा|ी|े) तो|ख़?राब (?:हुआ|हुई|निकला) तो|"
                   r"అవసరమైతే|అవసరం (?:అయితే|ఉంటే|పడితే|వస్తే)|కావాల్సి వస్తే|మార్చాల్సి వస్తే|మారిస్తే|వేస్తే|పడితే", re.I)
PARTS = re.compile(r"\bparts?\b|spare|पार्ट|పార్ట్", re.I)
