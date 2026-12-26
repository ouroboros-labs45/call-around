"""How an amount sounds. Inside the program our lines have digits, so that they can be checked; what is spoken and shown has words:
₹6,500 is "साढ़े छह हज़ार", or just "साढ़े छह" when both sides are talking in thousands. And the other way round: "8 कर दो" is 8000."""
import re

from .money import _plain, numbers

HINDI = ("शून्य एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस "
         "तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चौवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास "
         "पचास इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर "
         "सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उनासी अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी "
         "नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे").split()


def _hindi(n: int, top: bool = True) -> str:
    if n < 100:
        return HINDI[n]
    for unit, name in ((10_000_000, "करोड़"), (100_000, "लाख"), (1000, "हज़ार"), (100, "सौ")):
        if n < unit:
            continue
        whole, rest = divmod(n, unit)
        if unit == 1000 and 11 <= n // 100 < 25 and n // 100 not in (15, 20) and rest:          # "बाईस सौ"
            return f"{HINDI[n // 100]} सौ" + (f" {HINDI[n % 100]}" if n % 100 else "")
        if top and rest * 2 == unit:                                                                     # half
            return {1: "डेढ़", 2: "ढाई"}.get(whole, f"साढ़े {_hindi(whole)}") + f" {name}"
        if top and unit >= 1000 and rest * 4 == unit and whole > 1:
            return f"सवा {_hindi(whole)} {name}"
        if top and unit >= 1000 and rest * 4 == unit * 3 and whole > 1:
            return f"पौने {_hindi(whole + 1)} {name}"
        return f"{_hindi(whole)} {name}" + (f" {_hindi(rest, False)}" if rest else "")
    raise ValueError(n)


WORDS = {"hi-IN": _hindi}
MONTH = {"hi-IN": "महीना"}
RUPEE = re.compile(r"₹(\d[\d,]*)")


def aloud(text: str, lang: str, per: str = "job") -> str:
    """Our line, as it is said. An amount on its own, in a month's rent, loses its "thousand", the way people bargain. With "a month" next to it, it is said in full."""
    if not (words := WORDS.get(lang)):
        return text

    def say(m: re.Match) -> str:
        n, full = int(m[1].replace(",", "")), text[m.end():].lstrip().startswith(MONTH[lang])
        said = words(n)
        return re.sub(r" हज़ार$", "", said) if per == "month" and not full and 3000 <= n < 100_000 and n % 500 == 0 else said
    text = RUPEE.sub(say, text)
    return re.sub(r"(?<![\d:.,-])(\d{1,2})(?![\d:.,-]*\d|:|\s*(?:am|pm)\b)", lambda m: words(int(m[1])), text)


# ---- the other way: what they mean by "eight" ----

NUMBER = {w: i for i, w in enumerate(HINDI)} | {"पांच": 5, "छः": 6, "छे": 6, "छै": 6}
NUMBER |= {w: i for i, w in enumerate("సున్నా ఒకటి రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది పది పదకొండు పన్నెండు పదమూడు పద్నాలుగు పదిహేను".split())}
NUMBER |= {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
HALVES = {"साढ़े": 0.5, "साढे": 0.5, "saadhe": 0.5, "sadhe": 0.5, "सवा": 0.25, "पौने": -0.25}
_SMALL = "|".join(sorted(map(re.escape, NUMBER), key=len, reverse=True))
# what makes a small number something else: a time, a date, a count, or a thousand said in full
NOT_SHORT = (r"(?!\s*(?:%|per ?cent|बजे|तारी|दिन|महीन|साल|घंट|मिनट|मंज़िल|लोग|किलो|जन|बार|नंबर|हज़ार|हजार|सौ|लाख|k\b|am\b|pm\b|o'clock|days?\b|months?\b|years?\b|hours?\b|minutes?\b|th\b|st\b|nd\b|rd\b|people|persons?\b|box(?:es)?\b|trips?\b|pieces?\b|sharing|times?\b|km\b|floors?\b|beds?\b|rooms?\b|thousand|hundred|"
             r"గంట|తారీ|రోజు|నెల|ఏళ్|సంవత్స|మంది|వేల|వెయ్యి|వంద|జనవరి|january|february|जनवरी|फरवरी|[:/]\d))")
SHORT = re.compile(rf"(?<![\w.:/₹])(?:(?P<part>{'|'.join(HALVES)})\s+)?(?:(?P<digits>\d{{1,2}}(?:\.5)?)|(?P<word>{_SMALL}))(?![\w.:/]|\.\d)(?:\s*(?P<half>and a half|న్నర))?(?:\s+(?P<tail>\d00|[1-9]\s*(?:सौ|hundred|వందల?)|(?P<tw>{_SMALL})\s+(?:सौ|hundred|వందల?)))?{NOT_SHORT}", re.I)

# a small number next to one of these is that charge, not the rent
A_CHARGE = re.compile(r"charge|deposit|advance|maintenance|electric|current|bill|water|delivery|extra|separate|token|चार्ज|डिपॉ|डिपो|एडवांस|मेंटे|बिजली|बिल|पानी|अलग|ऊपर से|టోకెన్|ఛార్జ|చార్జ|డిపా|అడ్వాన్స్|మెయింటె|కరెంట్|బిల్|నీళ్|విడిగా|అదనం", re.I)


def in_full(text: str, near: int | None) -> str:
    """"8 कर दो" with "8000 कर दो" written out, when prices here are in thousands and 8000 could be the price. `near`: a price they or we named.
    The price is always read back in full before it counts."""
    if not near or near < 3000 or any(n >= near / 3 for n in numbers(text)):
        return text

    def full(m: re.Match) -> str:
        if A_CHARGE.search(re.split(r"[,.।?!;]", m.string[:m.start()])[-1] + re.split(r"[,.।?!;]", m.string[m.end():])[0]):
            return m[0]
        value = float(m["digits"]) if m["digits"] else NUMBER[(m["word"]).lower()]
        value += HALVES.get((m["part"] or "").lower(), 0) + (0.5 if m["half"] else 0)
        tail = 0
        if m["tail"]:
            tail = NUMBER[m["tw"].lower()] * 100 if m["tw"] else (lambda d: d if d >= 100 else d * 100)(int(re.match(r"\d+", m["tail"])[0]))
        amount = round(value * 1000) + tail
        return str(amount) if near * 0.45 <= amount <= near * 1.7 else m[0]
    plain = _plain(text)
    out = SHORT.sub(full, plain)
    return out if out != plain else text
