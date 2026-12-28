"""Find numbers in what people say, in any of the scripts we handle."""
import re
import unicodedata

from .switch import EDGE, WORD_END, WORD_START, whole

THOUSAND = r"(?:k\b(?!\w)|thousand|hazaa?r|हज़ार|हजार|వేలు|వేల|వెయ్యి)"
HUNDRED = r"(?:hundred|सौ|sau|వందలు|వందల|వంద)"
PART = {"साढ़े": 0.5, "साढे": 0.5, "saadhe": 0.5, "sadhe": 0.5, "सवा": 0.25, "sava": 0.25, "पौने": -0.25, "paune": -0.25}
FIXED = {"डेढ़": 1.5, "डेढ": 1.5, "dedh": 1.5, "ढाई": 2.5, "dhai": 2.5}
PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")


ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
VALUE = {w: i for i, w in enumerate(ONES)} | {w: 20 + 10 * i for i, w in enumerate(TENS)}
SPOKEN = re.compile(rf"\b(?:{'|'.join(VALUE)})(?:[\s-]+(?:and\s+)?(?:{'|'.join(VALUE)}|hundred|thousand))*\b", re.I)


# Small numbers said as words, for checking times and counts ("10 pm", "2 months"). Never used as a price.
SMALL = {w: i for i, w in enumerate("शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह".split())}
SMALL |= {"पांच": 5, "पाच": 5, "छः": 6, "छे": 6, "पंद्रह": 15, "बीस": 20, "तीस": 30, "पैंतालीस": 45, "साठ": 60, "नब्बे": 90}
SMALL |= {w: i for i, w in enumerate("సున్నా ఒకటి రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది పది పదకొండు పన్నెండు".split())}
SMALL |= {"ఒక": 1, "రెండున్నర": 2, "పదిహేను": 15, "ఇరవై": 20, "ముప్పై": 30, "అరవై": 60}
_UNIT_WORDS = {**{w: v for w, v in SMALL.items() if v and w != "రెండున్నర"}, **FIXED}
_UNIT_PAT = "|".join(re.escape(w) for w in sorted(_UNIT_WORDS, key=len, reverse=True))
_PART_PAT = "|".join(PART)
_ONE_TO_NINE = {w: v for w, v in SMALL.items() if 0 < v < 10 and w in _UNIT_WORDS}
_TAIL_PAT = "|".join(re.escape(w) for w in sorted(_ONE_TO_NINE, key=len, reverse=True))
_QTY = lambda p, n, h: rf"(?:(?P<{p}>{_PART_PAT})\s+)?(?P<{n}>\d+(?:\.\d+)?|{WORD_START}(?:{_UNIT_PAT}))(?P<{h}>\s+and (?:a )?half|న్నర)?"
AMOUNT = re.compile(
    rf"(?:{_QTY('lpart', 'low', 'lhalf')}(?:\s*(?:-|to|से|నుంచి|నుండి)\s*|\s+(?:or|या|ya|లేదా)\s+))?"       # "7 to 8 thousand", "साढ़े सात से आठ हज़ार", "7న్నర నుంచి 8 వేలు"
    rf"(?:(?P<near>{WORD_START}(?:{_UNIT_PAT}))\s+(?={_UNIT_PAT}))?"          # "तीन चार हज़ार" is 3000 or 4000
    rf"{_QTY('part', 'n', 'half')}\s*"
    rf"(?:{THOUSAND}(?:\s*(?:(?P<rest>[1-9]\d\d)(?!\d)|(?P<tail>[1-9]|{_TAIL_PAT})\s*{HUNDRED}))?|(?P<hundred>{HUNDRED}))", re.I)
_AFTER_THOUSAND = re.compile(rf"{THOUSAND}\s*$", re.I)
_EN_HALF = re.compile(rf"\b(\d{{1,2}}|{'|'.join(ONES[1:])})\s+and (?:a )?half\b", re.I)
_EN_RANGE = re.compile(rf"\b(\d+(?:\.\d+)?|{'|'.join(ONES[1:])})(?:\s*(?:-|to)\s*|\s+or\s+)(\d+(?:\.\d+)?|{'|'.join(ONES[1:])})\s+(thousand|hundred)\b", re.I)
PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|per ?cent\b|प्रतिशत|परसेंट|पर्सेंट|శాతం|పర్సెంట్)", re.I)
RUPEE = r"(?:₹|\brs\.?|\binr\b|rupees?|रुपय[ेो]|रुपए|रू\.?|रु\.?|రూపాయ\w*|రూ\.?)"


