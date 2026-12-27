"""How the bargaining goes: what we offer first, how fast we go up, and what a price usually covers. All of it is worked out here,
so the model never picks an amount."""
import re
from dataclasses import dataclass

from .lines import COME_AND_SEE
from .sarvam import setting
from .switch import whole
from .tongues import TONGUES

MOVES = ("group", "counter", "climb", "push", "reason", "rival", "why_not", "own_quote", "own_why_not", "own_price", "own_old", "budget", "include", "waive", "ease", "went_up", "walk_over", "walk_less", "walk_same")
OFFERS = ("counter", "climb", "budget")          # we name an amount of our own


@dataclass(frozen=True)
class Style:
    """Order only. The wordings are in lines.py, in the same order."""
    name: str
    rounds: int             # how often we ask for less
    asks_first: bool        # the user's questions come before the bargaining
    reason_first: bool      # the first offer already says why


STYLES = (Style("blunt", 5, False, False), Style("warm", 5, False, True), Style("careful", 5, True, True), Style("in a hurry", 4, False, False))


@dataclass(frozen=True)
class Thing:
    label: str
    say: dict
    words: tuple[str, ...]


def _more(name: str) -> dict:
    return {g: t["things"][name] for g, t in TONGUES.items()}


ELECTRICITY = Thing("Electricity", {"hi-IN": "current bill", "te-IN": "కరెంట్", "en-IN": "electricity"} | _more("electricity"), ("electric", "bijli", "current bill", "बिजली", "लाइट", "కరెంట్", "light bill"))
WATER = Thing("Water", {"hi-IN": "पानी", "te-IN": "నీళ్ళు", "en-IN": "water"} | _more("water"), ("water", "paani", "पानी", "నీళ్", "నీరు", "వాటర్", "वॉटर"))
CLEANING = Thing("Cleaning", {"hi-IN": "cleaning", "te-IN": "క్లీనింగ్", "en-IN": "cleaning"} | _more("cleaning"), ("cleaning", "सफ़ाई", "सफाई", "क्लीनिंग", "క్లీనింగ్", "శుభ్ర"))
VISIT = Thing("Visit charge", {"hi-IN": "विज़िट चार्ज", "te-IN": "విజిట్ ఛార్జ్", "en-IN": "the visit charge"} | _more("visit"), ("visit", "विज़िट", "विजिट", "आने का", "విజిట్"))
WIFI = Thing("Wi-Fi", {"hi-IN": "Wi-Fi", "te-IN": "Wi-Fi", "en-IN": "Wi-Fi"} | _more("wifi"), ("wifi", "wi-fi", "internet", "वाईफाई", "वाई-फाई", "వైఫై"))
FILTER = Thing("Filter cleaning", {"hi-IN": "filter cleaning", "te-IN": "filter క్లీనింగ్", "en-IN": "a filter clean"} | _more("filter"), ("filter", "फ़िल्टर", "फिल्टर", "ఫిల్టర్"))
DELIVERY = Thing("Delivery", {"hi-IN": "delivery", "te-IN": "delivery", "en-IN": "delivery"} | _more("delivery"), ("deliver", "डिलीवरी", "డెలివరీ"))

# What belongs to one of these: "lunch we don't give" is about the food, and "AC is separate" about the electricity
BELONGS = {
    "Food": rf"lunch|dinner|breakfast|supper|meals?|tiffin|snacks?|mess|(?:non-?)?veg|\btea\b|coffee|लंच|डिनर|ब्रेकफास्ट|ब्रेकफ़ास्ट|नाश्त|टिफिन|टिफ़िन|भोजन|मेस|चाय|खाने|दोपहर का|रात का|లంచ్|డిన్నర్|బ్రేక్|టిఫిన్|అల్పాహారం|మీల్స్|మెస్|అన్నం|{whole('టీ')}|మధ్యాహ్నం|రాత్రి భోజ",
    "Electricity": r"\bac\b|\bacs\b|geysers?|heaters?|\blights?\b|power|inverter|\bfans?\b|एसी|गीज़र|गीजर|हीटर|लाइट|ఏసీ|గీజర్|హీటర్|లైట్",
    "Water": r"\bro\b|tanker|\bborewell\b|hot water|drinking|गरम पानी|टैंकर|వేడి నీ|ట్యాంకర్|తాగే",
    "Cleaning": r"housekeeping|sweeping|mopping|\bmaid\b|bathrooms?|washrooms?|toilets?|झाड़ू|पोछा|बाथरूम|టాయిలెట్|బాత్రూమ్|ఊడ్చ",
}
BELONGS = {k: re.compile(v if k != "Food" else rf"\b(?:lunch|dinner|breakfast)\b|{v}", re.I) for k, v in BELONGS.items()}


