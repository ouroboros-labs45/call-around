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

from .brief import REFUSALS, NeedMore, about_medicine, clean, hidden

DATA = Path(__file__).parent.parent / "data" / "places.sqlite"
COLUMNS = "name, category, phones, address, lat, lon, confidence, source, updated"
LEAST = 0.4             # Overture's own confidence that the place exists. Below this it is dropped
SURE = 0.7              # below this it is marked "may be out of date"
OLD_DAYS = 730          # so is anything its source has not touched for two years
NEAR_KM, FAR_KM = 1.5, 6
SPREAD_KM = 3           # an area whose addresses are further apart than this is not one place
MOST = 10
NEVER = re.compile(r"pharma|\bdrug|chemist|druggist|medicine|medical|hospital|ambulance|\bblood\b|emergency|vaccin|मेडिकल|दवा|మెడికల్|ఫార్మ|మందుల", re.I)  # not kept, not shown
EMERGENCY = re.compile(r"\bambulances?\b|\bblood\b|\bhospital|\bicu\b|\boxygen\b|\bfire brigade\b|\bemergency\b|एम्बुलेंस|अस्पताल|అంబులెన్స్|ఆసుపత్రి", re.I)
WOMEN = re.compile(r" (?:women|woman|womens|ladies|lady|girls?|females?|sister|daughter|wife|mother) ")
MEN = re.compile(r" (?:men|man|mens|gents?|boys?|males?|brother|son|husband|father) ")
CREDITS = {"meta": "Meta", "Microsoft": "Microsoft", "Foursquare": "Foursquare"}

# What people ask for: words in a name, words in a category, and words that mean it is something else.
MACHINES = r"(?:geysers?|water heaters?|washing machines?|washer|fridges?|refrigerators?|microwaves?|(?:home )?appliances?)"
KINDS = [
    (r"\bpgs?\b|paying guest|\bhostels?\b", ("pg", "paying guest", "hostel", "co living", "coliving"), ("hostel",),
     ("college", "school", "education", "university", "place of learning", "real estate")),
    (r"\bpackers?\b|\bmovers?\b|house shift|shift(?:ing)? (?:my |a |the )?(?:house|home|flat)|\b\dbhk shift", ("packers", "movers"), ("mover",),
     ("packing supply store",)),
    (r"(?<!car )\bac (?:\w+ )?(?:repair|servic|technician|mechanic)|(?<!car )air condition", ("ac repair", "ac service", "ac services", "air condition", "air conditioner", "air conditioning"),
     ("hvac service",), ("automotive", "auto parts store")),
    (rf"{MACHINES} (?:\w+ ){{0,3}}(?:repair|servic|technician|mechanic|fix)|(?:repair|fix|servic)\w* (?:\w+ ){{0,3}}{MACHINES}",
     ("geyser", "geysers", "water heater", "washing machine", "fridge repair", "refrigerator", "refrigeration", "appliance repair", "appliances repair", "appliance service", "appliances service"),
     ("appliance repair service",), ("rental", "manufacturer", "automotive", "warehouse", "wholesale", "b2b", "laundry", "senior living facility")),
    (r"\bro (?:\w+ ){0,2}(?:repair|servic|technician|filter)|water purifiers?", ("water purifier", "water purifiers", "ro water", "ro service", "ro services"), ("water purification service",), ("automotive", "b2b", "manufacturer")),
]
SMALL = set("a an the my me for in at on of to and or with near nearby around some someone who can i need want find get call please good cheap best "
            "shop shops place places room rooms service services hyderabad".split())


def words(text: str) -> str:
    """Lower case, punctuation gone, a space at each end so whole words can be looked for."""
    return f" {' '.join(re.findall(r'[^\W_]+', re.sub(r'\b([ap])[./] ?([cg])\b', r'\1\2', text.lower())))} "


# The only ways of writing a number that are accepted. Anything else is shown back to the user: a guess could ring a stranger.
START = r"(?:(?:\+91|0)[ -]?)?"
MOBILE = r"[6-9][0-9]{4}[ -]?[0-9]{5}|[6-9][0-9]{2}[ -][0-9]{3}[ -][0-9]{4}"
HYDERABAD = r"40[ -]?[0-9]{4}[ -]?[0-9]{4}"
PHONE = re.compile(rf"{START}({MOBILE}|{HYDERABAD})")


def number(raw: str) -> str | None:
    """An Indian mobile or Hyderabad number as +91 and ten digits, or nothing."""
    match = None if any(map(hidden, raw)) else PHONE.fullmatch(clean(raw).strip())      # hidden marks can change the order digits are seen in
    return "+91" + re.sub(r"[ -]", "", match.group(1)) if match else None


