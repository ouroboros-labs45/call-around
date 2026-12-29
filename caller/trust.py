"""Did the owner really say this? Check one claim against the owner's own words and recording.

Works only from what was heard: the question we asked, the owner's words, the word timings
from the transcriber, and the clip name. It knows nothing about Facts, so the product can
change shape without touching this file.

Order of checks:
  1. Code. The amount must be in the owner's words. If it is not, the answer is "not supported",
     and nothing later can change that. A range, a starting price ("from 7000"), an amount in
     words we can't check digit by digit, or a different amount said later, make it "not sure" at best.
  2. Prism, only when code did not already say no. Below the threshold the answer is "not sure".
"""
import re
from collections.abc import Sequence
from dataclasses import dataclass, field

from .money import has_spelled_thousand, is_range, non_rent_numbers, numbers, strip_times
from .switch import EDGE, WORD_END, WORD_START, whole

SUPPORTED, NOT_SUPPORTED, NOT_SURE = "supported", "not supported", "not sure"
THRESHOLD = 0.7
# "from 7000", "starting 7000", "7000 onwards", "7000 से शुरू", "7000 నుంచి మొదలు"
STARTING = re.compile(r"(?:from|starting(?: at| from)?)\s*(?:rs\.?|₹)?\s*\d|\d\s*(?:onwards|and above|plus|se shuru|से शुरू|से ऊपर|నుంచి మొదలు|నుండి మొదలు|పైన)", re.I)
# "seven to eight thousand": money.py turns only the second half into digits
WORD_RANGE = re.compile(rf"{WORD_START}{EDGE}+(?:\s*-\s*|\s+(?:to|se|से|నుంచి|నుండి|or|या|ya|లేదా)\s+){EDGE}+\s+(?:thousand|hazaa?r|हज़ार|हजार|వేలు|వేల)", re.I)
HEDGES = ("around", "about", "approx", "roughly", "lagbhag", "लगभग", "करीब", "क़रीब", "తక్కువలో", "సుమారు", "దాదాపు")
AFTER_LOOKING = re.compile(
    r"(?:only |tell |know |say |price )?after (?:the |an? |we |i |he |our )?(?:man |technician )?(?:inspect|check|see|look|visit)|on inspection|depends on (?:the )?(?:inspection|problem|fault)|\binspect first\b|"
    rf"देख ?(?:ने|कर|के)(?! (?:भी|आ |आइए|आओ))|चेक (?:करने|करके)|(?:जाँच|जांच)(?! (?:भी )?(?:शामिल|फ्री))|\b(?:chusi|choosi) che(?:p|b)|చూసిన|చూసి{WORD_END}|చూశాక|చూస్తే|చెక్ ?చేస", re.I)

# Is this reply a yes to our read-back? One place for what is never one, whatever the model made of the words: then we ask once more.
# A clear yes with a "no" beside it ("no no, it's final", "yes, no change") is left to the model and Prism.
_SURE = r"final|fix(?:ed)?|confirm(?:ed)?|pakk[ai]|sure|correct|right|settled|पक्का|पक्की|फिक्स|फ़िक्स|फिक्स्ड|फाइनल|फ़ाइनल|तय|सही|ठीक|theek|thik|ok|okay|ఫైనల్|ఫిక్స్|ఫిక్స్‌డ్|ఫిక్స్డ్|పక్కా|ఖాయం|కన్ఫర్మ్"
_HAS_YES = re.compile(whole(rf"yes|yeah|yep|alright|fine|done|haan?|han|ji|sahi|avunu|sare|no problem|koi (?:baat|dikkat) nahi+n?|हाँ|हां|जी|हाँजी|बिल्कुल|बिलकुल|कोई (?:बात|दिक्कत) नहीं|అవును|అవునండి|హా|సరే|ఓకే|అలాగే|డన్|పర్వాలేదు|{_SURE}"), re.I)
# These hold the price although they have a "no" and no yes: "no, that's all", "इससे कम नहीं होगा"
_HOLDS = re.compile(rf"\bthat(?:['’]s| is) (?:all|it)\b|\d (?:only|{whole('ही')})|\bnothing (?:else|extra|more)\b|\bno (?:extra|other|more|change|increase|discount)\b|\b(?:not|no|never|n['’]t|cannot)\b[^.,;!?]{{0,15}}\b(?:less|lower|change)\b|n['’]t (?:be |go )?(?:less|lower|change)\b|"
                    rf"{whole('इतना ही|बस इतना|कम नहीं|कम नही|और कुछ नहीं|ज़्यादा नहीं|ज्यादा नहीं|kam nahi+n?|aur kuch nahi+n?|zyada nahi+n?|అంతే|ఇంకేమీ లేదు|ఇంకేం లేదు|వేరే ఏమీ లేదు')}", re.I)
