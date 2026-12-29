"""Turn one spoken or typed request into what every call needs, and show it before anyone is called."""
import json
import re
import unicodedata
from dataclasses import replace

from .agent import Brief, Item, Question
from .haggle import heard_as, known_words, usual_for
from . import group
from .lines import CAN_YOU, COME_AND_SEE, HOW_MUCH, LANGUAGES, SOMEONE, covers_text, in_area, line, price_text, together, unsafe
from .lines import A_MONTH_AT_MOST
from .money import has_spelled_amount, numbers, reveals, said, tells_money
from .private import AFFORD, about_money, odd_amount, sentences
from .sounds import same_name, spelled_right
from .switch import EDGE, SCRIPTS, WORD_END, right_language, whole
from .tongues import WHEN

LANGS = {"hi": "hi-IN", "te": "te-IN", "en": "en-IN"}


def _obj(**fields) -> dict:
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


_S = {"type": "string"}
_SAY = dict(hi=_S, te=_S, en=_S)
_N = {"anyOf": [{"type": "integer"}, {"type": "null"}]}


def _list(most: int, items: dict) -> dict:
    return {"type": "array", "maxItems": most, "items": items}


PER = ("job", "month", "day", "visit", "piece")
SCHEMA = _obj(
    refuse={"type": "string", "enum": ["no", "medicine", "emergency", "harmful", "not_a_phone_task"]},
    want=_S, kind={"type": "string", "enum": ["service", "thing"]}, place_type=_S, area=_S, when=_S, who=_S, budget=_N, limit=_N, per={"type": "string", "enum": list(PER)},
    ask_price={"type": "boolean"}, bargain={"type": "boolean"}, about=_S, must=_list(2, _S), to_ask=_list(3, _S), questions=_list(3, _S), basics=_list(2, _obj(label=_S, ask=_S)))
PROMPT = """Someone in India wants an everyday thing done and would normally phone several places to ask. Turn their request, in any language or mix, into a short brief in simple English. Use only what the request says. Never change or guess a fact.
- refuse: "medicine" for any medicine, drug, pharmacy or medical advice; "emergency" for ambulance, blood, hospital beds, fire or police; "harmful" for anything illegal, dangerous, or meant to bother or spy on someone; "not_a_phone_task" if there is nothing to ask a business by phone; otherwise "no".
- want: what they need, as a noun phrase that fits after "someone who needs". Keep every number, size, count and kind they gave: "stitching of 2 blouses", "a 1 kg eggless chocolate cake", "a 2 BHK house shift from Gachibowli to Uppal", "maths tuition for a class 9 girl, 3 days a week", "fridge repair", "repair of 2 ACs" for "2 ACs not cooling". It is said aloud as one short phrase, so leave out the price, the day, the area, what is wrong (that goes in about) and everything you put in must: "a PG room", not "a PG room with food from 5 January".
- kind: "service" if the place does something, "thing" if the place has something (a room, a cake, a hall).
- place_type: who to phone, singular, 1 to 3 words, such as "tailor", "fridge repair shop", "movers", "sofa cleaning service", "PG".
- area: the locality as they named it, in English letters, without the city. For a trip or a move, only the starting place. Empty if they named none.
- when: the day, date or time it is needed: "today", "by Friday", "on 14 January", "for Sunday", "from the 5th". Keep the small word in front. Not how long or how often. Empty if they did not say.
- who: the first name of the person it is for, only if given. Otherwise empty.
- budget: the price in rupees they hope to pay, or null. "15k" is 15000. limit: the most they would pay, only if they gave a second, higher amount, as in "7500, can go to 8000". Otherwise null.
- per: what the price is for. "job" is one total price for everything and is usual, also for a day trip, a cake, a repair, a wedding, a function, a shoot or several of the same thing. "month" for rent, tuition and subscriptions, "day" ONLY for hire charged per day across multiple days (not "a day trip" or "a full day").
- ask_price: true whenever they want to buy, hire, book, rent, repair or get anything done, even if they do not mention money, and whenever they mention any price, fare, fee, rent or total. false only if the whole request is a plain question where price does not matter, such as "is it open at 5 am?" or "just check stock". bargain: false if they say so, if ask_price is false, or if they only want to check stock, opening hours or official fees. Otherwise true.
- about: every other fact from the request a place may be told and that is NOT already in want, when, area or must — including number of people, size, model, colour, occasion, floor, lift, landmark or address part — written as short plain sentence(s) starting with "They" or "Their" (for example: "They are 4 people.", "Their fridge is a Samsung double door.", "It is for a birthday.", "They are on the 3rd floor, no lift."). It may also be what the person does or how they live if the request says so, or what is wrong with a thing ("Their fridge runs but does not cool."). Empty only if every fact from the request is already in want, when, area or must. Never the budget, a phone number, or something to ask the place (that goes in questions).
- must: 0 to 2 things that some places charge extra for and that this person needs: "food" in a PG, "visit charge" for a repair at home, "delivery" of a cake, "packing" for a move, "pickup" for a bike. A part the request says is needed or probably needed belongs here too: "AC not cooling, gas refill probably" gives "gas refill" and "visit charge". A noun of 1 to 3 words. Never the thing itself, its size or its quality.
- to_ask: everything the request tells you to ask or find out from the place, in any language ("ask about X", "X bhi pooch lena", "X adugu", "does X?"), each in 1 to 5 English words, such as "warranty" or "deposit". Empty only if it tells you nothing to ask.
- questions: 0 to 3 short questions to the place, first one for each thing in to_ask, then others that matter. Say "you" to the place. Ask each distinct question only once, even if repeated in to_ask. Stock now and having it now are the same question. Leave out the price, extra charges, anything in must in any words ("do you give meals?" when must has "food"), and whether they can do it, because those are always asked.
- basics: 0 to 2 facts about the customer or the job that such a place would almost surely ask back before giving a price and that the request does NOT already answer. For a PG: "What do they do?". For movers: "Which floors, and is there a lift?". For a cake: "Any message on the cake?". Read the request again: if it already says it, leave it out. Never the budget, a phone number, an exact address or anything private such as health or religion, and never something only the place knows, such as its timings, or the floor or lift of a room it lets. label is 1 to 3 words, ask is one short question to the user."""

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


class TryAgain(NeedMore):
    """A translation came back unusable. `reason` is told to the model on the next try; `trouble` is shown to the user if all tries fail."""

    def __init__(self, reason: str, trouble: str):
        super().__init__(trouble)
        self.reason = reason
        self.trouble = trouble


def _langs(got: dict) -> dict:
    return {code: got[k].strip() for k, code in LANGS.items()}


SCRIPT = {g: f"[{letters}]" for g, letters in SCRIPTS.items()} | {"mr-IN": f"[{SCRIPTS['hi-IN']}]", "en-IN": r"[A-Za-z]"}


def in_script(g: str, text: str, allowed: set[str] | None = None) -> bool:
    return re.search(SCRIPT[g], text) is not None and right_language(text, g, allowed)


def right_script(say: dict, allowed: set[str] | None = None) -> bool:
    """Hindi in Devanagari, Telugu in Telugu, English in neither. English words inside the first two are normal."""
    return all(in_script(g, say[g], allowed) for g in say)


def spoken_mix(say: dict, allowed: set[str] | None = None) -> bool:
    """For a thing's name. "lining" and "PG room" are what people say in Hindi and Telugu too."""
    return all(say.values()) and re.search(SCRIPT["en-IN"], say["en-IN"]) is not None and all(right_language(text, g, allowed, phrase=True) for g, text in say.items())