def part_of(thing, words: str) -> bool:
    """Do they speak of a part of it: lunch, when we asked about food?"""
    names = f"{thing.label} {thing.say.get('en-IN', '')}".lower()
    return any(x.search(words) for k, x in BELONGS.items() if k.lower() in names or k == "Food" and re.search(r"\bmeals?\b|\bmess\b|lunch|dinner|breakfast|tiffin", names))


# How such a part is called when it is paid apart. "AC room" is another room
PAID_APART = {
    "AC": r"\bacs?\b(?! rooms?\b)|एसी(?! (?:रूम|कमर|वाला))|ఏసీ(?! (?:రూమ్|గది))", "geyser": r"geyser|गीज़र|गीजर|గీజర్", "heater": r"\bheater|हीटर|హీటర్", "power backup": r"power backup|inverter|इनवर्टर|ఇన్వర్టర్",
    "hot water": r"hot water|गरम पानी|వేడి నీ", "drinking water": r"drinking water|पीने का पानी|తాగే నీ", "bathroom cleaning": r"(?:bathroom|washroom|toilet)s? clean|बाथरूम की सफ|బాత్రూమ్ క్లీ", "housekeeping": r"housekeeping",
}
PAID_APART = {k: re.compile(v, re.I) for k, v in PAID_APART.items()}


FOOD = Thing("Food", {"hi-IN": "food", "te-IN": "భోజనం", "en-IN": "food"}, ("खान", "भोजन", "फूड", "फ़ूड", "భోజన", "ఫుడ్", "తిండి"))
GAS = Thing("Gas refill", {"hi-IN": "गैस रिफ़िल", "te-IN": "గ్యాస్ రీఫిల్", "en-IN": "the gas refill"}, ())
KNOWN = {t.label.lower(): t for t in (ELECTRICITY, WATER, CLEANING, VISIT, WIFI, DELIVERY, FOOD, GAS)}


def known_words(label: str) -> dict:
    """How people say it, for the things most requests are about. A translation of "visit charge" can come out as "gift fee"."""
    name = re.sub(r"^(?:the|a|an) ", "", label.strip().lower())
    thing = KNOWN.get({"visiting charge": "visit charge", "visit charges": "visit charge", "visit fee": "visit charge", "wifi": "wi-fi", "home delivery": "delivery", "current bill": "electricity", "electricity bill": "electricity", "electricity charge": "electricity", "water charges": "water", "water charge": "water", "cleaning charges": "cleaning", "delivery charge": "delivery", "meals": "food"}.get(name, name))
    return thing.say if thing else {}


def heard_as(label: str) -> tuple[str, ...]:
    """What they may call it. We say "food", and they may say "खाना"."""
    said = known_words(label)
    return next((t.words for t in KNOWN.values() if t.say is said), ())


# what it is about, what the price usually covers, what to ask for when the price will not move
TRADES = [
    (re.compile(r"\bpg\b|paying guest|hostel|\bco-?living\b", re.I), (ELECTRICITY, WATER, CLEANING), WIFI),
    (re.compile(r"\bac\b|air ?condition", re.I), (VISIT,), FILTER),
    (re.compile(r"repair|plumb|electrician|\bfix(?:ing)?\b", re.I), (VISIT,), None),
    (re.compile(r"\bcakes?\b|flower|furniture|mattress|\bcylinder\b", re.I), (), DELIVERY),
]


