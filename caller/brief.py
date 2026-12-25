"""Turn one spoken or typed request into what every call needs, and show it before anyone is called."""
import json
import re

from .agent import Brief, Item, Question
from .lines import CLAIMS, covers_text, line, price_text, unsafe, CAN_YOU, HOW_MUCH, together
from .money import has_spelled_amount, numbers

LANGS = {"hi": "hi-IN", "te": "te-IN", "en": "en-IN"}


def _obj(**fields) -> dict:
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


_S = {"type": "string"}
_SAY = dict(hi=_S, te=_S, en=_S)
SCHEMA = _obj(
    refuse={"type": "string", "enum": ["no", "medicine", "emergency", "harmful", "not_a_phone_task"]},
    want=_S, want_in=_obj(**_SAY), kind={"type": "string", "enum": ["service", "thing"]}, place_type=_S,
    area=_S, area_in=_obj(**_SAY),
    budget={"anyOf": [{"type": "integer"}, {"type": "null"}]},
    per={"type": "string", "enum": ["month", "day", "visit", "piece", "job"]},
    ask_price={"type": "boolean"}, bargain={"type": "boolean"}, about=_S,
    must_include={"type": "array", "maxItems": 3, "items": _obj(label=_S, words={"type": "array", "items": _S, "maxItems": 6}, **_SAY)},
    questions={"type": "array", "maxItems": 3, "items": _obj(label=_S, kind={"type": "string", "enum": ["text", "yes_no", "amount"]}, **_SAY)},
)
PROMPT = """Someone in India wants an everyday thing done and would normally phone several places to ask. Turn their request into a brief for an assistant who will make those calls. Use only what the request says.
hi, te and en always mean: the same words in simple spoken Hindi, Telugu and English, in that language's own script.
- refuse: "medicine" for any medicine, drug, pharmacy or medical advice; "emergency" for ambulance, blood, hospital beds, fire or police; "harmful" for anything illegal, dangerous, or meant to bother or spy on someone; "not_a_phone_task" if there is nothing to ask a business by phone; otherwise "no".
- want: what they need, as a short English noun phrase that fits after "someone who needs", such as "a washing machine repair at home today". Include the day if it matters. No budget, no area. want_in: the same.
- kind: "service" if the place does something, "thing" if the place has something (a room, a cake, a hall).
- place_type: who to phone, singular, such as "laundry" or "PG".
- area: the place, in English letters, short. area_in: the same name written in each script. Empty if none is given.
- budget: the most they will pay in rupees, or null.
- per: how such a price is normally given: month, day, visit, piece, or job for one total.
- ask_price: false only if price does not matter to the request. bargain: true if people normally bargain over this and the request does not say otherwise.
- about: what the places may be told about this person, one short English sentence starting with "They". Never the budget, a name, a phone number or an exact address. Empty if nothing.
- must_include: up to 3 things the price has to cover before two prices can be compared: what the request demands (food in a PG) and the usual hidden extra for this job (visit charge for a repair, loading for a move). label is 1 to 3 English words; hi, te, en are the noun only; words are other ways people say it in any of the three languages.
- questions: up to 3 more things worth asking, first those in the request. Not the price, other charges, or anything in must_include. Never ask for a booking, a discount or an advance. label is 1 to 3 English words; hi, te, en are one short polite spoken question ending in a question mark."""

REFUSALS = {
    "medicine": "It doesn't phone about medicines. A drug name misheard on a call could hurt someone, so please ask a pharmacist or doctor yourself.",
    "emergency": "This is not for emergencies. Please call 112 now.",
    "harmful": "It can't help with that one.",
    "not_a_phone_task": "Tell me something you would phone a few places about, like a repair, a room or a cake.",
}
MEDICINE = re.compile(r"\bmedicines?\b|\bpharmac|\bchemist\b|medical (?:shop|store)|\bparacetamol\b|\binsulin\b|\bantibiotic|\bcough syrup\b|\b(?:tablets|capsules|injections?)\b|\d\s*mg\b|"
                      r"\bdawai?\b|दवा|मेडिकल|गोलियाँ|इंजेक्शन|మందులు|మెడికల్|ఫార్మసీ|టాబ్లెట్లు|ఇంజెక్షన్", re.I)


class NeedMore(ValueError):
    pass


async def make_brief(client, request: str) -> tuple[Brief, list[dict]]:
    """The brief, and what we left out of it with the reason."""
    if MEDICINE.search(request):
        raise NeedMore(REFUSALS["medicine"])
    raw = await client.chat([dict(role="system", content=PROMPT), dict(role="user", content=request)], schema=SCHEMA, temperature=0, max_tokens=1500)
    try:
        got = json.loads(raw)
    except json.JSONDecodeError:
        raise NeedMore("I could not make sense of that. Please say it another way.") from None
    return from_model(got, request)