def _why_bad_lang(text: str, code: str, keep: set[str], phrase: bool = True) -> str:
    from .switch import ONLY_HINDI, ONLY_MARATHI, ROMAN_INDIC, SCRIPTS
    text = text.strip()
    if not text:
        return "is empty"
    own = None if code == "en-IN" else SCRIPTS["hi-IN" if code == "mr-IN" else code]
    for other_code, letters in SCRIPTS.items():
        if letters != own and (m := re.search(f"[{letters}]", text)):
            hint = " (replace Telugu words like నుంచి/వరకు with Hindi से/तक in Devanagari)" if code == "hi-IN" and other_code == "te-IN" else " (replace Hindi words like से/तक with Telugu నుంచి/వరకు in Telugu script)" if code == "te-IN" and other_code == "hi-IN" else ""
            return f"contains {other_code} script character {m[0]!r}{hint}"
    if code == "hi-IN" and (m := ONLY_MARATHI.search(text)):
        return f"uses Marathi word {m[0]!r} instead of Hindi (use Hindi like से, तक, के लिए, का, की, के)"
    if code == "mr-IN" and (m := ONLY_HINDI.search(text)):
        return f"uses Hindi word {m[0]!r} instead of Marathi"
    if m := next((m for m in ROMAN_INDIC.finditer(text) if m[0].lower() not in {w.lower() for w in keep}), None):
        return f"uses Romanised word {m[0]!r} instead of native script"
    return f"is not in valid {LANGUAGES.get(code, code)}"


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
    keep = set(re.findall(r"[A-Za-z]+", f"{who} {area} {got['want']}"))
    if not spoken_mix(_langs(got["want_in"]), keep):
        reasons = [f"{k} ({got['want_in'][k]!r}) {_why_bad_lang(got['want_in'][k], code, keep, phrase=True)}" for k, code in (("hi", "hi-IN"), ("te", "te-IN")) if not got["want_in"][k].strip() or not right_language(got["want_in"][k].strip(), code, keep, phrase=True)]
        raise TryAgain(f"want_in invalid for {got['want']!r}: {'; '.join(reasons) or 'en missing'}. Write hi in Hindi (Devanagari script, NOT Marathi) and te in Telugu script.", "I could not put that into Hindi and Telugu properly. Please say it another way.")
    when_in = _langs(got["when_in"]) if any(got.get("when_in", {}).values()) else {}
    if when_in and (not spoken_mix(when_in, keep) or not _same_time(when_in)):
        if not spoken_mix(when_in, keep):
            reasons = [f"{k} ({when_in[code]!r}) {_why_bad_lang(when_in[code], code, keep, phrase=True)}" for k, code in (("hi", "hi-IN"), ("te", "te-IN")) if not when_in[code] or not right_language(when_in[code], code, keep, phrase=True)]
            reason = f"when_in invalid for {got.get('when', '')!r}: {'; '.join(reasons) or 'en missing'}."
        else:
            reason = f"when_in changed the time preposition (e.g. 'from' vs 'by' vs 'for') compared to {when_in['en-IN']!r}."
        raise TryAgain(reason, "I could not put the day into Hindi and Telugu properly. Please say it another way.")
    area_in = _langs(got["area_in"])
    area_in = {g: name if in_script(g, name, keep) and same_name(area, name) else area for g, name in area_in.items()}      # else as it was typed
    for text in (got["want"], *got["want_in"].values(), *when_in.values(), area, *area_in.values()):
        # one phrase, not a sentence. "a maths book" is fine, "book it" is not
        if re.search(r"[.?!।]", text) or len(text) > 120 or unsafe(re.sub(r"\bbooks?\b(?! (?:it|me|this|now|for))", "", text) or " ", allowed):
            raise TryAgain(f"{text!r} must be one short phrase with no punctuation (no ., ?, !, ।) and no changed numbers.", "I could not put that into words I can safely say on a call. Please say it another way.")
    left_out: list[dict] = []

    def keep_item(label: str, say: dict, question=False, thing=False) -> bool:
        texts = say.values()
        why = WRONG_SCRIPT if len(say) > 1 and not (spoken_mix if thing else right_script)(say, keep) else next((w for t in texts if (w := unsafe(t, allowed, question))), None)
        if why:
            left_out.append(dict(label=label[:40], why=why))
        return why is None

    items, questions, seen = [], [], set()
    for i, x in enumerate(got["must_include"], 1):
        x["label"] = _label(x["label"])
        if x["label"].lower() not in seen and "?" not in x["en"] + x["hi"] + x["te"] and keep_item(x["label"], _langs(x), thing=True):
            seen.add(x["label"].lower())
            items.append(Item(f"item{i}", x["label"], _langs(x), [w for w in x["words"] if len(w) > 1]))
    for q in got["questions"]:
        q["label"] = _label(q["label"])
        if q["label"].lower() not in seen and keep_item(q["label"], _langs(q), True):
            seen.add(q["label"].lower())
            questions.append(Question(q["label"], q["kind"], _langs(q)))
    about = got["about"].strip()
    if about and not keep_item("About you", {"en-IN": about}):
        about = ""
    reason = _langs(got["reason"]) if any(got.get("reason", {}).values()) else {}
    if reason and not keep_item("Why they are a good customer", reason):
        reason = {}
    return Brief(got["want"].strip(), area, budget, got["per"], got["kind"], about, items if got["ask_price"] else [], questions,
                 _langs(got["want_in"]), area_in, got["ask_price"], got["ask_price"] and (got["bargain"] or not NO_BARGAIN.search(request)), got["place_type"].strip() or "place", limit=limit, who=who, reason=reason, when=got.get("when", "").strip(), when_in=when_in), left_out


FROM = re.compile(rf"\b(?:from|since|starting|after|onwards?)\b|{whole('से|के बाद')}|(?:నుంచి|నుండి|తర్వాత|తరువాత){WORD_END}", re.I)
UNTIL = re.compile(rf"\b(?:by|before|until|till|within|to|in|between)\b|{whole('तक|से पहले|के अंदर|में|के बीच')}|లోపు|లోగా|వరకు|ముందు|(?:(?<!{EDGE[:-1]}\u200c\u200d])|(?:వారం|వారాల్?|నెల|నెలల్?|గంట|గంటల్?|రోజు|రోజుల్?|నిమిషం|నిమిషాల్?|సాయంత్రం)[\u200c\u200d]?)లో{WORD_END}|మధ్య", re.I)


def _same_time(when_in: dict) -> bool:
    """"for Sunday" must not become "from Sunday"."""
    own = when_in["en-IN"]
    return not any(FROM.search(t) and not (FROM.search(own) or UNTIL.search(own)) or UNTIL.search(t) and not (UNTIL.search(own) or FROM.search(own)) for g, t in when_in.items() if g != "en-IN")


def _label(text: str) -> str:
    return re.sub(r"^[\d.):\s]+", "", text).strip()[:40]


def _heading(text: str) -> str:
    text = re.sub(r"^(?:an?|the) ", "", text)
    return text[:1].upper() + text[1:]


def _bargain_text(brief: Brief, budget: str) -> str:
    if not brief.bargain:
        return "It will not bargain."
    most = f", never past your target of {budget}" if budget else ""
    several = f"It asks for a lower price each, because there are {brief.count}. " if brief.count else ""
    return several + (f"It first offers well under their price and goes up a little when they come down{most}. It may mention another place's price, only if that place really said it on one of these calls. "
            "If the price will not move, it asks for something extra, or leaves politely.")


def plan(brief: Brief, left_out: list[dict] = ()) -> dict:
    """Exactly what will be said, asked and shared, for the user to approve before any call."""
    langs = list(LANGS.values())

    def fixed(name, **blanks):
        return {g: line(g, name, **{k: v[g] for k, v in blanks.items()}) for g in langs}

    can_you = {g: brief.first_ask.get(g) or CAN_YOU[g][brief.kind] for g in langs}
    want, area = ({g: d.get(g) or plain for g in langs} for d, plain in ((brief.want_in, brief.want), (brief.area_in, brief.area)))
    asks = []
    if brief.ask_price:
        asks.append(dict(label="Price", text=fixed("price", how_much={g: group.asking(g, brief, HOW_MUCH[g][brief.per]) for g in langs}), optional=False))
        inside = [*brief.must_include, *usual_for(brief)]
        if inside:
            names = [i.label for i in inside]
            asks.append(dict(label=_heading(together("en-IN", names)), text=fixed("covers", item={g: together(g, [i.say[g] for i in inside]) for g in langs}), optional=False))
    asks += [dict(label=q.label, text=q.ask, optional=True) for q in brief.questions]
    price = lambda amount: group.price_for_one("en-IN", brief, price_text("en-IN", amount, brief.per))
    budget = price(brief.budget) if brief.budget else ""
    return dict(title=_heading(brief.want) + ("" if brief.area.lower() in brief.want.lower() else f" in {brief.area}"), opening=fixed("open_practice", want=want, in_area={g: in_area(g, area[g], brief.area.lower() not in brief.want.lower()) for g in langs}, can_you=can_you, who={g: brief.who or SOMEONE[g] for g in langs}, when={g: "".join(f", {x}" for x in (group.how_many(g, brief), brief.when_in.get(g)) if x) for g in langs}),
                asks=asks, shares=brief.shared, budget_text=budget, limit_text=price(brief.limit) if brief.limit else "", bargains=brief.bargain, left_out=list(left_out), place_type=brief.place_type,
                bargain_text=_bargain_text(brief, budget), covers_text=covers_text("en-IN", [i.say["en-IN"] for i in brief.must_include], []), count=brief.count, budget=brief.budget, limit=brief.limit)       # with a count these two are for one, like every price in the results


