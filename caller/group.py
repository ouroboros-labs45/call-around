"""One price for several people or jobs: "3 of us", "2 ACs". On a call every amount is kept for one, so that places can be compared.
What they say for all of them is turned into the price for one here, and when it is not clear which one they mean, the caller asks."""
import os
import re
from math import ceil

from .money import AMOUNT, _plain, numbers, rupees
from .switch import WORD_END, WORD_START, whole

MOST = 50
# Off: the calls ask for one person or one job, whatever the number in the request. GROUP_DEALS=on brings it back.
ENABLED = os.environ.get("GROUP_DEALS", "") == "on"
_HI = "x एक दो तीन चार पाँच छह सात आठ नौ दस".split()
_TE = "x ఒక రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది పది".split()
_EN = "x one two three four five six seven eight nine ten".split()
_ROMAN = "x ek do teen char paanch chhe saat aath nau das".split()

PEOPLE = r"(?:friends|girls|boys|ladies|men|women|people|persons|students|bachelors|colleagues|logo?n?|लोग|लड़के|लड़कियाँ|लड़कियां|మంది)"
THINGS = (r"(?:acs?|a\.c\.s?|fridges?|refrigerators?|geysers?|washing machines?|machines|tvs?|televisions|ro|purifiers|coolers|fans|laptops|phones|computers|printers|"
          r"beds|rooms|sofas|chairs|mattress(?:es)?|curtains|carpets|cars|bikes|scooters|cycles|blouses?|shirts?|kurtas?|suits|sarees?|dresses|trousers|cakes|cylinders|bathrooms|tanks|doors|windows|locks)")
ONE_FOR_ALL = re.compile(r"\b(?:\d ?bhk|flat|apartment|house|villa|hall|cab|taxi|car|bus|van|tempo|cake|table|catering|party|trip|tour|sharing)\b|कार|गाड़ी|कैब|टैक्सी|केक|కారు|క్యాబ్|కేక్", re.I)      # shared by everyone: the price is not for each person
_N = "|".join([r"(?<![\d.,])\d{1,2}(?![\d.,]*\d)", *(rf"\b{w}\b" for w in (*_EN[2:], *_ROMAN[3:])), *(rf"(?<!\w){w}(?!\w)" for w in (*_HI[2:], *_TE[2:]))])
_COUNTS = [re.compile(p, re.I) for p in (
    r"\b(?:hum|ham)\s+(do)\b", r"\b(do)\s+(?:log|logon|jan|ladke|ladkiyan)\b", rf"({_N})\s+of\s+us\b", rf"\b(?:we are|we're|us|hum|ham)\s+({_N})\b", rf"(?:हम|మేము)\s+({_N})(?!\w)", rf"({_N})\s+(?:working |college |young )?{PEOPLE}(?!\w)")]
_JOBS = re.compile(rf"({_N})\s+(?:(?:split|window|old|double|single)\s+)?{THINGS}(?!\w)", re.I)


# "Near my 2 friends", "a room with 2 beds": where or what it is, not how many are asked for
ONLY_DESCRIBES = re.compile(rf"\b(?:near|close to|next to|beside|around|behind|opposite|with|having|has|where|like|by|from|below|above)\s+(?:(?:my|our|the|his|her|their|some|other|of|to)\s+)*(?:{_N})\s+(?:\w+\s+)?(?:{PEOPLE}|{THINGS})(?!\w)|"
                            rf"(?:मेरे|mere)\s+(?:{_N})\s+(?:दोस्त\S*|dost\S*|{PEOPLE})\s+(?:के|ke)\s+(?:पास|paas|pas|साथ|saath)", re.I)


def _value(word: str) -> int:
    word = word.lower()
    return int(word) if word.isdigit() else next(words.index(word) for words in (_EN, _ROMAN, _HI, _TE) if word in words)