def _english(match: re.Match) -> str:
    """'nine thousand five hundred' to '9500'. 'ten thirty' stays two numbers."""
    words = re.split(r"[\s-]+", match[0].lower())
    if not {"hundred", "thousand"} & set(words):
        return match[0]
    total = part = 0
    for w in words:
        if w == "thousand":
            total, part = total + (part or 1) * 1000, 0
        elif w == "hundred":
            part = (part or 1) * 100
        elif w != "and":
            part += VALUE[w]
    return str(total + part)


def _digits(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("ज़", "ज़").replace("ढ़", "ढ़")
    text = "".join(str(unicodedata.digit(c)) if c.isdigit() and unicodedata.digit(c, None) is not None else c for c in text)
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    return re.sub(r"(?<![\d.])(\d+)\.0{1,2}(?![\d.])", r"\1", text)      # "1500.00" is 1500


def _plain(text: str) -> str:
    text = _digits(text)
    val = lambda s: str(VALUE[s.lower()]) if s.lower() in VALUE else s
    text = _EN_HALF.sub(lambda m: f"{float(val(m[1])) + 0.5:g}", text)
    text = _EN_RANGE.sub(lambda m: f"{val(m[1])} to {val(m[2])} {m[3]}", text)
    return SPOKEN.sub(_english, text)


def _qty(n: str, part: str | None, half: str | None) -> float:
    value = _UNIT_WORDS.get(n.lower())
    if value is None:
        value = float(n)
    return value + PART.get((part or "").lower(), 0) + (0.5 if half else 0)


def _near(match: re.Match) -> bool:
    """Two amounts side by side, the smaller first: "three four thousand" is a range."""
    return bool(match["near"]) and _UNIT_WORDS[match["near"].lower()] < _qty(match["n"], match["part"], match["half"])


def numbers(text: str) -> set[int]:
    """'7,500', '७५००', '7.5 हज़ार', 'साढ़े 7 हज़ार' and '7 వేల 500' all give 7500."""
    return set(number_mentions(text))


def number_mentions(text: str) -> list[int]:
    """Keep repeated mentions, using the same reading as numbers()."""
    found: list[int] = []

    def take(match: re.Match) -> str:
        unit = 100 if match["hundred"] else 1000
        if match["hundred"] and not match["n"][0].isdigit() and _AFTER_THOUSAND.search(match.string[:match.start()]):
            return " "                       # "पच्चीस हज़ार पाँच सौ" with a first word we do not know: 500 alone would be wrong
        value = _qty(match["n"], match["part"], match["half"])
        found.append(round(value * unit) + int(match["rest"] or 0) + 100 * int(_ONE_TO_NINE.get(match["tail"], match["tail"]) or 0))
        if _near(match):
            found.append(round(_UNIT_WORDS[match["near"].lower()] * unit))
        if match["low"]:
            found.append(round(_qty(match["low"], match["lpart"], match["lhalf"]) * unit))
        return " "

    rest = AMOUNT.sub(take, PHONE.sub(" ", PERCENT.sub(" ", _plain(text))))
    found.extend(int(n) for n in re.findall(r"(?<!\d)(?<!\d\.)\d+(?!\d|\.\d)", rest))
    return found


DIGIT = {**VALUE, **SMALL, "ज़ीरो": 0, "जीरो": 0, "జీరో": 0, "o": 0, "oh": 0, **{w: n for n, ws in enumerate("ek/do dho/teen tin/char chaar/paanch panch/chhe cheh chah/saat sat/aath aat/nau/das/gyarah/barah".split("/"), 1) for w in ws.split()},
         "pandrah": 15, "bees": 20, "pachees": 25, "pacchis": 25, "tees": 30, "pachaas": 50, "pachas": 50, "पच्चीस": 25, "पचास": 50}
SCALE = {"k": 1000, "grand": 1000, "g": 1000, "thousand": 1000, "hazar": 1000, "hazaar": 1000, "हज़ार": 1000, "हजार": 1000, "వేలు": 1000, "వేల": 1000, "వెయ్యి": 1000, "hundred": 100, "sau": 100, "सौ": 100, "వందలు": 100, "వందల": 100, "వంద": 100,
         "lakh": 100000, "lac": 100000, "लाख": 100000, "లక్ష": 100000, "లక్షల": 100000}


def reveals(text: str, private: int | None) -> bool:
    """Is this amount in the text, in any way we know of writing it? Says yes when unsure: used to keep something from being said."""
    if not private:
        return False
    plain = _plain(text).lower()
    if private in numbers(text) or private in numbers(plain):
        return True
    for run in re.findall(r"\d+(?:[\s,.'’_*/-]+\d+)*", plain):           # "1 500", "1.500", "15-00", "1500.50"
        digits, parts = re.sub(r"\D", "", run), [int(float(x)) for x in re.findall(r"\d+(?:\.\d+)?", run)]
        if digits == str(private) or private in parts or re.fullmatch(rf"{private}0{{1,2}}", digits) and "." in run:
            return True
    words = re.findall(r"\d+(?:\.\d+)?|[^\W\d_]+(?:[\u0900-\u0d7f]+)*", plain)
    words = re.findall(r"\d+(?:\.\d+)?|[^\s\d,.;:!?।()\"'₹/_-]+", plain) or words
    total, part, string, some, times = 0.0, None, "", False, 1
    for w in [*words, ""]:                                            # "15 hundred", "fifteen zero zero", "एक हज़ार पाँच सौ", "1.5 thousand"
        value = float(w) if w[:1].isdigit() else FIXED.get(w, DIGIT.get(w, -1))
        if w in ("double", "triple", "डबल", "ट्रिपल", "డబుల్"):       # "fifteen double zero"
            times = 3 if w in ("triple", "ट्रिपल") else 2
            continue
        if w in SCALE:
            total, part, some = total + (1 if part is None else part) * SCALE[w], None, True
        elif value is None or w in ("and", "और", "మరియు"):
            continue
        elif value >= 0:
            string, times = string + str(int(value)) * times, 1
            part = value if part is None else part + value
        elif w in PART:
            part = PART[w] + (part or 0)
        else:
            if some and round(total + (part or 0)) == private or string == str(private):
                return True
            total, part, string, some, times = 0.0, None, "", False, 1
        if some and round(total + (part or 0)) == private or string == str(private):
            return True
    return False


MONEY = re.compile(rf"{RUPEE}|₹|\b(?:pay|paid|paying|spend|spent|spending|afford|money|cash|cost|costs|price|priced|rate|budget|amount|saved|savings|set aside|kept aside|worth|paise|paisa|paisey|grand|bucks)\b|पैस|ख़र्च|खर्च|दाम|क़ीमत|कीमत|డబ్బు|ఖర్చు|ధర", re.I)
COUNTS = re.compile(r"\d|" + whole("|".join(re.escape(w) for w in sorted({*DIGIT, *SCALE, *FIXED, *PART} - {"do", "o", "oh", "k", "g", "char", "tin", "one", "एक", "ఒక", "ek", "das", "sat", "nau", "saat"}, key=len, reverse=True))), re.I)


def tells_money(text: str) -> bool:
    """Money and any number together. There is no end to the ways of writing an amount, so this is never shared about the user."""
    return MONEY.search(text) is not None and COUNTS.search(_plain(text)) is not None


def percents(text: str) -> set[float]:
    """'18% GST' is a rate, not eighteen rupees."""
    return {float(n) for n in PERCENT.findall(_plain(text))}


def said(text: str) -> set[int]:
    """Every number in the words, small spoken ones and clock halves too. For checking answers, not prices."""
    plain = _plain(text)
    words = re.findall(r"[^\s,.;:!?।()\"']+", plain.lower())
    found = numbers(text) | {round(p) for p in percents(text)}
    found |= {VALUE[w] for w in words if w in VALUE} | {SMALL[w] for w in words if w in SMALL}
    if "half" in words or any(w in PART and PART[w] == 0.5 for w in words) or re.search(rf"న్నర|{whole('అర')}", plain):
        found.add(30)
    if "quarter" in words or "सवा" in words:
        found.add(15)
    if {"quarter", "पौने"} & set(words):
        found |= {45} | {n - 1 for n in found if 1 < n <= 12}
    return found


def is_price_of(value: int, text: str) -> bool:
    """The words call this number rupees: '₹650', '650 रुपये'."""
    plain = _plain(text)
    return re.search(rf"{RUPEE}\s*{value}(?!\d)|(?<!\d){value}\s*(?:/-|{RUPEE})", plain, re.I) is not None


def has_spelled_amount(text: str) -> bool:
    """True for 'सात हज़ार' and 'पाँच सौ'."""
    stripped = re.sub(rf"(?:\d+(?:\.\d+)?|{'|'.join(FIXED)})\s*{HUNDRED}", " ", _plain(text), flags=re.I)
    return has_spelled_thousand(text) or re.search(whole(HUNDRED), stripped, re.I) is not None


def is_range(text: str) -> bool:
    """'7 to 8 thousand' or '7000-8000' is not one price."""
    text = PHONE.sub(" ", _plain(text))
    return any(m["low"] or _near(m) for m in AMOUNT.finditer(text)) or re.search(r"(?<!\d)\d{3,}(?:\s*(?:-|to|से|నుంచి|నుండి)\s*|\s+(?:or|या|ya|లేదా)\s+)\d{3,}", text, re.I) is not None


def has_spelled_thousand(text: str) -> bool:
    """True for 'सात हज़ार': an amount we cannot check digit by digit."""
    word_k = THOUSAND.replace(r"k\b(?!\w)|", "")
    stripped = re.sub(rf"(?:\d+(?:\.\d+)?|{'|'.join(FIXED)})\s*{word_k}", " ", _plain(text), flags=re.I)
    return re.search(word_k, stripped, re.I) is not None


def rupees(value: int) -> str:
    s = str(value)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    head = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head)
    return f"{head},{tail}"