# ---- the same in two steps, so the user can change anything in between ----

PHRASE = """An assistant will phone places in India. Say these details in simple spoken Hindi and Telugu (hi, te), the way people talk, each in that language's own script. Common English words such as "AC", "booking" or "fitting" may stay in English letters. Change nothing and add nothing: keep every number, count and size.
- want_in: translate the text in "want" as one noun phrase, in hi and te, without a word for "a" or "one". Translate exactly that text, all of it, and nothing else: no day, number or count that is not there. Keep it as short as people say it, like "PG room" or "AC repair". For a move or a trip keep both places, spelled in that language's script. IMPORTANT: Even for cities in Telangana/Andhra (like Hyderabad, Warangal, Kondapur, Gachibowli), hi MUST use Hindi words (से, तक, के लिए) in Devanagari script — never Telugu words like నుంచి or వరకు. te MUST use Telugu words (నుంచి, వరకు, కోసం) in Telugu script — never Hindi words like से or तक. Never a full sentence.
- when_in: the text in "when", in hi and te, as people add it after a sentence: "from 5 January" is "5 January से" and "5 January నుంచి", "by Friday" is "शुक्रवार तक" and "శుక్రవారం లోపు", "today" is "आज" and "ఈరోజు", "for Sunday" is "Sunday के लिए" and "Sunday కి". Only the day or time, no verb. Empty if "when" is empty.
- area_in: only the area's name, spelled in Devanagari for hi and in Telugu script for te. Spell the sounds of the name you are given.
- must: the same things in the same order. hi and te are the noun alone, as people say it on the phone. Never a literal translation: keep the English word where that is what they say, like "visit charge", "lining" or "packing". words are up to 4 other ways people say it in any of the three languages.
- questions: the same questions in the same order, each as one short polite spoken question to the place, ending in a question mark. hi is Hindi in Devanagari letters and te is Telugu in Telugu letters, so the two are never the same sentence. Ask it the way people do: "What are the night timings?" is "रात को कितने बजे तक आ सकते हैं?" and "రాత్రి ఎన్ని గంటల లోపు రావాలి?". kind is "amount" if the answer is a sum of money, "yes_no" or "text". label: 1 to 3 plain English words that name what is asked, never a question, like "Night curfew" for "By what time do I have to be back at night?"."""
# No field for what we know already: the model leaves it out, and then writes blanks until it is cut off
PHRASES = _obj(want_in=_obj(hi=_S, te=_S), when_in=_obj(hi=_S, te=_S), area_in=_obj(hi=_S, te=_S), must=_list(3, _obj(words=_list(4, _S), hi=_S, te=_S)),
               questions=_list(6, _obj(kind={"type": "string", "enum": ["text", "yes_no", "amount"]}, label=_S, hi=_S, te=_S)))


class WrongScript(Exception):
    """A question came back in the letters of another language. `result` is the brief without it."""

    def __init__(self, result, reason: str = ""):
        super().__init__(reason or "wrong script")
        self.result = result
        self.reason = reason


async def _form(client, prompt: str, text: str, schema: dict, trouble: str, use=lambda got: got, longest: int = 1800, part: bool = False):
    """A form filled in by the model, and what `use` makes of it. Tried again if it comes back broken or cannot be used.
    `part`: the last time, take it with fields missing, as empty text."""
    again = ""
    for temperature in (0, 0.3, 0.6):
        raw = await client.chat([dict(role="system", content=prompt), dict(role="user", content=text + again)], schema=schema, temperature=temperature, max_tokens=longest)
        try:
            if part and temperature == 0.6 and not raw.rstrip().endswith("}"):         # it wrote some fields, then only spaces
                raw = json.dumps({k: "" for k in schema["required"]} | json.loads(raw.rstrip().rstrip(",") + "}"))
            got = json.loads(raw)
            if got.keys() >= set(schema["required"]):
                return use(got)
        except WrongScript as error:
            if temperature == 0.6:                               # say what was left out rather than stop
                return error.result
            why = f" {error.reason}" if error.reason else ""
            again = "\n\nYour last answer had a line in the wrong language or letters, or with a changed number." + why + " " + ("Write every one in the exact language asked for (not a neighbouring language), as a question where it is one." if part else "hi: Hindi (not Marathi), only in Devanagari letters. te: Telugu, only in Telugu letters.")
            continue
        except TryAgain as error:
            trouble = error.trouble
            again = "\n\nYour last answer was rejected: " + error.reason + " Fix that exact problem; keep all numbers, names and dates the same."
            print("words not usable:", len(raw), "characters:", error.reason, flush=True)
            continue
        except NeedMore as error:
            trouble = str(error)
            print("words not usable:", len(raw), "characters", flush=True)
            continue
        except (json.JSONDecodeError, AttributeError):
            pass
        print("a form came back broken:", len(raw), "characters", flush=True)
    raise NeedMore(trouble)


ASKED = re.compile(r"\b(?:price|prices|cost|costs|charges?|fees?|rates?|how much|included?|discount|budget)\b", re.I)
WRONG_SCRIPT = "It was not in the right language."
PRICE_ITSELF = re.compile(r"\W*(?:(?:and )?(?:what|how much)(?:'s| is| are| will| would| do| does)? )?(?:(?:the|your|you|it|be|for|any|there|is|are|current|total|monthly|daily|final|usual|extra|other|additional|a|per|month|day|price|cost|costs|charges?|fees?|rates?|rent|take|much) ?)+(?:(?:of|for|in) (?:the |this |a )?(?:job|work|room|service|pg|total|all|month|this|it|that))?\W*", re.I)          # asked on every call anyway
TO_ASK = re.compile(r"^they (?:also )?(?:want|wants|would like|wish|need|are) (?:also )?(?:to )?(?:ask(?:ing)?(?: about)?|know(?: about)?|enquire about|find out(?: about)?) (.+)", re.I)
ADDRESS = re.compile(r"address|contact|mobile|whatsapp|venue|\bname of\b|\bnames?\?|where exactly|exact(?:ly)? (?:where|location)|phone|number to call|budget|price", re.I)


def _question(topic: str) -> str:
    """"warranty", "is it only for girls" or "if the gate closes", as a question."""
    topic = topic.strip(" .?")
    if re.match(r"(?:is|are|do|does|can|will|would|what|when|where|which|who|how)\b", topic, re.I):
        return topic[0].upper() + topic[1:] + "?"
    return f"Can you tell me {topic}?" if re.match(r"(?:if|whether)\b", topic, re.I) else f"What about {topic}?"


def _bare(want: str, must: list[str], when: str, area: str) -> str:
    """The thing alone. The day, the area and what has to be in the price are said, or asked, in their own place."""
    short = want
    for x in filter(None, (x.strip() for x in must)):
        short = re.sub(rf",? (?:with|including|incl\.?|and|plus) (?:the |a |an )?{re.escape(x)}s?(?=$|,| (?:in|at|near|from|by|on|for|with|and)\b)", "", short, flags=re.I)
    if when:
        bare = re.sub(r"^(?:from|by|on|for|at|before) (?:the )?", "", when, flags=re.I)
        short = re.sub(rf",? (?:(?:from|by|on|for|at|before|starting) (?:the )?)?{re.escape(bare)}(?!\w)", "", short, flags=re.I)
    if area:
        short = re.sub(rf",? (?:in|at|near) {re.escape(area)}(?!\w)", "", short, flags=re.I)
    return short.strip(" ,") or want


def _availability(words: set[str]) -> set[str] | None:
    """Keep the subject and time, but treat stock and having it as the same question."""
    if not words & {"stock", "availabl", "availability", "now", "today", "currently"}:
        return None
    return (words - {"stock", "availabl", "availability", "right", "currently", "now", "check", "if", "whether"}) | {"now"}


