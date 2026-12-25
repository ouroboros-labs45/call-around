"""Searching the list of places. Every place and number here is made up."""
import sqlite3
import subprocess
from datetime import date
from pathlib import Path

import pytest

from caller.brief import NeedMore
from caller.places import credit, number, pasted, search
from scripts.get_places import fetch, save

HERE, AWAY = (17.43, 78.44), (17.31, 78.60)
TODAY = date(2026, 12, 25)


def place(n, name, category, at=HERE, confidence=0.9, address="Old Mill Lane, Ameerpet", updated="2026-12-01T00:00:00Z", source="meta", phone=None):
    return name, category, [phone or f"+9112345000{n:02}"], address, at[0] + n / 5000, at[1], confidence, source, updated


@pytest.fixture
def data(tmp_path):
    path = tmp_path / "data" / "places.sqlite"
    save([
        place(1, "Blue Kite Boys Hostel", "hostel, lodging"),
        place(2, "Paper Boat P.G. for Women", "hostel, lodging", source="Foursquare"),
        place(3, "Quiet Corner", "hostel, lodging", confidence=0.55),
        place(4, "Red Lamp PG College", "college university"),
        place(5, "Faraway Hostel", "hostel, lodging", AWAY, address="Lake End"),
        place(6, "Doubtful Hostel", "hostel, lodging", confidence=0.2),
        place(7, "Dusty Hostel", "hostel, lodging", updated="2019-01-01T00:00:00Z"),
        place(8, "Blue Kite Hostel (new)", "hostel, lodging", confidence=0.75, phone="+911234500001"),
        place(9, "Tin Drum A/C Repair", "appliance repair service"),
        place(10, "Tin Drum Car AC Service", "automotive repair, automotive service"),
        place(11, "Snail Packers & Movers", "storage facility"),
        place(12, "Needle and Thread Tailors", "sewing and alterations"),
        place(13, "Abroad Hostel", "hostel, lodging", phone="+15550000000"),
    ], path)
    return path


def names(*asked, data, **more):
    return [p["name"] for p in search(*asked, data=data, today=TODAY, **more)]


def test_finds_the_kind_of_place_near_the_area_and_leaves_out_the_rest(data):
    got = names("a PG room for my friend", "ameerpet", data=data)
    assert got == ["Blue Kite Boys Hostel", "Paper Boat P.G. for Women", "Dusty Hostel", "Quiet Corner"]
    assert not {"Red Lamp PG College", "Faraway Hostel", "Doubtful Hostel", "Abroad Hostel", "Blue Kite Hostel (new)"} & set(got)
    assert "Faraway Hostel" in names("hostel", data=data)


def test_doubtful_and_old_entries_are_marked(data):
    notes = {p["name"]: p["note"] for p in search("PG", "Ameerpet", data=data, today=TODAY)}
    assert notes["Quiet Corner"] == notes["Dusty Hostel"] == "may be out of date" and notes["Blue Kite Boys Hostel"] is None


@pytest.mark.parametrize("want, found", [
    ("AC repair today", ["Tin Drum A/C Repair"]), ("packers and movers for a 1BHK", ["Snail Packers & Movers"]),
    ("shift my house", ["Snail Packers & Movers"]), ("a good tailor nearby", ["Needle and Thread Tailors"]), ("piano tuner", [])])
def test_other_everyday_things(data, want, found):
    assert names(want, data=data) == found


def test_at_most_ten_and_the_sources_are_credited(tmp_path):
    path = tmp_path / "places.sqlite"
    save([place(n, f"Made Up Hostel {n}", "hostel", source="meta" if n % 2 else "Foursquare") for n in range(1, 30)], path)
    got = search("hostel", "Ameerpet", data=path, today=TODAY)
    assert len(got) == 10 and credit(got) == "Places from Overture Maps (Foursquare, Meta). Numbers are not verified."
    assert credit([]) == ""


@pytest.mark.parametrize("want, area, says", [("paracetamol", "", "medicines"), ("PG", "Atlantis", "don't know where"), ("a good place", "", "What kind")])
def test_says_why_it_cannot_search(data, want, area, says):
    with pytest.raises(NeedMore, match=says):
        search(want, area, data=data)