def _langs(got: dict) -> dict:
    return {code: got[k].strip() for k, code in LANGS.items()}


def from_model(got: dict, request: str) -> tuple[Brief, list[dict]]:
    """Check everything the model wrote. Nothing it wrote is spoken unless it passes."""
    if got["refuse"] != "no":
        raise NeedMore(REFUSALS[got["refuse"]])
    if MEDICINE.search(" ".join([got["want"], got["place_type"], *got["want_in"].values()])):
        raise NeedMore(REFUSALS["medicine"])
    if not got["want"].strip():
        raise NeedMore("What do you need?")
    if not got["area"].strip():
        raise NeedMore("Which area should I call in?")
    budget = got["budget"] if (got["budget"] or 0) > 0 else None
    if budget and budget not in numbers(request) and not has_spelled_amount(request):
        budget = None                                      # it made one up
    allowed = numbers(request) - {budget}
    area = got["area"].strip()
    for text in (got["want"], *got["want_in"].values(), area, *got["area_in"].values()):
        # "book" and the like are fine in the name of a thing, a claim or a price never is
        if not text.strip() or len(text) > 120 or CLAIMS.search(text) or not numbers(text) <= allowed or has_spelled_amount(text):
            raise NeedMore("I could not put that into words I can safely say on a call. Please say it another way.")
    left_out: list[dict] = []

    def keep(label: str, texts, question=False) -> bool:
        why = next((w for t in texts if (w := unsafe(t, allowed, question))), None)
        if why:
            left_out.append(dict(label=label[:40], why=why))
        return why is None

    items, questions, seen = [], [], set()
    for i, x in enumerate(got["must_include"], 1):
        if x["label"].lower() not in seen and keep(x["label"], _langs(x).values()):
            seen.add(x["label"].lower())
            items.append(Item(f"item{i}", x["label"], _langs(x), [w for w in x["words"] if len(w) > 1]))
    for q in got["questions"]:
        if q["label"].lower() not in seen and keep(q["label"], _langs(q).values(), True):
            seen.add(q["label"].lower())
            questions.append(Question(q["label"], q["kind"], _langs(q)))
    about = got["about"].strip()
    if about and not keep("About you", [about]):
        about = ""
    return Brief(got["want"].strip(), area, budget, got["per"], got["kind"], about, items if got["ask_price"] else [], questions,
                 _langs(got["want_in"]), _langs(got["area_in"]), got["ask_price"], got["ask_price"] and got["bargain"], got["place_type"].strip() or "place"), left_out


def _heading(text: str) -> str:
    text = re.sub(r"^(?:an?|the) ", "", text)
    return text[:1].upper() + text[1:]


def _bargain_text(brief: Brief, budget: str) -> str:
    if not brief.bargain:
        return "It will not bargain."
    tell = f" It may tell them your budget, {budget}." if budget else ""
    return "It will ask for less, once or twice. It may mention another place's price, only if that place really said it on one of these calls." + tell


def plan(brief: Brief, left_out: list[dict] = ()) -> dict:
    """Exactly what will be said, asked and shared, for the user to approve before any call."""
    langs = list(LANGS.values())

    def fixed(name, **blanks):
        return {g: line(g, name, **{k: v[g] for k, v in blanks.items()}) for g in langs}

    can_you = {g: CAN_YOU[g][brief.kind] for g in langs}
    want, area = ({g: d.get(g) or plain for g in langs} for d, plain in ((brief.want_in, brief.want), (brief.area_in, brief.area)))
    asks = []
    if brief.ask_price:
        asks.append(dict(label="Price", text=fixed("price", how_much={g: HOW_MUCH[g][brief.per] for g in langs}), optional=False))
        if brief.must_include:
            names = [i.label for i in brief.must_include]
            asks.append(dict(label=_heading(" and ".join([", ".join(names[:-1]), names[-1]] if names[1:] else names)),
                             text=fixed("covers" if names[1:] else "item", item={g: together(g, [i.say[g] for i in brief.must_include]) for g in langs}), optional=False))
        asks.append(dict(label="Other charges", text=fixed("charges"), optional=False))
    asks += [dict(label=q.label, text=q.ask, optional=True) for q in brief.questions]
    budget = price_text("en-IN", brief.budget, brief.per) if brief.budget else ""
    return dict(title=f"{_heading(brief.want)}, in {brief.area}", opening=fixed("open", want=want, area=area, can_you=can_you),
                asks=asks, shares=brief.about, budget_text=budget, bargains=brief.bargain, left_out=list(left_out), place_type=brief.place_type,
                bargain_text=_bargain_text(brief, budget), covers_text=covers_text("en-IN", [i.say["en-IN"] for i in brief.must_include], []))