def _again(question: str, before: list[str]) -> bool:
    """Is it one of those once more, in nearly the same words? "What about night timing?" and "What are the night timings?" """
    words = _telling(question)
    if (topic := _availability(words)) and any(_availability(_telling(q)) == topic for q in before):
        return True
    return bool(words) and any(len(words & w) > 0.6 * max(len(words), len(w)) for w in map(_telling, before) if w)


TO_SEE_IT = re.compile(r"\b(?:visit(?!ors?|ing)|tour)\b|\b(?:see|look at|show)\s+(?:(?:me|us|them|the|a|your|this|my|around|actual)\s+)*(?:room|place|pg|it|property|flat|house|bed|hostel|space)\b(?!'s)|\b(?:room|place|pg|it|flat|house|bed)\s+be\s+(?:seen|shown)\b", re.I)
NOT_THE_PLACE = re.compile(r"\b(?:photos?|pics?|pictures?|images?|videos?|menu|bills?|agreement|papers|documents?|receipts?|location|map|visit charges?)\b", re.I)

_PEOPLE_FACT = re.compile(r"(?<!\d)(\d{1,2})\s+(?:people|persons?|passengers?|adults?|members?|लोग|మంది)\b", re.I)
_FLOOR_FACT = re.compile(r"\b(?:ground|\d{1,2}(?:st|nd|rd|th))\s+floor\b", re.I)
_LIFT_FACT = re.compile(r"\b(?:no|without|with)\s+lift\b", re.I)
_OCCASION_FACT = re.compile(r"\b(birthday|anniversary|wedding|housewarming|engagement|farewell|baby shower)\b", re.I)


def _missing_facts(request: str, used: str, shared_trip: bool) -> list[str]:
    """Rescue concrete request facts (people on a shared trip, floor, lift, occasion) if the model left them out of want/about."""
    low_used = used.lower()
    out: list[str] = []
    if shared_trip:
        for m in _PEOPLE_FACT.finditer(request):
            n = m[1]
            if not re.search(rf"\b{n}\s+(?:people|persons?|passengers?|adults?|members?)\b", low_used):
                out.append(f"They are {n} people.")
                break
    for m in _FLOOR_FACT.finditer(request):
        phrase = " ".join(m[0].lower().split())
        if phrase not in low_used:
            out.append(f"They are on the {phrase}.")
            break
    if (m := _LIFT_FACT.search(request)) and "lift" not in low_used:
        out.append("There is no lift." if re.search(r"no|without", m[0], re.I) else "There is a lift.")
    if (m := _OCCASION_FACT.search(request)) and m[1].lower() not in low_used:
        word = m[1].lower()
        article = "an" if word[0] in "aeiou" else "a"
        out.append(f"It is for {article} {word}.")
    return out


# Bargaining is off only when the request itself has words about it: the model has switched it off for a plain "around 7500 a month".
NO_BARGAIN = re.compile(r"bargain|negotiat|haggl|discount|\bfixed\b|\b(?:just|only|simply)\b|mol[- ]?(?:bhav|tol|jol)|bhav[- ]?tav|\bberam|\bsirf\b|\bbas\b|"
                        r"मोल|भाव|बार्गेन|सिर्फ|केवल|बस|घासाघीस|బేరం|బేరాలు|మాత్రమే|பேரம்|மட்டும்|ಚೌಕಾಸಿ|ಮಾತ್ರ|വിലപേശ|മാത്രം|দরদাম|দরাদরি|শুধু|ભાવતાલ|ફક્ત|ਮੁੱਲ|ਸਿਰਫ਼?|ମୂଲଚାଲ|କେବଳ", re.I)


ROUTE = re.compile(r"\bfrom (?!(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day|(?:January|February|March|April|May|June|July|August|September|October|November|December)\b)[A-Z][a-z]+(?: [A-Z][a-z]+)? to [A-Z][a-z]+(?: [A-Z][a-z]+)?\b")
PRICE_AGAIN = re.compile(r"(?:what(?:.s| is| are| will be| about)|how much (?:is|will|would|do|does))\s+(?:the |your |it |you )?(?:total|price|cost|fare|rate|rent|charge|(?:monthly |total )?(?:fee|cost|price|rent|charge))s?\b(?!.*\b(?:deposit|joining|extra|separate|cancel\w*|admission|tuition|books?|bus|stairs?|visit|exam|uniform|transport|parking|late)\b)", re.I)
PRICE_WORDS = re.compile(r"\b(?:how much|prices?|cost|fares?|rent|fees?|rates?|charges?|total|quotes?|cheap\w*|kitna|kitne|entha)\b|कितन|दाम|किराया|ఎంత|ధర|₹|\brs\b", re.I)
JUST_CHECK = re.compile(r"\b(?:in stock|stock|(?:are|is) (?:you|they|it) open|open (?:at|on|now|today|till|until)|opening (?:hours|time))\b", re.I)
NO_HAGGLE = re.compile(r"\b(?:no|don.t|do not|without|avoid|skip|never)\s+(?:any )?(?:bargain|negotiat|haggl|discount)", re.I)
WANTS_LESS = re.compile(r"\b(?:bargain\w*|negotiat\w*|haggl\w*|discount|cheaper|lower price|reduce|bring down|best (?:deal|price)|cut the price)\b", re.I)
_MUST_ASK = re.compile(r"\b(?:includ\w*|cover\w*|extra|separate|free|charg\w*|with)\b", re.I)
_ONE_OFF = re.compile(r"\b(?:day\s+trip|round\s+trip|trip|full\s+day|one\s+day|cake|repair\w*|servic\w*|stitch\w*|shift\w*|mov\w*|wedding|function|event|photographer|videographer|hall|banquet|screen|geyser|fridge|laptop|blouse|cooker|charger)\b", re.I)
_BY_THE_DAY = re.compile(r"\b(?:per|each|every)\s+day\b|\bdaily\b|\bfor\s+(?:[2-9]|\d{2,})\s+days\b|\ba\s+day\b(?!\s+(?:trip|out|tour|excursion)\b)", re.I)


def _fixed_per(per: str, text: str) -> str:
    """A trip, cake, repair or event is one total price ('job'), not 'a day'."""
    if per == "day" and _ONE_OFF.search(text) and not _BY_THE_DAY.search(text):
        return "job"
    return per


def _merge_must_questions(questions: list[str], must: list[str], want: str) -> tuple[list[str], list[str], str]:
    """Merge questions that ask whether a must-have item is included into must/want so the caller never argues twice."""
    if not must:
        return questions, must, want
    m_words = _telling(" ".join(must))
    out_q: list[str] = []
    out_m = list(must)
    for q in questions:
        q_words = _telling(q)
        if q_words & m_words and _MUST_ASK.search(q):
            if "return" in q_words and not ({"return", "back", "round"} & _telling(want + " " + " ".join(out_m))):
                if len(out_m) < 2:
                    out_m.append("return")
                else:
                    want = f"{want} and back"
            continue
        out_q.append(q)
    return out_q, out_m, want


def _asks_price(request: str, budget: int | None, asked: bool) -> bool:
    """A budget or a word about money means the price matters, whatever the model made of it."""
    return bool(asked or budget or PRICE_WORDS.search(request))


def _bargain(request: str, budget: int | None, asked: bool) -> bool:
    if NO_HAGGLE.search(request):
        return False
    if WANTS_LESS.search(request):
        return True
    if not budget and JUST_CHECK.search(request):
        return False
    return asked or not NO_BARGAIN.search(request)


