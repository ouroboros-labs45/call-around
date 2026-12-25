"""Find numbers in what people say, in any of the scripts we handle."""
import re
import unicodedata

THOUSAND = r"(?:k\b(?!\w)|thousand|hazaa?r|हज़ार|हजार|వేలు|వేల|వెయ్యి)"
HUNDRED = r"(?:hundred|सौ|sau|వందలు|వందల|వంద)"
PART = {"साढ़े": 0.5, "साढे": 0.5, "saadhe": 0.5, "sadhe": 0.5, "सवा": 0.25, "sava": 0.25, "पौने": -0.25, "paune": -0.25}
FIXED = {"डेढ़": 1.5, "डेढ": 1.5, "dedh": 1.5, "ढाई": 2.5, "dhai": 2.5}
PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")
AMOUNT = re.compile(
    rf"(?:(?P<low>\d+(?:\.\d+)?)\s*(?:-|to|से|నుంచి|నుండి)\s*)?"       # "7 to 8 thousand" is 7000 and 8000
    rf"(?:(?P<part>{'|'.join(PART)})\s*)?(?P<n>\d+(?:\.\d+)?|{'|'.join(FIXED)})\s*"
    rf"(?:{THOUSAND}(?:\s*(?:(?P<rest>[1-9]\d\d)(?!\d)|(?P<tail>[1-9])\s*{HUNDRED}))?|(?P<hundred>{HUNDRED}))", re.I)


ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
VALUE = {w: i for i, w in enumerate(ONES)} | {w: 20 + 10 * i for i, w in enumerate(TENS)}
SPOKEN = re.compile(rf"\b(?:{'|'.join(VALUE)})(?:[\s-]+(?:and\s+)?(?:{'|'.join(VALUE)}|hundred|thousand))*\b", re.I)


# Small numbers said as words, for checking times and counts ("10 pm", "2 months"). Never used as a price.
SMALL = {w: i for i, w in enumerate("शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह".split())}
SMALL |= {"पांच": 5, "पाच": 5, "छः": 6, "छे": 6, "पंद्रह": 15, "बीस": 20, "तीस": 30, "पैंतालीस": 45, "साठ": 60, "नब्बे": 90}
SMALL |= {w: i for i, w in enumerate("సున్నా ఒకటి రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది పది పదకొండు పన్నెండు".split())}
SMALL |= {"ఒక": 1, "రెండున్నర": 2, "పదిహేను": 15, "ఇరవై": 20, "ముప్పై": 30, "అరవై": 60}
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


def _plain(text: str) -> str:
    text = unicodedata.normalize("NFC", text).replace("ज़", "ज़").replace("ढ़", "ढ़")
    text = "".join(str(unicodedata.digit(c)) if c.isdigit() and unicodedata.digit(c, None) is not None else c for c in text)
    text = re.sub(r"(?<=\d),(?=\d)", "", text)
    return SPOKEN.sub(_english, re.sub(r"(?<![\d.])(\d+)\.0{1,2}(?![\d.])", r"\1", text))      # "1500.00" is 1500


def numbers(text: str) -> set[int]:
    """'7,500', '७५००', '7.5 हज़ार', 'साढ़े 7 हज़ार' and '7 వేల 500' all give 7500."""
    found: set[int] = set()

    def take(match: re.Match) -> str:
        unit = 100 if match["hundred"] else 1000
        value = FIXED.get(match["n"].lower()) or float(match["n"])
        value += PART.get((match["part"] or "").lower(), 0)
        found.add(round(value * unit) + int(match["rest"] or 0) + 100 * int(match["tail"] or 0))
        if match["low"]:
            found.add(round(float(match["low"]) * unit))
        return " "

    rest = AMOUNT.sub(take, PHONE.sub(" ", PERCENT.sub(" ", _plain(text))))
    found.update(int(n) for n in re.findall(r"(?<!\d)(?<!\d\.)\d+(?!\d|\.\d)", rest))
    return found


DIGIT = {**VALUE, **SMALL, "double": None, "ज़ीरो": 0, "जीरो": 0, "జీరో": 0, "o": 0, "oh": 0, **{w: n for n, ws in enumerate("ek/do dho/teen tin/char chaar/paanch panch/chhe cheh chah/saat sat/aath aat/nau/das/gyarah/barah".split("/"), 1) for w in ws.split()},
         "pandrah": 15, "bees": 20, "pachees": 25, "pacchis": 25, "tees": 30, "pachaas": 50, "pachas": 50, "पच्चीस": 25, "पचास": 50}
