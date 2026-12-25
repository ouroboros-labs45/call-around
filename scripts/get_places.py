"""Download the list of Hyderabad places with phone numbers to data/places.sqlite, on this computer.

    pip install duckdb && python scripts/get_places.py

The data is from Overture Maps (https://docs.overturemaps.org/attribution/). No account is needed.
Many of these numbers are someone's own mobile, so the file is in .gitignore: do not publish it.
"""
import json
import sqlite3
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))
from caller.places import DATA, LEAST, NEVER, number

WEST, EAST, SOUTH, NORTH = 78.25, 78.65, 17.25, 17.60
QUERY = """
select names.primary, replace(concat_ws(', ', taxonomy.primary, basic_category), '_', ' '), phones, coalesce(addresses[1].freeform, ''),
       bbox.ymin, bbox.xmin, confidence, sources[1].dataset, sources[1].update_time
from read_parquet('{files}')
where bbox.xmin between {w} and {e} and bbox.ymin between {s} and {n} and len(phones) > 0 and names.primary is not null
  and confidence >= {least} and coalesce(operating_status, 'open') = 'open'
"""


def latest() -> str:
    with urllib.request.urlopen("https://stac.overturemaps.org/catalog.json", timeout=30) as page:
        return json.load(page)["latest"]


def fetch(db, files: str) -> list:
    """Open places in the box, with a phone, that Overture is fairly sure of."""
    return db.execute(QUERY.format(files=files, w=WEST, e=EAST, s=SOUTH, n=NORTH, least=LEAST)).fetchall()


def save(rows, path: Path = DATA) -> int:
    """Write the list, without the places this tool must never phone. The old list stays until the new one is complete."""
    path.parent.mkdir(exist_ok=True)
    new = path.with_suffix(".new")
    new.unlink(missing_ok=True)
    db, kept = sqlite3.connect(new), 0
    db.execute("create table places (name, category, phones, address, lat, lon, confidence, source, updated)")
    for name, category, phones, *rest in rows:
        if NEVER.search(f"{name} {category}"):
            continue
        if good := list(dict.fromkeys(filter(None, map(number, phones)))):
            db.execute("insert into places values (?,?,?,?,?,?,?,?,?)", (name, category, json.dumps(good), *rest))
            kept += 1
    db.commit()
    db.close()
    new.replace(path)
    return kept


def main() -> None:
    try:
        import duckdb
    except ImportError:
        sys.exit("This needs duckdb: pip install duckdb")
    release = sys.argv[1] if len(sys.argv) > 1 else latest()
    print("Overture release", release)
    db = duckdb.connect()
    db.execute("install httpfs; load httpfs; set s3_region='us-west-2'")
    rows = fetch(db, f"s3://overturemaps-us-west-2/release/{release}/theme=places/type=place/*")
    print(save(rows), "places saved to", DATA)


if __name__ == "__main__":
    main()
