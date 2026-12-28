"""When a place says one thing first and another later: which of it is a clear clash, and how it is asked about and shown.
The wording stays neutral. People misremember, and we mishear."""
import re

from .haggle import known_words, usual_for
from .lines import together
from .money import numbers, rupees
from .switch import whole

FIRST_ONE = re.compile(r"\b(?:first|earlier|before|previous|old) (?:one|price|amount)\b|\bthe first\b|\bpehle ?wala\b|\bwhat (?:i|we) said (?:first|before|earlier)\b|पहले ?वाल|पहला|మొదటి|ముందు (?:చెప్పిం|అన్న|ద)", re.I)
LATER_ONE = re.compile(r"\b(?:second|later|latest|last|new|now|current|other) (?:one|price|amount)\b|\bthe (?:second|latter|new one)\b|\bnow is right\b|दूसरा|दूसरी|दूसरे|बाद ?वाल|अभी ?वाल|నాకు రెండో|రెండో|రెండవ|తర్వాత|ఇప్పుడు (?:చెప్పిం|అన్న)", re.I)
WRONG = re.compile(r"\b(?:wrong|mistake\w*|incorrect|old|not|isn't|wasn't|never)\b|n't\b|ग़लत|गलत|नहीं (?:है|था|थी)|ఇది కాదు|తప్పు|కాదు|పొరపాటు", re.I)
OPEN = re.compile(r"\?|\b(?:maybe|perhaps|think|not sure|don't know|either)\b|शायद|पता नहीं|తెలియదు|బహుశా", re.I)


def picked(words: str) -> str | None:
    """After "which one is right?": "first", "later", or None if the words do not plainly say so. "The first one was wrong" is no "first"."""
    a, b = FIRST_ONE.search(words), LATER_ONE.search(words)
    if bool(a) == bool(b) or not plain((FIRST_ONE if a else LATER_ONE).sub(" ", words)):
        return None
    return "first" if a else "later"


# All that may stand beside "the first one" or the number itself. With any other word the answer is not plain, and what they said last stays
BESIDE = re.compile(r"\b(?:yes|yeah|no|sorry|okay|ok|it|it's|its|is|was|the|that|that's|this|one|right|correct|fine|only|stands?|holds?|please|sir|madam|i|said|what|told|you|price|amount|rate|deposit|a|and|then|so|just|rupees|rs|wala|sahi|hai|haan|ji|nahi|earlier|included?)\b|"
                    r"सही|ठीक|हाँ|हां|जी|है|था|थी|नहीं|वाला|वाली|वाले|ही|वही|बोला|बताया|वो|रुपये|रुपए|డిపాజిట్|డిపాజిట్|ది|దే|చెప్పిందే|చెప్పింది|అన్నదే|కరెక్ట్|సరైనది|సరే|అండి|అవును|కాదు|లేదు|రూపాయలు|[\W_]+", re.I)
LOWER_ONE = re.compile(r"(?:\W|\b(?:yes|no|sorry|okay|it's|the|is|right)\b)*\b(?:lower|lesser|smaller|cheaper) (?:one|price|amount)\b(?:\W|\b(?:is|right|correct|fine|please)\b)*", re.I)


def plain(rest: str) -> bool:
    if OPEN.search(rest) or re.search(r"\b(?:wasn't|isn't|not)\b|n't\b", rest, re.I):
        return False
    return not BESIDE.sub("", re.sub(r"[\u200c\u200d\u093c]", "", rest)).strip("\u0900\u0901\u0902 ा ी े")


def is_extra(answer: str) -> bool:
    """An answer that says something is paid on top, without a number for it."""
    return _in_it(answer) == "extra" or not numbers(answer) and re.search(r"\b(?:extra|separate(?:ly)?|by (?:the )?meter|as per|not included|units?)\b", answer, re.I) is not None and not re.search(r"\bno (?:extra|separate)\b", answer, re.I)


