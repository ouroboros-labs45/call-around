"""Searching the list of places. Every place and number here is made up."""
import asyncio
import sqlite3
import subprocess
from datetime import date
from pathlib import Path

import pytest

from caller.brief import NeedMore, make_brief
from caller.places import credit, listed, number, pasted, search
from scripts.get_places import fetch, save

HERE, AWAY = (17.43, 78.44), (17.31, 78.60)
TODAY = date(2026, 12, 25)


def place(n, name, category, at=HERE, confidence=0.9, address="Old Mill Lane, Ameerpet", updated="2026-12-01T00:00:00Z", source="meta", phone=None):
    return name, category, [phone or f"+9140000000{n:02}"], address, at[0] + n / 5000, at[1], confidence, source, updated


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
        place(8, "Blue Kite Hostel (new)", "hostel, lodging", confidence=0.75, phone="+914000000001"),
        place(9, "Tin Drum A/C Repair", "appliance repair service"),
        place(10, "Tin Drum Car AC Service", "automotive repair, automotive service"),
        place(11, "Snail Packers & Movers", "storage facility"),
        place(12, "Needle and Thread Tailors", "sewing and alterations"),
        place(14, "Warm Kettle Geyser Service", "electrician, home service"),
        place(15, "Spin Top Repairs", "appliance repair service, home service"),
        place(16, "Fridge on Rent", "rental service, rental service"),
        place(17, "Clear Drop", "water purification service, home service"),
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
    ("AC repair today", ["Tin Drum A/C Repair"]), ("a geyser repair at home today", ["Warm Kettle Geyser Service", "Spin Top Repairs", "Tin Drum A/C Repair"]),
    ("fix my washing machine", ["Spin Top Repairs", "Tin Drum A/C Repair", "Warm Kettle Geyser Service"]), ("RO service", ["Clear Drop"]), ("packers and movers for a 1BHK", ["Snail Packers & Movers"]),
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


def test_the_list_can_not_be_committed():
    root = Path(__file__).parent.parent
    assert "data/" in (root / ".gitignore").read_text().split()
    assert not subprocess.run(["git", "ls-files", "data"], cwd=root, capture_output=True, text=True).stdout


MOBILE = "+919999999999"


@pytest.mark.parametrize("raw", ["9999999999", "99999 99999", "99999-99999", "999 999 9999", "09999999999", "0 99999 99999", "+919999999999", "+91 99999 99999",
                                 "+91-9999999999", " +91 99999 99999 ", "９９９９９ ９９９９９"])
def test_the_ways_of_writing_a_number_that_are_accepted(raw):
    assert number(raw) == MOBILE
    assert number("040-0000 0001") == number("+91 40 00000001") == number("04000000001") == "+914000000001"


@pytest.mark.parametrize("raw", [
    "+91 99999999", "0091 99999999", "0091 99999 99999", "+91 0 99999 99999", "+1 999 999 9999", "+ 1 9999 99999", "+44 99999 99999", "999999999 ext 2", "99999 99999 ext 2",
    "99999 99999 x42", "99999 99999 2", "1.999999999", "1.9999999999", "12345 00001", "99999.99999", "(99999) 99999", "٩٩٩٩٩٩٩٩٩٩", "999999\u202e9999\u202c", "\u206799999 99999\u2069", "\u202a+91 99999 99999\u202c", "99999\ufe0f99999", "99999\u200f99999", "919999999999", "1800 000 000", "abc", ""])
def test_any_other_number_is_refused_not_guessed(raw):
    assert number(raw) is None
    got, unread = pasted(raw)
    assert not got and (unread or raw in ("abc", ""))


def test_pasted_places_show_the_number_that_was_read():
    got, unread = pasted("Blue Kite PG - 99999 99999\n1. 040-0000 0002\n2) 040 00000003 Paper Boat\nhello\n24 Seven Movers: +91 40 0000 0004\nagain 9999999999")
    assert [(p["name"], p["shown"]) for p in got] == [
        ("Blue Kite PG", "+91 99999 99999"), ("No name given", "+91 40000 00002"), ("Paper Boat", "+91 40000 00003"), ("24 Seven Movers", "+91 40000 00004")]
    assert unread == []


@pytest.mark.parametrize("row", [
    "Kite +1 99999 99999", "Kite + 1 99999 99999", "Kite 1 99999 99999", "Kite 44-99999 99999", "1 99999 99999", "1.99999 99999", "1)99999 99999", "Kite 99999 99999 x42",
    "Kite \u206799999 99999\u2069", "\u2067Kite 99999 99999", "Kite 999999\u202e9999\u202c",
    "Kite 99999 99999 / 040 00000001", "99999 99999 2 beds", "Kite 99999 9999", "Kite99999 99999", "99999 99999Kite", "Kite 0091 99999 99999"])