SCALE = {"k": 1000, "thousand": 1000, "hazar": 1000, "hazaar": 1000, "हज़ार": 1000, "हजार": 1000, "వేలు": 1000, "వేల": 1000, "వెయ్యి": 1000, "hundred": 100, "sau": 100, "सौ": 100, "వందలు": 100, "వందల": 100, "వంద": 100,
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
    total, part, string, some = 0.0, None, "", False
    for w in [*words, ""]:                                            # "15 hundred", "fifteen zero zero", "एक हज़ार पाँच सौ", "1.5 thousand"
        value = float(w) if w[:1].isdigit() else FIXED.get(w, DIGIT.get(w, -1))
        if w in SCALE:
            total, part, some = total + (1 if part is None else part) * SCALE[w], None, True
        elif value is None or w in ("and", "और", "మరియు"):
            continue
        elif value >= 0:
            string += str(int(value))
            part = value if part is None else part + value
        elif w in PART:
            part = PART[w] + (part or 0)
        else:
            if some and round(total + (part or 0)) == private or string == str(private):
                return True
            total, part, string, some = 0.0, None, "", False
        if some and round(total + (part or 0)) == private or string == str(private):
            return True
    return False


def extra_cost(text: str | None) -> int:
    """Rupees they put on "other charges". "delivery 40" is 40; "2 coats, 300 extra" is 300; "after 10 km" and "15 per km" are not totals."""
    total = 0
    for part in re.split(r"[;+]|,(?!\d)|\band\b", PERCENT.sub(" ", _plain(text or ""))):
        for m in re.finditer(rf"({RUPEE}\s*)?(?<![\d.])(\d+)(?![\d.]|(?:st|nd|rd|th)\b)(\s*(?:/-|{RUPEE}))?", part, re.I):
            before, after, money = part[:m.start()], part[m.end():], bool(m[1] or m[3])
            if re.match(r"\s*(?:per|a|an|each|/)\s*(?:km|kms|kilometres?|hours?|hrs?|minutes?|units?|kg|sq)\b", after, re.I):
                continue
            if not money and (int(m[2]) < 5 or re.match(r"\s*(?:-\s*)?(?:days?|weeks?|months?|years?|hours?|hrs?|min(?:ute)?s?|km|kms|kg|litres?|floors?|people|persons?|am|pm|o'clock|inch|feet|pieces?|visits?|times)\b", after, re.I)
                              or re.search(r"\b(?:floor|after|within|by|before|above|beyond|no\.?)\s*$", before, re.I)):
                continue
            total += int(m[2])
    return total


def percents(text: str) -> set[float]:
    """'18% GST' is a rate, not eighteen rupees."""
    return {float(n) for n in PERCENT.findall(_plain(text))}


def said(text: str) -> set[int]:
    """Every number in the words, small spoken ones and clock halves too. For checking answers, not prices."""
    plain = _plain(text)
    words = re.findall(r"[^\s,.;:!?।()\"']+", plain.lower())
    found = numbers(text) | {round(p) for p in percents(text)}
    found |= {VALUE[w] for w in words if w in VALUE} | {SMALL[w] for w in words if w in SMALL}
    if "half" in words or any(w in PART and PART[w] == 0.5 for w in words) or re.search(r"న్నర|అర\b", plain):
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
    return has_spelled_thousand(text) or re.search(rf"(?<!\w){HUNDRED}(?!\w)", AMOUNT.sub(" ", _plain(text)), re.I) is not None


def is_range(text: str) -> bool:
    """'7 to 8 thousand' or '7000-8000' is not one price."""
    text = PHONE.sub(" ", _plain(text))
    return any(m["low"] for m in AMOUNT.finditer(text)) or re.search(r"(?<!\d)\d{3,}\s*(?:-|to|से|నుంచి|నుండి)\s*\d{3,}", text) is not None


def has_spelled_thousand(text: str) -> bool:
    """True for 'सात हज़ार': an amount we cannot check digit by digit."""
    return re.search(THOUSAND.replace(r"k\b(?!\w)|", ""), AMOUNT.sub(" ", _plain(text)), re.I) is not None


def rupees(value: int) -> str:
    s = str(value)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    head = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head)
    return f"{head},{tail}"