def taken_back(words: str, name: str) -> bool:
    """"No, there is no maintenance"."""
    names = r"\s+".join(map(re.escape, name.split()))
    return re.search(rf"\b(?:no|without|not any|isn't any|aren't any)\s+(?:(?:extra|other|separate|such|monthly|more|any)\s+)*{names}\b(?!\s+(?:is|are) (?:optional|negotiable))|{whole(names)}(?:\s+(?:charges?|fees?|चार्ज|ఛార్జ్\S*|भी|तो|का|की|कोई|ఏమీ|అంటూ))*\s+(?:(?:नहीं|मत)(?: (?:है|लगता|लगेगा|लगती|लगेगी|लेते|लेंगे|लूँगा|लूंगा|लूँगी|लूंगी|देना|दीजिए|चाहिए|रहेगा|होगा))?(?=\s*(?:$|[.,!?।]))|లేదు|ఉండదు|వద్దు|అక్కర్లేదు|తీసుకో(?:ను|ము|ం)|(?:is|are) not there|isn't there)", words, re.I) is not None


IN_IT = {"hi-IN": {"included": "included", "extra": "extra", "none": "नहीं मिलेगा"}, "te-IN": {"included": "ఇందులోనే", "extra": "విడిగా", "none": "ఉండదు"}, "en-IN": {"included": "included", "extra": "extra", "none": "not included"}}
YES_NO = {"hi-IN": ("हाँ", "नहीं"), "te-IN": ("ఉంది", "లేదు"), "en-IN": ("yes", "no")}
NOTHING = {"hi-IN": "कुछ नहीं", "te-IN": "ఏమీ లేదు", "en-IN": "none"}
CHARGE = {"hi-IN": "extra charge", "te-IN": "extra charge", "en-IN": "extra charges"}


def told(facts, brief) -> dict[str, tuple]:
    """Everything they have said that can change, by name. The price itself is watched where rises are."""
    out = {f"item:{i.id}": (c.state, c.cost, c.percent) for i in brief.must_include if (c := facts.covers.get(i.id)) and c.state}
    out |= {f"usual:{label}": (state, None, None) for label, state in facts.usual.items() if state}
    out |= {f"answer:{q.label}": (facts.answers[q.label],) for q in brief.questions if facts.answers.get(q.label)}
    if facts.charges is not None:
        out["charges"] = tuple((c.name, c.amount, c.per) for c in facts.charges if not c.power)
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


# ---- same-turn contradictions ----

