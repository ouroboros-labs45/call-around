"""Comparing words by how they sound, whether written in English, Hindi or Telugu letters."""
import re
import unicodedata
from difflib import SequenceMatcher

SOUNDS = {k: v for letters, v in (("कखक़ख़", "k"), ("गघ", "g"), ("चछ", "c"), ("जझज़", "j"), ("टठतथ", "t"), ("डढदधड़ढ़", "d"), ("ङञणनं", "n"), ("मँ", "m"), ("पफ", "p"), ("बभ", "b"), ("रऱ", "r"), ("लळ", "l"), ("व", "v"), ("शषस", "s"), ("ह", "h")) for k in letters}


def sounds(text: str) -> str:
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
    return re.sub(r"(.)\1+", r"\1", "".join(letters).replace("m", "n"))


def same_name(plain: str, spelled: str) -> bool:
    """Is that the same area, spelled in another script? The model once answered with a different one."""
    a, b = sounds(plain), sounds(spelled)
    return a == b or SequenceMatcher(None, a, b).ratio() >= 0.7


def tokens(text: str) -> list[str]:
    text = re.sub(r"(?<=\d),(?=\d)|₹", "", text.lower())
    return re.sub(r"[\s.,!?।'\"-]+", " ", text).split()


def alike(a: str, b: str) -> bool:
    """The same word, though one may be "Booking" and the other "बुकिंग". Numbers have to be equal."""
    if a == b:
        return True
    if any(c.isdigit() for c in a + b):
        return False
    x, y = sounds(a), sounds(b)
    return len(x) > 1 and x == y


def own_words(heard: list[str], ours: str) -> int:
    """How many words at the start of `heard` are our own line, coming back through their microphone."""
    line, at, score, best, cut, found = tokens(ours), 0, 0, 0, 0, 0
    for n, word in enumerate(heard, 1):
        parts = tokens(word) or [""]
        hit = next((i for i in range(at, len(line)) if alike(parts[0], line[i])), None)
        if hit is None and any(c.isdigit() for c in word):
            break                            # an amount we did not say is theirs
        if hit is None:
            score -= 1
        else:
            at, score, found = hit + 1, score + 1, found + 1
            if score >= best and found > 1:
                best, cut = score, n
    return cut