def _trade(brief):
    return next(((usual, extra) for what, usual, extra in TRADES if what.search(f"{brief.place_type} {brief.want}")), ((), None))


def _asked_already(brief, thing: Thing) -> bool:
    asked = " ".join([brief.want, *(f"{i.label} {i.say.get('en-IN', '')}" for i in brief.must_include), *(f"{q.label} {q.ask['en-IN']}" for q in brief.questions)]).lower()
    return any(w in asked for w in (thing.label.lower(), *thing.words))


def usual_for(brief) -> list[Thing]:
    """What we speak of as settled, besides what the user asked for. Nothing the user asks about anyway."""
    return [t for t in _trade(brief)[0] if not _asked_already(brief, t)] if brief.ask_price else []


def is_everyday(brief, question) -> bool:
    """What living there costs besides the rent, and when to come and see it."""
    text = f"{question.label} {question.ask['en-IN']}".lower()
    return question.ask["en-IN"] == COME_AND_SEE["en-IN"] or any(w in text for t in _trade(brief)[0] for w in (t.label.lower(), *t.words))


def sweetener(brief) -> Thing | None:
    thing = _trade(brief)[1]
    return thing if thing and not _asked_already(brief, thing) else None


def rounded(amount: float) -> int:
    """Always down: an offer never passes the target or the limit by rounding."""
    step = 500 if amount >= 5000 else 100 if amount >= 2000 else 50 if amount >= 500 else 10 if amount >= 100 else 1
    return max(1, int(amount // step) * step)


def _allowed(amount: int, too_much) -> int:
    """Never over the private limit. It steps far away from it, so that the amount says nothing about where the limit is."""
    while too_much(amount) and amount > 1:
        amount = rounded(amount * 0.8)
    return amount


def first_share(brief) -> float | None:
    """FIRST_OFFER sets the first offer as a percent of what they ask: one number for everything, or "month=45,service=35,other=50"
    (rent and other monthly prices, someone who comes to do a job, all the rest). None: nothing is set for this kind of request."""
    kind = "month" if brief.per == "month" else "service" if brief.kind == "service" else "other"
    given = setting("FIRST_OFFER").replace(" ", "").rstrip(",")
    if not given:
        return None
    parts = dict(p.partition("=")[::2] for p in given.split(",")) if "=" in given else {k: given for k in ("month", "service", "other")}
    if not set(parts) <= {"month", "service", "other"} or not all(re.fullmatch(r"\d\d", v) and 10 <= int(v) <= 90 for v in parts.values()):
        raise ValueError(f"FIRST_OFFER is not clear: {given!r}. Write a percent from 10 to 90, or month=45,service=35,other=50.")
    return int(parts[kind]) / 100 if kind in parts else None


def first_offer(brief, ask: int, too_much=lambda n: False) -> int | None:
    """Well below what they ask, but not so low that it ends the call, and never over the user's target."""
    given = first_share(brief)
    offer = ask * (given or (0.58 if brief.per == "month" else 0.5 if brief.kind == "service" else 0.6))
    if given:
        offer = min(offer, brief.budget or offer)
    elif brief.budget:
        offer = min(max(offer, brief.budget * 0.75), brief.budget)
    offer = _allowed(rounded(offer), too_much)
    return offer if offer < ask else None


def next_offer(brief, last: int, now: int, first_ask: int | None, too_much=lambda n: False, step: float = 0.4) -> int | None:
    """Part of the way to the target, after they came down. None when there is no room left to go up."""
    top = min(brief.budget or rounded((first_ask or now) * 0.85), now)
    top = top // 100 * 100 if top >= 2000 else top
    offer = rounded(last + step * (top - last))
    if offer <= last:                           # at least one round step up
        offer = next((n for n in (rounded(last + grain) for grain in (100, 500)) if n > last), last)
    offer = _allowed(min(offer, top), too_much)
    return offer if last < offer < now else None