def test_without_the_list_it_says_how_to_get_it(tmp_path):
    with pytest.raises(NeedMore, match="get_places"):
        search("PG", data=tmp_path / "none.sqlite")


def test_numbers_are_tidied_and_foreign_or_short_ones_dropped():
    assert number("+91 12345 00001") == number("0091-12345-00001") == number("012345 00001") == number("1234500001") == "+911234500001"
    assert number("+1 555 000 0000") is None and number("12345") is None


def test_pasted_numbers_keep_their_names():
    got, _ = pasted("Blue Kite PG - 12345 00001\n+91 12345 00002\nno number here\n1) Paper Boat: 01234500003\nagain 1234500001")
    assert [(p["name"], p["phone"]) for p in got] == [("Blue Kite PG", "+911234500001"), ("No name given", "+911234500002"), ("Paper Boat", "+911234500003")]


def test_the_list_can_not_be_committed():
    root = Path(__file__).parent.parent
    assert "data/" in (root / ".gitignore").read_text().split()
    assert not subprocess.run(["git", "ls-files", "data"], cwd=root, capture_output=True, text=True).stdout


@pytest.mark.parametrize("raw", [
    "+91 12345678", "0091 12345678", "123450001 ext 2", "12345 00001 ext 2", "+91 0123456789", "12345 00001 2", "+1 123 450 0001", "abc", ""])
def test_a_number_that_is_not_plainly_ten_digits_is_dropped_not_guessed(raw):
    assert number(raw) is None


@pytest.mark.parametrize("raw", ["+91 0 12345 00001", "91-12345-00001", "(+91) 12345.00001", "\u202a+91 12345 00001\u202c", "12345\u201100001"])
def test_usual_ways_of_writing_a_number(raw):
    assert number(raw) == "+911234500001"


def test_a_local_number_may_start_with_91():
    assert number("9112345678") == number("+91 91123 45678") == "+919112345678"


def test_pasted_lists_with_numbering_and_lines_that_can_not_be_read():
    got, unread = pasted("1. 12345 00001\n2) 12345 00002 Paper Boat\n3. Tin Drum 12345 0003\nhello\n12345 00004 / 12345 00005\n12345 00006 2 beds")
    assert [(p["name"], p["phone"][-2:]) for p in got] == [("No name given", "01"), ("Paper Boat", "02"), ("No name given", "04"), ("No name given", "05")]
    assert unread == ["Tin Drum 12345 0003", "12345 00006 2 beds"]


@pytest.mark.parametrize("want", [
    "ibuprofen", "Ibuprofen near me", "Dolo 650", "crocin", "amoxicillin", "azithromycin", "metformin", "atorvastatin", "pantoprazole", "ORS sachets",
    "a chemists", "medical", "drug store", "druggist", "dawai", "दवा", "दवाई की दुकान", "మందులు", "मेडिकल स्टोर", "ayurvedic medicine", "vaccine"])
def test_medicines_are_refused_by_name_even_when_a_shop_matches(tmp_path, want):
    path = tmp_path / "places.sqlite"
    save([place(1, f"{want} corner", "shop"), place(2, "Ibuprofen Traders", "shop")], path)
    with pytest.raises(NeedMore, match="medicines"):
        search(want, data=path)


@pytest.mark.parametrize("want", ["ambulance", "blood donor", "hospital bed", "oxygen cylinder"])
def test_emergencies_are_refused(data, want):
    with pytest.raises(NeedMore, match="112"):
        search(want, data=data)


@pytest.mark.parametrize("want", ["tailor", "april calendar printing", "band for a wedding", "tablet repair", "drum teacher"])
def test_ordinary_requests_are_not_taken_for_medicines(data, want):
    search(want, data=data)


def test_pharmacies_and_hospitals_are_never_kept_or_shown(tmp_path):
    path = tmp_path / "places.sqlite"
    shops = [place(1, "Blue Kite Traders", "pharmacy"), place(2, "Kite Medicals", "shop"), place(3, "Kite Hospital", "clinic"), place(4, "Kite Tailors", "tailor")]
    assert save(shops, path) == 1
    with sqlite3.connect(path) as db:
        db.execute("insert into places select 'Kite Chemist', category, '[\"+911234500009\"]', address, lat, lon, confidence, source, updated from places")
    assert names("kite", data=path) == ["Kite Tailors"]


