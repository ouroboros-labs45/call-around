"""What may be told about the user. The free text is kept sentence by sentence, and a sentence is left out unless it is plainly not about money.

There is no end to the ways of writing an amount, so numbers are not looked up in a list of amounts: a sentence with a number
stays only if each number is next to something that says what it counts, such as "2 people", "5 January" or "3rd floor".
"""
import re
import unicodedata

from .money import DIGIT, FIXED, MONEY, PART, SCALE, reveals

AFFORD = re.compile(r"\b(?:budget|limit|max(?:imum)?|upper|ceiling|stretch\w*|afford\w*|expensive|cheap\w*|costly|rich|wealthy|poor|well[- ]off|loaded|broke|salary|income|earn\w*|lpa|loan|emi|negotia\w*|bargain\w*|discount|tops|deposit|advance|"
                    r"(?:can|could|will|would|willing to|ready to|able to|happy to|may|might) (?:pay|spend|give|go|do|manage|offer|part with))\b|\bat most\b|\bup to\b|\bno more than\b|\bmore than (?:the|that|this|their|our)\b|"
                    r"बजट|महंग|महँग|सस्त|अमीर|ग़रीब|गरीब|तनख़्वाह|तनख्वाह|सैलरी|ज़्यादा दे|दे सक|दे देंगे|బడ్జెట్|జీతం|ఖరీదు|చవక|ఇవ్వగల|పెట్టగల", re.I)
MONTHS = "january february march april may june july august september october november december jan feb mar apr jun jul aug sept sep oct nov dec".split()
# What a number may count. Anything else, and nothing at all, leaves the sentence out.
COUNTED = set(MONTHS) | set("""am pm a.m p.m o'clock clock morning evening night noon day days week weeks weekend month months year years yr yrs hour hours hr hrs minute minutes min mins time times
    people persons person adults adult kids kid children child boys boy girls girl men man women woman guests guest students student members family friends sisters brothers babies
    floor floors storey storeys room rooms bed beds bedroom bedrooms bathroom bathrooms bhk rk seater seaters door doors window windows
    kg kgs kilo kilos gram grams g litre litres liter liters l ml km kms kilometre kilometres metre metres meter meters m cm mm inch inches feet foot ft sqft square ton tonne tons tonnes watt watts volt volts hp cc gb tb
    bag bags box boxes suitcase suitcases carton cartons piece pieces item items pair pairs set sets plate plates cat cats dog dogs pet pets bird birds plant plants
    car cars bike bikes scooter scooters cycle cycles sofa sofas chair chairs table tables fan fans ac acs unit units machine machines laptop laptops phone phones shirt shirts blouse blouses saree sarees dress dresses
    old class subjects subject layer layers tier colour colours color colors percent""".split())
BEFORE = set(MONTHS) | {"class", "grade", "standard", "std", "floor", "age", "aged", "size", "section", "semester", "sector", "phase"}
BIG = set(SCALE) | {"double", "triple", "डबल", "ट्रिपल", "డబుల్", "crore", "करोड़", "కోటి"}
NUMBER = (set(DIGIT) | set(FIXED) | set(PART) | BIG) - {"do", "o", "oh", "g", "das", "sat", "nau", "saat", "tin", "char", "one", "ek", "एक", "ఒక"}


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.?!।;\n])(?<!\b[ap]\.m\.)(?<!\b[Rr]s\.)\s+|\n+", text) if s.strip(" .")]


def _words(text: str) -> list[str]:
    text = "".join(str(unicodedata.digit(c)) if c.isdigit() and unicodedata.digit(c, None) is not None else c for c in unicodedata.normalize("NFKC", text).lower())
    return re.findall(r"\d+(?:[.,]\d+)*(?:st|nd|rd|th)?(?![^\W\d_])|\d+(?:[.,]\d+)*|[ap]\.m|o'clock|[^\s\d.,;:!?।()\"'“”‘’/_-]+", text)


def about_money(text: str, limit: int | None = None) -> bool:
    """True unless we are sure it is not. `text` is one sentence."""
    if MONEY.search(text) or AFFORD.search(text) or reveals(text, limit):
        return True
    words = _words(text)

    def is_number(w: str) -> bool:
        return w[0].isdigit() or w in NUMBER or any(w.startswith(b) and w[len(b):] in ("s", "ी", "वाला") for b in BIG if len(b) > 2)

    i = 0
    while i < len(words):
        if not is_number(words[i]):
            i += 1
            continue
        end = i
        while end < len(words) and (is_number(words[end]) or words[end] in ("to", "or", "and") and end + 1 < len(words) and is_number(words[end + 1])):
            end += 1
        run, after, before = [w for w in words[i:end] if is_number(w)], words[end] if end < len(words) else "", words[i - 1] if i else ""
        dates = after in MONTHS or before in MONTHS
        small = all(not w[0].isdigit() or float(re.match(r"[\d.]+", w.replace(",", ""))[0].rstrip(".")) < 100 or dates and re.fullmatch(r"20\d\d", w) for w in run)
        ordinal = len(run) == 1 and re.fullmatch(r"\d+(?:st|nd|rd|th)", run[0])
        if len(run) > 2 or not small or any(w in BIG or w.rstrip("s") in BIG for w in run) or not (after in COUNTED or before in BEFORE or ordinal):
            return True
        i = end
    return False


def odd_amount(text: str, limit: int | None) -> str | None:
    """A word that mixes digits and letters and could be an amount near the limit: "1k5" or "15oo", but not "5th", "2BHK" or "10am"."""
    for token in re.split(r"[\s/()\[\],;:!?।\"'“”‘’–-]+", unicodedata.normalize("NFKC", text)) if limit else ():
        word = token.strip(".").lower()
        if not re.search(r"\d", word) or not re.search(r"[^\W\d_]", word):
            continue
        unit = re.fullmatch(r"\d+(?:\.\d+)?(.+)", word)
        if unit and (unit[1] in COUNTED or unit[1] in ("st", "nd", "rd", "th", "x")):
            continue
        digits = int("0" + re.sub(r"\D", "", re.sub(r"[li](?=[\doli])|(?<=\d)[li]", "1", re.sub(r"(?<=[\dol])o", "0", word))))
        while digits and digits < limit * 0.7:
            digits *= 10
        if digits and digits <= limit * 1.3:
            return token.strip(".")
    return None
