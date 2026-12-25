"""Comparing words by how they sound, whether written in English, Hindi or Telugu letters."""
import re
import unicodedata
from difflib import SequenceMatcher

SOUNDS = {k: v for letters, v in (("कखक़ख़", "k"), ("गघ", "g"), ("चछ", "c"), ("जझज़", "j"), ("टठतथ", "t"), ("डढदधड़ढ़", "d"), ("ङञणनं", "n"), ("मँ", "m"), ("पफ", "p"), ("बभ", "b"), ("रऱ", "r"), ("लळ", "l"), ("व", "v"), ("शषस", "s"), ("ह", "h")) for k in letters if k != "\u093c"}


def sounds(text: str, loose: bool = True) -> str:
    """The consonants of a name, whichever of the three scripts it is in. Telugu letters sit in the same order as Hindi ones."""
    text = unicodedata.normalize("NFD", text.lower())
    if re.search(r"[\u0900-\u097f\u0c00-\u0c7f]", text):
        letters = [SOUNDS.get(chr(ord(c) - 0x300) if "\u0c00" <= c <= "\u0c7f" else c, "") for c in text]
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
    x, y = sounds(a, False), sounds(b, False)
    return len(x) > 1 and x == y




def _align(heard: list[str], line: list[str]) -> tuple[int, int, int]:
    """The longest run at the start of `heard` that follows our line: words covered, words matched, and where in the line it ended.
    It must begin with a word of ours. An amount or a "no" that is not in the line at that point is theirs, and ends it."""
    best = (0, 0, 0)
    for start in range(len(line)):
        if not heard or not alike(heard[0], line[start]):
            continue
        at, wrong, matched, found = start, 0, 0, (0, 0, 0)
        for n, word in enumerate(heard, 1):
            hit = next((i for i in range(at, min(at + 8, len(line))) if alike(word, line[i])), None)
            if hit is not None:
                at, matched = hit + 1, matched + 1
                found = (n, matched, at)
            elif any(c.isdigit() for c in word) or NO.fullmatch(word) or (wrong := wrong + 1) > 2:
                break
        best = max(best, found, key=lambda x: x[1])
    return best


def own_words(heard: list[str], ours: str, while_speaking: list[str]) -> int:
    """How many words at the start of `heard` are surely our own line, coming back through their microphone.

    `while_speaking`: what we had already heard while we were still talking. Without it nothing is taken out.
    When it is not clear, the words stay: better to ask again than to lose what the person said."""
    line, words = tokens(ours), [(tokens(w) or [""])[0] for w in heard]
    if len(while_speaking) < 2 or not words or not alike(words[0], while_speaking[0]):
        return 0                             # a new sentence, not the one we heard ourselves in
    covered, matched, ended = _align(words, line)
    if matched >= 3 and ended >= len(line) - 1:
        return covered                       # our line, through to its end. What follows is theirs
    known, matched, _ = _align(while_speaking, line)
    return known if matched >= 3 and [*map(alike, words[:known], while_speaking[:known])].count(False) <= 1 else 0
