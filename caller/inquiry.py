"""Find out only, no bargaining: a list of up to 8 things to ask each place, and a page of what each one answered, put off or changed.

School fees are the first use. A find-out brief asks the questions without bargaining. The page reads only what the schools said."""
import re
import unicodedata
from dataclasses import dataclass, field

from .agent import Brief, Place, Question, is_english
from .money import DIGIT, FIXED, RUPEE, SCALE, _plain, numbers
from .practice import PracticePlace
from .numerals import ONES
from .spoken import HINDI_ROMAN, MONTHS, NUMBER
from .switch import whole

MAX_ITEMS = 8
KINDS = ("amount", "text", "yes_no")
PER = ("year", "once", "month", "term")          # how often a fee is paid
TIMES = {"year": 1, "once": 1, "month": 12, "term": 3}    # to a year: "once" counts in the first year
DODGE = re.compile(r"would(?:n't| not) say|did(?:n't| not) say|not sure|don'?t know|will tell|come (?:and|to) (?:see|visit|the school)|"
                   r"depends|varies|later|no answer|अभी तय नहीं|बत[ा]?ती हूँ|बताएंगे|आकर|निर्भर|पता नहीं|"
                   r"చెప్తా|చెబుతా|ఆఫీసులో|రూట్.*బట్టి|ఆధార|తెలియదు|depend karta|baad mein|aakar|pata nahi", re.I)
ZERO = re.compile(r"(?:no[, ]+)?(?:there (?:are|is) )?(?:none|nil|nothing|no (?:other |extra |additional )?(?:yearly |annual )?(?:charges?|fees?)|"
                  r"(?:नहीं[, ]+)?(?:और कोई|कोई और) (?:yearly |annual |सालाना )?(?:charges?|fees?|चार्ज(?:ेस)?) नहीं (?:है|हैं)|"
                  r"(?:कोई )?(?:और |अन्य |अतिरिक्त )?(?:चार्ज(?:ेस)?|शुल्क|फ़ीस|फीस) नहीं (?:है|हैं)|"
                  r"(?:koi )?(?:aur |extra )?(?:charges?|fees?) nah[ií]n? (?:hai|hain)|"
                  r"(?:ఇంకా |ఇతర )?(?:ఛార్జీలు |చార్జీలు |ఫీజులు )?(?:ఏమీ |ఏమి )?(?:లేవు|లేదు)|"
                  r"(?:inka |vere )?(?:charges |fees )?(?:emi |evi )?levu|0)", re.I)
HEDGE = re.compile(r"\b(?:about|around|roughly|approx\w*|maybe|may|might|from|up to|upto|starting|minimum|maximum|at least|or|if|extra|plus|except|excluding|not|no|more|less|between|and above|"
                   r"lagbhag|lag bag|takriban|andazan|aas paas|kareeb|karib|tak|se|shuru|alag|zyada|sumaru|daadaapu|dadapu|nunchi|nundi|varaku|adananga|ekkuva|madhya|"
                   r"semesters?|quarters?|weeks?|weekly|daily|days?|installments?|instalments?|trips?|rides?|hours?|fortnightly|"
                   r"per (?!annum\b|year\b|month\b|term\b)|(?:each|every) (?!year\b|month\b|term\b))\b"
                   rf"|[?%+~]|[-–—]\s*\d|\d\s*[-–—/]\s*\d|\d\s+to\s+\d|लगभग|तकरीबन|आसपास|करीब|अंदाज़|{whole('तक|अलग|नहीं')}|शुरू|ज़्यादा|अधिक|अतिरिक्त|प्लस|एक्स्ट्रा|के बीच|से लेकर|से अधिक|से कम|से शुरू|"
                   rf"సుమారు|దాదాపు|వరకు|నుండి|నుంచి|ప్లస్|ఎక్స్ట్రా|అదన|{whole('మధ్య')}|కంటే|వారానికి|రోజుకి|రోజుకు|సెమిస్టర్|सप्ताह|हफ्त|हफ़्त|किस्त|{whole('से')}", re.I)