def pasted(text: str) -> tuple[list[dict], list[str]]:
    """One place on each line: a name and a number, either first. `shown` is the number as it was read, for the user to check.
    Also returns every line with a number that is not plainly one of the accepted forms."""
    found, unread = {}, []
    for row in text.splitlines():
        line = re.sub(r"^\s*[0-9]{1,2}[.)]\s+", "", clean(row))
        if len(re.findall(r"\d", line)) < 5:
            continue
        reads = [m for m in PHONE.finditer(line) if not re.search(r"[\d+][^\w+]*$", line[:m.start()]) and not re.search(r"[\d+]", line[m.end():])]
        before = line[:reads[0].start()] if len(reads) == 1 else ""
        if any(map(hidden, row)) or len(reads) != 1 or "+" in before or re.search(r"\d{4}|\w$", before) or re.match(r"\w", line[reads[0].end():]):
            unread.append(row.strip())
            continue
        ten = re.sub(r"[ -]", "", reads[0].group(1))
        name = f"{before} {line[reads[0].end():]}".strip(" \t,;:|()-")
        found.setdefault(ten, dict(name=name or "No name given", phone=f"+91{ten}", shown=f"+91 {ten[:5]} {ten[5:]}"))
    return list(found.values()), unread


def km(a: tuple, b: tuple) -> float:
    return math.hypot((a[0] - b[0]) * 111, (a[1] - b[1]) * 111 * math.cos(math.radians(a[0])))


def middle(db: sqlite3.Connection, area: str) -> tuple | None:
    """Roughly where an area is: the middle of the places with it in their address, not counting "near Ameerpet"."""
    area = words(area).strip()
    if not area or area == "hyderabad":
        return None
    spots = []
    for address, lat, lon in db.execute("select address, lat, lon from places where instr(lower(address), ?)", (area.split()[0],)):
        before, found, _ = words(address).partition(f" {area} ")
        if found and not re.search(r" (?:near|nr|opp|opposite|beside|behind|towards|to|from|off)(?: \w+){0,3}$", before):
            spots.append((lat, lon))
    if len(spots) < 5:
        raise NeedMore(f"I don't know where {area.title()} is. Try a bigger area nearby. The list covers Hyderabad only.")
    centre = median(s[0] for s in spots), median(s[1] for s in spots)
    if median(km(centre, s) for s in spots) > SPREAD_KM:
        raise NeedMore(f"There is more than one {area.title()}, or it is very spread out. Try a smaller area.")
    return centre


def wanted(want: str) -> tuple[tuple, tuple, tuple, bool]:
    """Name words, category words, words that rule it out, and whether any one name word is enough."""
    for asks, names, kinds, never in KINDS:
        if re.search(asks, words(want)):
            return names, kinds, never, True
    plain = tuple(w[:-1] if len(w) > 4 and w.endswith("s") else w for w in words(want).split() if w not in SMALL and len(w) > 1)
    if not plain:
        raise NeedMore("What kind of place should I look for? For example a tailor or a PG.")
    return plain, (), (), False


def search(want: str, area: str = "", limit: int = MOST, data: Path = DATA, today: date | None = None,
           *, request: str = "") -> list[dict]:
    """Best match first, never more than ten. Raises NeedMore with a sentence for the user."""
    want, area = clean(want), clean(area)
    if EMERGENCY.search(want):
        raise NeedMore(REFUSALS["emergency"])
    if about_medicine(want) or NEVER.search(want):
        raise NeedMore(REFUSALS["medicine"])
    if not data.exists():
        raise NeedMore("The list of places is not on this computer yet. Run scripts/get_places.py first.")
    names, kinds, never, any_word = wanted(want)
    asked = words(want)
    specific = tuple(n for n in names if f" {n} " in asked) if any_word and names[0] != "pg" else ()
    women, men = bool(WOMEN.search(asked)), bool(MEN.search(asked))
    if names[0] == "pg" and not (women or men):
        women, men = bool(WOMEN.search(words(request))), bool(MEN.search(words(request)))
    db = sqlite3.connect(f"file:{data}?mode=ro", uri=True)
    try:
        centre = middle(db, area)
        rows = db.execute(f"select {COLUMNS} from places where confidence >= ?", (LEAST,)).fetchall()
    finally:
        db.close()
    found = []
    for name, category, phones, address, lat, lon, confidence, source, updated in rows:
        called, kind = words(name), words(category)
        if NEVER.search(f"{name} {category}") or any(f" {n} " in kind for n in never):
            continue
        gender = 0
        if any_word and women != men:
            right = (WOMEN if women else MEN).search(called)
            other = (MEN if women else WOMEN).search(called)
            if other and not right:
                continue
            gender = int(bool(right and not other))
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
        exact = any(f" {n} " in called for n in specific)
        near = 0 if away is None else 2 * (1 - max(0.0, away - NEAR_KM / 2) / FAR_KM)
        age = ((today or date.today()) - date.fromisoformat(updated[:10])).days if updated else OLD_DAYS + 1
        old = confidence < SURE or age > OLD_DAYS
        found.append((in_name + in_kind + exact + gender + near, dict(
            name=name, category=category, phone=json.loads(phones)[0], address=address, km=None if away is None else round(away, 1),
            note="may be out of date" if old else None, source=CREDITS.get(source, source))))
    found.sort(key=lambda f: (-f[0], f[1]["name"]))
    seen, best = set(), []
    for _, place in found:                  # the same shop is often listed more than once
        if place["phone"] not in seen:
            seen.add(place["phone"])
            best.append(place)
    return best[:max(0, min(limit, MOST))]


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