_DEPOSIT_WORDS = re.compile(r"\b(?:deposit|advance|token)\b|डिपॉ(?:ज|ज़)िट|डिपोजिट|एडवांस|टोकन|డిపాజిట్|అడ్వాన్స్|టోకెన్", re.I)
_OTHER_PERIOD = re.compile(
    r"\b(?:yearly|annual(?:ly)?|per year|a year|every year|for (?:a|1|one) year|half[- ]?yearly|quarterly|"
    r"for (?:\d+|two|three|four|five|six|twelve) months?|(?:\d+|two|three|four|five|six|twelve) months?'? (?:rent|total|advance|together|upfront))\b|"
    r"सालाना|साल (?:का|भर|के)|(?:दो|तीन|चार|छह|बारह|\d+)\s*महीन[ेों]|సంవత్సరానికి|ఏడాదికి|(?:రెండు|మూడు|నాలుగు|ఆరు|పన్నెండు|\d+)\s*నెలల", re.I)


def non_rent_numbers(words: str, per: str = "month") -> set[int]:
    """Numbers that only appear in a deposit clause or (for monthly rent) a yearly/multi-month clause."""
    clauses = [c.strip() for c in re.split(r"[.,;!?।\n]+|\b(?:and|but|plus)\b|और|लेकिन|మరియు|కానీ", words, flags=re.I) if c.strip()]
    other, plain = set(), set()
    for c in clauses:
        nums = numbers(c)
        if not nums:
            continue
        if _DEPOSIT_WORDS.search(c) or (per == "month" and _OTHER_PERIOD.search(c)):
            other |= nums
        else:
            plain |= nums
    return other - plain