async def draft(client, request: str) -> dict:
    """What the model made of a request, for the user to change."""
    request = clean(request, keep="\u200c\u200d").strip()
    if about_medicine(request):
        raise NeedMore(REFUSALS["medicine"])
    got = await _form(client, PROMPT, request, SCHEMA, "I could not make sense of that. Please say it another way.")
    if got["refuse"] != "no":
        raise NeedMore(REFUSALS[got["refuse"]])
    if not got["want"].strip():
        raise NeedMore(REFUSALS["not_a_phone_task"])
    known, spelled = numbers(request) | {n * 1000 for n in numbers(request) if n < 1000 and re.search(rf"(?<!\d){n} ?k\b", request, re.I)}, has_spelled_amount(request)
    if re.fullmatch(r"(?:(?:a|an|per|each|every) (?:month|day|week|visit)|(?:month|dai|week)ly)?", got["when"].strip(" ."), re.I):
        got["when"] = ""                                        # "8000 a month" says what the price is for, not when it is needed
    got["about"] = " ".join(s for s in sentences(got["about"]) if not re.search(r"\b(?:for|of) (?:\w+ of )?us\b", s, re.I))
    got["ask_price"] = _asks_price(request, got["budget"], got["ask_price"])
    budget, limit = (n if n and n > 0 and (n in known or spelled) else None for n in (got["budget"], got["limit"]))          # else it made one up
    if not budget and got["ask_price"] and len(told := set(re.findall(r"(?:₹|\brs\.?|\baround|\babout|\bunder|\bbudget|\bup ?to|\bmax)\s*₹?\s*(\d[\d,]*\d)(?![\d,]*\s*(?:%|km|kg|days?|pm|am)\b)", request, re.I))) == 1:
        budget = next((n for n in [int(told.pop().replace(",", ""))] if n >= 50), None)      # it said so, and the model left it out
    who = got["who"].strip()
    said_, covered_ = _telling(request + " " + got["want"]), _telling(" ".join([got["want"], got["when"], got["area"], *got["must"], "service available availability possible provide do have can come open", "include" * (len(got["must"]) > 0)]))

    def new(question: str, known_words: set) -> bool:
        """Does it ask for anything that is not in there already?"""
        words = _telling(question)
        return len(words - known_words) > 0.34 * len(words)
    if not got["ask_price"]:
        covered_ = set()
    about = "" if ASKED.search(got["about"]) or re.search(r"bargain", got["about"], re.I) or not new(re.sub(r"\b(?:They|need|want|would|like)\b", "", got["about"]), covered_) else got["about"].strip()
    about = " ".join(s for s in sentences(about) if not about_money(s, limit))
    for s in sentences(about):                                  # "They want to ask about warranty" is for the place to answer, not for us to tell
        if m := TO_ASK.search(s):
            about = about.replace(s, "").strip()
            if new(m[1], _telling(" ".join(got["questions"])) | covered_):
                got["questions"] = [*got["questions"][:2], _question(m[1])]
    for x in got["to_ask"]:                                     # what the request itself says to ask is never lost
        if x.strip() and not _again(x, got["questions"]) and not PRICE_ITSELF.fullmatch(x) and new(x, _telling(" ".join(got["questions"])) | covered_):
            got["questions"] = [_question(x), *got["questions"]][:3]
    if limit and budget and limit > budget:                     # never suggest a detail that gives the private limit away
        for key in ("must", "questions"):
            got[key] = [x for x in got[key] if not reveals(x, limit)]
    count = group.counted(request) if got["ask_price"] else None
    for_all, budget, limit = group.own_prices(request, got["per"], count, budget, limit) if count else (False, budget, limit)
    one = ""
    if count and not group.ENABLED:             # it asks for one, and the page says so
        if budget and for_all is None:
            budget = limit = None
            one = f"The calls ask the price for one, not for all {count}. Add your price for one."
        else:
            budget, limit = (v and max(1, v // count) if for_all else v for v in (budget, limit))
            one = f"The calls ask the price for one, not for all {count}."
        got["want"] = group.only_one(got["want"].strip(), count)
        about = " ".join(s for s in sentences(about) if not group.names_several(s)).strip()
        count, for_all = None, None
    got["per"] = _fixed_per(got["per"], request)
    if got["ask_price"]:                                        # the price is asked anyway
        got["questions"] = [q for q in got["questions"] if not PRICE_AGAIN.match(q.strip())]
        got["questions"], got["must"], got["want"] = _merge_must_questions(got["questions"], got["must"], got["want"])
    questions = [q.strip()[:120] for i, q in enumerate(got["questions"]) if not _again(q, got["questions"][:i]) and q.strip() and not (got["ask_price"] and PRICE_ITSELF.fullmatch(q))
                 and (new(q, covered_) or _availability(_telling(q)) == {"now"})]
    if got["ask_price"] and got["per"] == "month" and got["kind"] == "thing" and not any(TO_SEE_IT.search(q) and not NOT_THE_PLACE.search(q) for q in questions):
        questions.append(COME_AND_SEE["en-IN"])
    if count:
        got["want"] = group.without_people(got["want"].strip(), count)
    used_for_about = " ".join([got["want"], got["when"], got["area"], about, *got["must"]])
    if missing := _missing_facts(request, used_for_about, bool(group.ONE_FOR_ALL.search(request))):
        about = " ".join(x for x in (about, *missing) if x).strip()
        said_ |= _telling(" ".join(missing))
    names = {word.casefold(): word for word in re.findall(r"[^\W\d_]+", request) if word[:1].isupper()}
    want = _bare(got["want"].strip(), got["must"], got["when"].strip(), got["area"].strip())
    want = re.sub(r"[^\W\d_]+", lambda m: names.get(m[0].casefold(), m[0]), want)
    if (route := ROUTE.search(request)) and not re.search(r"\bto\b", want):               # movers must hear where it goes
        want = f"{want} {route[0]}"
    return dict(
        count=count, for_one=one, budget_for_all=for_all, want=_heading(want)[:120], kind=got["kind"], place_type=got["place_type"].strip()[:120], area=got["area"].strip()[:80], when=got["when"].strip()[:120],
        who=who if re.fullmatch(r"[^\W\d_]{2,20}", who) and who.lower() in request.lower() else "", budget=budget, limit=limit if budget and limit and limit > budget else None, per=got["per"],
        ask_price=got["ask_price"], bargain=got["ask_price"] and _bargain(request, budget, got["bargain"]), about=about[:200],
        must=[_label(x) for x in got["must"] if x.strip()] if got["ask_price"] else [], questions=questions,
        basics=[dict(label=_label(b["label"]), ask=b["ask"].strip()[:200], answer="") for b in got["basics"] if b["ask"].strip() and not ADDRESS.search(b["ask"] + " " + b["label"]) and new(b["ask"], said_)])


async def finish(client, details: dict) -> tuple[Brief, list[dict]]:
    """The brief, from the details as the user left them, and what was left out of it with the reason."""
    d = details | {k: clean(details[k], keep="\u200c\u200d").strip() for k in ("want", "place_type", "area", "when", "who", "about")}
    d["questions"] = [q for i, q in enumerate(d["questions"]) if not _again(q, d["questions"][:i])]
    if d["ask_price"]:
        d["questions"] = [q for q in d["questions"] if not PRICE_AGAIN.match(q.strip()) and not PRICE_ITSELF.fullmatch(q)]
        d["questions"], d["must"], d["want"] = _merge_must_questions(d["questions"], d["must"], d["want"])
    basics = [dict(b, answer=clean(b["answer"], keep="\u200c\u200d").strip()) for b in d["basics"]]
    texts = [d["want"], d["place_type"], d["when"], d["about"], *d["must"], *d["questions"], *(b["answer"] for b in basics)]
    if about_medicine(" . ".join(texts)):
        raise NeedMore(REFUSALS["medicine"])
    for field, ask in (("want", "Say what you need."), ("area", "Say which area to call in.")):
        if not d[field]:
            raise NeedMore(ask)
    if d["limit"] and not d["budget"]:
        raise NeedMore("Give a target price too, below your upper limit.")
    if d["limit"] and d["limit"] <= d["budget"]:
        raise NeedMore("Your upper limit has to be more than your target price.")
    limits = [d["limit"]] if d["limit"] else []                 # every way the private one could be written
    if not group.ENABLED:
        d |= dict(count=None, budget_for_all=None)
    if count := d.get("count") if d["ask_price"] else None:
        if not 2 <= count <= group.MOST:
            raise NeedMore(f"It can ask for 2 to {group.MOST} at a time.")
        if d["budget"] and d.get("budget_for_all") is None:
            raise NeedMore(f"Say if your price is for each or for all {count}.")
        if d.get("budget_for_all"):                               # on the calls every amount is for one
            d |= {k: d[k] and max(1, d[k] // count) for k in ("budget", "limit")}
        d["want"] = group.without_people(d["want"], count)
        limits += [n for n in (d["limit"], (d["limit"] or 0) * count) if n and n not in limits]
    told, removed = await _sayable(client, d, basics)
    texts = [d["want"], d["place_type"], d["when"], *d["must"], *d["questions"], *told]
    if where := next((t for t in (*texts, d["area"], d["who"], *(b["label"] for b in basics)) if limits and (any(reveals(t, n) for n in limits) or tells_money(t) or AFFORD.search(t) and t in (d["want"], d["when"]))), None):
        raise NeedMore(f"Your upper limit is private, but it is written in “{where[:60]}”. Take it out there first.")
    if token := next((x for t in (*texts, d["area"], *(b["label"] for b in basics)) for n in limits or [None] if (x := odd_amount(t, n))), None):
        raise NeedMore(f"“{token}” could be read as an amount near your private upper limit. Please write it another way.")
    ask = dict(want=_small(d["want"])) | {k: d[k] for k in ("when", "area", "must", "questions")}
    return await _form(client, PHRASE, json.dumps(ask, ensure_ascii=False), PHRASES, "I could not put that into Hindi and Telugu. Please say it more simply.", lambda new: _brief(d, told, removed, texts, new))


async def _sayable(client, d: dict, basics: list[dict]) -> tuple[list[str], list[dict]]:
    """What the user wrote about themselves, without a single sentence about money, and each one that was taken out."""
    kept, removed = [], []
    for label, text in [("About you", d["about"]), *((b["label"], b["answer"]) for b in basics)]:
        for s in sentences(text):
            if d["limit"] and re.search(r"[^\W\d_]", re.sub(r"[A-Za-z\u00c0-\u024f]", "", s)):
                removed.append((label, s, "It can be checked for your private upper limit only in English."))
                continue
            (removed if about_money(s, d["limit"]) or label != "About you" and about_money(label, d["limit"]) else kept).append((label, s))
    if kept:                                                   # and one look by a model, for money without any of the words we know
        try:
            got = await client.decide({f"sentence {i}": s for i, (_, s) in enumerate(kept)}, {f"s{i}": {
                "type": "choice", "instructions": f"What is sentence {i} about?",
                "criteria": {"money": "What someone can pay, spend or afford, how well off they are, or any price, sum or budget, even as a hint", "other": "Something else"}} for i in range(len(kept))})
            money = [got[f"s{i}"]["probabilities"]["money"] > 0.3 for i in range(len(kept))]
        except (KeyError, TypeError, RuntimeError):
            money = [bool(d["limit"])] * len(kept)             # could not be checked: only a problem if there is something to keep private
        removed += [k for k, m in zip(kept, money) if m]
        kept = [k for k, m in zip(kept, money) if not m]
    told = []
    for label in dict.fromkeys(k for k, _ in kept):
        text = " ".join(s for k, s in kept if k == label)
        told.append(text.rstrip(".") + "." if label == "About you" else f"{label}: {text.rstrip('.')}.")
    return told, [dict(label=label, why=why[0] if why else "Nothing about money is told on a call. Prices go in the price boxes.", text=text) for label, text, *why in removed]


DAY = re.compile(r"(from|by|for|on) (?:the )?((?:\d{1,2}(?:st|nd|rd|th)?|(?:mon|tues|wednes|thurs|fri|satur|sun)day|january|february|march|april|may|june|july|august|september|october|november|december)(?: (?:january|february|march|april|may|june|july|august|september|october|november|december))?)", re.I)


def _day(lang: str, when: str) -> str | None:
    """"from 5 January" and the like in a newer language, without asking the model."""
    if when.lower() == "today":
        return WHEN[lang]["today"] if lang in WHEN else None
    m = DAY.fullmatch(when)
    return WHEN[lang][m[1].lower().replace("on", "for")].format(m[2]) if m and lang in WHEN else None


# The days people name most, in our own words. A model turned "tomorrow" into "from tomorrow" every time
PLAIN_DAYS = {"today": ("आज", "ఈరోజు"), "tomorrow": ("कल", "రేపు"), "day after tomorrow": ("परसों", "ఎల్లుండి"), "tonight": ("आज रात", "ఈరోజు రాత్రి"), "this week": ("इसी हफ़्ते", "ఈ వారం"), "next week": ("अगले हफ़्ते", "వచ్చే వారం"),
              "this weekend": ("इसी weekend", "ఈ weekend"), "this evening": ("आज शाम", "ఈరోజు సాయంత్రం"), "tomorrow morning": ("कल सुबह", "రేపు ఉదయం"), "tomorrow evening": ("कल शाम", "రేపు సాయంత్రం"), "tomorrow afternoon": ("कल दोपहर", "రేపు మధ్యాహ్నం")}
ADDED_FROM = re.compile(r"\s*(?:से|నుంచి|నుండి)$")


def _when(own: str, k: str, text: str) -> str:
    """In Hindi or Telugu. A "from" that the user did not say is taken off again."""
    if days := PLAIN_DAYS.get(re.sub(r"^(?:the )", "", own.strip(" .").lower())):
        return days[k == "te"]
    return ADDED_FROM.sub("", text) or text if not (FROM.search(own) or UNTIL.search(own)) else text


def _one_script(text: str, lang: str) -> str:
    """The model sometimes begins a Telugu word in Hindi letters. The letters of both sit in the same order."""
    own, other = (0x0c00, 0x0900) if lang == "te" else (0x0900, 0x0c00)
    if not any(own <= ord(c) < own + 0x80 for c in text):
        return text
    return "".join("" if c == "\u093c" else chr(ord(c) - other + own) if other <= ord(c) < other + 0x80 and c not in "।॥" else c for c in text)


def _small(want: str) -> str:
    """As in the middle of a sentence."""
    if re.match(r"(?:A|An|The|Stitching|Repair|Cleaning|Shifting|Moving|Delivery|Installation|Rental|Service)\b", want):
        return want[:1].lower() + want[1:]
    return want


ONE = re.compile(r"\b(?:room|bed|flat|house|hall|cake|car|bike|cab|van|table|tent)\b", re.I)          # "looking for a PG room"
NO_ARTICLE = re.compile(r"(?:an?|the|some|any|their|one)\b|\d+ (?!kg|kilo|litre|bhk|seater)|.*\b(?:repair|cleaning|shift|shifting|rental|wash|painting|service|decoration)\b", re.I)


def _expecting(q: Question, per: str) -> Question:
    """A deposit is asked about as someone who knows what is usual. What they say counts, never what we expected."""
    if per != "month" or not re.search(r"\bdeposit\b", q.ask["en-IN"], re.I) or not re.match(r"(?:how much|what)\b", q.ask["en-IN"], re.I) or re.search(r"\b(?:when|back|return|refund\w*|month)\b", q.ask["en-IN"], re.I):
        return q
    return replace(q, ask={g: f"{text} {A_MONTH_AT_MOST[g]}" for g, text in q.ask.items()})


def _brief(d: dict, told: list[str], removed: list[dict], texts: list[str], new: dict) -> tuple[Brief, list[dict]]:
    if (n := d.get("count")) and d["ask_price"] and n in numbers(d["want"]) and any(n not in said(new["want_in"][k]) for k in ("hi", "te")):
        d = d | dict(want=group.without_count(d["want"], n) or d["want"])       # a translation lost the number: it is said by itself, in our words
        new["want_in"] = {k: group.without_count(v, n) or v for k, v in new["want_in"].items()}
    want = re.sub(r"\bmy\b", "their", _small(d["want"]), flags=re.I)         # it speaks for someone else
    if 1 not in numbers(want):                # "1 washing machine" for "a washing machine"
        new["want_in"] = {k: re.sub(r"(?<!\S)1 (?=\S)", "", v) for k, v in new["want_in"].items()}
    new["want_in"]["en"] = f"{'an' if want[0] in 'aeiou' else 'a'} {want}" if ONE.search(want) and not NO_ARTICLE.match(want) else want
    apart = d["when"] and d["when"].lower() not in want.lower()        # the day has its own place in the sentence
    new["when_in"] = {k: _when(d["when"], k, v.strip(" .।,")) for k, v in new["when_in"].items()} | {"en": d["when"]} if apart else dict(hi="", te="", en="")
    for part in ("want_in", "when_in"):
        new[part] |= {k: _one_script(new[part][k], k) for k in ("hi", "te")}
    new["area_in"]["en"] = d["area"]
    for key in ("must", "questions"):
        new[key] = new[key][:len(d[key])]                    # it sometimes adds things nobody asked for
    if len(new["must"]) != len(d["must"]):                       # it put two into one: then each is said as people here know it, or in English
        new["must"] = [dict(words=[], hi=label, te=label) for label in d["must"]]
    for x, label in zip(new["must"], d["must"]):
        x["en"] = known_words(label).get("en-IN", label)
        x["words"] = [*(x.get("words") or []), *heard_as(label)]
        for k, g in (("hi", "hi-IN"), ("te", "te-IN")):
            x[k] = known_words(label).get(g, x[k])
            if not spoken_mix({g: x[k], "en-IN": label}):    # in the wrong script: people know the English word too
                x[k] = label
    for part, field in (("want_in", "want"), *([("when_in", "when")] if apart else [])):
        own = d[field]
        ours = _telling(own)
        for k in ("hi", "te"):
            text = new[part][k]
            lang_name = "Hindi (Devanagari)" if k == "hi" else "Telugu (Telugu script)"
            if not text:
                raise TryAgain(f"{part}.{k} is empty. Translate {own!r} into {lang_name}.", "I could not put that into Hindi and Telugu correctly. Please say it more simply.")
            strange = sorted({w for w in _telling(" ".join(re.findall(r"(?<![\dA-Za-z])[A-Za-z]+", text))) if not any(w[:4] == o[:4] for o in ours)})
            if strange:
                raise TryAgain(f"{part}.{k} ({text!r}) used unexpected English word(s) {strange} not in {own!r}. Write them in {lang_name} script or keep only words from {own!r}.", "I could not put that into Hindi and Telugu correctly. Please say it more simply.")
            extra_nums = sorted(numbers(text) - numbers(own))
            if extra_nums:
                raise TryAgain(f"{part}.{k} ({text!r}) added number(s) {extra_nums} that are not in {own!r}. Do not add numbers (for example, do not write '1 दिन' for 'a day').", "I could not put that into Hindi and Telugu correctly. Please say it more simply.")
            missing_nums = sorted(numbers(own) - said(text))
            if missing_nums:
                raise TryAgain(f"{part}.{k} ({text!r}) dropped number(s) {missing_nums} from {own!r}. Keep every number from {own!r}.", "I could not put that into Hindi and Telugu correctly. Please say it more simply.")
    dropped_questions = []
    if len(new["questions"]) < len(d["questions"]):
        for own in d["questions"][len(new["questions"]):]:
            dropped_questions.append(dict(label=_short(own), why="It could not be put into Hindi and Telugu."))
    for q, own in zip(new["questions"], d["questions"]):
        if own == COME_AND_SEE["en-IN"]:
            q |= dict(kind="text", label="Visit time", hi=COME_AND_SEE["hi-IN"], te=COME_AND_SEE["te-IN"])
    got = new | dict(
        refuse="no", reason={}, want=want, kind=d["kind"], place_type=d["place_type"], area=d["area"], when=d["when"], who=d["who"],
        budget=d["budget"], limit=d["limit"], per=d["per"], ask_price=d["ask_price"], bargain=d["bargain"], about="",
        must_include=[dict(x, label=label) for x, label in zip(new["must"], d["must"])],
        questions=[dict(q, label=_named(q.get("label"), own), en=own if own.endswith("?") else own + "?") for q, own in zip(new["questions"], d["questions"])])
    request = " . ".join([*texts, d["area"], d["who"], str(d["budget"] or ""), str(d["limit"] or "")])
    brief, left_out = from_model(got, request)
    left_out += dropped_questions
    brief = replace(brief, bargain=brief.ask_price and d["bargain"])
    if d.get("count") and brief.ask_price:
        brief = replace(brief, count=d["count"], per="piece" if brief.per == "job" else brief.per)
    safe = []
    for text in told:
        why = unsafe(text, numbers(request) - {d["budget"], d["limit"]})
        if why:
            left_out.append(dict(label="About you", why=why, text=text))
        else:
            safe.append(text)
    left_out += removed
    brief = replace(brief, about=" ".join(safe), questions=[_expecting(q, brief.per) for q in brief.questions])
    spoken = [brief.want, brief.when, brief.area, brief.who, brief.told, *brief.want_in.values(), *brief.when_in.values(), *brief.area_in.values(), *(s for i in brief.must_include for s in i.say.values()), *(s for q in brief.questions for s in q.ask.values())]
    if any(reveals(text, brief.limit) for text in spoken):       # everything that can be said, in all three languages, once more at the end
        raise NeedMore("Your upper limit came up in what would be said on the calls. Please put the details another way.")
    if dropped_questions:
        raise WrongScript((brief, left_out), f"Return all {len(d['questions'])} questions in the exact same order (you returned {len(new['questions'])}).")
    if len(brief.questions) < len(d["questions"]) and any(x["why"] == WRONG_SCRIPT for x in left_out):
        bad_labels = [x["label"] for x in left_out if x["why"] == WRONG_SCRIPT]
        raise WrongScript((brief, left_out), f"Question(s) {bad_labels} were not in valid Hindi (Devanagari) and Telugu (Telugu script).")
    return brief, left_out


IN_ANOTHER = """An assistant is on the phone with a place in India and has to go on in {language}. Say these details in simple spoken {language}, the way people talk on the phone, in {language}'s own script. Common English words such as "AC", "booking" or "PG room" may stay in English letters. Change nothing and add nothing: keep every number, count, size and day.
- want: the text in "want" as one noun phrase, never a sentence, and without a word for "a" or "one". area: only the name of the area, spelled in {language} letters by its sound. when: only that day or time, as people add it after a sentence, in {language}: "from 5 January" and "by Friday" with {language} words for "from" and "by", and the day and month may stay in English letters.
- thing_1, thing_2: that thing as a noun alone.
- question_1, question_2: that question as one short polite spoken question to the place, ending in a question mark.
- first_question: as short as it is. reason: the same, in full. The reason leaves the person out: no name, no "they", no "I"."""


def _brief_allowed(brief: Brief) -> set[str]:
    return set(re.findall(r"[A-Za-z]+", f"{brief.who} {brief.area} {brief.want}"))


def wrong_fields(brief: Brief, lang: str) -> list[str]:
    """Fields in `brief` that are missing or not in `lang`."""
    keep, bad = _brief_allowed(brief), []
    if not right_language(brief.want_in.get(lang, ""), lang, keep, phrase=True):
        bad.append("want")
    if brief.area and lang in brief.area_in and not right_language(brief.area_in[lang], lang, keep, phrase=True):
        bad.append("area")
    if brief.when and (lang not in brief.when_in or not right_language(brief.when_in[lang], lang, keep, phrase=True)):
        bad.append("when")
    if brief.first_ask and lang in brief.first_ask and not in_script(lang, brief.first_ask[lang], keep):
        bad.append("first_question")
    if brief.reason and lang in brief.reason and not in_script(lang, brief.reason[lang], keep):
        bad.append("reason")
    for n, i in enumerate(brief.must_include, 1):
        if not right_language(i.say.get(lang, ""), lang, keep, phrase=True):
            bad.append(f"thing_{n}")
    for n, q in enumerate(brief.questions, 1):
        if not in_script(lang, q.ask.get(lang, ""), keep):
            bad.append(f"question_{n}")
    return bad


def brief_in_language(brief: Brief, lang: str) -> bool:
    """Is every spoken line in `brief` ready for a call in `lang`?"""
    return not wrong_fields(brief, lang)


async def _fix_language(client, brief: Brief, lang: str, bad: list[str]) -> Brief:
    """Ask the model once for only the fields that are missing or in the wrong language, else use a safe fallback."""
    keep = _brief_allowed(brief)
    plain = {"want": brief.want_in.get("en-IN") or brief.need, "area": brief.area,
             "when": brief.when_in.get("en-IN") or brief.when, "first_question": brief.first_ask.get("en-IN", ""),
             "reason": brief.reason.get("en-IN", ""),
             **{f"thing_{n}": i.say.get("en-IN") or i.label for n, i in enumerate(brief.must_include, 1)},
             **{f"question_{n}": q.ask["en-IN"] for n, q in enumerate(brief.questions, 1)}}
    ask = {k: plain[k] for k in bad if plain.get(k)}
    allowed = set().union(*(said(t) | numbers(t) for t in ask.values())) if ask else set()
    got: dict = {}
    if lang != "en-IN" and ask:
        note = "\n\nWrite every field strictly in " + LANGUAGES[lang] + " (never a neighbouring language like Marathi for Hindi or Hindi for Marathi), in its own script."
        try:
            raw = await client.chat(
                [dict(role="system", content=IN_ANOTHER.replace("{language}", LANGUAGES[lang])),
                 dict(role="user", content=json.dumps(ask, ensure_ascii=False) + note)],
                schema=_obj(**{k: _S for k in ask}), temperature=0.3, max_tokens=700)
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                got = {k: v for k, v in parsed.items() if isinstance(v, str)}
        except Exception:
            got = {}

    def fits(text: str, src: str, question: bool = False) -> bool:
        return bool(text.strip()) and in_script(lang, text, keep) and unsafe(text, allowed, question) is None and numbers(src) <= said(text) and not tells_money(text)

    want_in, area_in, when_in = dict(brief.want_in), dict(brief.area_in), dict(brief.when_in)
    first_ask, reason = dict(brief.first_ask), dict(brief.reason)
    if "want" in bad:
        new = got.get("want", "").strip()
        ok = bool(new) and spoken_mix({lang: new, "en-IN": plain["want"]}, keep) and not re.search(r"[.?!।]", new) and numbers(plain["want"]) <= said(new) and numbers(new) <= allowed and unsafe(new, allowed) is None
        want_in[lang] = new if ok else plain["want"]
    if "area" in bad:
        new = got.get("area", "").strip()
        area_in[lang] = new if new and in_script(lang, new, keep) and spelled_right(brief.area, new) else brief.area
    if "when" in bad:
        new = (_day(lang, plain["when"]) or got.get("when", "").strip(" .।,"))
        ok = bool(new) and spoken_mix({lang: new, "en-IN": plain["when"]}, keep) and not (numbers(plain["when"]) - said(new)) and not (numbers(new) - allowed) and unsafe(new, allowed) is None
        when_in[lang] = new if ok else plain["when"]
    if "first_question" in bad:
        new = got.get("first_question", "").strip()
        if fits(new, plain["first_question"], True):
            first_ask[lang] = new
        else:
            first_ask.pop(lang, None)                                    # falls back to fixed CAN_YOU[lang]
    if "reason" in bad:
        new = got.get("reason", "").strip()
        if fits(new, plain["reason"], False):
            reason[lang] = new
        else:
            reason.pop(lang, None)
    items = []
    for n, i in enumerate(brief.must_include, 1):
        key = f"thing_{n}"
        if key in bad:
            new = known_words(i.label).get(lang) or got.get(key, "").strip()
            ok = bool(new) and spoken_mix({lang: new, "en-IN": plain[key]}, keep) and unsafe(new, allowed) is None
            items.append(replace(i, say=i.say | {lang: re.sub("^the ", "", new if ok else plain[key])}))
        else:
            items.append(i)
    questions = []
    for n, q in enumerate(brief.questions, 1):
        key = f"question_{n}"
        if key in bad:
            new = got.get(key, "").strip()
            questions.append(replace(q, ask=q.ask | {lang: new if fits(new, q.ask["en-IN"], True) else q.ask["en-IN"]}))
        else:
            questions.append(q)
    return replace(brief, want_in=want_in, area_in=area_in, when_in=when_in, first_ask=first_ask, reason=reason, must_include=items, questions=questions)


async def in_language(client, brief: Brief, lang: str) -> Brief:
    """The user's own words in one more language, checked like the first ones. What fails a check is said in English, which people know too."""
    bad = wrong_fields(brief, lang)
    if not bad:
        return brief
    if lang in brief.want_in:
        return await _fix_language(client, brief, lang, bad)
    keep = _brief_allowed(brief)
    things, asks = [i.say["en-IN"] for i in brief.must_include], [q.ask["en-IN"] for q in brief.questions]
    ask = dict(want=brief.want_in.get("en-IN") or brief.need, area=brief.area) | {k: v for k, v in (("when", brief.when_in.get("en-IN")), ("first_question", brief.first_ask.get("en-IN")), ("reason", brief.reason.get("en-IN"))) if v} \
        | {f"thing_{n}": x for n, x in enumerate(things, 1)} | {f"question_{n}": x for n, x in enumerate(asks, 1)}
    allowed = set().union(*(said(t) | numbers(t) for t in ask.values()))
    form = _obj(**{k: _S for k in ask})

    def use(got: dict) -> Brief:
        def fits(text: str, plain: str, question=False) -> bool:
            return bool(text.strip()) and in_script(lang, text, keep) and unsafe(text, allowed, question) is None and numbers(plain) <= said(text) and not tells_money(text)
        if not spoken_mix({lang: got["want"], "en-IN": ask["want"]}, keep) or re.search(r"[.?!।]", got["want"]) or not numbers(ask["want"]) <= said(got["want"]) or not numbers(got["want"]) <= allowed:
            raise NeedMore("not usable")
        when = (_day(lang, ask["when"]) or got["when"].strip(" .।,")) if "when" in ask else ""
        in_english = bool(when) and not in_script(lang, when, keep)
        if when and (not spoken_mix({lang: when, "en-IN": ask["when"]}, keep) or numbers(ask["when"]) - said(when) or numbers(when) - allowed or unsafe(when, allowed)):
            when = ask["when"]
        told = {k: got[k].strip() for k in ("first_question", "reason") if k in ask and fits(got[k], ask[k], k != "reason")}
        done = replace(
            brief, want_in=brief.want_in | {lang: got["want"].strip()}, when_in=brief.when_in | ({lang: when or ask["when"]} if "when" in ask else {}), area_in=brief.area_in | {lang: got["area"].strip() if in_script(lang, got["area"], keep) and spelled_right(brief.area, got["area"]) else brief.area},
            first_ask=brief.first_ask | ({lang: told["first_question"]} if "first_question" in told else {}), reason=brief.reason | ({lang: told["reason"]} if "reason" in told else {}),
            must_include=[replace(i, say=i.say | {lang: re.sub("^the ", "", new.strip() if spoken_mix({lang: new, "en-IN": i.say["en-IN"]}, keep) and not unsafe(new, allowed) else i.say["en-IN"])})
                          for n, i in enumerate(brief.must_include, 1) for new in [known_words(i.label).get(lang) or got[f"thing_{n}"]]],
            questions=[replace(q, ask=q.ask | {lang: new.strip() if fits(new, q.ask["en-IN"], True) else q.ask["en-IN"]}) for n, q in enumerate(brief.questions, 1) for new in [got[f"question_{n}"]]])
        if in_english or any(q.ask[lang] == q.ask["en-IN"] for q in done.questions) or len(told) < sum(k in ask for k in ("first_question", "reason")):
            raise WrongScript(done)
        return done
    return await _form(client, IN_ANOTHER.replace("{language}", LANGUAGES[lang]), json.dumps(ask, ensure_ascii=False) + "\n\nFill in every field, down to the last: " + ", ".join(ask), form, f"The details could not be put into {LANGUAGES[lang]}.", use, 700, True)


async def make_brief(client, request: str) -> tuple[Brief, list[dict]]:
    """Both steps at once, taking the draft as it is."""
    return await finish(client, await draft(client, request))


def _telling(text: str) -> set:
    """The words that carry meaning, without plural endings."""
    return {SAME.get(w, w) for w in (re.sub(r"(?<=\w{3})(?:ing|ed|e)$", "", re.sub(r"(?<=\w{3})s$", "", w)) for w in re.findall(r"[^\W_]+", text.lower()) if w not in DULL)}


DULL = "is are do does did can could will would you your the a an it what which how much many i we they them there have has any for of to in at on be this that with about tell me please"
DULL = set(DULL.split())
SAME = dict(meal="food", mess="food", tiffin="food", wifi="internet", bijli="electricity", power="electricity", bill="electricity", mes="food", delivery="deliver", curfew="tim", gate="tim", clos="tim", security="deposit", refundabl="deposit", advanc="deposit")


def _named(label: str | None, question: str) -> str:
    """The model's own label if it is one: short, plain, and about the question."""
    words_ = re.sub(r"(?<=\w) (?:amount|details?|info|information)$", "", (label or "").strip(" .?"), flags=re.I).split()
    fine = 1 <= len(words_) <= 3 and re.fullmatch(r"[A-Za-z][A-Za-z '/-]{1,29}", " ".join(words_)) and not re.match(r"(?:how|what|when|where|who|is|are|do|does|can|will)\b", words_[0], re.I)
    return _heading(" ".join(words_)) if fine else _short(question)


def _short(question: str) -> str:
    """A label for a question."""
    words_ = [w for w in re.findall(r"[^\W_]+", question) if w.lower() not in DULL]
    return _heading(" ".join(words_[:3]))[:40] or "Question"
