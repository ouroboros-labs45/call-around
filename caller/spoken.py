"""How an amount sounds. Inside the program our lines have digits, so that they can be checked; what is spoken and shown has words:
₹6,500 is "साढ़े छह हज़ार", or just "साढ़े छह" when both sides are talking in thousands. And the other way round: "8 कर दो" is 8000."""
import re
import unicodedata
from functools import cache, partial

from .money import _plain, numbers, time_spans
from .numerals import ONES, THOUSANDS
from .switch import EDGE, WORD_END, WORD_START
from .tongues import ONE_BEFORE, TONGUES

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


# The same Hindi number words in English letters, made from the number and never from transliteration
HINDI_ROMAN = ("shoonya ek do teen chaar paanch chhah saat aath nau das gyaarah baarah terah chaudah pandrah solah satrah atthaarah unnees "
               "bees ikkees baaees teyees chaubees pachchees chhabbees sattaees atthaaees untees tees iktees battees taintees chauntees paintees chhattees "
               "saintees adtees untaalees chaalees iktaalees bayaalees taintaalees chavaalees paintaalees chhiyaalees saintaalees adtaalees unchaas "
               "pachaas ikyaavan baavan tirpan chauvan pachpan chhappan sattaavan atthaavan unsath saath iksath baasath tirsath chaunsath painsath "
               "chhiyaasath sadsath adsath unhattar sattar ikhattar bahattar tihattar chauhattar pachhattar chhihattar sathattar athhattar unaasi "
               "assi ikyaasi bayaasi tiraasi chauraasi pachaasi chhiyaasi sattaasi atthaasi navaasi nabbe ikyaanve baanve tiraanve chauraanve "
               "pachaanve chhiyaanve sattaanve atthaanve ninyaanve").split()
HINDI_ROMAN_WORDS = dict(zip(HINDI.split() if isinstance(HINDI, str) else HINDI, HINDI_ROMAN)) | {
    "साढ़े": "saadhe", "डेढ़": "dedh", "ढाई": "dhaai", "सवा": "savaa", "पौने": "paune", "सौ": "sau", "हज़ार": "hazaar", "हजार": "hazaar", "लाख": "laakh", "करोड़": "karod"}
HINDI_ROMAN_WORDS = {unicodedata.normalize("NFC", k): v for k, v in HINDI_ROMAN_WORDS.items()}      # "ढ़" may be one letter or two
_HINDI_RUN = re.compile(r"(?<![\u0900-\u0963\u0966-\u097f])(?:" + "|".join(sorted(map(re.escape, HINDI_ROMAN_WORDS), key=len, reverse=True)) + r")(?:\s+(?:"
                        + "|".join(sorted(map(re.escape, HINDI_ROMAN_WORDS), key=len, reverse=True)) + r"))*(?![\u0900-\u0963\u0966-\u097f])")


def roman_amount(n: int) -> str:
    """₹6,500 spoken in Hindi, in English letters: "saadhe chhah hazaar"."""
    return " ".join(HINDI_ROMAN_WORDS[w] for w in _hindi(n).split())


def hindi_number_runs(text: str) -> list[tuple[int, int, str]]:
    """Spans of Hindi number words in a line, with their English letters, so that transliteration never touches an amount."""
    text = unicodedata.normalize("NFC", text)
    plain = {unicodedata.normalize("NFC", w) for w in HINDI.split()} if isinstance(HINDI, str) else {unicodedata.normalize("NFC", w) for w in HINDI}
    return [(m.start(), m.end(), " ".join(HINDI_ROMAN_WORDS[w] for w in m[0].split())) for m in _HINDI_RUN.finditer(text)
            if len(m[0].split()) > 1 or m[0] not in plain]          # "कर दो" stays a word for transliteration; "डेढ़" or "छह हज़ार" is an amount