_NOT_A_MONTH = re.compile(
    r"(?:\bnot (?:per |a |every )?month(?:ly)?\b|\bnot monthly\b|"
    r"महीन[ेा] (?:का )?नहीं|नहीं,? (?:महीन[ेा]|rent)|"
    r"నెల(?:కి|కు) కాదు|నెల అద్దె కాదు)", re.I)


def not_a_month_numbers(words: str) -> set[int]:
    """Numbers the owner explicitly says are a total, not a monthly rent (e.g. '11800 महीना नहीं, total है!')."""
    clauses = [c.strip() for c in re.split(r"[.,;!?।\n]+", words) if c.strip()]
    return {n for c in clauses if _NOT_A_MONTH.search(c) for n in numbers(c)}


# ---- time of day: hours are never money ----

_HOUR_WORD_VAL = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
    "एक": 1, "दो": 2, "तीन": 3, "चार": 4, "पाँच": 5, "पांच": 5, "छह": 6, "छः": 6, "छे": 6, "सात": 7, "आठ": 8, "नौ": 9, "दस": 10, "ग्यारह": 11, "बारह": 12,
    "ek": 1, "teen": 3, "chaar": 4, "char": 4, "paanch": 5, "panch": 5, "chhe": 6, "che": 6, "saat": 7, "aath": 8, "aat": 8, "nau": 9, "das": 10, "gyaarah": 11, "gyarah": 11, "baarah": 12, "barah": 12,
    "ఒకటి": 1, "ఒక": 1, "రెండు": 2, "మూడు": 3, "నాలుగు": 4, "ఐదు": 5, "ఆరు": 6, "ఏడు": 7, "ఎనిమిది": 8, "తొమ్మిది": 9, "పది": 10, "పదకొండు": 11, "పన్నెండు": 12,
    "okati": 1, "rendu": 2, "moodu": 3, "naalugu": 4, "nalugu": 4, "aidu": 5, "aaru": 6, "edu": 7, "enimidi": 8, "tommidi": 9, "padi": 10, "padakondu": 11, "pannendu": 12,
}
_HOUR_WORDS = "|".join(re.escape(w) for w in sorted(_HOUR_WORD_VAL, key=len, reverse=True))
_TIME_HALF_PRE = r"(?:(?:साढ़े|साढे|सवा|पौने|saadhe|sadhe|sava|paune)\s+)?"
_NOT_MONEY_UNIT = rf"(?!\s*(?:{THOUSAND}|{HUNDRED}|lakh|lac|लाख|లక్ష|rupees?|rs\.?|inr\b|₹|/-|रुपय|रुपए|రూపాయ))"
_TIME_POST = (
    r"(?:am|pm|a\.m\.|p\.m\.|o'?clock|oclock|बजे|baje|"
    r"గంట(?:లకు|లకి|ల|కు|లు)?|ganta(?:laku|laki|la|ku|lu)?|"
    r"lopu|lopala?|lopalaki|లోపు|లోపల|లోపట్లో|లోపలికి|"
    r"(?:ke|k)\s+andar|के\s+(?:अंदर|अन्दर)|"
    r"se\s+p[ae]h[ae]?le|से\s+पहले|"
    r"(?:ki\s+|kante\s+)?mundu|(?:కి\s+|కంటే\s+)?ముందు|"
    r"(?:ke|k)\s+baa?d|के\s+बाद|"
    r"(?:ki\s+)?t[h]?ar(?:u)?v[ae]t[h]?a|(?:కి\s+)?త(?:ర్వా|రువా)త)"
)
_TAK = r"(?:tak|तक|varaku|వరకు)"
_HOUR_DIGIT = rf"(?<!\d)(?<!\d[.,:])(?<!₹)(?<!₹ ){_TIME_HALF_PRE}(?:[01]?\d|2[0-4])(?:\.5(?=\s*{_TIME_POST})|న్నర)?(?![\d:]|[.,]\d){_NOT_MONEY_UNIT}"
_HOUR_WORD = rf"(?<!₹)(?<!₹ ){_TIME_HALF_PRE}{WORD_START}(?:{_HOUR_WORDS})(?:న్నర)?{WORD_END}{_NOT_MONEY_UNIT}"
_HOUR = rf"(?:{_HOUR_DIGIT}|{_HOUR_WORD})"
_RANGE_SEP = r"(?:\s*(?:-|to|or|ya|या|leda|లేదా|se|से|nunchi|నుంచి|nundi|నుండి)\s*)"
_TIME_PRE = (
    rf"(?:{WORD_START}(?:at|by|before|after|till|until|latest(?:\s+by)?|"
    r"night|morning|evening|afternoon|midnight|raat|rat|subah|shaam|sham|dopahar|"
    r"raatri|ratri|raathri|udayam|sayantram|madhyahnam|curfew|gate|closing|entry|"
    rf"रात|सुबह|शाम|दोपहर|गेट|రాత్రి(?:కి)?|ఉదయం|సాయంత్రం|మధ్యాహ్నం|గేట్){WORD_END}"
    rf"(?:\s+{WORD_START}(?:at|by|night|morning|evening|ko|ke|ki|को|के|కి){WORD_END})?)"
)
_COLON_TIME = (
    rf"(?<!\d)(?:[01]?\d|2[0-3]):[0-5]\d(?!\d)"
    rf"(?:\s*(?:{_TIME_POST}|{_TAK})(?!{EDGE}))*"
    rf"(?:{_RANGE_SEP}{_HOUR}(?:\s*(?:{_TIME_POST}|{_TAK})(?!{EDGE}))?|"
    rf"(?:,\s*|\s+){_HOUR}\s*(?:{_TIME_POST}|{_TAK}|కి|కు|ki|ku|ko|को)(?!{EDGE})|"
    rf",\s*{_HOUR}(?=\s*(?:$|[.?!।])))?"
)
_POST_TIME = rf"(?:{_HOUR}{_RANGE_SEP})?{_HOUR}\s*{_TIME_POST}(?!{EDGE})(?:\s*{_TAK}(?!{EDGE}))?"
_PRE_TIME = rf"{_TIME_PRE}\s+{_HOUR}(?:{_RANGE_SEP}{_HOUR})?(?:\s*(?:{_TIME_POST}|{_TAK})(?!{EDGE}))?"
_HALF_PAIR = rf"(?:(?:साढ़े|साढे|saadhe|sadhe)\s+(?:{_HOUR_DIGIT}|{_HOUR_WORD})|(?:[01]?\d|2[0-4]|{WORD_START}(?:{_HOUR_WORDS}))న్నర)\s*,\s*{_HOUR}\s*(?:{_TIME_POST}|{_TAK})(?!{EDGE})"
_SPOKEN_CLOCK = rf"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)\s+(?:fifteen|thirty|forty[- ]?five)\b|\b(?:half past|quarter (?:past|to))\s+{_HOUR}"
TIME_EXPR = re.compile(rf"{_COLON_TIME}|{_HALF_PAIR}|{_POST_TIME}|{_PRE_TIME}|{_SPOKEN_CLOCK}", re.I)


