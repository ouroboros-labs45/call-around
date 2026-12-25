"""Turn one spoken or typed request into what every call needs, and show it before anyone is called."""
import json
import re
import unicodedata
from dataclasses import replace

from .agent import Brief, Item, Question
from .lines import CAN_YOU, HOW_MUCH, SOMEONE, covers_text, line, price_text, together, unsafe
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
    limit={"anyOf": [{"type": "integer"}, {"type": "null"}]}, who=_S, when=_S, reason=_obj(**_SAY),
    ask_price={"type": "boolean"}, bargain={"type": "boolean"}, about=_S,
    must_include={"type": "array", "maxItems": 3, "items": _obj(label=_S, words={"type": "array", "items": _S, "maxItems": 6}, **_SAY)},
    questions={"type": "array", "maxItems": 3, "items": _obj(label=_S, kind={"type": "string", "enum": ["text", "yes_no", "amount"]}, **_SAY)},
    basics={"type": "array", "maxItems": 3, "items": _obj(label=_S, ask=_S)},
)
PROMPT = """Someone in India wants an everyday thing done and would normally phone several places to ask. Turn their request into a brief for an assistant who will make those calls. Use only what the request says.
hi, te and en always mean: the same words in simple spoken Hindi, Telugu and English, in that language's own script.
- refuse: "medicine" for any medicine, drug, pharmacy or medical advice; "emergency" for ambulance, blood, hospital beds, fire or police; "harmful" for anything illegal, dangerous, or meant to bother or spy on someone; "not_a_phone_task" if there is nothing to ask a business by phone; otherwise "no".
- want: what they need, as a short English noun phrase that fits after "someone who needs", such as "a washing machine repair at home". Leave out the day, the budget and the area. want_in: the same, and here do include the day or date if there is one.
- when: the day, date or time it is needed, in short English, such as "today after 4 pm" or "from 5 January". Empty if the request does not say.
- kind: "service" if the place does something, "thing" if the place has something (a room, a cake, a hall).
- place_type: who to phone, singular, such as "laundry" or "PG".
- area: the place, in English letters, short. For a trip, only the starting place. area_in: the same name in each script. Empty if none is given.
- budget: the price they hope to pay in rupees, or null. limit: the most they would pay, only if they gave a second, higher amount, as in "7500, can go to 8000". Otherwise null.
- who: the first name of the person it is for, if the request gives one. Otherwise empty.
- reason: one short spoken sentence saying why a place should want this customer, only from what the request says: a long stay, a flexible date, several items. Call them by name or "they". No price, no promise. Empty if the request gives no such reason.
- per: "job" for one total price, which is usual. "month" for rent and subscriptions, "day" for hire by the day, "piece" only when buying several of the same thing.
- ask_price: false only if price does not matter to the request. bargain: true if people normally bargain over this and the request does not say otherwise.
- about: what the places may be told about this person, one short English sentence starting with "They". Never the budget, a name, a phone number or an exact address. Empty if nothing.
- must_include: 0 to 2 things that some places charge extra for and that this person needs: food in a PG, the visit charge for a repair, delivery of a cake, driver and toll for a hired van. Never the thing itself, its size or its quality. label is 1 to 3 plain English words such as "visit charge". hi, te, en are that noun alone, never a question. words are other ways people say it in any of the three languages.
- questions: 0 to 3 more things worth asking, first those in the request. Leave out the price, other charges, anything in must_include, and whether they can do it at all, because those are always asked. Never ask for a booking, a discount or an advance. label is 1 to 3 English words such as "Warranty". hi, te, en are one short polite spoken question to the place, saying "you" to them, ending in a question mark.
- basics: 0 to 3 facts about the customer or the job that such a place would almost surely ask back before giving a price, and that the request does not already say: for a PG "What do they do?" and "Is it for a man or a woman?", for movers "Which floors, and is there a lift?", for a cake "How many people is it for?". Never the budget, a phone number, an exact address or anything private such as health or religion. label is 1 to 3 English words, ask is one short question to the user in English."""