_NO = r"no|nope|nah|never|not|nahi+n?|ledu|kaa?du|vaddu|नहीं|नही|ना|मत|కాదు|లేదు|లేవు|వద్దు|కుదరదు"
_DENIAL = re.compile(rf"{whole(_NO)}|\bcannot\b|n['’]t\b|\bdont\b", re.I)
_POLITE_NO = re.compile(rf"{whole('जी|ji')}\W+(?={whole('नहीं|नही|nahi+n?')})|(?<=नहीं) {whole('जी')}|(?<=nahi) {whole('ji')}", re.I)      # "जी नहीं": that जी is no yes
_ENDS_IN_NO = re.compile(rf"(?:^|[,.;!।]|{whole('yes|yeah|ok|okay|but|पर|लेकिन|par|lekin|కానీ|kani')})\s*{whole('no|nope|nahi+n?|नहीं|नही|కాదు|లేదు|kaa?du|ledu')}\W*(?:wait|रुको|रुकिए|ఆగండి)?\W*$", re.I)      # "yes, no, wait"
_DOUBT = re.compile(
    rf"(?:\b(?:not|never)|n['’]t)\s+(?:(?:yet|so|really|completely|the)\s+)?{whole(_SURE)}|{whole(_SURE)}\s+(?:(?:hai|yet|है)\s+)?{whole('not|nahi+n?|नहीं|नही|కాదు|kaa?du')}|"
    r"\b(?:unsure|uncertain|maybe|perhaps|depends|we(?:'ll| will) see|let me (?:see|check|ask|think)|i'?ll (?:see|check|ask|let you know)|i will confirm|will confirm (?:later|soon)|don['’]t tell anyone(?: yet)?|(?:have|need) to ask|cannot say|can't say|hard to say)\b|"
    r"\bcome and see\b[^.?!]{0,30}\bthen\b[^.?!]{0,20}\btalk\b|"
    rf"{whole('शायद')}|(?:कह|बता) नहीं सक|देखते हैं|देखेंगे|सोचूँगा|सोचूंगा|सोच ?(?:कर|के)|पूछ ?(?:कर|के)|(?:बाद में|फिर) बता|"
    r"\b(?:shayad|dekh(?:te|enge|ta|kar)|(?:phir|baad mein?) bata\w*)\b|"
    r"చెప్పలే(?:ను|ం|ము)|తెలియదు|తెలీదు|బహుశా|చూద్దాం|ఆలోచించి|అడిగి చెప్|తర్వాత చెప్|నిర్ణయించలే", re.I)
_BUSY = re.compile(r"\bbusy\b|\btied up\b|(?:other|many|more) calls\b|calls? (?:ఉన్నాయి|వస్తున్నాయి|आ रहे|आ रही)|(?:टाइम|time|समय) नहीं|बिज़ी|बिजी|బిజీ", re.I)
_INVITE = re.compile(
    rf"^\W*(?:(?:hello|hi|hey|yes|yeah|ok|okay|haan|han|ji|sir|madam|हाँ|हां|जी|अरे|हेलो|हैलो|అవును|ఆ|హా|హలో|అండి)\W+)*"
    rf"(?:tell me|go ahead|boliye|bataiye|bolo|batao|cheppandi|बोलिए|बताइए|बोलो|बताओ|చెప్పండి|చెప్పు)"
    rf"(?:\W+(?:sir|madam|ji|जी|అండి))*\W*$", re.I)