def _ascii_digits(text: str) -> str:
    """Convert Unicode digits to ASCII 1-to-1, preserving character offsets."""
    return "".join(str(unicodedata.digit(c)) if c.isdigit() and unicodedata.digit(c, None) is not None else c for c in text)


def time_spans(text: str) -> list[tuple[int, int]]:
    """Sorted, non-overlapping spans of time-of-day expressions in `text`."""
    spans: list[tuple[int, int]] = []
    for m in TIME_EXPR.finditer(_ascii_digits(text)):
        if spans and m.start() <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(spans[-1][1], m.end()))
        else:
            spans.append(m.span())
    return spans


def strip_times(text: str) -> str:
    """`text` with every time-of-day expression blanked out."""
    spans = time_spans(text)
    if not spans:
        return text
    out, at = [], 0
    for a, b in spans:
        out.extend((text[at:a], " "))
        at = b
    out.append(text[at:])
    return "".join(out)


def time_numbers(text: str) -> set[int]:
    """Numbers that only appear inside a time-of-day expression (e.g. '10:30, 11 lopu' -> {10, 30, 11})."""
    spans = time_spans(text)
    if not spans:
        return set()
    in_time: set[int] = set()
    for a, b in spans:
        chunk = text[a:b]
        in_time |= said(chunk)
        for w in re.findall(r"[^\s,.;:!?।()\"'-]+", chunk.lower()):
            base = w[:-4] if w.endswith("న్నర") else w
            if base in _HOUR_WORD_VAL:
                in_time.add(_HOUR_WORD_VAL[base])
                if w.endswith("న్నర"):
                    in_time.add(30)
    return in_time - numbers(strip_times(text))


def is_time_amount(amount: int, text: str, english: str = "") -> bool:
    """True when `amount` only comes from a time of day in `text` (or its translation), e.g. '10:30, 11 lopu' -> 11 or 11000."""
    if not amount or amount <= 0:
        return False
    outside_text = strip_times(text)
    outside = numbers(outside_text)
    if amount in outside:
        return False
    if amount % 1000 == 500 and re.search(rf"(?<!\d){amount // 1000}\.5(?!\d)", _ascii_digits(outside_text)):
        return False

    def from_time(t: str) -> bool:
        t_nums = time_numbers(t)
        if not t_nums:
            return False
        if amount in t_nums or (amount % 1000 == 0 and amount // 1000 in t_nums):
            return True
        if amount % 1000 == 500 and amount // 1000 in t_nums and 30 in t_nums:
            return True
        if 100 <= amount <= 2359:
            h, m = divmod(amount, 100)
            if m < 60 and re.search(rf"(?<!\d)0?{h}:{m:02d}(?!\d)", _ascii_digits(t)):
                return True
        return False

    return from_time(text) or (bool(english) and not outside and from_time(english))