def counted(request: str) -> int | None:
    """How many people or jobs a request is for, only if it says so with a number. None if it names two different ones."""
    if re.search(r"\b(?:and|with|plus|aur|\+)\s+(?:my |mere )?(?:\d+|" + "|".join(_EN[1:]) + r") (?:friends?|others?|more)\b", request, re.I):
        return None                             # "me and 2 friends"
    request = ONLY_DESCRIBES.sub(" ", request)
    found = {_value(m[1]) for m in _JOBS.finditer(request)}
    if re.search(r"\bfor me\b(?! and)|\bjust me\b|\bmere liye\b|मेरे लिए|నా కోసం|నాకు", request, re.I) and not re.search(r"\bus\b|\bwe\b|\bhum\b|हम", request, re.I) and not found:
        return None
    if not ONE_FOR_ALL.search(request):
        found |= {_value(m[1]) for p in _COUNTS for m in p.finditer(request)}
    return found.pop() if len(found) == 1 and 2 <= min(found) <= MOST else None


ONE = re.compile(r"\beach\b|\bapiece\b|\bper (?:person|head|piece|bed|unit|student|ac|machine|room|one)\b|\b(?:for|of) one\b|\bone (?:person|ac|piece|bed)\b|\b(?:ek|har ek|hare?k|ek ek) (?:(?:jan|jane|bande|aadmi|ladke|ladki|ac|bed) )?(?:ka|ke|ko)\b|"
                 rf"एक[- ]एक|हर ?एक|{WORD_START}(?:एक|हर) (?:(?:जन|जने|बंदे|बन्दे|आदमी|लड़के|लड़की|बच्चे|व्यक्ति|बेड|एसी|ए सी|AC|बेड|पीस|मशीन) )?(?:का|के|की|को|पर){WORD_END}|प्रति|"
                 r"ఒక్కరికి|ఒక్కొక్క|ఒక్కోటి|ఒక్కో|ఒక్కదానికి|ఒక దానికి|ఒకరికి|మనిషికి|తలకి", re.I)
TOGETHER = re.compile(r"\btotal(?:ly)?\b|\b(?:al)?together\b|\bin all\b|\b(?:whole|entire) (?:group|lot)\b|\b(?:for|between|among) the (?:group|lot)\b|\bevery(?:one|body)\b|\b(?:for|of) all\b|\ball of (?:them|you)\b|\bkul\b|\bsab(?:ka| ka|ke| ke)\b|"
                      rf"{WORD_START}कुल|टोटल|मिला ?(?:के|कर)|{WORD_START}सब ?(?:का|के|को){WORD_END}|सभी|मिलाके|మొత్తం|అందరిక[ిీ]|అన్నిటిక[ిీ]|అన్నింటిక[ిీ]|కలిపి|టోటల్", re.I)
_BOTH = {2: r"दोनों|\bdono\b|\bboth\b|ఇద్దరిక[ిీ]|రెండిటిక[ిీ]|రెండింటిక[ిీ]|రెండూ", 3: r"तीनों|\bteeno\b|ముగ్గురిక[ిీ]|మూడిటిక[ిీ]|మూడింటిక[ిీ]|మూడూ", 4: r"चारों|\bchaaro\b|నలుగురిక[ిీ]|నాలుగింటిక[ిీ]", 5: r"पाँचों|पांचों|ఐదుగురిక[ిీ]|ఐదింటిక[ిీ]", 6: r"छहों|ఆరుగురిక[ిీ]"}


def _for_all(n: int) -> re.Pattern:
    word = lambda words: words[n] if n < len(words) else str(n)
    return re.compile(rf"\b(?:for|of|between|among|across)\s+(?:all\s+|the\s+)*(?:{n}|{word(_EN)})\b(?!\s*(?:months?|days?|years?|hours?|%))|\ball\s+(?:the\s+)?(?:{n}|{word(_EN)})\b|"
                      rf"(?<![\d.,]){WORD_START}(?:{n}|{word(_HI)}|{word(_ROMAN)})\s+(?:(?:लोगों|लोग|जनों|जन|जने|बेड|AC|एसी|log|logon|jan)\s+)?(?:का|के लिए|के|को|ka|ke|ko){WORD_END}|(?<![\d.,]){WORD_START}{n}\s*(?:మందికి|మందికీ|కి)"
                      + (f"|{_BOTH[n]}" if n in _BOTH else ""), re.I)


def _all_told(n: int) -> re.Pattern:
    """Without "for 3", which in the user's own request is only the number."""
    word = _EN[n] if n < len(_EN) else str(n)
    return re.compile(TOGETHER.pattern + rf"|\ball\s+(?:the\s+|of\s+)?(?:{n}|{word})\b" + (f"|{_BOTH[n]}" if n in _BOTH else ""), re.I)


