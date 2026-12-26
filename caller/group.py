"""One price for several people or jobs: "3 of us", "2 ACs". On a call every amount is kept for one, so that places can be compared.
What they say for all of them is turned into the price for one here, and when it is not clear which one they mean, the caller asks."""
import re
from math import ceil

from .money import AMOUNT, _plain, numbers, rupees

MOST = 50
_HI = "x एक दो तीन चार पाँच छह सात आठ नौ दस".split()
_TE = "x ఒక రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది పది".split()
_EN = "x one two three four five six seven eight nine ten".split()
_ROMAN = "x ek do teen char paanch chhe saat aath nau das".split()

PEOPLE = r"(?:friends|girls|boys|ladies|men|women|people|persons|students|bachelors|colleagues|logo?n?|लोग|लड़के|लड़कियाँ|लड़कियां|మంది)"
THINGS = (r"(?:acs?|a\.c\.s?|fridges?|refrigerators?|geysers?|washing machines?|machines|tvs?|televisions|ro|purifiers|coolers|fans|laptops|phones|computers|printers|"
          r"beds|rooms|sofas|chairs|mattress(?:es)?|curtains|carpets|cars|bikes|scooters|cycles|blouses?|shirts?|kurtas?|suits|sarees?|dresses|trousers|cakes|cylinders|bathrooms|tanks|doors|windows|locks)")
ONE_FOR_ALL = re.compile(r"\b(?:\d ?bhk|flat|apartment|house|villa|hall|cab|taxi|car|bus|van|tempo|cake|table|catering|party|trip|tour|sharing)\b", re.I)      # shared by everyone: the price is not for each person
_N = "|".join([r"(?<![\d.,])\d{1,2}(?![\d.,]*\d)", *(rf"\b{w}\b" for w in (*_EN[2:], *_ROMAN[3:])), *(rf"(?<!\w){w}(?!\w)" for w in (*_HI[2:], *_TE[2:]))])
_COUNTS = [re.compile(p, re.I) for p in (
    r"\b(?:hum|ham)\s+(do)\b", r"\b(do)\s+(?:log|logon|jan|ladke|ladkiyan)\b", rf"({_N})\s+of\s+us\b", rf"\b(?:we are|we're|us|hum|ham)\s+({_N})\b", rf"(?:हम|మేము)\s+({_N})(?!\w)", rf"({_N})\s+(?:working |college |young )?{PEOPLE}(?!\w)")]
_JOBS = re.compile(rf"({_N})\s+(?:(?:split|window|old|double|single)\s+)?{THINGS}(?!\w)", re.I)


def _value(word: str) -> int:
    word = word.lower()
    return int(word) if word.isdigit() else next(words.index(word) for words in (_EN, _ROMAN, _HI, _TE) if word in words)


def counted(request: str) -> int | None:
    """How many people or jobs a request is for, only if it says so with a number. None if it names two different ones."""
    if re.search(r"\b(?:and|with|plus|aur|\+)\s+(?:my |mere )?(?:\d+|" + "|".join(_EN[1:]) + r") (?:friends?|others?|more)\b", request, re.I):
        return None                             # "me and 2 friends"
    found = {_value(m[1]) for m in _JOBS.finditer(request)}
    if not ONE_FOR_ALL.search(request):
        found |= {_value(m[1]) for p in _COUNTS for m in p.finditer(request)}
    return found.pop() if len(found) == 1 and 2 <= min(found) <= MOST else None


ONE = re.compile(r"\beach\b|\bapiece\b|\bper (?:person|head|piece|bed|unit|student|ac|machine|room|one)\b|\b(?:for|of) one\b|\bone (?:person|ac|piece|bed)\b|\b(?:ek|har ek|hare?k|ek ek) (?:(?:jan|jane|bande|aadmi|ladke|ladki|ac|bed) )?(?:ka|ke|ko)\b|"
                 r"एक[- ]एक|हर ?एक|(?<!\w)(?:एक|हर) (?:(?:जन|जने|बंदे|बन्दे|आदमी|लड़के|लड़की|बच्चे|व्यक्ति|बेड|एसी|ए सी|AC|बेड|पीस|मशीन) )?(?:का|के|की|को|पर)(?!\w)|प्रति|"
                 r"ఒక్కరికి|ఒక్కొక్క|ఒక్కోటి|ఒక్కో|ఒక్కదానికి|ఒక దానికి|ఒకరికి|మనిషికి|తలకి", re.I)