NIGHT_Q = re.compile(r"\b(?:gate|night|curfew)\b", re.I)          # a visit time is nearly always a span: never asked about
OTHER_TIMES = re.compile(r"\b(?:dinner|lunch|breakfast|food|meals?|mess|visit|come and see|open\w*|morning|water|wi-?fi|laundry)\b|खाना|डिनर|नाश्ता|सुबह|खुल|देखने|भोजन|డిన్నర్|భోజనం|టిఫిన్|పొద్దున|ఉదయం|చూడ|తెరు", re.I)
DEPOSIT_WORD = re.compile(r"\b(?:deposit|advance|security(?: deposit)?|token)\b(?!\s+(?:processing|handling|service|agreement|admin)\s+(?:fee|fees|charge|charges))|डिपॉ(?:ज|ज़)िट|डिपोजिट|एडवांस|टोकन|డిపాజిట్|అడ్వాన్స్|టోకెన్", re.I)
RENT_WORD = re.compile(r"\b(?:rent|price|rate|room|monthly|charge|charges|fee|fees|processing|handling|maintenance|bill|electricity|current|water|food|mess)\b|किराय|रेंट|रूम|అద్దె|రెంట్|రూమ్|ధర", re.I)
SELF_CORRECT = re.compile(
    r"\b(?:sorry|actually|i mean|i meant|my mistake|mistake|typo|not really|correction)\b"
    r"|,\s*(?:no|nope|nahi|not)\b"
    r"|\b(?:no|nope),?\s+(?:no,?\s*)?(?:it(?:'s| is)\s+)?(?:₹|rs\.?\s*)?\d"
    r"|\bnot\s+(?:₹|rs\.?\s*)?\d[\d,]*(?:\s*(?:am|pm|a\.m\.?|p\.m\.?|baje))?"
    r"|\b(?:included|free|extra|separate)\s*,\s*(?:no|sorry|actually)\b"
    r"|सॉरी|माफ़|गलती|ग़लती|नहीं\s*नहीं|मतलब|असल\s*में|नहीं,?\s*(?:₹\s*)?\d"
    r"|సారీ|పొరపాటు|కాదు,?\s*(?:₹\s*)?\d|లేదు,?\s*(?:₹\s*)?\d|కాదు\s+కాదు|అంటే",
    re.I,
)
EXCEPTION = re.compile(
    r"\b(?:if|unless|except|only when|inform|permission|prior notice|tell (?:us|me)|let (?:us|me) know|call (?:us|me) (?:first|before)|message (?:us|me)|emergency|request|extend\w*|flexib\w*|adjust\w*|sometimes|occasionally|depends?|depending|subject to)\b"
    r"|अगर|यदि|बोल ?कर|बता ?(?:कर|के|दो|देंगे|दोगे|दें|ओगे|ओ)|परमिशन|इजाज़त|इजाजत|अलावा|सिवा|इमरजेंसी|कभी ?कभी"
    r"|చెబితే|చెప్తే|చెప్పితే|చెప్పి|అడిగితే|పర్మిషన్|అనుమతి|తప్ప|ఎమర్జెన్సీ",
    re.I,
)
WEEKEND = re.compile(
    r"\b(?:weekdays?|weekends?|saturdays?|sundays?|mondays?|tuesdays?|wednesdays?|thursdays?|fridays?|mon\s*[-–]\s*fri|sat\s*[-–]\s*sun|working days?|holidays?|office days?)\b"
    r"|वीकेंड|वीकडे|शनिवार|रविवार|सोमवार|शुक्रवार|छुट्टी|छुट्टियों"
    r"|వీకెండ్|వీక్\s*డే|శనివారం|ఆదివారం|సోమవారం|శుక్రవారం|సెలవు",
    re.I,
)
ROOM_TYPE = re.compile(
    r"\b(?:single|double|triple|four|two|three|1|2|3|4)[ -]?(?:sharing|bed|occupancy|seater|bhk)\b"
    r"|\b(?:single|double|triple|shared|private)\s+(?:room|bed|sharing)\b"
    r"|\b(?:ac|a\.c\.|non[- ]?ac|deluxe|standard|attached|common)\b"
    r"|\b(?:furnished|unfurnished|semi[- ]?furnished)\b"
    r"|सिंगल|डबल|ट्रिपल|शेयरिंग|एसी|नॉन[- ]?एसी"
    r"|సింగిల్|డబుల్|ట్రిపుల్|షేరింగ్|ఏసీ|నాన్[- ]?ఏసీ",
    re.I,
)
CLOCK_TIME = re.compile(
    r"\b(1[0-2]|0?[1-9])(?::([0-5]\d))?\s*(a\.?\s*m\.?|p\.?\s*m\.?|o'?clock|बजे|baje|గంటలకు|గంటల|గంట|gantalu|gantalaku)(?=$|[\s,.;:?!।\"'\-])",
    re.I,
)
CLAUSE_SPLIT = re.compile(r"[.,;!?।\n]+|\b(?:but|and|kaani|aur|lekin|magar)\b|కానీ|కాని|लेकिन|मगर|पर|और", re.I)
AMOUNT_TOKEN = re.compile(r"(?:₹|rs\.?\s*)?(\d{1,3}(?:,\d{2,3})+|\d{3,6})(?![\d,]*(?:\.\d+)?\s*(?:%|percent|km|ft|feet|sq|w|watt|am|pm|a\.m\.?|p\.m\.?))", re.I)
NO_EXTRA_PHRASE = re.compile(r"\b(?:no|not|without)\s+(?:any\s+)?(?:extra|separate|additional)\b|(?:extra|एक्स्ट्रा|अलग|విడిగా|అదనం\S*)\s*(?:नहीं|లేదు|కాదు|ఉండదు)", re.I)
NOT_INC_PHRASE = re.compile(r"\bnot\s+includ\w*\b|(?:included|शामिल|इंक्लूड)\s*(?:नहीं|नही)|(?:కలిపి|ఇందులో)\s*(?:కాదు|లేదు)", re.I)
ITEM_INCLUDED = re.compile(r"\b(?:includ\w*|inclusive|free|no extra(?: charge)?)\b|शामिल|इसी में|इसमें|इंक्लूड|फ्री|కలిపి|ఇందులోనే|ఇందులో|ఫ్రీ", re.I)
ITEM_EXTRA = re.compile(r"\b(?:extra|separate(?:ly)?|additional|charged|not included)\b|अलग|एक्स्ट्रा|ऊपर से|शामिल नहीं|విడిగా|వేరే|ఎక్స్‌ట్రా|ఎక్స్ట్రా|అదనంగా", re.I)
YES_INCLUDED = re.compile(r"\b(?:included|free|in it|in this|same|no extra)\b|शामिल|इसी में|इसमें|इंक्लूड|फ्री|కలిపి|ఇందులోనే|ఇందులో|ఫ్రీ", re.I)
YES_EXTRA = re.compile(r"\b(?:extra|separate(?:ly)?|not included|additional)\b|अलग|एक्स्ट्रा|ऊपर से|విడిగా|వేరే|ఎక్స్‌ట్రా|ఎక్స్ట్రా|అదనంగా", re.I)
UNCLEAR_PICK = re.compile(r"\b(?:both|either|maybe|perhaps|depends?|not sure|don't know|whatever|same|anything)\b|दोनों|शायद|पता नहीं|रెండు|రెండూ|బహుశా|తెలియదు|\?", re.I)