NOT_BEFORE = re.compile(r"(?:\bnot|n't|\bnever)\s+(?:(?:just|only|for|the|a|price|rate|per|of|it|as)\s+)*$", re.I)
NOT_AFTER = re.compile(r"^\s*(?:(?:price|rate|वाला|दाम)\s+)?(?:नहीं|नही|nahi+n?\b|కాదు|కాద)", re.I)


EACH_OF = re.compile(r"\b(?:for )?(?:each|every)(?: one)? of (?:(?:the|all|you|them|us|these) ?)*(?:\d+\b|(?:two|three|four|five|six|seven|eight|nine|ten)\b)?", re.I)


def marks(text: str, n: int, one: re.Pattern = ONE, whole: re.Pattern | None = None) -> tuple[bool, bool]:
    """Do the words say "each", and do they say "for all of them"? "Not for one" says the second."""
    yes, no = set(), set()
    text, found = EACH_OF.subn(" each ", text)          # "8000 for each of the three"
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


def _strongly(n: int) -> re.Pattern:
    """Nobody says these about a price for one. "Total" may be the room and the food, and "for 3" only repeats the number."""
    word = _EN[n] if n < len(_EN) else str(n)
    both = (rf"\b(?:for|of) both\b|\bboth (?:of (?:them|us|you)|acs?|people|persons?|units?|machines?)\b|{WORD_START}(?:दोनों|dono)\s*(?:का|के|को|लोग|जन|ac|एसी|ka|ke|ko){WORD_END}|ఇద్దరిక[ిీ]|రెండిటిక[ిీ]|రెండింటిక[ిీ]" if n == 2 else _BOTH.get(n))
    return re.compile(rf"\ball\s+(?:the\s+|of\s+)?(?:{n}|{word})\b|\bfor all\b(?! (?:months?|days?|meals?))|\ball of (?:them|you)\b" + (f"|{both}" if both else ""), re.I)


EACH_AFTER = re.compile(r"^\s*(?:/-|rupees|rs\.?|₹|रुपये|रुपए|రూపాయలు|only|a month|per month|monthly|महीना|నెలకి|\s)*\s*(?:" + ONE.pattern + ")", re.I)
JOINS = re.compile(r"\s(?=(?:plus|and|और|aur|with|\+|प्लस|ప్లస్|మరియు)\s)", re.I)
WITH_WHAT = re.compile(r"\b(?:with|includ\w*|food|charges?|extra|everything|plus)\b|के साथ|समेत|शामिल|खान|सब कुछ|ఇందులో|భోజన|సహా|అన్నీ", re.I)
A_CHARGE = re.compile(r"\b(?:maintenance|deposit|advance|electricity|current bill|water|cleaning|visit|delivery|gst|(?:other|extra|service) charges?|fees?)\b|मेंटेनेंस|मेंटेनेन्स|डिपॉजिट|डिपॉज़िट|एडवांस|बिजली|మెయింటెనెన్స్|డిపాజిట్|అడ్వాన్స్|కరెంట్", re.I)
BESIDE = re.compile(rf"{WORD_START}(?:plus|and|also|और|aur|भी|ఇంకా|\+|प्लस|ప్లస్|మరియు|కూడా)\s+₹?\d[\d,]*\s+(?!(?:is|for|total|each|final|last|in|with|all|both|a|per|only|rupees|together|fixed|का|के|में|कुल|टोटल|आख़िरी|మొత్తం|ఫైనల్|రూపాయలు|रुपये){WORD_END})[^\W\d]{{3,}}", re.I)      # "plus 3600 parts": not their price
FILLER = re.compile(r"\b(?:yes|no|that's|that is|it's|it is|is|the|price|rate|rent|rupees|only|just|for|of|a|month|per|okay|ok)\b|हाँ|हां|जी|है|हैं|होगा|लगेगा|किराया|महीने|అవును|అండి|అవుతుంది|నెలకి|[\W_]+", re.I)


def _bare(text: str, n: int) -> bool:
    """Nothing but "for all three" or "each"."""
    for p in (_for_all(n), _strongly(n), TOGETHER, ONE):
        text = p.sub(" ", text)
    return FILLER.sub("", NOT_AFTER.sub("", text)).strip() in ("", "का", "के", "को")