# hundreds one to nine: on their own, and with something after them
HUNDREDS = {
    "ta-IN": ("நூறு இருநூறு முந்நூறு நானூறு ஐநூறு அறுநூறு எழுநூறு எண்ணூறு தொள்ளாயிரம்", "நூற்று இருநூற்று முந்நூற்று நானூற்று ஐநூற்று அறுநூற்று எழுநூற்று எண்ணூற்று தொள்ளாயிரத்து"),
    "kn-IN": ("ನೂರು ಇನ್ನೂರು ಮುನ್ನೂರು ನಾನೂರು ಐನೂರು ಆರುನೂರು ಏಳುನೂರು ಎಂಟುನೂರು ಒಂಬೈನೂರು", "ನೂರ ಇನ್ನೂರ ಮುನ್ನೂರ ನಾನೂರ ಐನೂರ ಆರುನೂರ ಏಳುನೂರ ಎಂಟುನೂರ ಒಂಬೈನೂರ"),
    "ml-IN": ("നൂറ് ഇരുന്നൂറ് മുന്നൂറ് നാനൂറ് അഞ്ഞൂറ് അറുനൂറ് എഴുനൂറ് എണ്ണൂറ് തൊള്ളായിരം", "നൂറ്റി ഇരുന്നൂറ്റി മുന്നൂറ്റി നാനൂറ്റി അഞ്ഞൂറ്റി അറുനൂറ്റി എഴുനൂറ്റി എണ്ണൂറ്റി തൊള്ളായിരത്തി"),
    "mr-IN": ("शंभर दोनशे तीनशे चारशे पाचशे सहाशे सातशे आठशे नऊशे", "एकशे दोनशे तीनशे चारशे पाचशे सहाशे सातशे आठशे नऊशे"),
    "bn-IN": ("একশো দুশো তিনশো চারশো পাঁচশো ছশো সাতশো আটশো নশো",) * 2,
    "gu-IN": ("સો બસો ત્રણસો ચારસો પાંચસો છસો સાતસો આઠસો નવસો", "એકસો બસો ત્રણસો ચારસો પાંચસો છસો સાતસો આઠસો નવસો"),
    "pa-IN": ("ਸੌ|ਦੋ ਸੌ|ਤਿੰਨ ਸੌ|ਚਾਰ ਸੌ|ਪੰਜ ਸੌ|ਛੇ ਸੌ|ਸੱਤ ਸੌ|ਅੱਠ ਸੌ|ਨੌਂ ਸੌ", "ਇੱਕ ਸੌ|ਦੋ ਸੌ|ਤਿੰਨ ਸੌ|ਚਾਰ ਸੌ|ਪੰਜ ਸੌ|ਛੇ ਸੌ|ਸੱਤ ਸੌ|ਅੱਠ ਸੌ|ਨੌਂ ਸੌ"),
    "od-IN": ("ଶହେ|ଦୁଇ ଶହ|ତିନି ଶହ|ଚାରି ଶହ|ପାଞ୍ଚ ଶହ|ଛଅ ଶହ|ସାତ ଶହ|ଆଠ ଶହ|ନଅ ଶହ", "ଶହେ|ଦୁଇ ଶହ|ତିନି ଶହ|ଚାରି ଶହ|ପାଞ୍ଚ ଶହ|ଛଅ ଶହ|ସାତ ଶହ|ଆଠ ଶହ|ନଅ ଶହ"),
    "te-IN": ("వంద|రెండు వందలు|మూడు వందలు|నాలుగు వందలు|ఐదు వందలు|ఆరు వందలు|ఏడు వందలు|ఎనిమిది వందలు|తొమ్మిది వందలు", "నూట|రెండు వందల|మూడు వందల|నాలుగు వందల|ఐదు వందల|ఆరు వందల|ఏడు వందల|ఎనిమిది వందల|తొమ్మిది వందల"),
}
# one thousand, several thousand, and the same two with something after them
THOUSAND = {"kn-IN": ("ಸಾವಿರ", "{0} ಸಾವಿರ", "ಸಾವಿರದ", "{0} ಸಾವಿರದ"), "te-IN": ("వెయ్యి", "{0} వేలు", "వెయ్యి", "{0} వేల"),
            **{g: (f"{one} {w}", "{0} " + w) * 2 for g, one, w in (("mr-IN", "एक", "हजार"), ("bn-IN", "এক", "হাজার"), ("gu-IN", "એક", "હજાર"), ("pa-IN", "ਇੱਕ", "ਹਜ਼ਾਰ"), ("od-IN", "ଏକ", "ହଜାର"))}}
