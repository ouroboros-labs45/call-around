"""What a place charges on top of its price: a list with a name, an amount and what the amount is for.

The model that takes notes fills in the list. An amount counts only if it was heard in their words, and is added
to the price only if it is for the same thing: a monthly charge on a monthly rent, a one-time charge on a one-time job.
"""
import re
from dataclasses import dataclass

from .lines import PRICE, together
from .money import numbers, percents, rupees, said

PER = ("once", "month", "day", "visit", "piece", "percent", "unclear")
SAME = {"job": ("once", "percent"), "month": ("month", "percent"), "day": ("day", "percent"), "visit": ("visit", "percent"), "piece": ("piece", "percent")}
ONCE = {"hi-IN": "₹{0} एक बार", "te-IN": "₹{0} ఒకసారి", "en-IN": "₹{0} one time"}
MORE = {"hi-IN": "एक और charge", "te-IN": "ఇంకో charge", "en-IN": "one more charge"}
EMPTY = {"charge", "charges", "fee", "fees", "extra", "cost", "costs", "other", "additional", "separate", "the", "a", "an", "of", "for", "and"}


@dataclass(frozen=True)
class Charge:
    name: str
    amount: int | None = None       # rupees, or a rate if per is "percent"
    per: str = "unclear"

    @property
    def clear(self) -> bool:
        return self.amount is not None and self.per != "unclear"

    def rupees(self, price: int | None) -> int:
        return round((price or 0) * self.amount / 100) if self.per == "percent" else self.amount

    def about(self, other: "Charge") -> bool:
        """"delivery" and "delivery charge" are the same one. One without a real name is whichever was unclear."""
        mine, theirs = _key(self.name), _key(other.name)
        return bool(mine & theirs) or mine == theirs or (not other.clear and (not mine or not theirs))

    def text(self, per: str) -> str:
        """In English, for the page."""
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


def _key(name: str) -> frozenset:
    return frozenset(w for w in re.findall(r"[^\W\d_]+", name.lower()) if w not in EMPTY)


def heard_charges(form: list, words: str) -> tuple[list[Charge], list[str]]:
    """The model's list, with every amount that is not in their words taken out. Also what was taken out."""
    found, dropped, rates = [], [], percents(words)
    sums = numbers(words) | {n for n in said(words) if n not in rates}
    for x in form:
        name = " ".join(str(x.get("name") or "").split())[:40] or "extra charge"
        amount, per = x.get("amount"), x.get("per") if x.get("per") in PER else "unclear"
        if amount is not None and amount != 0 and (amount < 0 or amount not in (rates if per == "percent" else sums)):
            dropped.append(f"{name}={amount}")
            amount = None
        found.append(Charge(name, amount, per))
    return found, dropped


def merged(known: list[Charge] | None, new: list[Charge]) -> list[Charge]:
    """What we knew, with what they said now. An amount of 0 means they will not charge it after all."""
    out = list(known or [])
    for c in new:
        at = next((i for i, old in enumerate(out) if c.about(old)), None)
        if c.amount == 0:
            if at is not None:
                out.pop(at)
        elif at is None:
            out.append(c)
        elif c.clear or not out[at].clear:
            name = c.name if _key(c.name) else out[at].name
            out[at] = Charge(name, c.amount if c.amount is not None else out[at].amount, c.per if c.per != "unclear" else out[at].per)
    return out


def added(charges: list[Charge] | None, per: str, price: int | None) -> int:
    """Rupees to add to the price: only charges that are for the same thing as the price."""
    return sum(c.rupees(price) for c in charges or [] if c.clear and c.per in SAME[per])


def all_clear(charges: list[Charge] | None) -> bool:
    return all(c.clear for c in charges or [])


def as_text(charges: list[Charge] | None, per: str) -> str | None:
    return None if charges is None else "; ".join(c.text(per) for c in charges) or "none"


def spoken(charges: list[Charge], lang: str, per: str, price: int | None) -> str:
    """Every charge we know of, for the read-back."""
    return together(lang, [c.spoken(lang, per, price) for c in charges])


def shown_total(charges: list[Charge] | None, per: str, price: int | None) -> str:
    """"₹300", "₹300 and ₹500 one time", or "" if nothing with a clear amount."""
    same = added(charges, per, price)
    return together("en-IN", [f"₹{rupees(same)}"] * bool(same) + [c.spoken("en-IN", per) for c in charges or [] if c.clear and c.per not in SAME[per]])