# "Okay, when are you coming?": they agreed, and ask about the visit. "Okay, how much?" is not that.
_YES_THEN_PLANS = re.compile(
    r"^\W*(?:yes|ok|okay|fine|done|haan|han|theek hai|thik hai|हाँ|हां|ठीक है|పక్కా|అవును|సరే|ఓకే)(?:\s+(?:sir|madam|ji|जी|bhai|भाई|అండి))?\s*[,.।]\s*(?:(?:so|then|to|तो|फिर|మరి)\s+)?"
    r"(?:(?:when|what time) (?:are you|will you|can you|do you want to) (?:coming|come|visit|join|move in)|kab (?:aaoge|aoge|aa rahe|aayenge|aana)|कब (?:आओगे|आ रहे|आएँगे|आएंगे|आना)|ఎప్పుడు (?:వస్తారు|వస్తున్నారు))[^?.,।]*\?\W*$", re.I)


def not_a_yes(words: str) -> str | None:
    """Why these words are not a real yes to a read-back, or None if they can be."""
    text = words.strip()
    if not text:
        return "empty reply"
    if AFTER_LOOKING.search(text):
        return "only after a look"
    if _DOUBT.search(text):
        return "not sure"
    says_yes = _HAS_YES.search(_POLITE_NO.sub(" ", text)) or _HOLDS.search(text)
    if _ENDS_IN_NO.search(text) or _DENIAL.search(text) and not says_yes:
        return "said no"
    if _BUSY.search(text) and not says_yes:
        return "busy, no yes"
    if _INVITE.match(text):
        return "only an invitation to speak"
    if all(s.rstrip().endswith("?") for s in re.split(r"(?<=[.?!।])\s+", text)) and not _YES_THEN_PLANS.search(text):
        return "only a question"
    return None


@dataclass
class Check:
    verdict: str                     # supported / not supported / not sure
    probability: float | None        # Prism's chance for the verdict it leaned to; None if code decided
    start: float | None = None       # seconds into the clip where the amount is said
    end: float | None = None
    clip: str | None = None
    reasons: list[str] = field(default_factory=list)


def find_span(value: int, timing: list[dict]) -> tuple[float, float] | None:
    """The shortest run of words (up to 4) that says this amount, as (start, end) in seconds."""
    best = None
    for i in range(len(timing)):
        for j in range(i, min(i + 4, len(timing))):
            words = " ".join(w["text"] for w in timing[i:j + 1])
            if value in numbers(words):
                if best is None or (j - i) < best[0]:
                    best = (j - i, timing[i]["start"], timing[j]["end"])
                break
    return best and (best[1], best[2])


