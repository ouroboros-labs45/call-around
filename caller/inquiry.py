"""Find out only, no bargaining: a list of up to 8 things to ask each place, and a page of what each one answered, dodged or changed.

School fees are the first use. Nothing here touches agent.py or answer.py: a find-out brief is an ordinary Brief with
ask_price and bargain off, so today's no-price path asks the questions. What still needs answer.py is listed in NEEDS_ANSWER."""
import re
from dataclasses import dataclass, field

from .agent import Brief, Place, Question
from .practice import PracticePlace

MAX_ITEMS = 8
KINDS = ("amount", "text", "yes_no")
PER = ("year", "once", "month", "term")          # how often a fee is paid
TIMES = {"year": 1, "once": 1, "month": 12, "term": 3}    # to a year: "once" counts in the first year
DODGE = re.compile(r"\b(?:would(?:n'?t| not) say|did(?:n'?t| not) say|not sure|don'?t know|will tell (?:you )?(?:at|when|on)|come (?:and|to) (?:see|visit)|"
                   r"at the (?:school|office|visit)|depends|varies|later|no answer)\b", re.I)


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
        return Brief(want=self.want, area=self.area, per="job",           # per is for a price; fees carry their own per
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


def _amount(text: str | None) -> int | None:
    """'₹60,000 a year' -> 60000. Only a single clear number counts; 'none' or 'no other charges' is 0."""
    if re.search(r"^\s*(?:none|nil|no(?:thing| other)?(?: charges?)?|0)\b", text or "", re.I):
        return 0
    nums = [int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", text or "") if int(n.replace(",", "")) >= 100]
    return nums[0] if len(nums) == 1 else None


def _per(text: str | None, default: str) -> str:
    t = (text or "").lower()
    return "term" if re.search(r"\b(?:a|per|each) term\b|\bterm(?:ly)?\b", t) else "month" if re.search(r"\b(?:a|per|each) month\b|monthly", t) \
        else "once" if re.search(r"\bonce\b|one[- ]time", t) else "year" if re.search(r"\b(?:a|per|each) year\b|yearly|annual", t) else default


def school_file(find: FindOut, row: dict) -> dict:
    """One place: each item answered, dodged or not asked; what changed; a first-year total only when every fee has a clear amount."""
    answers = {k.lower(): v for k, v in (row.get("answers") or {}).items()}
    changed = {c["what"].lower(): c for c in row.get("changed") or ()}
    items, total, missing = [], 0, []
    for a in find.asks:
        text = answers.get(a.label.lower())
        c = changed.get(a.label.lower())
        state = "changed" if c else "dodged" if text and DODGE.search(text) else "answered" if text else "not said"
        item = dict(label=a.label, kind=a.kind, state=state, text=text or "")
        if c:
            item |= dict(before=c["before"], after=c["after"])
        if a.kind == "amount":
            n = _amount(text) if state == "answered" else None
            per = _per(text, a.per) if n is not None else a.per
            item |= dict(amount=n, per=per)
            if n is None:
                missing.append(a.label)
            else:
                total += n * TIMES[per]
        items.append(item)
    return dict(id=row["place"]["id"], name=row["place"].get("name", ""), items=items,
                answered=sum(i["state"] == "answered" for i in items), of=len(items),
                first_year=total if not missing else None, missing=missing)


def school_page(find: FindOut, rows: list[dict]) -> dict:
    """Every place's file, the fees side by side, and the clear first-year totals, lowest first. No total is guessed."""
    files = [school_file(find, r) for r in rows]
    side = [dict(label=a.label, by={f["id"]: next(i for i in f["items"] if i["label"] == a.label) for f in files}) for a in find.asks]
    clear = sorted((f for f in files if f["first_year"] is not None), key=lambda f: f["first_year"])
    return dict(mode="find_out", files=files, side_by_side=side, totals=[dict(id=f["id"], first_year=f["first_year"]) for f in clear],
                no_total=[dict(id=f["id"], missing=f["missing"]) for f in files if f["first_year"] is None])


# Where this stops. These need caller/answer.py (and one line in search.py), which friend-a's lead is in: wait until they are done.
NEEDS_ANSWER = [
    "answer.py: in find-out mode, the verdict is per place (items answered, dodged, changed, first-year total), not 'X said yes' or the lowest price.",
    "answer.py: keep every answer's text as said; school_file() reads amounts and per-term/per-month from it. Today shown_answers() only formats bare digits.",
    "answer.py changes(): a fee said two ways must come through `changed` with what=<the item label>, so the page can show 'first said, later said'.",
    "search.py results(): call inquiry.school_page() instead of before.page() when the brief came from a FindOut (needs a mode flag on Brief, which lives in agent.py).",
    "app/result.js: nothing to change if s.before.mode is 'find_out' (before.js handles both the words and the page), but check its 'best' and ring buttons, which assume a price.",
    "practice.py: practice_places() builds owners from the brief; for a FindOut, use inquiry.SCHOOLS instead (or a one-line switch there).",
    "brief.py draft(): let the model write a FindOut (up to 8 items) from a request like 'school fees near Kukatpally'. Today questions are capped at 3 and fee-like questions are dropped.",
]