REFUSALS = {
    "medicine": "It doesn't phone about medicines. A drug name misheard on a call could hurt someone, so please ask a pharmacist or doctor yourself.",
    "emergency": "It doesn't phone about emergencies, blood or hospitals. In an emergency, call 112 now.",
    "harmful": "It can't help with that one.",
    "not_a_phone_task": "Tell me something you would phone a few places about, like a repair, a room or a cake.",
}
# Common names in India. No list is complete: the model is also asked, and the place search never holds pharmacies.
DRUGS = (r"\b(?:ibuprofen|brufen|crocin|dolo|calpol|combiflam|aspirin|ecosprin|disprin|diclofenac|voveran|aceclofenac|nimesulide|tramadol|morphine|codeine|"
         r"augmentin|azithral|azee|cefixime|cephalexin|doxycycline|metronidazole|flagyl|norflox|cetirizine|levocetirizine|montelukast|allegra|avil|benadryl|"
         r"metformin|glimepiride|glycomet|januvia|ozempic|thyronorm|thyroxine|eltroxin|telma|ramipril|enalapril|clopidogrel|warfarin|heparin|lasix|furosemide|"
         r"ranitidine|digene|gelusil|eno|omez|pan ?d|ondansetron|loperamide|ors|electral|prednisolone|dexamethasone|betadine|salbutamol|asthalin|inhalers?|"
         r"alprazolam|clonazepam|sertraline|fluoxetine|gabapentin|pregabalin|sildenafil|viagra|vaccines?|steroids?|drugs?|druggists?|"
         r"\w+(?:cillin|mycin|floxacin|prazole|sartan|vastatin|dipine|olol|azepam|conazole|mectin))\b|")
MEDICINE = re.compile(DRUGS + r"\bmedicines?\b|\bpharmac|\bchemists?\b|medical (?:shop|store)|\bparacetamol\b|\binsulin\b|\bantibiotic|\bcough syrup\b|\btablets\b(?! (?:repair|screen|computer|cover))|\b(?:capsules|injections?)\b|\d\s*mg\b|"
                      r"\bdawa(?:i|yi|iyan)?\b|दवा|मेडिकल|गोलियाँ|इंजेक्शन|మందులు|మెడికల్|ఫార్మసీ|టాబ్లెట్లు|ఇంజెక్షన్", re.I)


def hidden(c: str) -> bool:
    """Characters nobody sees: zero width, text direction, variation selectors."""
    return unicodedata.category(c) == "Cf" or "\ufe00" <= c <= "\ufe0f" or "\U000e0100" <= c <= "\U000e01ef" or c == "\u034f"


def clean(text: str, keep: str = "") -> str:
    """What anyone types or pastes goes through this first. `keep`: joiners that Hindi and Telugu spelling needs."""
    return "".join(c for c in unicodedata.normalize("NFKC", text) if c in keep or not hidden(c))


def about_medicine(text: str) -> bool:
    """Checked against a list of words, also when a name is stuck to a dose or spelled with dots: "Dolo650", "d.o.l.o". It can miss names."""
    text = clean(text)

    def plain(gap: str) -> str:
        """Punctuation turned into `gap`, letters split from digits, and single letters in a row joined."""
        bare = "".join(gap if unicodedata.category(c)[0] in "PS" else c for c in text)
        bare = " ".join(re.sub(r"(?<=[^\W\d_])(?=\d)|(?<=\d)(?=[^\W\d_])", " ", bare).split())
        return re.sub(r"\b([a-z]) (?=[a-z]\b)", r"\1", bare, flags=re.I)

    return any(MEDICINE.search(t) for t in (text, plain(" "), plain("")))


class NeedMore(ValueError):
    pass


async def make_brief(client, request: str) -> tuple[Brief, list[dict]]:
    """The brief, and what we left out of it with the reason."""
    request = clean(request, keep="\u200c\u200d")
    if about_medicine(request):
        raise NeedMore(REFUSALS["medicine"])
    raw = await client.chat([dict(role="system", content=PROMPT), dict(role="user", content=request)], schema=SCHEMA, temperature=0, max_tokens=2500)
    try:
        got = json.loads(raw)
    except json.JSONDecodeError:
        raise NeedMore("I could not make sense of that. Please say it another way.") from None
    return from_model(got, request)