def _is_range(text: str, m1: re.Match, m2: re.Match) -> bool:
    between = text[m1.end():m2.start()]
    before = text[max(0, m1.start() - 16):m1.start()]
    if re.fullmatch(r"\s*(?:to|-|–|—|se|से|నుండి|నుంచి|થી|ते|থেকে|ਤੋਂ|ଠାରୁ)(?:\s+(?:morning|evening|night|सुबह|शाम|रात|दोपहर|ఉదయం|సాయంత్రం|రాత్రి))?\s*", between, re.I):
        return True
    return bool(re.search(r"\b(?:from|between)\s*$", before, re.I) and re.fullmatch(r"\s*(?:to|and|till|until|-|–|—)\s*", between, re.I))


def _norm_time(m: re.Match) -> tuple[tuple, str]:
    h, mins, raw_unit = int(m[1]), int(m[2] or 0), m[3].lower().replace(".", "").replace(" ", "")
    if raw_unit in ("am", "pm"):
        label = f"{h}:{mins:02d} {raw_unit.upper()}" if mins else f"{h} {raw_unit.upper()}"
        return (h, mins, raw_unit), label
    unit = "बजे" if raw_unit in ("बजे", "baje") else "గంటలకు" if ("గంట" in raw_unit or "ganta" in raw_unit) else raw_unit
    label = f"{h}:{mins:02d} {unit}" if mins else f"{h} {unit}"
    return (h, mins, unit), label


def _late(key: tuple, text: str) -> bool:
    """A time someone may have to be back by: 8 PM to 3 AM. "Shuts at 11 PM, opens at 6 AM" is no clash."""
    h, _, unit = key
    if unit == "pm":
        return 8 <= h <= 11
    if unit == "am":
        return h in (12, 1, 2, 3)
    return h in (8, 9, 10, 11, 12, 1, 2, 3)


