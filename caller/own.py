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


# What is done, whatever it is done to. "AC installation" is no price for an AC repair
DONE = {"repair": r"repair\w*|fix\w*|not (?:cooling|working|heating)", "install": r"(?<!un)install\w*|fitting|mounting", "uninstall": r"uninstall\w*|remov\w*|dismantl\w*|demount\w*", "replace": r"replac\w*|exchang\w*|upgrad\w*", "clean": r"clean\w*|wash(?:ing)?(?! machine)|servic\w*",
        "gas": r"gas(?: refill\w*| fill\w*| top\w*)?|refill\w*", "move": r"shift\w*|mov(?:e|ing)|relocat\w*|packers", "paint": r"paint\w*|polish\w*", "stitch": r"stitch\w*|tailor\w*|alter\w*", "rent": r"rent\w*|hire", "buy": r"(?:new|buy\w*|purchase|second ?hand|used)", "parts": r"(?:spare )?parts?|compressor|pcb|motor"}
KIND = [("single", "double", "triple", "twin"), ("split", "window"), ("front", "top"), ("male", "female"), ("boys", "girls"), ("small", "medium", "large")]
SIZE = re.compile(r"(\d+(?:\.\d+)?)\s*(bhk|kg|ton|tons|seater|sharing|litres?|ltr|sq ?ft)\b", re.I)
OTHER_TIME = re.compile(r"\b(?:\d+|two|three|four|six|twelve) ?(?:months?|days?|weeks?|years?)\b|\b(?:per|a|each) (?:day|week|year|night|hour)\b|\b(?:daily|weekly|yearly|hourly|annual)\b", re.I)


SEVERAL = re.compile(rf"(?<![\w.])(?:[2-9]|[1-9]\d|{'|'.join(group._EN[2:])})\s+(?!(?:bhk|kg|tons?|seater|sharing|litres?|ltr|sq|months?|days?)\b)(?:\w+\s+){{0,2}}\w+s\b", re.I)          # "two AC repairs"


def _done(text: str) -> set[str]:
    found = {name for name, words in DONE.items() if re.search(rf"\b(?:{words})\b", text, re.I)}
    return found - {"clean"} if found & {"repair", "install"} and not re.search(r"clean|wash(?:ing)?(?! machine)", text, re.I) else found       # "AC repair service" is a repair


def _other_job(brief) -> bool:
    """Another thing, another kind or size of it, or anything done to it that we do not ask for."""
    what = brief.own_quote.get("what") or ""
    need = f"{brief.want} {brief.place_type} {' '.join(i.label for i in brief.must_include)}"
    acts = {w for w in _about(what) if _done(w)}
    ours, theirs = _about(need), _about(what) - acts
    if not what.strip():
        return False
    if theirs and not ours & theirs or _done(what) - _done(need) or _done(what) and _done(brief.want) - {"gas", "parts"} - _done(what):
        return True
    if _done(brief.want) and not _done(what) and (theirs - ours or acts) or re.search(r"\b(?:deposit|advance|token)\b", what, re.I):
        return True                             # a word for a job we do not know, like any other job
    for kinds in KIND:
        a, b = ({k for k in kinds if re.search(rf"\b{k}\b", t, re.I)} for t in (need, what))
        if a and b and a != b:
            return True
    a, b = ({(n, unit.lower().rstrip("s")) for n, unit in SIZE.findall(t)} for t in (need, what))
    things = re.compile(rf"\b{group.THINGS}\b", re.I)
    known = lambda t: {m[0].lower().replace(".", "").rstrip("s") for m in things.finditer(t)}
    return bool(a and b and a != b or known(what) - known(need) - {"room", "bed"} or OTHER_TIME.search(what))


def _for_one_unsaid(brief) -> bool:
    """Whose price is it? For 2 ACs it has to say "each" of the price itself, not of what is included. For one, it may not be a price for two."""
    what, covers = brief.own_quote.get("what") or "", brief.own_quote.get("covers") or ""
    several = group.counted(what) is not None or SEVERAL.search(what) or any(p.search(f"{what}. {covers}") for p in (group.TOGETHER, *(group._strongly(n) for n in {2, brief.count or 2})))
    if not brief.count:
        return bool(several)
    each = group.ONE.search(what) or any(group.ONE.search(p) and group._bare(p, brief.count) for p in re.split(r"[.,;]", covers))
    return bool(several) or not each


def note(brief) -> str | None:
    """How the calls treat the quote when it is not a plain price for the same things, for the user."""
    if _for_one_unsaid(brief) and not brief.count:
        return "It can be the price for more than one, so the calls do not mention it."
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
