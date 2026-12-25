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


def after_ours(heard: str, ours: str) -> str:
    """What is left of what was heard if our line, or the end of it, came back first, up to its very last word, and more was
    said after it. An echo cannot go on once our line is over, so the rest is theirs. A word in between that is not ours is
    kept too. If it is not surely the end of our line, everything is kept."""
    line, words = tokens(ours), heard.split()
    for start in range(len(line) - 3):
        at, hits, others = start, 0, []
        for i, word in enumerate(words, 1):
            for w in tokens(word):
                if "₹" in ours and RUPEES.fullmatch(w):
                    continue
                near = next((j for j in range(at, min(at + 4, len(line))) if alike(w, line[j])), None)
                if near is None:
                    others.append(word)
                else:
                    at, hits = near + 1, hits + 1
            if at == len(line):
                if hits >= max(4, 0.8 * (len(line) - start)) and len(others) <= 0.2 * hits and len(tokens(" ".join(words[i:]))) > 2:
                    return " ".join([*others, *words[i:]])
                break
    return heard