def _langs(got: dict) -> dict:
    return {code: got[k].strip() for k, code in LANGS.items()}


SCRIPT = {"hi-IN": r"[\u0900-\u097f]", "te-IN": r"[\u0c00-\u0c7f]", "en-IN": r"[A-Za-z]"}


def right_script(say: dict) -> bool:
    """Hindi in Devanagari, Telugu in Telugu, English in neither. English words inside the first two are normal."""
    return all(re.search(own, say[g]) and not any(re.search(SCRIPT[o], say[g]) for o in ("hi-IN", "te-IN") if o != g) for g, own in SCRIPT.items())


def from_model(got: dict, request: str) -> tuple[Brief, list[dict]]:
    """Check everything the model wrote. Nothing it wrote is spoken unless it passes."""
    if got["refuse"] != "no":
        raise NeedMore(REFUSALS[got["refuse"]])
    if about_medicine(" ".join([got["want"], got["place_type"], *got["want_in"].values()])):
        raise NeedMore(REFUSALS["medicine"])
    if not got["want"].strip():
        raise NeedMore("What do you need?")
    if not got["area"].strip():
        raise NeedMore("Which area should I call in?")
    budget = got["budget"] if (got["budget"] or 0) > 0 else None
    if budget and budget not in numbers(request) and not has_spelled_amount(request):
        budget = None                                      # it made one up
    limit = got.get("limit")
    if not budget or not limit or limit <= budget or (limit not in numbers(request) and not has_spelled_amount(request)):
        limit = None
    allowed = numbers(request) - {budget, limit}
    who = got.get("who", "").strip()
    if not re.fullmatch(r"[^\W\d_]{2,20}", who) or who.lower() not in request.lower():
        who = ""
    area = got["area"].strip()
    if not right_script(_langs(got["want_in"])):
        raise NeedMore("I could not put that into Hindi and Telugu properly. Please say it another way.")
    area_in = _langs(got["area_in"])
    if not right_script(area_in):
        area_in = dict.fromkeys(LANGS.values(), area)
    for text in (got["want"], *got["want_in"].values(), area, *area_in.values()):
        # one phrase, not a sentence. "a maths book" is fine, "book it" is not
        if re.search(r"[.?!।]", text) or len(text) > 120 or unsafe(re.sub(r"\bbooks?\b(?! (?:it|me|this|now|for))", "", text) or " ", allowed):
            raise NeedMore("I could not put that into words I can safely say on a call. Please say it another way.")
    left_out: list[dict] = []

    def keep(label: str, say: dict, question=False) -> bool:
        texts = say.values()
        why = "It was not in the right language." if len(say) > 1 and not right_script(say) else next((w for t in texts if (w := unsafe(t, allowed, question))), None)
        if why:
            left_out.append(dict(label=label[:40], why=why))
        return why is None

    items, questions, seen = [], [], set()
    for i, x in enumerate(got["must_include"], 1):
        x["label"] = _label(x["label"])
        if x["label"].lower() not in seen and "?" not in x["en"] + x["hi"] + x["te"] and keep(x["label"], _langs(x)):
            seen.add(x["label"].lower())
            items.append(Item(f"item{i}", x["label"], _langs(x), [w for w in x["words"] if len(w) > 1]))
    for q in got["questions"]:
        q["label"] = _label(q["label"])
        if q["label"].lower() not in seen and keep(q["label"], _langs(q), True):
            seen.add(q["label"].lower())
            questions.append(Question(q["label"], q["kind"], _langs(q)))
    about = got["about"].strip()
    if about and not keep("About you", {"en-IN": about}):
        about = ""
    reason = _langs(got["reason"]) if any(got.get("reason", {}).values()) else {}
    if reason and not keep("Why they are a good customer", reason):
        reason = {}
    return Brief(got["want"].strip(), area, budget, got["per"], got["kind"], about, items if got["ask_price"] else [], questions,
                 _langs(got["want_in"]), area_in, got["ask_price"], got["ask_price"] and got["bargain"], got["place_type"].strip() or "place", limit=limit, who=who, reason=reason, when=got.get("when", "").strip()), left_out


