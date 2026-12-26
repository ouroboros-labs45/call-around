"""Comparing words by how they sound, whether written in English, Hindi or Telugu letters."""
import re
import unicodedata
from difflib import SequenceMatcher

SOUNDS = {k: v for letters, v in (("कखक़ख़", "k"), ("गघ", "g"), ("चछ", "c"), ("जझज़", "j"), ("टठतथ", "t"), ("डढदधड़ढ़", "d"), ("ङञणनं", "n"), ("मँ", "m"), ("पफ", "p"), ("बभ", "b"), ("रऱ", "r"), ("लळ", "l"), ("व", "v"), ("शषस", "s"), ("ह", "h")) for k in letters if k != "\u093c"}


def sounds(text: str, loose: bool = True) -> str:
    """The consonants of a name, whichever script it is in. The letters of all these scripts sit in the same order as the Hindi ones."""
    text = unicodedata.normalize("NFD", text.lower())
    if re.search(r"[\u0900-\u0d7f]", text):
        letters = [SOUNDS.get(chr(0x900 + ord(c) % 0x80) if "\u0980" <= c <= "\u0d7f" else c, "") for c in text]
    else:
        for a, b in (("ch", "c"), ("sh", "s"), ("ph", "p"), ("f", "p"), ("w", "v"), ("z", "j"), ("x", "ks"), ("q", "k")):
            text = text.replace(a, b)
        text = re.sub(r"(?<=[kgcjtdpb])h", "", text)
        text = re.sub(r"(?<!^)c(?=[^aeiou]|$)", "k", text)
        letters = [c for c in text if c in "kgcjtdnmpbrlvsh"]
    return re.sub(r"(.)\1+", r"\1", "".join(letters).replace("m", "n") if loose else "".join(letters))


def same_name(plain: str, spelled: str) -> bool:
    """Is that the same area, spelled in another script? The model once answered with a different one."""
    a, b = sounds(plain), sounds(spelled)
    return a == b or SequenceMatcher(None, a, b).ratio() >= 0.7


def _vowels(text: str) -> str:
    text = unicodedata.normalize("NFC", text.lower())
    if re.search(r"[\u0900-\u0d7f]", text):
        at = {n: v for v, ns in dict(i=(0x07, 0x08, 0x3f, 0x40), u=(0x09, 0x0a, 0x41, 0x42), e=(0x0e, 0x0f, 0x10, 0x46, 0x47, 0x48), o=(0x12, 0x13, 0x14, 0x4a, 0x4b, 0x4c)).items() for n in ns}
        return "".join(at.get(ord(c) % 0x80, "") for c in text if "\u0900" <= c <= "\u0d7f")
    for a, b in ((r"ee", "i"), (r"oo", "u"), (r"[ae]i|ay\b", "e"), (r"y\b", "i")):
        text = re.sub(a, b, text)
    return re.sub(r"[^iueo]", "", text)


def spelled_right(plain: str, spelled: str) -> bool:
    """The same with its vowels: "Madhapur" is not "Madhupur"."""
    return same_name(plain, spelled) and _vowels(plain) == _vowels(spelled)


NO = re.compile(r"no|not|nope|never|don't|can't|nahi+n?|nahin|na|mat|नहीं|नही|ना|न|मत|లేదు|కాదు|వద్దు|కుదరదు|లేవు", re.I)


def tokens(text: str) -> list[str]:
    text = re.sub(r"(?<=\d),(?=\d)|₹", "", text.lower())
    return re.sub(r"[\s.,!?।'\"-]+", " ", text).split()


def alike(a: str, b: str) -> bool:
    """The same word, though one may be "Booking" and the other "बुकिंग". Numbers have to be equal."""
    if a == b:
        return True
    if any(c.isdigit() for c in a + b):
        return False
    if NO.fullmatch(a) or NO.fullmatch(b):
        return False                         # "नहीं" is not "महीना"
    x, y = (sounds(re.sub(r"(?<=r)ge$", "j", re.sub(r"^c(?=[aoulr])", "k", w)), False) for w in (a, b))        # "current" is "करंट", "charge" is "चार्ज"
    return len(x) > 1 and x == y


RUPEES = re.compile(r"rs|rupees?|रुपय[ेो]|रुपए|रुपये|రూపాయ\S*|రూ", re.I)
FILLER = re.compile(r"h+m+|u+h+|u+m+|a+h+|o+h+|हम्म*|हूँ|अच्छा|ఆహా|ఊ+|mm+", re.I)


def echo_of(heard: str, ours: str) -> str:
    """Is this our own line coming back through their microphone? "all": every word is ours, in our order. "some": words of
    ours and something else too. "none": nothing of ours.

    Nothing is ever cut out of what was heard. One word that is not in our line makes the whole of it theirs."""
    line, words = tokens(ours), tokens(heard)
    if "₹" in ours:
        words = [w for w in words if not RUPEES.fullmatch(w)] or words
        line = [w for w in line if not RUPEES.fullmatch(w)]
    at, all_ours = 0, bool(words)
    for w in words:
        at = next((i + 1 for i in range(at, len(line)) if alike(w, line[i])), 0)
        if not at:
            all_ours = False
            break
    if all_ours:
        return "all"
    return "some" if any(alike(w, o) for w in words for o in line) else "none"


DECIDES = re.compile(r"yes|yeah|yep|ok|okay|sure|haan?|ha|han|ji|हाँ|हां|हा|जी|ठीक|पक्का|అవును|సరే|ఖాయం|stop|wait|hello|bas|ruko|रुको|रुकिए|रुकिये|बस|बंद|सुनो|सुनिए|ఆగండి|ఆపండి|చాలు|record\w*|रिकॉर्ड\w*|रिकार्ड\w*|రికార్డ\S*", re.I)


def _near(a: str, b: str) -> bool:
    """The same word, or that word a little misspelled by the transcription. Never for a yes, a no or a number."""
    if alike(a, b):
        return True
    if any(c.isdigit() for c in a + b) or any(x.fullmatch(w) for x in (NO, DECIDES) for w in (a, b)):
        return False
    x, y = sounds(a), sounds(b)
    return len(x) > 1 and x == y or min(len(x), len(y)) > 2 and SequenceMatcher(None, x, y).ratio() >= 0.8


def not_ours(heard: str, ours: str) -> list[str]:
    """The words that are not our line coming back, once or several times. A word is ours next to its neighbour from our
    line. On its own it is ours only if it decides nothing: a "no" or a number put in between is theirs, even if our line
    has the same word somewhere else."""
    line, words = [[w for w in tokens(t) if not ("₹" in ours and RUPEES.fullmatch(w))] for t in (ours, heard)]
    pairs = [any(_near(a, x) and _near(b, y) for x, y in zip(line, line[1:])) for a, b in zip(words, words[1:])]
    return [w for i, w in enumerate(words) if not (i and pairs[i - 1] or i < len(pairs) and pairs[i]
            or any(alike(w, x) for x in line) and not (NO.fullmatch(w) or DECIDES.fullmatch(w) or any(c.isdigit() for c in w)))]