def code_check(value: int, words: str, later: Sequence[str] = (), question: str = "", known: Sequence[int] = (), exact_total: int | None = None) -> tuple[str | None, list[str]]:
    """'no' if the amount was never said, 'unsure' if it was said in a way we can't rely on, else None.

    A bare "yes" to our read-back ("So 7500 a month, fixed?" / "Yes, fixed.") counts as saying it,
    but only when the owner names no other price (a time, a deposit, or an already-counted charge is not one)
    and our question had exactly this one. If `exact_total` is given (base + named extras), restating that exact
    sum counts as the same deal; any other amount stays "no".
    """
    low, why, note = words.lower(), [], []
    found = numbers(words)
    allowed = {value} | ({exact_total} if exact_total is not None else set())
    known_set = set(known)
    if value not in found:
        if exact_total is not None and exact_total in found:
            others = numbers(strip_times(words)) - non_rent_numbers(words) - {exact_total} - known_set
            if others:
                return "no", ["the amount is not in the owner's words"]
            note.append("owner restated the same total")
            if reason := not_a_yes(words):
                return "unsure", note + [reason]
        else:
            others = numbers(strip_times(words)) - non_rent_numbers(words) - known_set      # "Yes, fixed. Come at 4 PM, 2000 deposit" names no other price
            qnums = numbers(question)
            q_ok = bool(qnums) and (qnums == {value} or (qnums - known_set) == {value} or (exact_total is not None and qnums <= allowed))
            if others or not q_ok:
                return "no", ["the amount is not in the owner's words"]
            why_yes = ["owner answered our read-back without repeating the amount"]
            if reason := not_a_yes(words):
                return "unsure", why_yes + [reason]
            if found and not (_HAS_YES.search(_POLITE_NO.sub(" ", words)) or _HOLDS.search(words)):
                return "no", ["the amount is not in the owner's words"]        # "Come at 3 PM" alone agrees to nothing
            if any(h in low for h in HEDGES):
                return "unsure", why_yes + ["said as an estimate"]
            for text in later:
                if {n for n in numbers(text) if value / 2 <= n <= value * 2} - allowed:
                    return "unsure", why_yes + ["a different amount came later"]
            return None, why_yes
    if AFTER_LOOKING.search(words):
        why.append("only after a look")
    if is_range(words) or WORD_RANGE.search(words):
        why.append("said as a range")
    if STARTING.search(low):
        why.append("said as a starting price")
    if any(h in low for h in HEDGES):
        why.append("said as an estimate")
    if has_spelled_thousand(words):
        why.append("amount in words, not checked digit by digit")
    for text in later:
        other = {n for n in numbers(text) if n not in allowed and value / 2 <= n <= value * 2}
        if other and not (allowed & numbers(text)):
            why.append(f"a different amount came later: {sorted(other)[0]}")
            break
    return ("unsure" if why else None), note + why


def prism_question(claim: str) -> dict:
    return {"said": {
        "type": "choice",
        "instructions": f"The caller wants to write down this claim about what the owner said: \"{claim}\". "
                        "Judge it only from the owner's words, including any later words.",
        "criteria": {
            "yes": "The owner plainly states or agrees to exactly this, and does not take it back later",
            "no": "The owner states a different amount, refuses, takes it back later, or the amount is for something else",
            "hedged": "The owner gives it only as a range, an estimate, a starting price, or with a condition that changes it",
        },
    }}


def decide(probabilities: dict, code: str | None, threshold: float = THRESHOLD) -> tuple[str, float]:
    """Combine code and Prism. Prism can only lower our trust, never lift a code-level no."""
    top = max(probabilities, key=lambda k: probabilities[k])
    p = probabilities[top]
    if code == "no":
        return NOT_SUPPORTED, p
    if top == "no" and p >= threshold:
        return NOT_SUPPORTED, p
    if top == "yes" and p >= threshold and code is None:
        return SUPPORTED, p
    return NOT_SURE, p


async def check(client, claim: str, value: int, question: str, words: str, timing: list[dict] | None = None,
                clip: str | None = None, later: Sequence[str] = (), threshold: float = THRESHOLD,
                known: Sequence[int] = (), exact_total: int | None = None) -> Check:
    """Is `claim` (with amount `value`) backed by what the owner said in this clip?"""
    span = find_span(value, timing or []) or (exact_total is not None and find_span(exact_total, timing or [])) or None
    start, end = span if span else (None, None)
    code, why = code_check(value, words, later, question, known=known, exact_total=exact_total)
    if code == "no":
        return Check(NOT_SUPPORTED, None, start, end, clip, why)
    state = {"caller asked": question, "owner's words": words, "owner's later words": list(later) or "none"}
    answers = await client.decide(state, prism_question(claim))
    probabilities = answers["said"]["probabilities"]
    verdict, p = decide(probabilities, code, threshold)
    leaned = max(probabilities, key=lambda k: probabilities[k])
    return Check(verdict, round(p, 3), start, end, clip, why + [f"Prism leaned {leaned}"])
