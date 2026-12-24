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
    return SPOKEN.sub(_english, re.sub(r"(?<=\d),(?=\d)", "", text))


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

    rest = AMOUNT.sub(take, PHONE.sub(" ", _plain(text)))
    found.update(int(n) for n in re.findall(r"(?<!\d)(?<!\d\.)\d+(?!\d|\.\d)", rest))
    return found


def is_range(text: str) -> bool:
    """'7 to 8 thousand' or '7000-8000' is not one price."""
    text = PHONE.sub(" ", _plain(text))
    return any(m["low"] for m in AMOUNT.finditer(text)) or re.search(r"\d{4,}\s*(?:-|to|से|నుంచి|నుండి)\s*\d{4,}", text) is not None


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