def for_one(words: str, n: int, known: int | None = None, asked_for_one: bool = False) -> tuple[str, set[int], dict[int, int]]:
    """Their words with every amount that is plainly for all `n` turned into the one for each, the amounts that could be either, and what each divided one was.
    `known`: their last price for one. `asked_for_one`: our question was about the price for one, so a plain amount answers that."""
    split = [(i, x) for i, part in enumerate(re.split(f"({CUT.pattern})", words, flags=re.I)) if part for x in (re.split(f"({JOINS.pattern})", part) if len(_amounts(part)) > 1 or marks(part, n) == (True, True) else [part]) if x]
    parts = [x for _, x in split]
    amounts, said = [_amounts(p) for p in parts], [marks(p, n) for p in parts]
    for_n = re.compile(rf"\b(?:for|of)\s+(?:the\s+)?(?:{n}|{_EN[n] if n < len(_EN) else n})\b", re.I)
    strong = [bool(whole and (_strongly(n).search(p) or for_n.search(p) and TOGETHER.search(p))) for p, (_, whole) in zip(parts, said)]
    vague = {i for i, (clause, _) in enumerate(split) if not any(said[i]) and any(said[j][1] for j, (c, _) in enumerate(split) if c == clause)}         # "24000 plus 1500 maintenance for all three"
    for i, p in enumerate(parts):               # "24000, for all three"
        if amounts[i] or not any(said[i]):
            continue
        beside = [j for j in (i - 1, i - 2, i + 1, i + 2) if 0 <= j < len(parts) and all(not parts[k].strip(" ,.") for k in range(min(i, j) + 1, max(i, j)))]
        at = next((j for j in beside if amounts[j] and not any(said[j])), None)
        if said[i] == (True, False) and known and _bare(p, n):          # "8000 total, each": the number we had
            at = next((j for j in beside if amounts[j] and not strong[j] and max(amounts[j]) <= 1.15 * known), at)
        if at is not None and _bare(p, n) and "?" not in p:
            said[at], strong[at] = said[i], strong[i]
        elif said[i][1]:
            vague |= {j for j in range(len(parts)) if amounts[j] and not any(said[j])}
    out, unclear, wholes = [], set(), {}
    for i, part in enumerate(parts):
        found, (one, whole) = amounts[i], said[i]
        if not found or one and not whole:
            out.append(part)
            continue
        top, sums = max(found), set()
        fits = known and top > 1.15 * known and each(top, n) >= 0.5 * known
        if len(found) == 2 and one and abs(top - min(found) * n) < n:
            sums = {top}                        # "8000 for one, 24000 for all"
        elif one and whole:
            if not all(EACH_AFTER.search(_plain(part)[m.end():]) for m in re.finditer(r"\d+", _plain(part)) if int(m[0]) in found):
                unclear |= found                # "24000 for all three with food for each"
        elif known and any(abs(a - known * n) < n for a in found):
            sums = {a for a in found if abs(a - known * n) < n}           # they only multiplied it
        elif whole and len(found) > 1:
            unclear |= found
        elif strong[i]:
            if not known or fits or top < 0.5 * known or A_CHARGE.search(part) or BESIDE.search(part) and "?" not in part:          # a charge, not their price
                sums = found
            else:
                unclear |= found                # "all three for 7500": each, or together?
        elif whole:
            if (A_CHARGE.search(part) or BESIDE.search(part)) and not re.search(r"\b(?:deposit|advance)\b", part, re.I) and THE_GROUP.search(part):
                sums = found                    # "plus 4560 water charges for the whole group"
            elif known and BESIDE.search(part) and "?" not in part and not WITH_WHAT.search(re.sub(r"\b(?:plus|charges?|extra)\b", " ", part)):
                unclear |= found                # "plus 1500 maintenance in total"
            elif fits:
                sums = found
            elif not (known and TOGETHER.search(part) and WITH_WHAT.search(part)):         # "8500 in total, with food"
                unclear |= found
        elif i in vague or fits or not known and not asked_for_one and top >= 100:
            unclear |= found
        if sums:
            wholes |= {each(a, n): a for a in sums}
            part = "each " + _divided(_for_all(n).sub(" ", part), n, sums)
        out.append(part)
    return "".join(out) if wholes else words, unclear, wholes


