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

from .money import has_spelled_thousand, is_range, numbers
from .switch import EDGE, WORD_END, WORD_START, whole

SUPPORTED, NOT_SUPPORTED, NOT_SURE = "supported", "not supported", "not sure"
THRESHOLD = 0.7
# "from 7000", "starting 7000", "7000 onwards", "7000 से शुरू", "7000 నుంచి మొదలు"
STARTING = re.compile(r"(?:from|starting(?: at| from)?)\s*(?:rs\.?|₹)?\s*\d|\d\s*(?:onwards|and above|plus|se shuru|से शुरू|से ऊपर|నుంచి మొదలు|నుండి మొదలు|పైన)", re.I)
# "seven to eight thousand": money.py turns only the second half into digits
WORD_RANGE = re.compile(rf"{WORD_START}{EDGE}+(?:\s*-\s*|\s+(?:to|or|se|से|या|ya|నుంచి|నుండి|లేదా)\s+){EDGE}+\s+(?:thousand|hazaa?r|हज़ार|हजार|వేలు|వేల)", re.I)
HEDGES = ("around", "about", "approx", "roughly", "lagbhag", "लगभग", "करीब", "क़रीब", "తక్కువలో", "సుమారు", "దాదాపు")
AFTER_LOOKING = re.compile(
    r"(?:only |tell |know |say |price )?after (?:the |an? |we |i |he |our )?(?:man |technician )?(?:inspect|check|see|look|visit)|on inspection|depends on (?:the )?(?:inspection|problem|fault)|"
    rf"देख ?(?:ने|कर|के)|चेक (?:करने|करके)|जाँच|जांच|చూసిన|చూసి{WORD_END}|చూశాక|చూస్తే|చెక్ ?చేస", re.I)
_DOUBT = re.compile(
    rf"\b(?:not sure|unsure|uncertain|maybe|perhaps|depends|not fixed|not confirmed|not final|we'?ll see|let me (?:see|check|ask|think)|i'?ll (?:see|check|ask|let you know)|cannot say|can't say|hard to say)\b|"
    rf"{whole(r'पक्का|फिक्स|फ़िक्स|तय')} {whole(r'नहीं|नही')}|{whole('शायद')}|(?:कह|बता) नहीं सक|देखते हैं|देखेंगे|सोच ?(?:कर|के)|पूछ ?(?:कर|के)|"
    rf"\b(?:pakka|fix(?:ed)?|confirm(?:ed)?|sure)\s+nahi+n?\b|\b(?:shayad|dekh(?:te|enge|kar))\b|"
    rf"ఖచ్చితంగా చెప్పలే|చెప్పలే(?:ను|ం|ము)|తెలియదు|తెలీదు|బహుశా|చూద్దాం|ఆలోచించి|అడిగి చెప్త|(?:ఫిక్స్|పక్కా) కాదు", re.I)
_BENIGN_NO = re.compile(
    rf"\b(?:no problem|no issues?|no worries|don't worry)\b|कोई (?:दिक्कत|बात|प्रॉब्लम) (?:नहीं|नही)|koi (?:dikkat|baat|problem) nahi+n?|పర్వాలేదు|"
    rf"\b(?:no|nothing|without any)\s+(?:(?:(?:other|more|hidden|separate|additional|extra|else)\b\s*)+(?:charges?|costs?|fees?|money|payments?)?|(?:charges?|costs?|fees?))\b|"
    rf"\bnothing (?:else|extra|more)\b|और कुछ (?:नहीं|नही)(?: लगेगा| लगता| है| देना)?|(?:अलग से|ऊपर से|और|कोई|एक्स्ट्रा|extra|अलग) +(?:(?:चार्ज|charges?|पैसा|पैसे|कुछ|भी) )*(?:नहीं|नही)(?: (?:है|लगेगा|लगता|देना))?|"
    rf"(?:వేరే|విడిగా|అదనంగా|extra|ఎక్స్‌ట్రా|ఇంకేమీ) ?(?:(?:ఛార్జీ\S*|చార్జీ\S*|charges?|ఏమీ|ఏం|ఏవీ) )*(?:లేదు|లేవు|ఉండదు|ఉండవు|అక్కర్లేదు)|"
    rf"\b(?:not|no|never|won't|will not|can't|cannot)\b[^.,;!?।]{{0,20}}\b(?:less|lower|below|reduce|down|discount)\b|"
    rf"(?:इससे |उससे |और )?(?:कम|नीचे) (?:नहीं|नही)(?: होगा| हो सकता| कर सकते| करेंगे)?|(?:isse |us ?se |aur )?kam nahi+n?(?: hoga)?|"
    rf"(?:ఇంతకంటే |అంతకంటే |ఇంకా )?తగ్గ(?:దు|ించలే|ించను|లే)", re.I)