TOGETHER = re.compile(r"\btotal(?:ly)?\b|\b(?:al)?together\b|\bin all\b|\b(?:whole|entire) (?:group|lot)\b|\bevery(?:one|body)\b|\b(?:for|of) all\b|\ball of (?:them|you)\b|\bkul\b|\bsab(?:ka| ka|ke| ke)\b|"
                      r"(?<!\w)कुल|टोटल|मिला ?(?:के|कर)|सब ?(?:का|के|को)(?!\w)|सभी|मिलाके|మొత్తం|అందరిక[ిీ]|అన్నిటిక[ిీ]|అన్నింటిక[ిీ]|కలిపి|టోటల్", re.I)
_BOTH = {2: r"दोनों|\bdono\b|\bboth\b|ఇద్దరిక[ిీ]|రెండిటిక[ిీ]|రెండింటిక[ిీ]|రెండూ", 3: r"तीनों|\bteeno\b|ముగ్గురిక[ిీ]|మూడిటిక[ిీ]|మూడింటిక[ిీ]|మూడూ", 4: r"चारों|\bchaaro\b|నలుగురిక[ిీ]|నాలుగింటిక[ిీ]", 5: r"पाँचों|पांचों|ఐదుగురిక[ిీ]|ఐదింటిక[ిీ]", 6: r"छहों|ఆరుగురిక[ిీ]"}


def _for_all(n: int) -> re.Pattern:
    word = lambda words: words[n] if n < len(words) else str(n)
    return re.compile(rf"\b(?:for|of)\s+(?:all\s+|the\s+)*(?:{n}|{word(_EN)})\b(?!\s*(?:months?|days?|years?|hours?|%))|\ball\s+(?:the\s+)?(?:{n}|{word(_EN)})\b|"
                      rf"(?<![\d.,\w])(?:{n}|{word(_HI)}|{word(_ROMAN)})\s+(?:(?:लोगों|लोग|जनों|जन|जने|बेड|AC|एसी|log|logon|jan)\s+)?(?:का|के लिए|के|को|ka|ke|ko)(?!\w)|(?<![\d.,\w]){n}\s*(?:మందికి|మందికీ|కి)"
                      + (f"|{_BOTH[n]}" if n in _BOTH else ""), re.I)


def _all_told(n: int) -> re.Pattern:
    """Without "for 3", which in the user's own request is only the number."""
    word = _EN[n] if n < len(_EN) else str(n)
    return re.compile(TOGETHER.pattern + rf"|\ball\s+(?:the\s+|of\s+)?(?:{n}|{word})\b" + (f"|{_BOTH[n]}" if n in _BOTH else ""), re.I)


NOT_BEFORE = re.compile(r"(?:\bnot|n't|\bnever)\s+(?:(?:just|only|for|the|a|price|rate|per|of|it|as)\s+)*$", re.I)
NOT_AFTER = re.compile(r"^\s*(?:(?:price|rate|वाला|दाम)\s+)?(?:नहीं|नही|nahi+n?\b|కాదు|కాద)", re.I)


def marks(text: str, n: int, one: re.Pattern = ONE, whole: re.Pattern | None = None) -> tuple[bool, bool]:
    """Do the words say "each", and do they say "for all of them"? "Not for one" says the second."""
    yes, no = set(), set()
    for name, patterns in (("one", [one]), ("all", [whole] if whole else [_for_all(n), TOGETHER])):
        for m in (m for p in patterns for m in p.finditer(text)):
            (no if NOT_BEFORE.search(text[:m.start()]) or NOT_AFTER.search(text[m.end():]) else yes).add(name)
    if not yes and len(no) == 1:
        yes = {"one", "all"} - no
    return "one" in yes, "all" in yes


CUT = re.compile(r"(?<=[.;!?।])\s+|,\s+|\s(?=(?:but|लेकिन|मगर|కానీ)\s)", re.I)


def each(whole: int, n: int) -> int:
    """Rounded up: the price for one is never shown lower than it is."""
    return ceil(whole / n)