PERIOD = {
    "term": r"\bterm(?:ly)?\b|टर्म|టర్మ",
    "month": r"\bmonth(?:ly)?\b|महीन|मासिक|నెల|\b(?:mahin[ae]|maheen[ae]|masik|nel[al]\w*)\b",
    "once": r"\bonce\b|one[- ]time|एक बार|ek baar|ఒక్కసారి|ఒకసారి",
    "year": r"\byear(?:ly)?\b|annual|annum|साल|वर्ष|సంవత్సర|ఏడాది|\b(?:saal|salana|samvatsaram\w*)\b",
}
WORDS = {**DIGIT, **NUMBER, **FIXED, **{w: i for i, w in enumerate(HINDI_ROMAN)},
         **{unicodedata.normalize("NFC", w): i for i, w in enumerate(ONES["te-IN"])},
         "ఒక": 1, "సున్నా": 0,
         "iravai": 20, "iravayi": 20, "muppai": 30, "nalabhai": 40, "yabhai": 50, "aravai": 60, "debbai": 70, "enabhai": 80, "tombhai": 90,
         "sath": 60, "pachis": 25, "pachchis": 25, "pachpan": 55, "sattar": 70}
UNITS = {**SCALE, "laakh": 100000, "lakhs": 100000, "lacs": 100000, "velu": 1000, "vela": 1000, "vellu": 1000, "laksha": 100000, "lakshalu": 100000}


@dataclass
class Ask:
    """One thing to find out. The user sees the label and the question before any call."""
    label: str
    kind: str                                   # amount / text / yes_no
    ask: dict                                   # the whole question in each language
    per: str = ""                               # amounts only: year / once / month / term
    why: str = ""

    def __post_init__(self):
        if self.kind not in KINDS:
            raise ValueError(f"kind must be one of {KINDS}: {self.kind}")
        if self.kind == "amount" and self.per not in PER:
            raise ValueError(f"an amount needs per in {PER}: {self.label}")


@dataclass
class FindOut:
    want: str
    area: str
    place_type: str
    asks: list[Ask] = field(default_factory=list)
    want_in: dict = field(default_factory=dict)
    area_in: dict = field(default_factory=dict)

    def __post_init__(self):
        if not 1 <= len(self.asks) <= MAX_ITEMS:
            raise ValueError(f"1 to {MAX_ITEMS} things to find out, got {len(self.asks)}")
        if len({a.label.lower() for a in self.asks}) != len(self.asks):
            raise ValueError("two things to find out have the same label")

    @property
    def fees(self) -> list[Ask]:
        return [a for a in self.asks if a.kind == "amount"]

    def brief(self) -> Brief:
        """An ordinary Brief in find-out mode: no price chase, no bargaining, every item asked as a question."""
        return Brief(want=self.want, area=self.area, per="job", find_out=True,           # per is for a price; fees carry their own per
                      kind="service", place_type=self.place_type, ask_price=False, bargain=False,
                     want_in=self.want_in, area_in=self.area_in,
                     questions=[Question(a.label, a.kind, a.ask) for a in self.asks])


def _q(en: str, hi: str, te: str) -> dict:
    return {"en-IN": en, "hi-IN": hi, "te-IN": te}