_DENIAL = re.compile(
    rf"\b(?:no|nope|nah|never|not|won't|can't|cannot|don't|dont|nahi+n?)\b|"
    rf"{whole(r'नहीं|नही|ना|मत|కాదు|లేదు|లేవు|వద్దు|కుదరదు')}", re.I)
_BUSY = re.compile(
    rf"\bbusy\b|(?:other|many|more) calls\b|calls? (?:ఉన్నాయి|వస్తున్నాయి|आ रहे|आ रही)|(?:टाइम|time|समय) नहीं|बिज़ी|बिजी|బిజీ", re.I)
_HAS_YES = re.compile(
    whole(r"yes|yeah|yep|ok|okay|alright|fine|done|sure|fixed|confirmed|correct|right|pakka|haan|han|ji|theek|thik|sahi|"
          r"हाँ|हां|जी|हाँजी|पक्का|ठीक|बिल्कुल|बिलकुल|అవును|అవునండి|సరే|ఓకే|అలాగే|డన్|ఖాయం"), re.I)
_INVITE = re.compile(
    rf"^\W*(?:(?:hello|hi|hey|yes|yeah|ok|okay|haan|han|ji|sir|madam|हाँ|हां|जी|अरे|हेलो|हैलो|అవును|హలో|అండి)\W+)*"
    rf"(?:tell me|go ahead|boliye|bataiye|bolo|batao|बोलिए|बताइए|बोलो|बताओ|చెప్పండి|చెప్పు)"
    rf"(?:\W+(?:sir|madam|ji|जी|అండి))*\W*$", re.I)


def not_a_yes(words: str) -> str | None:
    """Why these words are not a real yes to a read-back, or None if they can be."""
    text = words.strip()
    if not text:
        return "empty reply"
    if AFTER_LOOKING.search(text):
        return "only after a look"
    if _DOUBT.search(text):
        return "not sure"
    if _DENIAL.search(_BENIGN_NO.sub(" ", text)):
        return "said no"
    if _BUSY.search(text) and not _HAS_YES.search(text):
        return "busy, no yes"
    if _INVITE.match(text):
        return "only an invitation to speak"
    parts = [s.strip() for s in re.split(r"(?<=[.?!।])\s+", text) if s.strip()]
    if parts and all(s.endswith("?") for s in parts) and not (_HAS_YES.search(text) and len(parts[-1].split()) > 2):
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


def code_check(value: int, words: str, later: Sequence[str] = (), question: str = "") -> tuple[str | None, list[str]]:
    """'no' if the amount was never said, 'unsure' if it was said in a way we can't rely on, else None.

    A bare "yes" to our read-back ("So 7500 a month, fixed?" / "Yes, fixed.") counts as saying it,
    but only when the owner names no amount at all and our question had exactly this one.
    """
    low, why = words.lower(), []
    if value not in numbers(words):
        if numbers(words) or numbers(question) != {value}:
            return "no", ["the amount is not in the owner's words"]
        why_yes = ["owner answered our read-back without repeating the amount"]
        if reason := not_a_yes(words):
            return "unsure", why_yes + [reason]
        if any(h in low for h in HEDGES):
            return "unsure", why_yes + ["said as an estimate"]
        for text in later:
            if {n for n in numbers(text) if value / 2 <= n <= value * 2} - {value}:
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
        other = {n for n in numbers(text) if n != value and value / 2 <= n <= value * 2}
        if other and value not in numbers(text):
            why.append(f"a different amount came later: {sorted(other)[0]}")
            break
    return ("unsure" if why else None), why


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
                clip: str | None = None, later: Sequence[str] = (), threshold: float = THRESHOLD) -> Check:
    """Is `claim` (with amount `value`) backed by what the owner said in this clip?"""
    span = find_span(value, timing or [])
    start, end = span if span else (None, None)
    code, why = code_check(value, words, later, question)
    if code == "no":
        return Check(NOT_SUPPORTED, None, start, end, clip, why)
    state = {"caller asked": question, "owner's words": words, "owner's later words": list(later) or "none"}
    answers = await client.decide(state, prism_question(claim))
    probabilities = answers["said"]["probabilities"]
    verdict, p = decide(probabilities, code, threshold)
    leaned = max(probabilities, key=lambda k: probabilities[k])
    return Check(verdict, round(p, 3), start, end, clip, why + [f"Prism leaned {leaned}"])
