"""When a place says one thing first and another later: which of it is a clear clash, and how it is asked about and shown.
The wording stays neutral. People misremember, and we mishear."""
import re

from .haggle import known_words, usual_for
from .lines import together
from .money import numbers, rupees

FIRST_ONE = re.compile(r"\b(?:first|earlier|before|previous|old) (?:one|price|amount)\b|\bthe first\b|\bpehle ?wala\b|पहले ?वाल|पहला|మొదటి|ముందు (?:చెప్పిం|అన్న|ద)", re.I)
LATER_ONE = re.compile(r"\b(?:second|later|latest|last|new|now|current|other) (?:one|price|amount)\b|\bthe (?:second|latter|new one)\b|\bnow is right\b|दूसरा|दूसरी|दूसरे|बाद ?वाल|अभी ?वाल|నాకు రెండో|రెండో|రెండవ|తర్వాత|ఇప్పుడు (?:చెప్పిం|అన్న)", re.I)
WRONG = re.compile(r"\b(?:wrong|mistake\w*|incorrect|old|not|isn't|wasn't|never)\b|n't\b|ग़लत|गलत|नहीं (?:है|था|थी)|ఇది కాదు|తప్పు|కాదు|పొరపాటు", re.I)
OPEN = re.compile(r"\?|\b(?:maybe|perhaps|think|not sure|don't know|either)\b|शायद|पता नहीं|తెలియదు|బహుశా", re.I)


def picked(words: str) -> str | None:
    """After "which one is right?": "first", "later", or None if the words do not plainly say so. "The first one was wrong" is no "first"."""
    a, b = FIRST_ONE.search(words), LATER_ONE.search(words)
    if bool(a) == bool(b) or OPEN.search(words):
        return None
    if WRONG.search(words):
        return "later" if a else None
    return "first" if a else "later"


def taken_back(words: str, name: str) -> bool:
    """"No, there is no maintenance"."""
    names = r"\s+".join(map(re.escape, name.split()))
    return re.search(rf"\b(?:no|without|not any|isn't any|aren't any)\s+(?:(?:extra|other|separate|such|monthly|more|any)\s+)*{names}\b(?!\s+(?:is|are) (?:optional|negotiable))|(?<!\w){names}(?!\w)(?:\s+(?:charges?|fees?|चार्ज|ఛార్జ్\S*|भी|तो|का|की|कोई|ఏమీ|అంటూ))*\s+(?:नहीं (?:है|लगता|लगेगा|लगती|लगेगी|लेते)|లేదు|ఉండదు|(?:is|are) not there|isn't there)", words, re.I) is not None


IN_IT = {"hi-IN": {"included": "इसी में", "extra": "अलग से", "none": "नहीं मिलेगा"}, "te-IN": {"included": "ఇందులోనే", "extra": "విడిగా", "none": "ఉండదు"}, "en-IN": {"included": "included", "extra": "extra", "none": "not included"}}
YES_NO = {"hi-IN": ("हाँ", "नहीं"), "te-IN": ("ఉంది", "లేదు"), "en-IN": ("yes", "no")}
NOTHING = {"hi-IN": "कुछ नहीं", "te-IN": "ఏమీ లేదు", "en-IN": "none"}
CHARGE = {"hi-IN": "extra charge", "te-IN": "extra charge", "en-IN": "extra charges"}


def told(facts, brief) -> dict[str, tuple]:
    """Everything they have said that can change, by name. The price itself is watched where rises are."""
    out = {f"item:{i.id}": (c.state, c.cost, c.percent) for i in brief.must_include if (c := facts.covers.get(i.id)) and c.state}
    out |= {f"usual:{label}": (state, None, None) for label, state in facts.usual.items() if state}
    out |= {f"answer:{q.label}": (facts.answers[q.label],) for q in brief.questions if facts.answers.get(q.label)}
    if facts.charges is not None:
        out["charges"] = tuple((c.name, c.amount, c.per) for c in facts.charges if not c.by_use)
    return out