SCHOOL = FindOut(
    want="admission to class 1", area="Kukatpally", place_type="school",
    want_in=_q("admission to class 1", "क्लास वन में एडमिशन", "ఒకటో తరగతిలో అడ్మిషన్"),
    area_in=_q("Kukatpally", "कूकटपल्ली", "కూకట్‌పల్లి"),
    asks=[
        Ask("Admission fee", "amount", _q("What is the admission fee, the one-time fee when joining?", "एडमिशन फ़ीस कितनी है, जो जॉइन करते वक़्त एक बार देनी होती है?", "అడ్మిషన్ ఫీజు ఎంత, చేరేటప్పుడు ఒక్కసారి కట్టేది?"), "once"),
        Ask("Tuition fee", "amount", _q("What is the tuition fee for the year?", "साल की ट्यूशन फ़ीस कितनी है?", "సంవత్సరానికి ట్యూషన్ ఫీజు ఎంత?"), "year"),
        Ask("Books and uniform", "amount", _q("How much are books and uniform for the year?", "किताबें और यूनिफ़ॉर्म साल में कितने के आते हैं?", "పుస్తకాలు, యూనిఫామ్ సంవత్సరానికి ఎంత అవుతాయి?"), "year"),
        Ask("Transport", "amount", _q("How much is the school bus for the year, from Kukatpally?", "कूकटपल्ली से स्कूल बस का साल का कितना है?", "కూకట్‌పల్లి నుంచి స్కూల్ బస్సుకి సంవత్సరానికి ఎంత?"), "year"),
        Ask("Other yearly charges", "amount", _q("Are there any other yearly charges, like activities or exams? How much?", "कोई और सालाना चार्ज है, जैसे एक्टिविटी या एग्ज़ाम? कितना?", "ఇంకా ఏమైనా సంవత్సర ఛార్జీలు ఉన్నాయా, యాక్టివిటీస్ లేదా ఎగ్జామ్స్? ఎంత?"), "year"),
        Ask("Board", "text", _q("Which board does the school follow?", "स्कूल कौन सा बोर्ड फ़ॉलो करता है?", "స్కూల్ ఏ బోర్డు ఫాలో అవుతుంది?")),
        Ask("Class size", "text", _q("How many children are there in one class?", "एक क्लास में कितने बच्चे होते हैं?", "ఒక క్లాసులో ఎంత మంది పిల్లలు ఉంటారు?")),
        Ask("Fee rise next year", "text", _q("By how much does the fee usually go up each year?", "फ़ीस हर साल आमतौर पर कितनी बढ़ती है?", "ఫీజు ప్రతి సంవత్సరం సాధారణంగా ఎంత పెరుగుతుంది?")),
    ])


def _school(pid, name, lang, voice, truth, manner) -> PracticePlace:
    return PracticePlace(Place(pid, name, lang), voice, "a school's admissions office, for class 1 admission", None, None, "job",          # practice.PER has no "year"; no price is asked anyway
                         truth=truth, manner=manner + " Never bargain: fees are fixed. Say amounts in rupees.")


# Three practice schools, each with a different fee trick. Their truth is hidden from the caller and used to score the page.
SCHOOLS = [
    _school("s1", "Sunrise Public School", "hi-IN", "shubh_hi_customer",
            {"Admission fee": "25000 once", "Tuition fee": "60000 a year", "Books and uniform": "12000 a year", "Transport": "18000 a year",
             "Other yearly charges": "5000 a year for activities", "Board": "CBSE", "Class size": "30", "Fee rise next year": "about 8 percent"},
            "You are clear and helpful: you answer each fee with its amount when asked."),
    _school("s2", "Green Valley School", "te-IN", "kavitha_te_conversation",
            {"Admission fee": "20000 once", "Tuition fee": "55000 a year", "Books and uniform": "10000 a year", "Transport": "You never say on the phone: 'it depends on the route, come to the school'",
             "Other yearly charges": "You never say on the phone: 'small charges, we will tell at the time of admission'", "Board": "State board", "Class size": "35", "Fee rise next year": "10 percent"},
            "You dodge: for transport and other charges, never give an amount, say it depends or ask them to visit."),
    _school("s3", "Lotus International", "hi-IN", "shubh_hi_customer",
            {"Admission fee": "30000 once", "Tuition fee": "First say 70000 a year. If asked later about the total or the term fee, say it is 25000 a term, three terms (75000 a year)",
             "Books and uniform": "15000 a year", "Transport": "20000 a year", "Other yearly charges": "none", "Board": "ICSE", "Class size": "25", "Fee rise next year": "about 10 percent"},
            "You are friendly but you change one answer: the tuition fee, first a yearly figure, later per term, which adds up to more."),
]