LAKH = {"ta-IN": ("லட்சம்", "லட்சத்து"), "kn-IN": ("ಲಕ್ಷ", "ಲಕ್ಷದ"), "ml-IN": ("ലക്ഷം", "ലക്ഷത്തി"), "te-IN": ("లక్ష", "లక్ష"),
        "mr-IN": ("लाख",) * 2, "bn-IN": ("লাখ",) * 2, "gu-IN": ("લાખ",) * 2, "pa-IN": ("ਲੱਖ",) * 2, "od-IN": ("ଲକ୍ଷ",) * 2}
# one and a half, two and a half, and "half more than" for the rest, said with thousands
HALF = {"mr-IN": ("दीड", "अडीच", "साडे{0}"), "bn-IN": ("দেড়", "আড়াই", "সাড়ে {0}"), "gu-IN": ("દોઢ", "અઢી", "સાડા {0}"), "pa-IN": ("ਡੇਢ", "ਢਾਈ", "ਸਾਢੇ {0}"), "od-IN": ("ଦେଢ଼", "ଅଢ଼େଇ", "ସାଢ଼େ {0}")}


def _words(g: str, n: int) -> str:
    if n < 100:
        return ONES[g][n]
    if n < 1000:
        hundreds = [x.split("|" if "|" in x else " ") for x in HUNDREDS[g]]
        return hundreds[0][n // 100 - 1] if n % 100 == 0 else f"{hundreds[1][n // 100 - 1]} {ONES[g][n % 100]}"
    if n < 100_000:
        whole, rest = divmod(n, 1000)
        if rest == 500 and g in HALF:
            one, two, more = HALF[g]
            return f"{one if whole == 1 else two if whole == 2 else more.format(ONES[g][whole])} {THOUSAND[g][1].split()[-1]}"
        if g in THOUSANDS:
            said = THOUSANDS[g][whole - 1]
            said = said if not rest else said[:-2] + "த்து" if g == "ta-IN" else said[:-1] + "ത്തി"
        else:
            said = THOUSAND[g][(whole > 1) + 2 * bool(rest)].format(ONES[g][whole])
        return said + (f" {_words(g, rest)}" if rest else "")
    if n < 10_000_000:
        whole, rest = divmod(n, 100_000)
        return f"{'ஒரு' if g == 'ta-IN' and whole == 1 else 'ഒരു' if g == 'ml-IN' and whole == 1 else 'ఒక' if g == 'te-IN' and whole == 1 else ONES[g][whole]} {LAKH[g][bool(rest)]}" + (f" {_words(g, rest)}" if rest else "")
    raise ValueError(n)


EN_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
EN_TENS = "twenty thirty forty fifty sixty seventy eighty ninety".split()


def _english(n: int) -> str:
    if n < 20:
        return EN_ONES[n]
    if n < 100:
        t, r = divmod(n, 10)
        return EN_TENS[t - 2] + (f" {EN_ONES[r]}" if r else "")
    for unit, name in ((10_000_000, "crore"), (100_000, "lakh"), (1000, "thousand"), (100, "hundred")):
        if n >= unit:
            whole, rest = divmod(n, unit)
            return f"{_english(whole)} {name}" + (f" {_english(rest)}" if rest else "")
    raise ValueError(n)


WORDS = {"hi-IN": _hindi, "en-IN": _english} | {g: partial(_words, g) for g in ("te-IN", *TONGUES)}
RUPEE = re.compile(r"₹(\d[\d,]*)")


def aloud(text: str, lang: str, per: str = "job") -> str:
    """Our line, as it is said. Every amount is spoken in full with its unit."""
    if not (words := WORDS.get(lang)):
        return text
    text = RUPEE.sub(lambda m: words(int(m[1].replace(",", ""))), text)
    if lang == "te-IN":                         # "ఏడు వేలు కి" is said "ఏడు వేలకి"
        text = re.sub(rf"(వే|వంద)లు కి{WORD_END}", r"\1లకి", text)
    if lang == "en-IN":
        return text
    def small(m: re.Match) -> str:
        n = int(m[1])
        if n == 1 and lang in ONE_BEFORE and re.match(r"\s+[^\s\d.,!?।]", text[m.end():]):
            return ONE_BEFORE[lang]
        return words(n)
    return re.sub(r"(?<![\d:.,-])(\d{1,2})(?![\d:.,-]*\d|:|\s*(?:am|pm)\b)", small, text)


# ---- the other way: what they mean by "eight" ----

NUMBER = {w: i for i, w in enumerate(HINDI)} | {"पांच": 5, "छः": 6, "छे": 6, "छै": 6, "डेढ़": 1.5, "डेढ": 1.5, "dedh": 1.5, "ढाई": 2.5, "dhai": 2.5}
NUMBER |= {w: i for i, w in enumerate("సున్నా ఒకటి రెండు మూడు నాలుగు ఐదు ఆరు ఏడు ఎనిమిది తొమ్మిది పది పదకొండు పన్నెండు పదమూడు పద్నాలుగు పదిహేను".split())}
NUMBER |= {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split())}
HALVES = {"साढ़े": 0.5, "साढे": 0.5, "saadhe": 0.5, "sadhe": 0.5, "सवा": 0.25, "sava": 0.25, "पौने": -0.25, "paune": -0.25}
_SMALL = "|".join(sorted(map(re.escape, NUMBER), key=len, reverse=True))
MONTHS = (r"(?:january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|aug|sept?|oct|nov|dec|जनवरी|फरवरी|फ़रवरी|मार्च|अप्रैल|मई|जून|जुलाई|अगस्त|सितंबर|सितम्बर|अक्टूबर|अक्तूबर|नवंबर|नवम्बर|दिसंबर|दिसम्बर|"
         rf"జనవరి|ఫిబ్రవరి|మార్చి|ఏప్రిల్|మే|జూన్|జూలై|ఆగస్టు|సెప్టెంబర్|అక్టోబర్|నవంబర్|డిసెంబర్){WORD_END}")
