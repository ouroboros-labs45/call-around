"""The quote the user already has. It is used like a price from another place, for the same things only, and the caller says what it is:
a quote we have, not something another place said on the phone just now. Who gave it is never told to anyone."""
import re

from .board import Quote

OWN = "own"             # stands for the place on the board
GENERAL = set("repair repairs repairing service services servicing fix fixing charge charges price rate quote quotation bill total cost job work visit home today tomorrow room rooms "
              "for the and with included including month monthly per from day new full complete one".split())
WITHOUT = re.compile(r"\b(?:without|extra|separate(?:ly)?|excluding|excludes?|except|not|no|on top|plus)\b", re.I)


def _about(text: str) -> set[str]:
    return {w.rstrip("s") for w in re.findall(r"[a-z]{2,}", text.lower()) if w not in GENERAL}


def _says(item, text: str) -> bool:
    return any(w.lower() in text.lower() for w in (*item.words, item.label, *item.say.values()) if w)


def included(brief) -> tuple[str, ...]:
    """The things we need that the quote plainly includes."""
    q = brief.own_quote
    parts = [p for p in re.split(r"[.,;]|\bbut\b|\band\b(?=[^,;.]*\b(?:extra|separate|not)\b)", f"{q.get('covers') or ''}, {q.get('what') or ''}") if p.strip()]
    if re.search(r"\b(?:all|everything)\b", q.get("covers") or "", re.I) and not WITHOUT.search(q.get("covers") or ""):
        return tuple(sorted(i.id for i in brief.must_include))
    return tuple(sorted(i.id for i in brief.must_include if any(_says(i, p) for p in parts) and not any(_says(i, p) and WITHOUT.search(p) for p in parts)))


def why_not(brief) -> str | None:
    """Why the quote can't be used in the calls, for the user. None if it can."""
    q = brief.own_quote
    ours, theirs = _about(f"{brief.want} {brief.place_type}"), _about(q.get("what") or "")
    if ours and theirs and not ours & theirs:
        return f"It is for {q['what']}, not for {brief.want}, so it is not mentioned in the calls."
    if missing := [i.label for i in brief.must_include if i.id not in included(brief)]:
        return f"It does not say that it includes {' and '.join(missing)}, so it is not mentioned in the calls."
    return None


def as_quote(brief) -> Quote | None:
    q = brief.own_quote
    if not q or not q.get("amount") or not (brief.ask_price and brief.bargain) or why_not(brief):
        return None
    return Quote(OWN, "Your own quote", q["amount"], included(brief), True, "", 0)