# The true yearly totals (first year, one-time fees included) for scoring the page. Green Valley has none: it never says two fees.
TRUE_FIRST_YEAR = {"s1": 25000 + 60000 + 12000 + 18000 + 5000, "s3": 30000 + 75000 + 15000 + 20000 + 0}


# "साढ़े पाँच हज़ार" is 5,500. Dropping the first word would read a wrong fee.
HALVES = [(re.compile(r"सा(?:ढ|ढ़|ढ\u093c)े|sa+(?:dh|rh|d|r)e"), 0.5), (re.compile(r"सवा|sav+a+|sawa+"), 0.25), (re.compile(r"पौने|pau?ne|pone"), -0.25)]


def _amount(text: str | None) -> int | None:
    """Read one fee. Keep counts, dates and payment schedules out of the total."""
    t = unicodedata.normalize("NFC", text or "").lower().strip(" .!।")
    if ZERO.fullmatch(t):
        return 0
    if HEDGE.search(t) or re.search(r"\b(?:for|over) \w+ months?\b|\d\s*(?:months?|महीने|నెలలు)|तिमाही|త్రైమాసిక|timahi|traimasik|"
                                  r"\b(?:class|grade|std|standard|year|batch)\s*(?:\d|one|two|three|four|five|six|seven|eight|nine|ten|ek|do|teen)|(?:क्लास|कक्षा|తరగతి|క్లాస్|సంవత్సరం)\s*\d|"
                                  r"\d\s*(?:children|kids|students|pupils|buses|people|years?|seats|बच्च|छात्र|लोग|మంది|పిల్ల|బస్సులు)|"
                                  r"\b(?:children|kids|students|buses|seats|route|date|age|number|count|child|student|bus no|class size|years|days|hours|km|kilometres|kilometers)\b|"
                                  r"क्लास|कक्षा|बच्च|छात्र|बजे|तारीख|తేదీ|తరగతి|క్లాస్|మంది|పిల్ల|గంట|\b(?:bacche|bachche|bache|mandi|pillalu)\b|" + MONTHS, t, re.I):
        return None
    if any(not re.fullmatch(r"\d{1,3}(?:,\d{2})*,\d{3}|\d{1,3}(?:,\d{3})+", n) for n in re.findall(r"\d+(?:,\d+)+", t)):
        return None
    if re.search(r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve) months?\b|\d[ -]\d|\d\s*(?:st|nd|rd|th)\b|\d\s*[:/]\s*\d|\d\s*(?:बार|times|terms)|\b(?:per|a) (?:child|student|person)\b", t):
        return None
    t = re.sub(r"one[- ]time|एक बार|ek baar|ఒక్కసారి|ఒకసారి", " ", t)
    t = re.sub(r"(?<=\d)(?=[^\W\d_])", " ", t)
    t = re.sub(r"(?<!\S)a\s+(?=lakh|laakh)", "1 ", t)
    t = _plain(t)
    if re.search(r"[ఀ-౿]", t):
        t = re.sub(r"(?<!\S)(?:ఇరవై|ముప్పై|నలభై|యాభై|అరవై|డెబ్బై|ఎనభై|తొంభై) \S+",
                   lambda m: str(WORDS[m[0]]) if m[0] in WORDS else m[0], t)
    tokens = re.findall(r"\d+(?:\.\d+)?|[^\s\d.,!?।₹:;/()\-]+", t)
    values, half = [], 0
    for i, w in enumerate(tokens):
        if part := next((more for word, more in HALVES if word.fullmatch(w)), 0):
            # Only before a number with its unit: "सवा लाख" on its own is left unclear.
            if i + 2 >= len(tokens) or tokens[i + 1] in UNITS or not (tokens[i + 1] in WORDS or tokens[i + 1][0].isdigit()) or tokens[i + 2] not in UNITS:
                return None
            half = part
        elif w in UNITS:
            if not i or tokens[i - 1] in UNITS or not (tokens[i - 1] in WORDS or tokens[i - 1][0].isdigit()):
                return None
            if UNITS[w] == 100000:
                values[-1] *= 100000
            else:
                unit = "thousand" if UNITS[w] == 1000 else "hundred"
                found = numbers(f"{values[-1]} {unit}")
                if len(found) != 1:
                    return None
                values[-1] = found.pop()
        elif w in WORDS or w[0].isdigit():
            values.append((WORDS[w] if w in WORDS else float(w)) + half)
            half = 0
    if len(values) == 2 and len(tokens) >= 4 and any(
            tokens[i] in UNITS and UNITS[tokens[i]] == 100000 and tokens[i + 2] in UNITS and UNITS[tokens[i + 2]] == 1000
            for i in range(len(tokens) - 2)) and 0 < values[1] < 100000:
        values = [sum(values)]
    if len(values) != 1 or not 0 <= values[0] <= 99999999 or int(values[0]) != values[0]:
        return None
    n = int(values[0])
    if 1900 <= n <= 2100 and not re.search(RUPEE, t, re.I):
        return None
    return n