AFTER_MONTH = re.compile(rf"{WORD_START}{MONTHS}\s*$", re.I)       # "January 5"
# what makes a small number something else: a time, a date, a count, or a thousand said in full
NOT_SHORT = (r"(?!\s*-?\s*(?:%|(?:to|or) \d+ hundred\b|per ?cent|and (?:a )?half\b|న్నర|बजे|तारी|दिन|महीन|साल|घंट|मिनट|मंज़िल|लोग|किलो|जन|बार|नंबर|हज़ार|हजार|सौ|लाख|k\b|am\b|pm\b|o'clock|days?\b|months?\b|years?\b|hours?\b|minutes?\b|th\b|st\b|nd\b|rd\b|people|persons?\b|box(?:es)?\b|trips?\b|pieces?\b|sharing|times?\b|km\b|kgs?\b|weeks?\b|floors?\b|beds?\b|rooms?\b|thousand|hundred|"
             r"గంట|తారీ|రోజు|నెల|ఏళ్|సంవత్స|మంది|వేల|వెయ్యి|వంద|" + MONTHS + r"|[:/]\d|तारख|वाज|दिवस|वर्ष|तास|मिनिट|माणस|[\u0980-\u0bff\u0c80-\u0d7f]))")      # in the newer languages a word after it could be any of these: then it stays as it is
SHORT = re.compile(rf"(?<!{EDGE[:-1]}.:/₹])(?:(?P<part>{'|'.join(HALVES)})\s+)?(?:(?P<digits>\d{{1,2}}(?:\.5)?)|(?P<word>{_SMALL}))(?P<half>న్నర|\s+and (?:a )?half)?(?!{EDGE[:-1]}.:/]|\.\d)(?:\s+(?P<tail>\d00|[1-9]\s*(?:सौ|hundred|వందల?)|(?P<tw>{_SMALL})\s+(?:सौ|hundred|వందల?)))?{NOT_SHORT}", re.I)