def _label(text: str) -> str:
    return re.sub(r"^[\d.):\s]+", "", text).strip()[:40]


def _heading(text: str) -> str:
    text = re.sub(r"^(?:an?|the) ", "", text)
    return text[:1].upper() + text[1:]


def _bargain_text(brief: Brief, budget: str) -> str:
    if not brief.bargain:
        return "It will not bargain."
    tell = f" It may tell them your budget, {budget}." if budget else ""
    return "It will ask for less a few times. It may mention another place's price, only if that place really said it on one of these calls." + tell


def plan(brief: Brief, left_out: list[dict] = ()) -> dict:
    """Exactly what will be said, asked and shared, for the user to approve before any call."""
    langs = list(LANGS.values())

    def fixed(name, **blanks):
        return {g: line(g, name, **{k: v[g] for k, v in blanks.items()}) for g in langs}

    can_you = {g: brief.first_ask.get(g) or CAN_YOU[g][brief.kind] for g in langs}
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
    return dict(title=_heading(brief.want) + ("" if brief.area.lower() in brief.want.lower() else f" in {brief.area}"), opening=fixed("open", want=want, area=area, can_you=can_you, who={g: brief.who or SOMEONE[g] for g in langs}),
                asks=asks, shares=brief.shared, budget_text=budget, limit_text=price_text("en-IN", brief.limit, brief.per) if brief.limit else "", bargains=brief.bargain, left_out=list(left_out), place_type=brief.place_type,
                bargain_text=_bargain_text(brief, budget), covers_text=covers_text("en-IN", [i.say["en-IN"] for i in brief.must_include], []))


# ---- the same in two steps, so the user can change anything in between ----

PER = ("job", "month", "day", "visit", "piece")
REPHRASE = """An assistant will phone places in India. Put these details into simple spoken Hindi, Telugu and English, each in that language's own script. Change nothing and add nothing.
- want_in: what is needed, as a short noun phrase, with the day or date if there is one. No price, no area.
- area_in: the area's name in each script.
- reason: one short spoken sentence saying why a place should want this customer, only from "who", "when" and "about": a long stay, a flexible date, several items. Call them by name or "they". No price, no promise. Empty strings if there is no such reason.
- must_include: the same things in the same order. hi, te, en are the noun alone. words are other ways people say it in any of the three languages.
- questions: the same questions in the same order, as one short polite spoken question to the place, ending in a question mark. kind is "amount" if the answer is a sum of money, "yes_no" or "text"."""
REPHRASED = _obj(**{k: SCHEMA["properties"][k] for k in ("want_in", "area_in", "reason", "must_include", "questions")})


async def draft(client, request: str) -> tuple[dict, dict]:
    """What the model made of a request: everything the user can change, and the raw form to build the brief from."""
    request = clean(request, keep="\u200c\u200d").strip()
    if about_medicine(request):
        raise NeedMore(REFUSALS["medicine"])
    raw = await client.chat([dict(role="system", content=PROMPT), dict(role="user", content=request)], schema=SCHEMA, temperature=0, max_tokens=2500)
    try:
        got = json.loads(raw)
    except json.JSONDecodeError:
        raise NeedMore("I could not make sense of that. Please say it another way.") from None
    if got["refuse"] != "no":
        raise NeedMore(REFUSALS[got["refuse"]])
    if not got["want"].strip():
        raise NeedMore(REFUSALS["not_a_phone_task"])
    known, spelled = numbers(request), has_spelled_amount(request)
    budget, limit = (n if n and n > 0 and (n in known or spelled) else None for n in (got["budget"], got.get("limit")))
    who = got["who"].strip()
    details = dict(
        want=_heading(got["want"].strip()), place_type=got["place_type"].strip(), area=got["area"].strip(), when=got["when"].strip(),
        who=who if who and who.lower() in request.lower() else "", budget=budget, limit=limit if budget and limit and limit > budget else None, per=got["per"],
        ask_price=got["ask_price"], bargain=got["ask_price"] and got["bargain"], about=got["about"].strip(),
        must=[_label(x["label"]) for x in got["must_include"] if x["label"].strip()], questions=[q["en"].strip() for q in got["questions"] if q["en"].strip()],
        basics=[dict(label=_label(b["label"]), ask=b["ask"].strip(), answer="") for b in got["basics"] if b["ask"].strip()])
    return details, got