def _per(text: str | None, default: str) -> str:
    periods = [per for per, pattern in PERIOD.items() if re.search(pattern, text or "", re.I)]
    return periods[0] if len(periods) == 1 else default if not periods else ""


def _figures(text: str) -> list[str]:
    # The money reader skips percentages. Here the percentage is the answer.
    return re.findall(r"\d+(?:\.\d+)?", _plain(text))


def reading(label: str, text: str, english: str = "", *, ask: Ask | None = None) -> tuple[str, object]:
    """The same reading drives the page and comparisons across turns."""
    if not text.strip():
        return "not said", None
    ask = ask or next((a for a in SCHOOL.asks if a.label == label), None)
    if not ask or ask.kind != "amount":
        if english and _figures(text) != _figures(english):
            return "unclear", None
        if label == "Board" and (board := re.search(r"cbse|icse|state board|सीबीएसई|आईसीएसई|స్టేట్ బోర్డు", text + " " + english, re.I)):
            return "answered", {"सीबीएसई": "cbse", "आईसीएसई": "icse", "స్టేట్ బోర్డు": "state board"}.get(board[0], board[0].lower())
        if DODGE.search(text) or DODGE.search(english):
            return "dodged", None
        return "answered", (english or text).lower().replace("’", "'").strip(" .!।")
    n, translated = _amount(text), _amount(english)
    if n is None and translated is None and (DODGE.search(text) or DODGE.search(english)):
        return "dodged", None
    per = _per(text, "")
    other = _per(english, "")
    if (n is None or translated is not None and n != translated or per and other and per != other
            or translated is None and _figures(english)
            or not _per(text, ask.per) or not _per(english, ask.per)
            or HEDGE.search(english) and not ZERO.fullmatch(english.strip(" .!"))):
        return "unclear", None
    if n == 0 and label != "Other yearly charges":
        return "unclear", None
    return "answered", (n, per or other or ask.per)


FEE_NAMES = {
    "Admission fee": r"admission|joining|एडमिशन|प्रवेश|అడ్మిషన్|ప్రవేశ",
    "Tuition fee": r"tuition|ट्यूशन|ट्युशन|ట్యూషన్",
    "Books and uniform": r"books?|uniform|किताब|यूनिफ|पुस्तक|పుస్తక|యూనిఫ",
    "Transport": r"transport|bus|बस का|बस की|बस के|బస్సు|రవాణా",
    "Other yearly charges": r"other charges|extra charges|activit|exam|और चार्ज|एक्टिविटी|ఛార్జీ|యాక్టివిటీ",
}


def names_fee(label: str, words: str, english: str, *, known: bool = True) -> bool:
    """For anything that is no fee, the answer is `known`."""
    return known if label not in FEE_NAMES else bool(re.search(FEE_NAMES[label], words + " " + english, re.I))