def _time_clash(*sources: str) -> tuple[str, str] | None:
    """Two conflicting clock times in one reply (never a range, exception, or weekday/weekend split)."""
    for text in sources:
        if not text:
            continue
        matches = list(CLOCK_TIME.finditer(text))
        if len(matches) < 2:
            continue
        distinct: list[tuple[tuple, str, re.Match]] = []
        for m in matches:
            key, label = _norm_time(m)
            if not any(d[0] == key for d in distinct):
                distinct.append((key, label, m))
        if len(distinct) == 2 and all(_late(d[0], text) for d in distinct) and not _is_range(text, distinct[0][2], distinct[1][2]):
            return distinct[0][1], distinct[1][1]
    return None


def _deposit_amounts_in(text: str) -> list[tuple[int, re.Match]]:
    """Amounts tied to deposit/advance/token words, never rent/room/other bills."""
    found: list[tuple[int, re.Match]] = []
    for cm in re.finditer(r"[^.,;!?।\n]+", text):
        clause = cm.group(0)
        if not DEPOSIT_WORD.search(clause):
            continue
        for am in AMOUNT_TOKEN.finditer(clause):
            val = int(am[1].replace(",", ""))
            if val < 100:
                continue
            # Look at the words immediately before/after this number: skip if closer to a rent/bill word
            left = clause[:am.start()]
            right = clause[am.end():am.end() + 35]
            dep_left = [d.end() for d in DEPOSIT_WORD.finditer(left)]
            rent_left = [r.end() for r in RENT_WORD.finditer(left)]
            last_dep = dep_left[-1] if dep_left else -1
            last_rent = rent_left[-1] if rent_left else -1
            if last_rent > last_dep:
                continue
            if RENT_WORD.search(right) and not DEPOSIT_WORD.search(right):
                continue
            if not any(v == val for v, _ in found):
                abs_m = re.match(r".*", clause[am.start():am.end()])
                # Store match relative to original text for _is_range
                found.append((val, am))
    return found


def _deposit_clash(answer: str, words: str, english: str) -> tuple[str, str] | None:
    """Two conflicting deposit amounts in one reply (never rent beside deposit, range, self-correction, or room types)."""
    for source in (words, english):
        if not source:
            continue
        for cm in re.finditer(r"[^.!?\n।]+", source):
            text = cm.group(0)
            dep_list = _deposit_amounts_in(text)
            if len(dep_list) == 2:
                same_clause = dep_list[0][1].string is dep_list[1][1].string
                if same_clause and _is_range(dep_list[0][1].string, dep_list[0][1], dep_list[1][1]):
                    continue
                return f"₹{rupees(dep_list[0][0])}", f"₹{rupees(dep_list[1][0])}"
    # Fallback: check across clauses of the same reply when deposit is mentioned twice in separate sentences
    for source in (words, english):
        if not source:
            continue
        dep_list = _deposit_amounts_in(source)
        if len(dep_list) == 2:
            # Check range using absolute positions
            if dep_list[0][1].string is dep_list[1][1].string and _is_range(dep_list[0][1].string, dep_list[0][1], dep_list[1][1]):
                continue
            return f"₹{rupees(dep_list[0][0])}", f"₹{rupees(dep_list[1][0])}"
    return None


def _item_mentions(item, text: str) -> bool:
    low = text.lower()
    return any(w.lower() in low for w in (*getattr(item, "words", ()), *item.say.values(), item.label) if w)


def _item_clash(item, words: str, english: str) -> bool:
    """Same item called both included and extra in one reply."""
    for text in (words, english):
        if not text:
            continue
        inc = ext = False
        for clause in CLAUSE_SPLIT.split(text):
            if not clause or not _item_mentions(item, clause):
                continue
            if NOT_INC_PHRASE.search(clause):
                ext = True
                continue
            if NO_EXTRA_PHRASE.search(clause):
                inc = True
                continue
            if ITEM_INCLUDED.search(clause):
                inc = True
            if ITEM_EXTRA.search(clause):
                ext = True
        if inc and ext:
            return True
    return False