def _yes_no(text: str) -> str | None:
    m = re.match(r"(yes|no)\b", text.strip(), re.I)
    return m and m[1].lower()


def _in_it(text: str) -> str | None:
    """"Electricity: included", when it was asked as a question of its own."""
    text = text.strip(" .").lower()
    if re.fullmatch(r"(?:yes,? )?(?:it is |it's )?(?:included|no extra(?: charge)?|not extra)", text):
        return "included"
    return "extra" if re.fullmatch(r"(?:no,? )?(?:it is |it's )?(?:extra|separate|not included)", text) else None


def clash(key: str, before: tuple, after: tuple) -> bool:
    """Only what can't both be true: included and then extra, 5000 and then 8000, yes and then no."""
    if key.startswith(("item:", "usual:")):
        return before[0] == "included" and after[0] in ("extra", "none")
    if key == "charges":
        return not before and bool(after)
    a, b = before[0], after[0]
    if _in_it(a) and _in_it(b):
        return (_in_it(a), _in_it(b)) == ("included", "extra")
    if _yes_no(a) and _yes_no(b):
        return _yes_no(a) != _yes_no(b)
    shape = lambda text: re.sub(r"\d[\d,]*", "#", text.split(",")[0] if not re.match(r"\d[\d,]*\d$", text) else text).strip(" .₹").lower()
    return len(numbers(a)) == 1 == len(numbers(b)) and numbers(a) != numbers(b) and shape(a) == shape(b)


def lower(before: tuple, after: tuple) -> bool:
    return len(before) == 1 and bool(numbers(before[0]) and numbers(after[0])) and max(numbers(after[0])) < min(numbers(before[0]))


def _name(key: str, brief, lang: str) -> str:
    kind, _, rest = key.partition(":")
    if kind == "charges":
        return CHARGE.get(lang, CHARGE["en-IN"])
    if kind == "item":
        return next(i.say.get(lang) or i.label for i in brief.must_include if i.id == rest)
    if kind == "usual":
        return next((u.say.get(lang, rest) for u in usual_for(brief) if u.label == rest), rest)
    return known_words(rest).get(lang) or (rest if re.match(r"[A-Z]{2}", rest) else rest[:1].lower() + rest[1:])


def _amount(text: str) -> str:
    return re.sub(r"(?<![\d₹,])(\d{3,6})(?![\d,]*\d)(?!\s*(?:km|w|watt))", lambda m: f"₹{rupees(int(m[1]))}", text)


def _said(key: str, value: tuple, lang: str, per: str) -> str:
    """A value the way it is spoken in the question."""
    if key == "charges":
        from .charges import Charge
        return together(lang, [f"{c.name} {c.spoken(lang, per)}" if c.clear else c.name for c in (Charge(*v) for v in value)]) or NOTHING[lang]
    if key.startswith("answer:"):
        if state := _in_it(value[0]):
            return IN_IT[lang][state]
        return YES_NO[lang][yes == "no"] if (yes := _yes_no(value[0])) else _amount(value[0]).rstrip(".")
    return IN_IT[lang][value[0]] + (f", ₹{rupees(value[1])}" if value[1] else "")


def blanks(key: str, brief, before: tuple, after: tuple, lang: str) -> dict:
    words = lang if lang in IN_IT else "en-IN"
    return dict(thing=_name(key, brief, words), before=_said(key, before, words, brief.per), after=_said(key, after, words, brief.per))


def shown(key: str, brief, before: tuple, after: tuple) -> dict:
    """For the page."""
    kind, _, rest = key.partition(":")
    what = "Other charges" if kind == "charges" else rest if kind != "item" else next(i.label for i in brief.must_include if i.id == rest)
    return dict(what=what[:1].upper() + what[1:], before=_said(key, before, "en-IN", brief.per), after=_said(key, after, "en-IN", brief.per))