@pytest.mark.parametrize("want", ["PG for women", "P.G. for ladies", "pg for my sister", "girls hostel"])
def test_a_place_for_the_other_gender_is_left_out(data, want):
    got = names(want, "Ameerpet", data=data)
    assert "Blue Kite Boys Hostel" not in got and "Paper Boat P.G. for Women" in got and "Quiet Corner" in got


@pytest.mark.parametrize("want", ["P.G. room", "p.g", "P/G for a student", "boys hostel"])
def test_pg_with_dots_finds_the_same_kind(data, want):
    got = names(want, "Ameerpet", data=data)
    assert "Red Lamp PG College" not in got and "Blue Kite Boys Hostel" in got


def test_a_car_ac_is_not_a_home_ac(data):
    assert names("car AC repair", data=data) != ["Tin Drum A/C Repair"]


@pytest.mark.parametrize("limit, most", [(20, 10), (3, 3), (0, 0), (-1, 0), (-20, 0)])
def test_never_more_than_ten_whatever_is_asked(tmp_path, limit, most):
    path = tmp_path / "places.sqlite"
    save([place(n, f"Made Up Hostel {n}", "hostel") for n in range(1, 30)], path)
    assert len(search("hostel", limit=limit, data=path)) == most


def test_places_only_near_an_area_do_not_move_it(tmp_path):
    path = tmp_path / "places.sqlite"
    here = [place(n, f"Here Hostel {n}", "hostel") for n in range(1, 6)]
    far = [place(n, f"Far Hostel {n}", "hostel", AWAY, address="Lake End, near Ameerpet") for n in range(6, 16)]
    save(here + far, path)
    assert all(n.startswith("Here") for n in names("hostel", "Ameerpet", data=path)) and names("hostel", "Ameerpet", data=path)


def test_an_area_name_used_all_over_the_city_is_not_guessed(tmp_path):
    path = tmp_path / "places.sqlite"
    save([place(n, f"Hostel {n}", "hostel", HERE if n % 2 else AWAY, address="Gandhi Road") for n in range(1, 21)], path)
    with pytest.raises(NeedMore, match="more than one"):
        search("hostel", "Gandhi Road", data=path)


def test_the_download_keeps_only_open_hyderabad_places_with_a_phone(tmp_path):
    duckdb = pytest.importorskip("duckdb")
    made = [("Good Tailor", "tailor", 78.4, 17.4, 0.9, None, True), ("Open Tailor", "tailor", 78.4, 17.4, 0.9, "open", True),
            ("Closed Tailor", "tailor", 78.4, 17.4, 0.9, "permanently_closed", True), ("Far Tailor", "tailor", 77.5, 12.9, 0.9, None, True),
            ("Doubtful Tailor", "tailor", 78.4, 17.4, 0.2, None, True), ("Silent Tailor", "tailor", 78.4, 17.4, 0.9, None, False),
            ("Some Shop", "pharmacy", 78.4, 17.4, 0.9, None, True)]
    db, file = duckdb.connect(), tmp_path / "made.parquet"
    rows = " union all ".join(
        f"select {{'primary': '{n}'}} as names, {{'primary': '{c}'}} as taxonomy, '{c}' as basic_category, {['+911234500001'] if p else []}::varchar[] as phones, "
        f"[{{'freeform': 'Old Mill Lane'}}] as addresses, {{'xmin': {x}::double, 'ymin': {y}::double}} as bbox, {k}::double as confidence, "
        f"[{{'dataset': 'meta', 'update_time': '2026-12-01'}}] as sources, {repr(s) if s else 'null'}::varchar as operating_status" for n, c, x, y, k, s, p in made)
    db.execute(f"copy ({rows}) to '{file}' (format parquet)")
    rows = fetch(db, str(file))
    assert sorted(r[0] for r in rows) == ["Good Tailor", "Open Tailor", "Some Shop"] and save(rows, tmp_path / "places.sqlite") == 2