def same_turn_clashes(brief, heard: dict, words: str, english: str) -> list[tuple[str, tuple, tuple]]:
    """Contradictions inside a single reply: (key, before_tuple, after_tuple).
    Conservative: when not sure, returns nothing."""
    combined = f"{words} {english}".strip()
    if SELF_CORRECT.search(words) or SELF_CORRECT.search(english):
        return []
    out: list[tuple[str, tuple, tuple]] = []
    has_exception = bool(EXCEPTION.search(words) or EXCEPTION.search(english))
    has_weekend = bool(WEEKEND.search(words) or WEEKEND.search(english))
    has_room_type = bool(ROOM_TYPE.search(words) or ROOM_TYPE.search(english))

    for i, q in enumerate(brief.questions, 1):
        ans = heard.get(f"answer_{i}")
        if not isinstance(ans, str) or not ans.strip():
            continue
        about = f"{q.label} {q.ask.get('en-IN', '')}"
        if NIGHT_Q.search(about):
            if has_exception or has_weekend or OTHER_TIMES.search(combined):
                continue
            if pair := _time_clash(ans, english, words):
                out.append((f"answer:{q.label}", (pair[0],), (pair[1],)))
        elif DEPOSIT_WORD.search(about) and not has_exception and not has_room_type:
            if pair := _deposit_clash(ans, words, english):
                out.append((f"answer:{q.label}", (pair[0],), (pair[1],)))

    if not has_exception and not has_room_type and not re.search(r"\b(?:only|except)\b", combined, re.I):
        for item in brief.must_include:
            if _item_clash(item, words, english):
                out.append((f"item:{item.id}", ("included", None, None), ("extra", None, None)))
        for u in usual_for(brief):
            if _item_clash(u, words, english):
                out.append((f"usual:{u.label}", ("included", None, None), ("extra", None, None)))
    return out


def resolve_same_turn(key: str, was: tuple, now: tuple, words: str, english: str, heard: dict, brief) -> str | None:
    """After asking 'Is it X or Y?': return the single clear answer they gave, or None if still unclear."""
    check = f"{words} {english}".strip()
    if UNCLEAR_PICK.search(words) or UNCLEAR_PICK.search(english):
        return None
    kind, _, name = key.partition(":")
    if kind in ("item", "usual"):
        inc = bool(YES_INCLUDED.search(words) or YES_INCLUDED.search(english)) and not NOT_INC_PHRASE.search(check)
        ext = bool(YES_EXTRA.search(words) or YES_EXTRA.search(english)) and not NO_EXTRA_PHRASE.search(check)
        if NOT_INC_PHRASE.search(check):
            inc, ext = False, True
        elif NO_EXTRA_PHRASE.search(check):
            inc, ext = True, False
        if inc != ext:
            return "included" if inc else "extra"
        if (choice := picked(words) or picked(english)) is not None:
            return was[0] if choice == "first" else now[0]
        return None

    # answer:* (time or deposit)
    if (choice := picked(words) or picked(english)) is not None:
        return was[0] if choice == "first" else now[0]

    # Time answer
    times: list[tuple[tuple, str]] = []
    for text in (english, words):
        for m in CLOCK_TIME.finditer(text):
            tk, label = _norm_time(m)
            if not any(t[0] == tk for t in times):
                times.append((tk, label))
    if len(times) == 1:
        return times[0][1]

    # Deposit / amount answer
    nums = [n for n in numbers(words) | numbers(english) if n >= 100]
    if len(set(nums)) == 1:
        return str(nums[0])
    # If they repeated both numbers with a self-correction, don't guess
    return None