def test_a_pasted_line_that_is_not_plain_is_handed_back_whole(row):
    assert pasted(row) == ([], [row])


@pytest.mark.parametrize("want", [
    "Dolo650", "paracetamol500", "amoxicillin500", "DOLO-650", "dolo_650", "650dolo", "p\u200baracetamol", "D.o.l.o650", "D.o.l.o.6.5.0", "d o l o 650", "Do\ufe0flo650", "d-o-l-o", "Crocin.", "(crocin)",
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


@pytest.mark.parametrize("want", ["tailor", "april calendar printing", "band for a wedding", "tablet repair", "tablets repair", "pan delivery", "A.C. repair", "a P.G. in S.R. Nagar", "plan b cafe", "wedding band", "cake (1.5 kg)", "2 BHK shift", "drum teacher"])
def test_ordinary_requests_are_not_taken_for_medicines(data, want):
    search(want, data=data)


def test_pharmacies_and_hospitals_are_never_kept_or_shown(tmp_path):
    path = tmp_path / "places.sqlite"
    shops = [place(1, "Blue Kite Traders", "pharmacy"), place(2, "Kite Medicals", "shop"), place(3, "Kite Hospital", "clinic"), place(4, "Kite Tailors", "tailor")]
    assert save(shops, path) == 1
    with sqlite3.connect(path) as db:
        db.execute("insert into places select 'Kite Chemist', category, '[\"+914000000009\"]', address, lat, lon, confidence, source, updated, city, website from places")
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
    far = [place(n, f"Far Hostel {n}", "hostel", AWAY, address="Lake End, near the old Ameerpet" if n % 2 else "Lake End, near Ameerpet") for n in range(6, 16)]
    save(here + far, path)
    assert all(n.startswith("Here") for n in names("hostel", "Ameerpet", data=path)) and names("hostel", "Ameerpet", data=path)


def test_an_area_name_used_all_over_the_city_is_not_guessed(tmp_path):
    path = tmp_path / "places.sqlite"
    save([place(n, f"Hostel {n}", "hostel", HERE if n % 2 else AWAY, address="Gandhi Road") for n in range(1, 21)], path)
    with pytest.raises(NeedMore, match="more than one"):
        search("hostel", "Gandhi Road", data=path)


def test_the_download_keeps_only_open_indian_places_with_a_phone(tmp_path):
    duckdb = pytest.importorskip("duckdb")
    made = [("Good Tailor", "tailor", 78.4, 17.4, 0.9, None, True), ("Open Tailor", "tailor", 78.4, 17.4, 0.9, "open", True),
            ("Closed Tailor", "tailor", 78.4, 17.4, 0.9, "permanently_closed", True), ("Far Tailor", "tailor", -0.1, 51.5, 0.9, None, True),
            ("Doubtful Tailor", "tailor", 78.4, 17.4, 0.2, None, True), ("Silent Tailor", "tailor", 78.4, 17.4, 0.9, None, False),
            ("Some Shop", "pharmacy", 78.4, 17.4, 0.9, None, True)]
    db, file = duckdb.connect(), tmp_path / "made.parquet"
    rows = " union all ".join(
        f"select {{'primary': '{n}'}} as names, {{'primary': '{c}'}} as taxonomy, '{c}' as basic_category, {['+914000000001'] if p else []}::varchar[] as phones, "
        f"[{{'freeform': 'Old Mill Lane', 'locality': 'Hyderabad', 'country': 'IN'}}] as addresses, ['https://example.org'] as websites, '{n}' as id, {{'xmin': {x}::double, 'ymin': {y}::double}} as bbox, {k}::double as confidence, "
        f"[{{'dataset': 'meta', 'update_time': '2026-12-01'}}] as sources, {repr(s) if s else 'null'}::varchar as operating_status" for n, c, x, y, k, s, p in made)
    db.execute(f"copy ({rows}) to '{file}' (format parquet)")
    rows = fetch(db, str(file)).fetchall()
    assert sorted(r[0] for r in rows) == ["Good Tailor", "Open Tailor", "Some Shop"] and save(rows, tmp_path / "places.sqlite") == 2


@pytest.mark.parametrize("request_", ["Get me Dolo650", "paracetamol500 near Ameerpet", "amoxicillin500", "D\u200bolo 650", "D.o.l.o650", "Do\ufe0flo650"])
def test_the_request_itself_is_checked_before_any_model_sees_it(request_):
    with pytest.raises(NeedMore, match="medicines"):
        asyncio.run(make_brief(None, request_))          # no client: it would fail if it got as far as asking


def test_request_prefers_the_right_hostel_without_assuming_food_or_price(tmp_path):
    path = tmp_path / "places.sqlite"
    save([place(1, "A Hostel with Food", "hostel"),
          place(2, "B Ladies Hostel", "hostel", confidence=0.5),
          place(3, "C Boys Hostel", "hostel")], path)
    assert names("hostel", data=path, request="PG for my sister with food") == ["B Ladies Hostel", "A Hostel with Food"]
    assert names("boys hostel", data=path, request="PG for my sister") == ["C Boys Hostel", "A Hostel with Food"]


def test_specific_kind_and_distance_come_before_source_confidence(tmp_path):
    path = tmp_path / "places.sqlite"
    save([place(1, "A Appliance Repair", "appliance repair service"),
          place(2, "B Geyser Service", "appliance repair service", confidence=0.75),
          place(3, "C Geyser Service", "appliance repair service", at=(17.44, 78.44)),
          place(4, "D Tailors", "tailor"), place(5, "E Tailors", "tailor")], path)
    assert names("geyser repair", "Ameerpet", data=path) == ["B Geyser Service", "C Geyser Service", "A Appliance Repair"]


def city(n, name, town, at, area="Lake Road", count=160):
    """A made-up city of tailors, all in one area."""
    return [(*place(i % 40, f"{name} {i}", "tailor", at, address=area, phone=f"+91{n}{i:08}"), town, "") for i in range(count)]


@pytest.fixture
def india(tmp_path):
    path = tmp_path / "places.sqlite"
    save(city(98, "South Tailor", "Bangalore", (12.97, 77.59)) + city(97, "North Tailor", "Delhi", (28.61, 77.20)), path)
    return path


@pytest.mark.parametrize("area, request_, first", [
    ("Bangalore", "", "South"), ("Bengaluru", "", "South"), ("New Delhi", "", "North"), ("Lake Road, Delhi", "", "North"), ("lake road bangalore", "", "South"),
    ("Lake Road", "a tailor on Lake Road in Delhi", "North"), ("Some Unknown Street, Delhi", "", "North")])
def test_finds_the_right_city(india, area, request_, first):
    got = names("tailor", area, data=india, request=request_)
    assert got and all(n.startswith(first) for n in got)


def test_the_same_area_name_in_two_cities_asks_which(india):
    with pytest.raises(NeedMore, match="Add the city"):
        search("tailor", "Lake Road", data=india)


def test_a_long_list_needs_an_area(india, monkeypatch):
    monkeypatch.setattr("caller.places.SCAN", 100)
    with pytest.raises(NeedMore, match="Which area or city"):
        search("tailor", data=india)


def test_looks_further_when_nothing_is_near(tmp_path):
    path = tmp_path / "places.sqlite"
    save([place(n, f"Shop {n}", "shop") for n in range(1, 8)] + [place(9, "Far Tailor", "tailor", (17.53, 78.44), address="Lake End")], path)
    got = search("tailor", "Ameerpet", data=path)
    assert [p["name"] for p in got] == ["Far Tailor"] and 9 < got[0]["km"] < 13


@pytest.mark.parametrize("raw, read", [("+91 90000 00001", "+919000000001"), ("+918025550000", "+918025550000"), ("+911141234567", "+911141234567"), ("022-41234567", "+912241234567"),
                                       ("+9118605005555", None), ("+1 555 000 0000", None), ("12345", None), ("+919999999999", None)])
def test_numbers_in_the_list(raw, read):
    assert listed(raw) == read


def test_the_public_site_finds_places_but_not_the_whole_list(data, monkeypatch):
    from types import SimpleNamespace

    import server

    monkeypatch.setattr(server.places, "DATA", data)
    monkeypatch.setattr(server, "PUBLIC", "example.org")
    monkeypatch.setattr(server, "visitors", object())
    monkeypatch.setattr(server, "looks", {})
    monkeypatch.setattr(server, "LOOKS", 2)
    server.visit.set(SimpleNamespace(network="one"))
    for _ in range(2):
        assert asyncio.run(server.look_up("hostel"))["places"]
    with pytest.raises(server.HTTPException) as error:
        asyncio.run(server.look_up("hostel"))
    assert error.value.status_code == 429
    server.visit.set(SimpleNamespace(network="two"))
    assert asyncio.run(server.look_up("hostel"))["places"]
    server.visit.set(None)
