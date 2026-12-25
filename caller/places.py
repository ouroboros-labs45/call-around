"""Search real places near you, in a list kept on your own computer. Hyderabad only.

Nothing here can start a call. `python -m caller.places "PG room" Ameerpet` prints what it finds.
The list comes from Overture Maps: get it with scripts/get_places.py. Nobody has checked the numbers.
"""
import json
import math
import re
import sqlite3
import sys
from datetime import date
from pathlib import Path
from statistics import median

from .brief import MEDICINE, REFUSALS, NeedMore

DATA = Path(__file__).parent.parent / "data" / "places.sqlite"
COLUMNS = "name, category, phones, address, lat, lon, confidence, source, updated"
LEAST = 0.4             # Overture's own confidence that the place exists. Below this it is dropped
SURE = 0.7              # below this it is marked "may be out of date"
OLD_DAYS = 730          # so is anything its source has not touched for two years
NEAR_KM, FAR_KM = 1.5, 6
CREDITS = {"meta": "Meta", "Microsoft": "Microsoft", "Foursquare": "Foursquare"}

# What people ask for: words in a name, words in a category, and words that mean it is something else.
KINDS = [
    (r"\bpgs?\b|paying guest|\bhostels?\b", ("pg", "paying guest", "hostel", "co living", "coliving"), ("hostel",),
     ("college", "school", "education", "university", "place of learning", "real estate")),
    (r"\bpackers?\b|\bmovers?\b|house shift|shift(?:ing)? (?:my |a |the )?(?:house|home|flat)|\b\dbhk shift", ("packers", "movers"), ("mover",),
     ("packing supply store",)),
    (r"\ba\.?c\.? (?:\w+ )?(?:repair|servic|technician|mechanic)|air condition", ("ac repair", "ac service", "ac services", "air condition", "air conditioner", "air conditioning"),
     ("hvac service",), ("automotive", "auto parts store")),
]
SMALL = set("a an the my me for in at on of to and or with near nearby around some someone who can i need want find get call please good cheap best "
            "shop shops place places room rooms service services hyderabad".split())


def words(text: str) -> str:
    """Lower case, punctuation gone, a space at each end so whole words can be looked for."""
    return f" {' '.join(re.findall(r'[^\W_]+', re.sub(r'\b([ap])[./] ?([cg])\b', r'\1\2', text.lower())))} "


def number(raw: str) -> str | None:
    """An Indian number as +91 and ten digits, or nothing."""
    digits = re.sub(r"\D", "", raw)
    if raw.strip().startswith("+") and not digits.startswith("91"):
        return None
    digits = digits.lstrip("0")
    if len(digits) > 10 and digits.startswith("91"):
        digits = digits[2:].lstrip("0")
    return f"+91{digits}" if len(digits) == 10 else None


def pasted(text: str) -> list[dict]:
    """Numbers the user pastes, one place on each line, with or without a name."""
    found = {}
    for row in text.splitlines():
        for match in re.finditer(r"\+?\d[\d\s().-]{8,}\d", row):
            if phone := number(match.group()):
                name = re.sub(r"^\s*\d{1,2}[.)]\s", "", row[:match.start()] + " " + row[match.end():]).strip(" \t,;:|()-")
                found.setdefault(phone, dict(name=name or "No name given", phone=phone))
    return list(found.values())


def km(a: tuple, b: tuple) -> float:
    return math.hypot((a[0] - b[0]) * 111, (a[1] - b[1]) * 111 * math.cos(math.radians(a[0])))


def middle(db: sqlite3.Connection, area: str) -> tuple | None:
    """Where an area is, going by the places that have it in their address."""
    area = words(area).strip()
    if not area or area == "hyderabad":
        return None
    rows = [(lat, lon) for address, lat, lon in db.execute("select address, lat, lon from places where address like ?", (f"%{area.split()[0]}%",))
            if f" {area} " in words(address)]
    if len(rows) < 5:
        raise NeedMore(f"I don't know where {area.title()} is. Try a bigger area nearby. The list covers Hyderabad only.")
    return median(r[0] for r in rows), median(r[1] for r in rows)


def wanted(want: str) -> tuple[tuple, tuple, tuple, bool]:
    """Name words, category words, words that rule it out, and whether any one name word is enough."""
    for asks, names, kinds, never in KINDS:
        if re.search(asks, want, re.I):
            return names, kinds, never, True
    plain = tuple(w[:-1] if len(w) > 4 and w.endswith("s") else w for w in words(want).split() if w not in SMALL and len(w) > 1)
    if not plain:
        raise NeedMore("What kind of place should I look for? For example a tailor or a PG.")
    return plain, (), (), False


def search(want: str, area: str = "", limit: int = 10, data: Path = DATA, today: date | None = None) -> list[dict]:
    """Up to `limit` places, best match first. Raises NeedMore with a sentence for the user."""
    if MEDICINE.search(want):
        raise NeedMore(REFUSALS["medicine"])
    if not data.exists():
        raise NeedMore("The list of places is not on this computer yet. Run scripts/get_places.py first.")
    names, kinds, never, any_word = wanted(want)
    db = sqlite3.connect(f"file:{data}?mode=ro", uri=True)
    try:
        centre = middle(db, area)
        rows = db.execute(f"select {COLUMNS} from places where confidence >= ?", (LEAST,)).fetchall()
    finally:
        db.close()
    found = []
    for name, category, phones, address, lat, lon, confidence, source, updated in rows:
        called, kind = words(name), words(category)
        if any(f" {n} " in kind for n in never):
            continue
        if any_word:
            in_name, in_kind = any(f" {n} " in called for n in names), any(f" {k} " in kind for k in kinds)
        else:
            hits = [(f" {n}" in called, f" {n}" in kind) for n in names]
            if not all(a or b for a, b in hits):
                continue
            in_name, in_kind = any(a for a, _ in hits), all(b for _, b in hits)
        if not (in_name or in_kind):
            continue
        away = km(centre, (lat, lon)) if centre else None
        if away is not None and away > FAR_KM:
            continue
        near = 0 if away is None else 2 * max(0.0, 1 - max(0.0, away - NEAR_KM / 2) / FAR_KM)
        age = ((today or date.today()) - date.fromisoformat(updated[:10])).days if updated else OLD_DAYS + 1
        old = confidence < SURE or age > OLD_DAYS
        found.append((in_name + in_kind + near + 2 * confidence - 0.5 * old, dict(
            name=name, category=category, phone=json.loads(phones)[0], address=address, km=None if away is None else round(away, 1),
            note="may be out of date" if old else None, source=CREDITS.get(source, source))))
    found.sort(key=lambda f: (-f[0], f[1]["name"]))
    seen, best = set(), []
    for _, place in found:                  # the same shop is often listed more than once
        if place["phone"] not in seen:
            seen.add(place["phone"])
            best.append(place)
    return best[:limit]


def credit(places: list[dict]) -> str:
    """Shown under the results."""
    return f"Places from Overture Maps ({', '.join(sorted({p['source'] for p in places}))}). Numbers are not verified." if places else ""


if __name__ == "__main__":
    try:
        got = search(*sys.argv[1:3])
    except (NeedMore, TypeError) as error:
        sys.exit(str(error) if isinstance(error, NeedMore) else 'Usage: python -m caller.places "PG room" Ameerpet')
    for p in got:
        print(p["name"], p["phone"], f"{p['km']} km" if p["km"] is not None else "", p["address"], p["note"] or "", sep=" | ")
    print(credit(got) or "Nothing found.")
