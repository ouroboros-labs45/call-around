"""A quote the user already has: typed, or read from a photo or PDF of a bill with Sarvam Document AI.

Only the amount, what it is for, what it covers and the date are taken. The file is never kept, and nothing here is used until the user has confirmed it."""
import json
import re
import zlib

from .brief import NeedMore
from .money import has_spelled_amount, numbers
from .sarvam import Sarvam

MAX_FILE = 5_000_000
LONG = dict(what=80, covers=160, date=10)
_S = dict(type="string")
FIELDS = dict(
    amount=dict(type="number", description="The total the customer is asked to pay, in rupees. The final total, not one row of it. Never a phone number, GST number or date."),
    what=dict(_S, description="What is charged for, in a few plain English words in Latin letters. No names of people or shops, no phone numbers, no addresses."),
    covers=dict(_S, description="What the price is said to include or leave out, such as 'visit included' or 'parts extra', in English. Empty if nothing says so. No names, numbers to call or addresses."),
    date=dict(_S, description="The date of the bill or quotation, as YYYY-MM-DD. Empty if there is none."))
TYPED = """Someone types a price they were already quoted for a job or a thing. Fill in: amount, the total price in rupees as a number, or 0 if no price is there; what, what it is for in a few plain English words; covers, what they say the price includes or leaves out, in English, or empty. Latin letters only. Never add anything the text does not say. No names of people, phone numbers or addresses."""
TYPE_IT = "Type the price instead."
HIDE = re.compile(r"(?:\+?\d[\s-]?){9,}\d"                              # a phone or account number
                  r"|\b\d{2}[A-Z]{5}\d{4}[A-Z][A-Z\d]{3}\b|\b[A-Z]{5}\d{4}[A-Z]\b"       # GST number, PAN
                  r"|\S+@\S+|\b(?:Mr|Mrs|Ms|Shri|Smt|Sri|Dr)\b\.? +[A-Z]\w*(?: [A-Z]\w*)*")
FOREIGN = re.compile("[\u0600-\u06ff\u0900-\u0dff\u1c50-\u1c7f]")


def tidy(text: str, longest: int) -> str:
    """Without numbers to call, tax numbers or names with a title, and in Latin letters only."""
    text = str(text or "")
    if FOREIGN.search(text):
        return ""
    return " ".join(HIDE.sub("", text).split()).strip(" ,;:-")[:longest]


def _quote(got: dict) -> dict:
    amount = got.get("amount")
    if isinstance(amount, bool) or not isinstance(amount, (int, float)) or not 1 <= amount < 10_000_000:
        raise NeedMore(f"I could not find a total price in it. {TYPE_IT}")
    out = {k: tidy(got.get(k), most) for k, most in LONG.items()}
    if not re.fullmatch(r"\d{4}-\d\d-\d\d", out["date"]):
        out["date"] = ""
    return dict(amount=round(amount), what=out["what"], covers=out["covers"], **{"from": ""}, date=out["date"])          # `from` is only ever typed by the user


def _pages(data: bytes) -> int:
    """How many pages a PDF has, or 0 if that can't be told. Every page is billed, so it is counted before it is sent."""
    def plain(b: bytes) -> bytes:           # names may be written as /P#61ge
        return re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m[1], 16)]), b)
    outside, inside, at = [], [], 0
    for m in re.finditer(rb"\bstream\r?\n", data):
        if m.start() < at:
            continue
        end = data.find(b"endstream", m.end())
        if end < 0:
            return 0
        head = plain(data[max(at, m.start() - 4000):m.start()].rsplit(b"obj", 1)[-1])
        if b"/ObjStm" in head:              # objects packed away: open them, or give up
            if b"DecodeParms" in head or b"/FlateDecode" not in head or re.search(rb"/(?!Flate)\w+Decode", head):
                return 0
            try:
                inside.append(plain(zlib.decompressobj().decompress(data[m.end():end], 4 * MAX_FILE)))
            except zlib.error:
                return 0
        outside.append(data[at:m.start()])
        at = end + len(b"endstream")
    whole = [plain(b"".join([*outside, data[at:]])), *inside]
    if any(b"/Encrypt" in part for part in whole):
        return 0
    pages = sum(len(re.findall(rb"/Type\s*/Page(?![A-Za-z])", part)) for part in whole)
    listed = max((len(re.findall(rb"\d+\s+\d+\s+R", kids)) for part in whole for kids in re.findall(rb"/Kids\s*\[([^\]]*)\]", part)), default=0)
    return max(pages, listed) if pages else 0


def file_kind(data: bytes) -> tuple[str, str]:
    """A name and a type for the file, from what is in it, never from what it was called."""
    if len(data) > MAX_FILE:
        raise NeedMore("That file is over 5 MB. Send a smaller one.")
    if data.startswith(b"\xff\xd8\xff"):
        return "quote.jpg", "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "quote.png", "image/png"
    if data.startswith(b"%PDF-"):
        if (n := _pages(data)) == 1:
            return "quote.pdf", "application/pdf"
        raise NeedMore("Send one page only." if n > 1 else "I could not open that PDF safely. Send a photo or a screenshot of it instead.")
    raise NeedMore("That is not a photo or a PDF I can read. Send a JPG, PNG or one-page PDF.")


async def from_file(client: Sarvam, data: bytes) -> dict:
    """{amount, what, covers, from, date}, or NeedMore with a plain reason."""
    name, kind = file_kind(data)
    got = await client.extract(name, kind, data, dict(type="object", properties=FIELDS))
    if not got:
        raise NeedMore(f"Sarvam could not read that one. Try a clearer photo, or type the price.")
    return _quote(got)


async def from_words(client: Sarvam, text: str) -> dict:
    """The same from a typed line, such as "geyser guy said 1,800, visit included"."""
    form = dict(type="object", properties=dict(amount=dict(type="number"), what=_S, covers=_S), required=["amount", "what", "covers"], additionalProperties=False)
    raw = await client.chat([dict(role="system", content=TYPED), dict(role="user", content=text)], schema=form, temperature=0, max_tokens=200)
    try:
        got = _quote(json.loads(raw) | dict(date=""))
    except (json.JSONDecodeError, TypeError, AttributeError):
        raise NeedMore(f"I could not make sense of that. Fill it in below.")
    if got["amount"] not in numbers(text) and not has_spelled_amount(text):          # only a price that was typed
        raise NeedMore("I could not find a price in that. Fill it in below.")
    return got