def _amounts(text: str) -> set[int]:
    return {n for n in numbers(text) if n >= 50}


def _divided(text: str, n: int, only: set[int]) -> str:
    def cut(m: re.Match) -> str:
        found = numbers(m[0])
        return m[0] if len(found) != 1 or not found <= only else str(each(*found, n)) + " " * m[0].endswith(" ")
    return re.sub(r"(?<![\d.])\d+(?![\d]|\.\d)", cut, AMOUNT.sub(cut, _plain(text)))


def mark(words: str, n: int) -> str:
    """"3 का" is a count, and must not be read as three thousand."""
    return re.sub(rf"(?<![\d.,])\b{n}\b(?=\s+(?:का|के|को|लोग|जन|ka|ke|ko|मंदि))", lambda m: _HI[n] if n < len(_HI) else m[0], words) if not re.search(rf"(?<!\w){n}\s+(?:का|के) (?:हिसाब|रेट)", words) else words


def for_one(words: str, n: int, known: int | None = None, asked_for_one: bool = False) -> tuple[str, bool]:
    """Their words with every amount for all `n` turned into the one for each, and whether an amount is left that could be either.
    `known`: their last price for one. `asked_for_one`: our question was about the price for one, so a plain amount answers that."""
    out, unclear, changed = [], False, False
    parts = re.split(f"({CUT.pattern})", words, flags=re.I)
    all_of_them = _for_all(n)
    for part in parts:
        amounts = _amounts(part or "")
        if not amounts or ONE.search(part):
            out.append(part or "")
            continue
        marked, together, top = all_of_them.search(part), TOGETHER.search(part), max(amounts)
        if known and any(abs(a - known * n) < n for a in amounts):
            sums = {a for a in amounts if abs(a - known * n) < n}           # they only multiplied it
        elif marked or together:
            both_things = marked and n == 2 and together                    # "both together" may be the room and the food
            if known:
                fits = [a for a in amounts if each(a, n) >= 0.6 * known]
                sums = amounts if marked and fits or together and top > 1.3 * known and fits else set()
                unclear |= bool(marked and not sums)                        # "all three for 7500": each, or together?
            else:
                sums = amounts if marked and not both_things else set()
                unclear |= not sums
        else:
            sums = set()
            unclear |= bool(known and 1.5 * known < top <= known * n) or not known and not asked_for_one and top >= 100
        if sums:
            changed, part = True, "each " + _divided(all_of_them.sub(" ", part), n, sums)
        out.append(part)
    return "".join(out) if changed else words, unclear


def answered(words: str, n: int) -> str | None:
    """After "is that for one, or for all?": "one", "all", or None."""
    if ONE.search(words):
        return "one"
    return "all" if _for_all(n).search(words) or TOGETHER.search(words) or re.search(r"\ball\b|(?<!\w)सब(?!\w)", words, re.I) else "one" if re.search(r"(?<!\w)(?:one|single|एक|ek|ఒక్కటి|ఒకటి)(?!\w)", words, re.I) else None


# ---- what we say ----

MANY = {"hi-IN": ("{n} लोग", "{n}"), "te-IN": ("{n} మంది ఉన్నారు", "{n} ఉన్నాయి"), "en-IN": ("{n} people", "{n} of them")}


def blanks(lang: str, brief) -> dict:
    return dict(many=MANY[lang][not people(brief)].format(n=brief.count), each=EACH[lang][not people(brief)], count=str(brief.count)) if brief.count and lang in EACH else {}


def people(brief) -> bool:
    return brief.per == "month"


HOW_MANY = {"hi-IN": ("{n} लोगों के लिए", "{n} हैं"), "te-IN": ("{n} మందికి", "{n} ఉన్నాయి"), "en-IN": ("for {n} people", "{n} of them")}
EACH = {"hi-IN": ("एक जन का", "एक का"), "te-IN": ("ఒక్కరికి", "ఒక్కోదానికి"), "en-IN": ("for one person", "for one")}
ALL = {"hi-IN": ("{n} लोगों का {price}", "{n} का {price}"), "te-IN": ("{n} మందికి {price}", "{n} కి {price}"), "en-IN": ("{price} for all {n}", "{price} for all {n}")}


