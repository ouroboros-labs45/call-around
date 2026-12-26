"""What a place charges on top of its price: a list with a name, an amount and what the amount is for.

The model that takes notes fills in the list. An amount counts only if it was heard in their words, and is added
to the price only if it is for the same thing: a monthly charge on a monthly rent, a one-time charge on a one-time job.
"""
import re
from dataclasses import dataclass

from .haggle import known_words
from .lines import PRICE, together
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
ITS_NAME = re.compile(r"\b(?:electric(?:ity)?|current|bijli|light|power|room|ac|bills?|charges?|costs?|amount|meter(?:ed)?|units?|usage|use|as|per|by|the|of|for|extra|separate(?:ly)?|included?|other|additional)\b|बिजली|बिल|मीटर|लाइट|का|करंट|లైట్|బిల్లు|బిల్|కరెంటు|కరెంట్|విద్యుత్|మీటర్|\W", re.I)
EMPTY = {"charge", "charges", "fee", "fees", "extra", "cost", "costs", "other", "additional", "separate", "the", "a", "an", "of", "for", "and"}


@dataclass(frozen=True)
class Charge:
    name: str
    amount: int | None = None       # rupees, or a rate if per is "percent"
    per: str = "unclear"

    @property
    def clear(self) -> bool:
        return self.amount is not None and self.per != "unclear"

    @property
    def by_use(self) -> bool:
        """Electricity, when they said it goes by the meter. Nobody can name that amount beforehand, so it leaves nothing open."""
        return self.per == "meter"

    @property
    def power(self) -> bool:
        """Electricity without an amount, by the meter or not said how. No price "for everything" takes it in, unless they say so."""
        return self.amount is None and is_electricity(self.name)

    def rupees(self, price: int | None) -> int:
        return round((price or 0) * self.amount / 100) if self.per == "percent" else self.amount

    def text(self, per: str) -> str:
        """In English, for the page."""
        if self.by_use:
            return "electricity: separate, by use"
        if not self.clear:
            return f"{self.name}: extra charge, amount unclear" if _key(self.name) else "extra charge, amount unclear"
        if self.per == "percent":
            return self.name if percents(self.name) else f"{self.name} {self.amount}%"
        return f"{self.name} {self.spoken('en-IN', per)}"

    def spoken(self, lang: str, per: str, price: int | None = None) -> str:
        if not self.clear:
            return MORE[lang]
        if self.per == "percent" or (self.per == "once" and per == "job"):
            return f"₹{rupees(self.rupees(price))}"
        return (ONCE if self.per == "once" else {g: PRICE[g][self.per] for g in PRICE})[lang].format(rupees(self.amount))


# The same charge in another script, and the words that do not make it another charge
SPELLED = {"maintenance": "मेंटेनेंस मेंटेनेन्स मेन्टेनेंस मेंटनेंस మెయింటెనెన్స్ మెయింటనెన్స్ మేంటెనెన్స్", "lift": "लिफ्ट लिफ़्ट లిఫ్ట్", "parking": "पार्किंग పార్కింగ్", "laundry": "लॉन्ड्री लांड्री लॉन्ड्रि లాండ్రీ", "parts": "part पार्ट पार्ट्स పార్ట్ పార్ట్స్", "visit": "visiting विज़िट विजिट విజిట్", "gst": "जीएसटी జీఎస్టీ"}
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


def metered(charge: Charge) -> Charge:
    return Charge(charge.name, None, "meter") if charge.amount is None and is_electricity(charge.name) else charge


def heard_charges(form: list, words: str, known: list[Charge] | None = None) -> tuple[list[Charge], list[str]]:
    """The model's list, with every amount that is not in their words taken out. Also what was taken out.
    An amount we already had for the same charge was heard earlier."""
    found, dropped, rates = [], [], percents(words)
    sums = numbers(words) | {n for n in said(words) if n not in rates}
    for x in form:
        name = " ".join(str(x.get("name") or "").split())[:40] or "extra charge"
        amount, per = x.get("amount"), x.get("per") if x.get("per") in PER else "unclear"
        if amount and amount <= 30 and is_electricity(name) and by_the_meter(words):       # "8 rupees a unit"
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
        elif not c.clear and not out[at].clear:              # "delivery is extra", then "40"
            out[at] = Charge(c.name, c.amount if c.amount is not None else out[at].amount, c.per if c.per != "unclear" else out[at].per)
        elif c.clear or c.amount != out[at].amount:          # a clear amount can become unclear again
            out[at] = c
    return out


# The deposit itself, which comes back. "Deposit processing fee" and "non-refundable deposit" are charges like any other
THE_DEPOSIT = re.compile(r"\W*(?:(?:refundable )?(?:security )?deposit|advance)\W*", re.I)


@dataclass(frozen=True)
class Total:
    """What a price comes to with every charge they named. This is the only place where that is worked out."""
    price: int
    beside: int = 0                 # rupees on top, for the same thing as the price
    left_out: tuple = ()            # charges that have no amount for that: one payment beside a rent, or not said
    metered: tuple = ()             # electricity by the meter: never in an amount, and said so wherever one is named or shown

    @property
    def so_far(self) -> int:
        return self.price + self.beside

    @property
    def whole(self) -> int | None:
        """None while anything is left out: then nobody knows the total. Electricity by the meter is paid beside it."""
        return None if self.left_out else self.so_far


def total(price: int, charges: list[Charge] | None, per: str) -> Total:
    counted = [(c, in_unit(c, per, price)) for c in charges or () if not THE_DEPOSIT.fullmatch(c.name)]
    return Total(price, sum(n for _, n in counted if n), tuple(c for c, n in counted if n is None and not c.by_use), tuple(c for c, _ in counted if c.by_use))


def in_unit(charge: Charge, per: str, price: int | None) -> int | None:
    """The charge as rupees for the same thing as the price, or None if that can't be worked out: one payment beside a rent, a visit that may not be the only one."""
    if not charge.clear:
        return None
    if charge.per in SAME[per]:
        return charge.rupees(price)
    return 30 * charge.amount if (charge.per, per) == ("day", "month") else None


def all_clear(charges: list[Charge] | None) -> bool:
    return all(c.clear or c.by_use for c in charges or [])


def as_text(charges: list[Charge] | None, per: str) -> str | None:
    return None if charges is None else "; ".join(c.text(per) for c in charges) or "none"


def spoken(charges: list[Charge], lang: str, per: str, price: int | None) -> str:
    """Every charge we know of, for the read-back."""
    def named(c: Charge) -> str:
        name = "electricity" if is_electricity(c.name) else " ".join(w for w in c.name.split() if w.lower() not in ("extra", "separate", "additional", "other"))
        name = known_words(name).get(lang) or name
        if not _key(name) or len(name) > 30 or re.search(r"\d", name) or c.per == "percent" or lang == "en-IN" and not name.isascii():
            return c.spoken(lang, per, price)
        return f"{name.removeprefix('the ')} {c.spoken(lang, per, price)}" if c.clear else name.removeprefix("the ")
    return together(lang, [named(c) for c in charges])


def shown_total(charges: list[Charge] | None, per: str, price: int | None) -> str:
    """"₹300", "₹300 and ₹500 one time", or "" if nothing with a clear amount."""
    same = total(price or 0, charges, per).beside
    return together("en-IN", [f"₹{rupees(same)}"] * bool(same) + [c.spoken("en-IN", per) for c in charges or [] if c.clear and in_unit(c, per, price) is None])
