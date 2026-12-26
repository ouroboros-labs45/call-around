"""The quote the user already has. It is used like a price from another place, for the same things only, and the caller says what it is:
a quote we have, not something another place said on the phone just now. Who gave it is never told to anyone."""
import re
from datetime import date

from . import group
from .board import Quote

OWN = "own"             # stands for the place on the board
NAME = "Your own quote"
FRESH = 7               # days: after that it is not said as if it were today's price
GENERAL = set("repair repairs repairing service services servicing fix fixing charge charges price rate quote quotation bill total cost job work visit home today tomorrow room rooms "
              "for the and with included including month monthly per from day new full complete one".split())
WITHOUT = re.compile(r"\b(?:without|extra|separate(?:ly)?|excluding|excludes?|except|not|no|on top|plus)\b", re.I)


NOTHING_EXTRA = re.compile(r"\b(?:no|nothing|without(?: any)?)\s+(?:other |hidden |more )*(?:extra|charges?|else)(?: charges?| costs?)?\b", re.I)


def _covers(brief) -> str:
    return NOTHING_EXTRA.sub("", brief.own_quote.get("covers") or "")


def _about(text: str) -> set[str]:
    return {w.rstrip("s") for w in re.findall(r"[a-z]{2,}", text.lower()) if w not in GENERAL}


def _says(item, text: str) -> bool:
    return any(w.lower() in text.lower() for w in (*item.words, item.label, *item.say.values()) if w)


def included(brief) -> tuple[str, ...]:
    """The things we need that the quote plainly includes."""
    covers = _covers(brief)
    if re.search(r"\b(?:all|everything)\b", covers, re.I) and not WITHOUT.search(covers):
        return tuple(sorted(i.id for i in brief.must_include))
    parts = re.split(r"[.,;]|\bbut\b", f"{covers}, {brief.own_quote.get('what') or ''}")
    return tuple(sorted(i.id for i in brief.must_include if any(_says(i, p) for p in parts) and not any(_says(i, p) and WITHOUT.search(p) for p in parts)))


def _missing(brief) -> list:
    return [i for i in brief.must_include if i.id not in included(brief)]


def _leaves_out(brief) -> bool:
    """It says itself that something comes on top."""
    return WITHOUT.search(_covers(brief)) is not None


def is_old(brief, today: date | None = None) -> bool:
    try:
        return ((today or date.today()) - date.fromisoformat(brief.own_quote.get("date") or "")).days > FRESH
    except ValueError:
        return False


def _other_job(brief) -> bool:
    ours, theirs = _about(f"{brief.want} {brief.place_type}"), _about(brief.own_quote.get("what") or "")
    return bool(ours and theirs and not ours & theirs)


def _for_one_unsaid(brief) -> bool:
    """For 2 ACs, a quote is only of use if it says it is for each."""
    return bool(brief.count) and not group.ONE.search(f"{brief.own_quote.get('what') or ''} {brief.own_quote.get('covers') or ''}")


def note(brief) -> str | None:
    """How the calls treat the quote when it is not a plain price for the same things, for the user."""
    if _for_one_unsaid(brief):
        return f"It does not say if it is the price for each or for all {brief.count}, so the calls do not mention it. Write “each” with it if it is."
    if _other_job(brief):
        return f"It is for {brief.own_quote['what']}, not for {brief.want}, so the calls do not mention it."
    if _leaves_out(brief):
        return "It says that something is extra, so the calls do not mention it."
    if missing := _missing(brief):
        return f"It does not say whether it includes {' and '.join(i.label for i in missing)}, so the calls mention only the price."
    return "It is some days old, and the calls say so." if is_old(brief) else None


def _usable(brief) -> bool:
    q = brief.own_quote
    return bool(q and q.get("amount") and brief.ask_price and brief.bargain and not _for_one_unsaid(brief) and not _other_job(brief) and not _leaves_out(brief))


def as_quote(brief) -> Quote | None:
    """A price for the same things that still stands: it is compared like any other place's."""
    if not _usable(brief) or _missing(brief) or is_old(brief):
        return None
    return Quote(OWN, NAME, brief.own_quote["amount"], included(brief), True, "", 0)


def to_mention(brief) -> tuple[str, Quote] | None:
    """An old one, or one that does not say what it includes: named once, as that, and nothing is concluded from it."""
    if not _usable(brief) or as_quote(brief):
        return None
    return "own_old" if is_old(brief) else "own_price", Quote(OWN, NAME, brief.own_quote["amount"], (), False, "", 0)