async def finish(client, details: dict, before: dict, got: dict) -> tuple[Brief, list[dict]]:
    """The brief from the details as the user left them. `before` is what the model first drafted, `got` its raw form."""
    d = details | {k: clean(details[k], keep="\u200c\u200d").strip() for k in ("want", "place_type", "area", "when", "who", "about")}
    texts = [d["want"], d["place_type"], d["when"], d["about"], *d["must"], *d["questions"], *(b["answer"] for b in d["basics"])]
    if about_medicine(" . ".join(texts)):
        raise NeedMore(REFUSALS["medicine"])
    for field, ask in (("want", "Say what you need."), ("area", "Say which area to call in.")):
        if not d[field]:
            raise NeedMore(ask)
    if d["limit"] and not d["budget"]:
        raise NeedMore("Give a target price too, below your upper limit.")
    if d["limit"] and d["limit"] <= d["budget"]:
        raise NeedMore("Your upper limit has to be more than your target price.")
    spoken = ("want", "area", "when", "who", "about", "must", "questions")
    got = dict(got)
    if any(d[k] != before[k] for k in spoken):
        ask = {k: d[k] for k in spoken}
        try:
            new = json.loads(await client.chat([dict(role="system", content=REPHRASE), dict(role="user", content=json.dumps(ask, ensure_ascii=False))], schema=REPHRASED, temperature=0, max_tokens=2000))
        except json.JSONDecodeError:
            raise NeedMore("I could not put that into Hindi and Telugu. Please say it more simply.") from None
        if len(new["must_include"]) != len(d["must"]) or len(new["questions"]) != len(d["questions"]):
            raise NeedMore("I could not put all of that into Hindi and Telugu. Please make the must-haves and questions simpler.")
        for x, label in zip(new["must_include"], d["must"]):
            x["label"] = label
        labels = {q["en"].strip(): q["label"] for q in got["questions"]}
        for q, own in zip(new["questions"], d["questions"]):
            q["label"], q["en"] = labels.get(own) or _short(own), own if own.endswith("?") else own + "?"
        got |= new
    got |= dict(refuse="no", want=d["want"][:1].lower() + d["want"][1:] if not d["want"][:2].isupper() else d["want"], area=d["area"], place_type=d["place_type"], when=d["when"], who=d["who"],
                budget=d["budget"], limit=d["limit"], per=d["per"], ask_price=d["ask_price"], bargain=d["bargain"], about="")
    request = " . ".join([*texts, d["area"], d["who"], str(d["budget"] or ""), str(d["limit"] or "")])
    brief, left_out = from_model(got, request)
    told = []
    for label, text in [("About you", d["about"]), *((b["label"], b["answer"]) for b in d["basics"])]:
        text = clean(text, keep="\u200c\u200d").strip()
        if not text:
            continue
        if why := unsafe(text, numbers(request) - {d["budget"], d["limit"]}):
            left_out.append(dict(label=label, why=why))
        else:
            told.append(text if label == "About you" else f"{label}: {text}.")
    return replace(brief, about=" ".join(told), when=d["when"], place_type=brief.place_type), left_out


def _short(question: str) -> str:
    """A label for a question the user wrote."""
    words = [w for w in re.findall(r"[^\W_]+", question) if w.lower() not in ("is", "are", "do", "does", "can", "you", "the", "a", "an", "it", "what", "how", "much", "will", "i", "they", "there", "your")]
    return _heading(" ".join(words[:3]))[:40] or "Question"