THE_GROUP = re.compile(r"\b(?:whole|entire|the) (?:group|lot)\b|\bevery(?:one|body)\b|\b(?:for|of) all\b|\ball of (?:them|you)\b|सब ?(?:का|के|को)(?!\w)|सभी|అందరిక[ిీ]|అన్నిటిక[ిీ]|అన్నింటిక[ిీ]", re.I)


def without_marks(words: str, n: int) -> str:
    """Without "for all three" and the like, so that its "all" is not taken for "everything"."""
    return _strongly(n).sub(" ", _for_all(n).sub(" ", words))


def count_words(n: int) -> re.Pattern:
    """"Three" and "3" where they stand for the people or things, not for an amount."""
    word = "|".join({str(n), *(w[n] for w in (_EN, _HI, _TE, _ROMAN) if n < len(w))})
    return re.compile(rf"\b(?:all|both|every|each|for|of)\s+(?:(?:the|of|us|you|them|all|one)\s+)*(?:{word})(?!\w|[.,]?\d|\s*(?:thousand|hundred|k\b|हज़ार|हजार))|(?<![\w.,])(?:{word})\s+(?:of (?:us|you|them)|{PEOPLE}|{THINGS})(?!\w)|" + _for_all(n).pattern, re.I)


def told_for_all(words: str, n: int) -> set[int]:
    """The amounts that stand beside "for all of them", and not beside "each"."""
    return {a for part in CUT.split(words) for piece in JOINS.split(part or "") if (m := marks(piece, n))[1] and not m[0] and (_for_all(n).search(piece) or _strongly(n).search(piece) or THE_GROUP.search(piece)) for a in _amounts(piece)}


def divide(words: str, n: int, only: set[int]) -> str:
    return _divided(words, n, only)


def answered(words: str, n: int, price: int | None = None) -> str | None:
    """After "is that for one, or for all?": "one", "all", or None if it is not plain."""
    words = " ".join(p for p in re.split(r"(?<=[.?!।])\s+", words) if not p.endswith("?"))
    one, all_of = marks(words, n)
    if one and all_of and price:                 # "8000 for one, 24000 for all"
        return "all" if each(price, n) in numbers(words) else "one" if price * n in numbers(words) else None
    if one or all_of:
        return None if one and all_of else "one" if one else "all"
    if re.search(r"\bnot\b|n't\b|नहीं|नही|కాదు", words, re.I):
        return None
    one, all_of = (re.search(p, words, re.I) for p in (whole(r"one|single|एक|ek|ఒక్కటి|ఒకటి"), rf"\ball\b|{whole('सब')}"))
    return None if bool(one) == bool(all_of) else "one" if one else "all"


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


def only_one(want: str, n: int) -> str:
    """"PG room for 3 of us" as "PG room", and "Service of 2 split ACs" as "Service of 1 split AC"."""
    word = f"|{_EN[n]}" if n < len(_EN) else ""
    def one(m: re.Match) -> str:
        return "1 " + re.sub(r"(?i)(?<=mattress)es$|(?<=[^\W\d_])'?s$", "", m[1])
    return re.sub(rf"(?<![\d.,-])\b(?:{n}{word})\s+((?:(?:split|window|old|double|single)\s+)?{THINGS})(?!\w)", one, without_people(want, n), count=1, flags=re.I)


def names_several(text: str) -> bool:
    """"We are 3 friends": not told to a place that is asked the price for one."""
    return bool(counted(text)) or re.search(rf"(?:{_N})\s+(?:of (?:us|them)|{PEOPLE})(?!\w)", text, re.I) is not None


ABOUT = {"hi-IN": "क़रीब {}", "te-IN": "సుమారు {}"}


def text_for_all(lang: str, brief, whole: int) -> str:
    return ALL[lang][not people(brief)].format(n=brief.count, price=f"₹{rupees(whole)}") if brief.count and lang in ALL else ""


def about(lang: str, text: str) -> str:
    """The price for one, when what they said for all does not divide evenly."""
    return ABOUT.get(lang, "about {}").format(text)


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
