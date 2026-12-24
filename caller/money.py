"""Find numbers in what people say, in any of the scripts we handle."""
import re
import unicodedata

THOUSAND = r"(?:k\b|thousand|hazaa?r|हज़ार|हजार|వేలు|వేల|వెయ్యి)"
HALF = r"(?:साढ़े|साढे|saadhe|sadhe)"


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
    """'7,500', '७५००', '7.5 हज़ार' and 'साढ़े 7 हज़ार' all give 7500."""
    text = _plain(text)
    found: set[int] = set()

    def take(match: re.Match) -> str:
        value = float(match["n"]) + (0.5 if match["half"] else 0)
        found.add(round(value * 1000))
        return " "

    rest = re.sub(rf"(?P<half>{HALF}\s*)?(?P<n>\d+(?:\.\d+)?)\s*{THOUSAND}", take, text, flags=re.I)
    found.update(int(n) for n in re.findall(r"(?<![\d.])\d+(?![\d]|\.\d)", rest))
    return found


def has_spelled_thousand(text: str) -> bool:
    """True for 'सात हज़ार': an amount we cannot check digit by digit."""
    rest = re.sub(rf"\d+(?:\.\d+)?\s*{THOUSAND}", " ", _plain(text), flags=re.I)
    return re.search(THOUSAND, rest, re.I) is not None


def rupees(value: int) -> str:
    s = str(value)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    head = re.sub(r"(?<=\d)(?=(\d\d)+$)", ",", head)
    return f"{head},{tail}"