def how_many(lang: str, brief) -> str:
    """Said with what is needed, unless the thing itself has the number: "service of 2 ACs"."""
    if not brief.count or brief.count in numbers(brief.want) or lang not in HOW_MANY:
        return ""
    return HOW_MANY[lang][not people(brief)].format(n=brief.count)


def asking(lang: str, brief, question: str) -> str:
    """"How much is it a month?" with "for one person" in it."""
    if not brief.count or brief.per == "piece" or lang not in EACH:
        return question
    one = EACH[lang][not people(brief)]
    return f"{question.rstrip('?')} {one}?" if lang == "en-IN" else f"{one} {question}"


def price_for_one(lang: str, brief, text: str) -> str:
    if not brief.count or brief.per == "piece":
        return text
    return f"{text} each" if lang == "en-IN" or lang not in EACH else f"{EACH[lang][not people(brief)]} {text}"


def without_people(want: str, n: int) -> str:
    """"PG room for 3 of us" as "PG room": how many it is for is said in our own words, never as "us"."""
    word = f"|{_EN[n]}" if n < len(_EN) else ""
    return re.sub(rf"\s*\bfor (?:the )?(?:{n}{word})(?: (?:of us|{PEOPLE}))?(?=$|[,.]|\s+(?:in|near|at|from|with)\b)", "", want, flags=re.I) or want


def without_count(want: str, n: int) -> str:
    """"Service of 2 ACs" as "service of ACs", for when a translation has lost the number."""
    word = f"|{_EN[n]}" if n < len(_EN) else ""
    return re.sub(rf"(?<![\d.,-])\b(?:{n}{word})\s+(?=[^\W\d_])(?!(?:kg|g|bhk|litres?|ltr|tons?|seater|days?|hours?|months?|years?)\b)", "", without_people(want, n), count=1, flags=re.I)


def text_for_all(lang: str, brief, amount: int) -> str:
    return ALL[lang][not people(brief)].format(n=brief.count, price=f"₹{rupees(amount * brief.count)}") if brief.count and lang in ALL else ""


FOR_ONE_BUDGET = re.compile(ONE.pattern + r"|\bper (?!month|week|day|visit|job)", re.I)
OWN_PARTS = re.compile(CUT.pattern + r"|\s(?=(?:and |but )?(?:max|maximum|limit|up ?to|upto|not more|no more|never|at most|budget|target)\b)", re.I)


def _of(request: str, amount: int, n: int) -> str | None:
    """Is this amount of the user's own "one" or "all"? Only if the words beside it say so: "PG for 3 people" is no price for three."""
    found = set()
    for part in filter(None, OWN_PARTS.split(request)):
        if amount in numbers(part):
            one, whole = marks(part, n, FOR_ONE_BUDGET, _all_told(n))
            found.add("one" if one and not whole else "all" if whole and not one else None)
    return found.pop() if len(found) == 1 else None


def own_prices(request: str, per: str, n: int, budget: int | None, limit: int | None) -> tuple[bool | None, int | None, int | None]:
    """The user's target and upper limit, and whether they are for all of them (True), for each (False), or it has to be asked (None).
    Two that are not alike are both made into the price for each."""
    if not budget:
        return None, budget, limit
    of = {k: v and _of(request, v, n) for k, v in (("budget", budget), ("limit", limit))}
    if limit and (of["budget"] is None) != (of["limit"] is None):       # one is plain: the other is what makes them a target and a limit just above it
        near = [(b, l) for b in ("one", "all") for l in ("one", "all") if of["budget"] in (b, None) and of["limit"] in (l, None)
                and 1 < (limit / (n if l == "all" else 1)) / (budget / (n if b == "all" else 1)) <= 2]
        if len(near) != 1:
            return None, budget, limit
        of = dict(zip(of, near[0]))
    if of["budget"] is None:            # "2 ACs under 1000" is for both, the lower of the two readings. "3 of us, 8000 a month" can be either
        return (True if per in ("job", "piece", "visit") else None), budget, limit
    if limit and of["budget"] != of["limit"]:
        return False, *(max(1, v // n) if of[k] == "all" else v for k, v in (("budget", budget), ("limit", limit)))
    return of["budget"] == "all", budget, limit
