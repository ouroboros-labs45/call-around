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
        """Electricity on its own meter. Nobody can name that amount beforehand, so it leaves nothing open."""
        return self.amount is None and BY_USE.search(self.name) is not None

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


def _key(name: str) -> tuple:
    """The whole name, without words like "charge": "delivery charge" is "delivery", but "delivery insurance" is something else."""
    if BY_USE.search(name):
        return ("electricity",)
    return tuple(w for w in re.findall(r"[^\W\d_]+", name.lower()) if w not in EMPTY)


def heard_charges(form: list, words: str, known: list[Charge] | None = None) -> tuple[list[Charge], list[str]]:
    """The model's list, with every amount that is not in their words taken out. Also what was taken out.
    An amount we already had for the same charge was heard earlier."""
    found, dropped, rates = [], [], percents(words)
    sums = numbers(words) | {n for n in said(words) if n not in rates}
    for x in form:
        name = " ".join(str(x.get("name") or "").split())[:40] or "extra charge"
        amount, per = x.get("amount"), x.get("per") if x.get("per") in PER else "unclear"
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
    left_out: tuple = ()            # charges that have no amount for that: by meter, one payment beside a rent, or not said

    @property
    def so_far(self) -> int:
        return self.price + self.beside

    @property
    def whole(self) -> int | None:
        """None while anything is left out: then nobody knows the total."""
        return None if self.left_out else self.so_far


def total(price: int, charges: list[Charge] | None, per: str) -> Total:
    counted = [(c, in_unit(c, per, price)) for c in charges or () if not THE_DEPOSIT.fullmatch(c.name)]
    return Total(price, sum(n for _, n in counted if n), tuple(c for c, n in counted if n is None))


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
        name = "electricity" if c.by_use else " ".join(w for w in c.name.split() if w.lower() not in ("extra", "separate", "additional", "other"))
        name = known_words(name).get(lang) or name
        if not _key(name) or len(name) > 30 or re.search(r"\d", name) or c.per == "percent" or lang == "en-IN" and not name.isascii():
            return c.spoken(lang, per, price)
        return f"{name.removeprefix('the ')} {c.spoken(lang, per, price)}" if c.clear else name.removeprefix("the ")
    return together(lang, [named(c) for c in charges])


def shown_total(charges: list[Charge] | None, per: str, price: int | None) -> str:
    """"₹300", "₹300 and ₹500 one time", or "" if nothing with a clear amount."""
    same = total(price or 0, charges, per).beside
    return together("en-IN", [f"₹{rupees(same)}"] * bool(same) + [c.spoken("en-IN", per) for c in charges or [] if c.clear and in_unit(c, per, price) is None])