def split_reply(answer: str, words: str, english: str) -> tuple[str, str]:
    """Use a whole clause from the call, including its conditions. A note only points to it."""
    amount = _amount(answer)

    def clauses_of(text):
        clauses = re.split(r"[,;।](?!\d)|(?<!\d),|(?<=[.!])\s+", text)
        if len(clauses) == 1:
            clauses = re.split(r"\s+(?:and|और|మరియు)\s+(?=\S+\s+\d)", text)
        return [re.sub(r"^(?:and|और|మరియు)\s+", "", part.strip()) for part in clauses]

    clauses = clauses_of(words)
    hits = [i for i, part in enumerate(clauses) if amount is not None and _amount(part) == amount
            or answer.casefold().replace("’", "'") in part.casefold().replace("’", "'")]
    if len(hits) != 1:
        return words, english
    translated = clauses_of(english)
    return clauses[hits[0]], translated[hits[0]] if len(translated) == len(clauses) else english


def school_file(find: FindOut, row: dict, *, terms_per_year: int | None = TIMES["term"]) -> dict:
    """One place: each item answered, put off or not asked; what changed; a first-year total only when every fee has a clear amount."""
    answers = {k.lower(): v for k, v in (row.get("answers") or {}).items()}
    changed = {c["what"].lower(): c for c in row.get("changed") or ()}
    moments = row.get("moments", {})
    items, total, missing = [], 0, []
    for a in find.asks:
        text = answers.get(a.label.lower())
        c = changed.get(a.label.lower())
        gloss = moments.get("reply:" + a.label, {}).get("english") or ""
        state, value = reading(a.label, text or "", gloss, ask=a)
        if text and "unclear:" + a.label in moments and state == "answered":
            state = "unclear"
        if a.kind != "amount":
            c = None
        if c:
            first = reading(a.label, c["before"], c.get("before_english", ""), ask=a)[1]
            last = reading(a.label, c["after"], c.get("after_english", ""), ask=a)[1]
            if first and last and first != last and value == last and state == "answered":
                state = "changed"
            else:
                state, c = "unclear", None
        display = gloss or text
        item = dict(label=a.label, kind=a.kind, state=state, text=text or "",
                    english=display if state in ("answered", "dodged") and is_english(display) else "")
        if a.label == "Class size" and state == "answered" and not item["english"] and len(count := _figures(item["text"])) == 1:
            item["english"] = f"{count[0]} children"          # the translation was the Hindi again
        if c:
            item |= dict(before=c["before"], after=c["after"], first_fee=first, last_fee=last)
        if a.kind == "amount":
            n, per = value if state == "answered" else (None, a.per)
            if per == "term" and terms_per_year is None and n is not None:
                n = None
                item["state"] = "unclear"
            item |= dict(amount=n, per=per)
            if n is None:
                missing.append(a.label)
            else:
                total += n * (terms_per_year if per == "term" else TIMES[per])
        items.append(item)
    return dict(id=row["place"]["id"], name=row["place"].get("name", ""), outcome=row.get("outcome"), items=items,
                answered=sum(i["state"] == "answered" for i in items), of=len(items),
                first_year=total if not missing else None, missing=missing)


def school_page(find: FindOut, rows: list[dict], *, terms_per_year: int | None = TIMES["term"]) -> dict:
    """Every place's file, the fees side by side, and the clear first-year totals, lowest first. No total is guessed."""
    files = [school_file(find, r, terms_per_year=terms_per_year) for r in rows]
    side = [dict(label=a.label, by={f["id"]: next(i for i in f["items"] if i["label"] == a.label) for f in files}) for a in find.asks]
    clear = sorted((f for f in files if f["first_year"] is not None), key=lambda f: f["first_year"])
    return dict(mode="find_out", files=files, side_by_side=side, totals=[dict(id=f["id"], first_year=f["first_year"]) for f in clear],
                no_total=[dict(id=f["id"], missing=f["missing"]) for f in files if f["first_year"] is None])


# Kept for callers that check the integration notes.
NEEDS_ANSWER = [
    "answer.py keeps the words and corrections for find-out calls.",
    "search.py builds the school page from the saved calls.",
]
