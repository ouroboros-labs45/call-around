"""A question back is not an answer. We ask "when can someone come?", they say "when do you want to come?": nothing is known yet."""
import re

from .money import numbers
from .switch import WORD_END, WORD_START, whole

ENDS = re.compile(r"(?<=[.!?।,;\n])\s+")
START = re.compile(rf"^\W*(?:(?:so|and|but|ok|okay|well|yes|no|sir|madam|first|then|tell me|अच्छा|और|तो|जी|हाँ|అయితే|మరి|సరే|అవును){WORD_END}\W*)+", re.I)
OPEN = re.compile(r"^(?:who|whom|whose|what|when|where|which|why|how|kaun|kab|kahan|kitne|kis)\b", re.I)
ANY_TIME = re.compile(r"^when(?:ever)?(?: (?:is|it is|it's))? ?(?:you(?:'re| are)? ?)?(?:like|want|wish|please|can|free|convenient|feel like it)?(?: it)?(?: for you)?\W*$|^what ?ever\b|^how ?ever\b", re.I)
YES_OR_NO = re.compile(r"^(?:do|does|did|are|is|will|would|can|could|shall|should|have|has) (?:you|he|she|they|it|this|that|we|i|your|the)\b", re.I)
HINDI_TELUGU = re.compile(rf"कौन|कब|कहाँ|कहां|कितन|किस|कैस|क्यों|{whole('क्या')}|ఎవరు|ఎప్పుడు|ఎక్కడ|ఎంత|ఏమి|{whole('ఏం')}|ఏ (?:రోజు|టైమ్|సమయ)|ఎలా|ఎన్ని|ఎందుకు", re.I)
ANY = re.compile(r"(?:कब|कितन\S*|किस|कैस\S*)(?: \S+)? भी|ఎప్పుడు కావాల|ఎప్పుడైనా|(?:ఎన్ని|ఎంత|ఎలా|ఎప్పుడు|ఎప్పుడ|ఏ) ?\S*(?:ైనా|కైనా|యినా|అయినా)|ఎలా కావాల", re.I)
# "All included, no?" says it and only wants a nod. "You will come, no?" still asks
TAG = re.compile(rf"(?:\bna|\bno|\bright|\bcorrect|\bok(?:ay)?|\bisn't it|{WORD_START}(?:ना|न|है न|ठीक है|सही है)|కదా|కదండి|కదా అండి|కద)\W*$", re.I)
ABOUT_US = re.compile(r"\byou(?:'ll| will|'re| are| want| need)\b|(?:आप|तुम).*(?:ओगे|ओगी|एँगे|एंगे|येंगे|चाहिए|चाहते|चाहती|रहे हो|रहे हैं)|మీరు.*(?:వస్తారు|వస్తున్నారు|కావాల|ఉంటారు)", re.I)
REPORTS = re.compile(r"^(?:(?:the )?(?:owner|they|he|she) )?(?:asks?|asked|asking|wants? to know|wanted to know)\b", re.I)
SMALL = set("a an the is are was be do does did will would can you your we us i it to of in on at for and or so he she they them come want".split())


def only_a_tag(piece: str) -> bool:
    """A statement with "right?" at its end."""
    said = TAG.sub("", piece.strip())
    return said != piece.strip() and re.search(r"\w", said) is not None and not ABOUT_US.search(said)


def _pieces(text: str) -> tuple[list[str], list[str]]:
    """What they ask, and what they say."""
    asks, says, pieces = [], [], []
    for p in (p for p in ENDS.split(text) if re.search(r"\w", p)):
        if pieces and p.rstrip().endswith("?") and not re.search(r"\w", TAG.sub("", p)):
            pieces[-1] += f" {p}"               # "tomorrow, okay?"
        else:
            pieces.append(p)
    for piece in pieces:
        plain = START.sub("", piece).strip()
        asking = bool(plain) and not ANY_TIME.search(plain) and (
            OPEN.search(plain) or YES_OR_NO.search(plain) or HINDI_TELUGU.search(plain) and not ANY.search(plain) or piece.rstrip().endswith("?") and not only_a_tag(piece))
        (asks if asking or not plain and piece.rstrip().endswith("?") else says if plain else []).append(piece)
    return asks, says


def _names_a_number(asks: list[str]) -> bool:
    """"5 pm, okay?" and "is 5000 fine?" tell us something."""
    return any(re.search(r"\d", p) or numbers(p) for p in asks) and not any(OPEN.search(START.sub("", p)) or HINDI_TELUGU.search(p) for p in asks)


def only_asks(words: str) -> bool:
    """Is there nothing in it but a question of theirs?"""
    asks, says = _pieces(words)
    return bool(asks) and not says and not _names_a_number(asks)


def is_theirs(answer: str, words: str, english: str | None = None) -> bool:
    """Did our notes take their question for the answer to ours?"""
    if REPORTS.search(answer.strip()) or only_asks(answer) or only_asks(words) or english and only_asks(english):
        return True
    asks, says = map(" ".join, map(lambda x: [*x[0], *x[1]], zip(_pieces(words), _pieces(english or ""))))
    told = lambda t: {w for w in re.findall(r"[^\W_]+(?:[\u0900-\u0d7f]*)", t.lower())} - SMALL
    mine = told(answer)
    return bool(mine) and mine <= told(asks) and not mine & told(says) and not re.search(r"\d", answer)
