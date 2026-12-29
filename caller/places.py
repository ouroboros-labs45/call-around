"""Search real places near you, anywhere in India, in a list kept beside the app.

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
COLUMNS = "name, category, phones, address, lat, lon, confidence, source, updated, city, website"
LEAST = 0.4             # Overture's own confidence that the place exists. Below this it is dropped
SURE = 0.7              # below this it is marked "may be out of date"
OLD_DAYS = 730          # so is anything its source has not touched for two years
NEAR_KM, FAR_KM = 1.5, 6
CITY_KM = 12            # around the middle of a whole city
WIDER = 1, 2.5, 5       # look this many times further while fewer than ENOUGH are found
ENOUGH = 3
WIDEST_KM = 30
CITY_SPAN_KM = 45       # an area this close to the middle of a city is in it
NOT_CITIES = {"nagar", "city", "town", "road", "india", "east", "west", "north", "south"}        # "T Nagar" is not a place in Nagar
SCAN = 200_000          # without an area, a list longer than this is not searched
SAME_CITY = {"bangalore": "bengaluru", "bombay": "mumbai", "madras": "chennai", "calcutta": "kolkata", "gurgaon": "gurugram", "vizag": "visakhapatnam", "mysore": "mysuru",
             "trivandrum": "thiruvananthapuram", "cochin": "kochi", "pondicherry": "puducherry", "baroda": "vadodara", "poona": "pune", "mangalore": "mangaluru",
             "allahabad": "prayagraj", "banaras": "varanasi", "benares": "varanasi", "calicut": "kozhikode", "trichy": "tiruchirappalli", "new delhi": "delhi", "hyd": "hyderabad", "blr": "bengaluru"}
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
    (r"\b(?:cabs?|taxis?|car (?:hire|rental|with driver))\b", ("cab", "cabs", "taxi", "taxis", "car rental", "car rentals", "tours and travels", "tours travels", "car travels"),
     ("taxi service", "town car service", "taxi or ride share service", "car rental service"), ("school", "wholesaler", "manufacturer", "automotive dealer")),
    (r"\b(?:cakes?|baker(?:y|ies|s)?)\b", ("cake", "cakes", "bakery", "bakers", "bakes", "patisserie"), ("bakery", "patisserie cake shop", "custom cakes shop", "cupcake shop"), ("school", "wholesaler", "manufacturer", "supplier or distributor")),
    (r"\b(?:laptops?|computers?|pcs?|macbooks?)\b (?:\w+ ){0,3}(?:repair|servic|fix|screen|technician)|(?:repair|fix|replace)\w* (?:\w+ ){0,4}(?:laptops?|computers?|macbooks?)\b",
     ("laptop", "laptops", "laptop repair", "laptop service", "computer repair", "computer service", "computer services"), ("it service and computer repair",), ("school", "coaching", "wholesaler", "manufacturer", "software")),
    (r"\b(?:mobiles?|phones?|iphones?)\b (?:\w+ ){0,3}(?:repair|servic|fix|screen)|(?:repair|fix)\w* (?:\w+ ){0,4}(?:mobiles?|phones?|iphones?)\b",
     ("mobile repair", "mobile service", "phone repair", "mobile care", "iphone repair", "iphone service"), ("mobile phone repair",), ("school", "wholesaler")),
    (r"\bphotograph|\bvideograph|\bphotos? ?shoot", ("photography", "photographer", "photographers", "photo studio", "wedding films", "digital studio"), ("event photography service", "session photography service", "photography service"), ("school", "museum", "electronics store")),
    (r"\b(?:function|banquet|marriage|wedding|party|kalyana) (?:halls?|venues?|mandapams?)\b|\bbanquets?\b", ("function hall", "banquet", "banquets", "banquet hall", "convention", "conventions", "marriage hall", "kalyana mandapam", "party hall", "gardens function hall"),
     ("event venue", "wedding venue", "auditorium"), ("school", "government")),
    (r"\bcater(?:ers?|ing)\b", ("caterers", "catering", "caterer"), ("caterer",), ("lodging", "school")),
    (r"\bplumb", ("plumber", "plumbers", "plumbing"), ("plumbing",), ("wholesaler", "manufacturer", "hardware home and garden store")),
    (r"\belectrician|\belectrical (?:work|repair)", ("electrician", "electricians", "electrical works", "electrical services"), ("electrician",), ("wholesaler", "manufacturer", "electronics store")),
    (r"\btailor|\bstitch|\balterations?\b|\bblouse", ("tailor", "tailors", "tailoring", "ladies tailor", "stitching", "boutique and tailors"), ("sewing and alterations", "tailor"), ("school", "wholesaler", "manufacturer")),
    (r"\bgyms?\b|\bfitness\b", ("gym", "gyms", "fitness", "crossfit"), ("gym",), ("school", "wholesaler", "manufacturer", "sporting goods store")),
    (r"\b(?:salons?|parlou?rs?|hair ?cut|bridal makeup)\b", ("salon", "saloon", "beauty parlour", "beauty parlor", "unisex salon"), ("beauty salon", "hair salon", "barber"), ("school", "supplier or distributor", "wholesaler")),
    (r"\b(?:electronics?|laptop charger|charger|computer) (?:shop|store|accessor\w+)|\bchargers?\b", ("computers", "laptop store", "laptops", "electronics", "computer store"), ("computer store", "electronics store"), ("school", "wholesaler", "manufacturer", "mobile phone store")),
    (r"\bpest", ("pest control",), ("pest control service",), ("manufacturer",)),
    (r"\b(?:home|house|deep|sofa|bathroom) clean", ("cleaning services", "home cleaning", "deep cleaning", "house cleaning", "housekeeping"), ("home cleaning", "cleaning service"), ("manufacturer", "supplier or distributor")),
    (r"\b(?:car|bike|scooter) (?:\w+ ){0,2}(?:repair|servic|mechanic)|\bmechanic", ("car service", "car care", "bike service", "garage", "motor works", "auto garage"), ("automotive repair", "motorcycle repair"), ("school", "wholesaler", "manufacturer")),
    (r"\bro (?:\w+ ){0,2}(?:repair|servic|technician|filter)|water purifiers?", ("water purifier", "water purifiers", "ro water", "ro service", "ro services"), ("water purification service",), ("automotive", "b2b", "manufacturer")),
]
SMALL = set("a an the my me for in at on of to and or with near nearby around some someone who can i need want find get call please good cheap best "
            "shop shops place places room rooms service services store stores centre center".split())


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


def listed(raw: str) -> str | None:
    """A number from the list, which is always meant as an Indian one: a mobile, or a landline with its city code. No toll-free or call-centre numbers."""
    digits = re.sub(r"\D", "", raw)
    ten = digits[2:] if len(digits) == 12 and digits.startswith("91") else digits[1:] if len(digits) == 11 and digits.startswith("0") else digits
    if raw.strip().startswith("+") and not digits.startswith("91") or len(ten) != 10 or ten[0] == "0" or re.match(r"1800|1860|(\d)\1{8}", ten):
        return None
    return "+91" + ten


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


def _text(area: str) -> str:
    """The words of an area, with old city names turned into the ones the list uses."""
    said = words(area)
    for old, new in SAME_CITY.items():
        said = said.replace(f" {old} ", f" {new} ")
    return said.strip()


def cities(db: sqlite3.Connection) -> dict[str, tuple]:
    try:
        rows = db.execute("select name, lat, lon from cities")
    except sqlite3.OperationalError as error:
        if "no such table" in str(error):
            raise NeedMore("The list of places on this computer is out of date. Run scripts/get_places.py again to update it.") from None
        raise
    return {name: (lat, lon) for name, lat, lon in rows if name not in NOT_CITIES}


def _spots(db: sqlite3.Connection, area: str) -> list[tuple]:
    """Where the places with this area in their address are, not counting "near Ameerpet"."""
    phrase, spots = '"' + area.replace('"', "") + '"', []
    for address, city, lat, lon in db.execute(
            "select address, city, lat, lon from places where rowid in (select rowid from spots where spots match ? limit 6000)", (phrase,)):
        before, found, _ = _text(f"{address} , {city}").join("  ").partition(f" {area} ")
        if found and not re.search(r" (?:near|nr|opp|opposite|beside|behind|towards|to|from|off)(?: \w+){0,3}$", before):
            spots.append((lat, lon))
    return spots


def _groups(spots: list[tuple]) -> list[list[tuple]]:
    """The spots in groups of ones close to each other, the biggest group first."""
    cells: dict[tuple, list] = {}
    for s in spots:
        cells.setdefault((round(s[0] * 25), round(s[1] * 25)), []).append(s)        # about 4 km
    groups, left = [], dict(sorted(cells.items(), key=lambda c: -len(c[1])))
    while left:
        top = next(iter(left))
        near = [c for c in left if abs(c[0] - top[0]) <= 1 and abs(c[1] - top[1]) <= 1]
        groups.append([s for c in near for s in left.pop(c)])
    return sorted(groups, key=len, reverse=True)


def middle(db: sqlite3.Connection, area: str, request: str = "") -> tuple | None:
    """Roughly where an area is, and how far around it to look first. "Indiranagar, Bangalore", "Indiranagar" and "Bangalore" all work."""
    if re.search(r"[\u0900-\u0DFF]", area):
        raise NeedMore("Type the area in English letters, like Ameerpet, Hyderabad, or use a 6-digit pin code.")
    area, known = _text(area), cities(db)
    if not area:
        return None
    if area in known:
        return known[area], CITY_KM
    city = next((c for c in sorted(known, key=len, reverse=True) if area.endswith(" " + c)), None)
    part = area[:-len(city)].strip() if city else area
    if not city:            # the request often says the city even when the area does not
        said = f" {_text(request)} "
        city = next((c for c in sorted(known, key=len, reverse=True) if f" {c} " in said and c != part), None)
    spots = _spots(db, part)
    if city:
        inside = [s for s in spots if km(known[city], s) <= CITY_SPAN_KM]
        spots = inside or ([] if area.endswith(city) else spots)
    groups, title = _groups(spots), part.title()
    if not groups or len(groups[0]) < 5:
        if city and area.endswith(city):
            return known[city], CITY_KM         # a street we do not know, in a city we do
        raise NeedMore(f"I don't know where {title} is. Add the city, or try a bigger area nearby.")
    at = [(median(s[0] for s in g), median(s[1] for s in g)) for g in groups[:8]]
    if not city and any(len(g) > 0.3 * len(groups[0]) and km(at[0], a) > 15 for g, a in zip(groups[1:8], at[1:])):
        raise NeedMore(f"There is more than one {title}. Add the city, like {title}, Hyderabad.")
    return at[0], FAR_KM


def wanted(want: str) -> tuple[tuple, tuple, tuple, bool]:
    """Name words, category words, words that rule it out, and whether any one name word is enough."""
    for asks, names, kinds, never in KINDS:
        if re.search(asks, words(want)):
            return names, kinds, never, True
    plain = tuple(w[:-1] if len(w) > 4 and w.endswith("s") else w for w in (re.sub(r"(?<=\w{4})(?:shops?|stores?|ware)$", "", w) for w in words(want).split()) if w not in SMALL and len(w) > 1)
    if not plain:
        raise NeedMore("What kind of place should I look for? For example a tailor or a PG.")
    return plain, (), (), False


def _around(db: sqlite3.Connection, centre: tuple, far: float, times: float, must: tuple = ()):
    """Every place in a box around the middle."""
    up = min(far * times, max(far, WIDEST_KM)) / 111
    side = up / max(0.2, math.cos(math.radians(centre[0])))
    return db.execute(f"select {COLUMNS} from places where lat between ? and ? and lon between ? and ? and confidence >= ?"
                      + " and instr(lower(name || ' ' || category), ?)" * len(must), (centre[0] - up, centre[0] + up, centre[1] - side, centre[1] + side, LEAST, *must))


def _match(rows, centre, far, asked, names, kinds, never, any_word, specific, women, men, today) -> list[tuple]:
    """The places that are what was asked for, each with how well it fits."""
    found = []
    for name, category, phones, address, lat, lon, confidence, source, updated, city, website in rows:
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
        if away is not None and away > far:
            continue
        exact = any(f" {n} " in called for n in specific)
        near = 0 if away is None else 2 * (1 - max(0.0, away - NEAR_KM / 2) / max(far, FAR_KM))
        age = ((today or date.today()) - date.fromisoformat(updated[:10])).days if updated else OLD_DAYS + 1
        old = confidence < SURE or age > OLD_DAYS
        found.append((in_name + in_kind + exact + gender + near + confidence / 10 - 0.6 * old, dict(
            name=name, category=category, city=city, website=website if re.match(r"https?://", website or "") else None, phone=json.loads(phones)[0], address=address, km=None if away is None else round(away, 1),
            note="may be out of date" if old else None, source=CREDITS.get(source, source))))
    return found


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
        found, at = [], middle(db, area, request)
        if at:
            for times in WIDER:
                found = _match(_around(db, *at, times, () if any_word else names), at[0], at[1] * times, asked, names, kinds, never, any_word, specific, women, men, today)
                if len({f[1]["phone"] for f in found}) >= ENOUGH:
                    break
        elif (db.execute("select max(rowid) from places").fetchone()[0] or 0) > SCAN:
            raise NeedMore("Which area or city should I look in? For example Indiranagar, Bengaluru.")
        else:
            found = _match(db.execute(f"select {COLUMNS} from places where confidence >= ?", (LEAST,)), None, 0, asked, names, kinds, never, any_word, specific, women, men, today)
    finally:
        db.close()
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