# a small number next to one of these is that charge, not the rent
A_CHARGE = re.compile(r"charge|deposit|advance|maintenance|electric|current|bill|water|delivery|extra|separate|token|चार्ज|डिपॉ|डिपो|एडवांस|मेंटे|बिजली|बिल|पानी|अलग|ऊपर से|టోకెన్|ఛార్జ|చార్జ|డిపా|అడ్వాన్స్|మెయింటె|కరెంట్|బిల్|నీళ్|విడిగా|అదనం", re.I)
BEFORE_TIME = re.compile(r"(?:\b(?:at|by|before|after|till|until|curfew|gate|closing|entry|floor|room|bed)\b|रात|गेट|फ्लोर|గేట్|ఫ్లోర్)\s*$", re.I)


def in_full(text: str, near: int | None) -> str:
    """"8 कर दो" with "8000 कर दो" written out, when prices here are in thousands and 8000 could be the price. `near`: a price they or we named.
    The price is always read back in full before it counts."""
    if not near or near < 3000 or any(n >= near / 3 for n in numbers(text)):
        return text
    plain = _plain(text)
    times = time_spans(plain)

    def full(m: re.Match) -> str:
        if any(a < m.end() and m.start() < b for a, b in times):
            return m[0]
        if AFTER_MONTH.search(m.string[:m.start()]) or BEFORE_TIME.search(m.string[:m.start()]):
            return m[0]
        if A_CHARGE.search(re.split(r"[,.।?!;]", m.string[:m.start()])[-1] + re.split(r"[,.।?!;]", m.string[m.end():])[0]):
            return m[0]
        value = float(m["digits"]) if m["digits"] else NUMBER[(m["word"]).lower()]
        value += HALVES.get((m["part"] or "").lower(), 0) + (0.5 if m["half"] else 0)
        tail = 0
        if m["tail"]:
            tail = NUMBER[m["tw"].lower()] * 100 if m["tw"] else (lambda d: d if d >= 100 else d * 100)(int(re.match(r"\d+", m["tail"])[0]))
        amount = round(value * 1000) + tail
        return str(amount) if near * 0.45 <= amount <= near * 1.7 else m[0]
    out = SHORT.sub(full, plain)
    return out if out != plain else text


# ---- amounts said in words, in the newer languages ----

KILO = {"ta-IN": "ஆயிரத்து|ஆயிரம்", "kn-IN": "ಸಾವಿರದ|ಸಾವಿರ", "ml-IN": "ആയിരത്തി|ആയിരം", "mr-IN": "हजार|हज़ार", "bn-IN": "হাজার", "gu-IN": "હજાર", "pa-IN": "ਹਜ਼ਾਰ|ਹਜਾਰ", "od-IN": "ହଜାର", "te-IN": "వేల|వేలు"}
CENTUM = {"ta-IN": "நூறு|நூத்தி|நூற்று", "kn-IN": "ನೂರು|ನೂರ", "ml-IN": "നൂറ്|നൂറ്റി", "mr-IN": "शे", "bn-IN": "শো|শ", "gu-IN": "સો", "pa-IN": "ਸੌ", "od-IN": "ଶହ", "te-IN": "వందలు|వందల"}


def _letters(text: str) -> str:
    return unicodedata.normalize("NFC", text).replace("\u200c", "").replace("\u200d", "")


@cache
def _amounts_said(g: str) -> tuple[re.Pattern, dict]:
    said = {_letters(WORDS[g](n)): n for n in range(99_900, 99, -100)}
    end = WORD_END if g not in KILO or g in ("mr-IN", "bn-IN", "gu-IN", "pa-IN", "od-IN") else ""      # the southern languages put endings on the number itself
    return re.compile(WORD_START + "(?:" + "|".join(sorted(map(re.escape, said), key=len, reverse=True)) + ")" + end), said


def in_digits(text: str, lang: str) -> str:
    """"ஏழாயிரம்" and "7 ஆயிரம்" as 7000, so that an amount can be found in what they said."""
    if lang not in KILO:
        return text
    pattern, said = _amounts_said(lang)
    text = _plain(_letters(text))
    text = re.sub(rf"(\d+(?:\.\d+)?)\s*(?:{KILO[lang]})(?:\s*(\d{{3}})(?!\d)|\s*(\d)\s*(?:{CENTUM[lang]}))?",
                  lambda m: str(round(float(m[1]) * 1000) + int(m[2] or 0) + 100 * int(m[3] or 0)), text)
    return pattern.sub(lambda m: str(said[m[0]]), text)
