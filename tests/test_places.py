"""Searching the list of places. Every place and number here is made up."""
import subprocess
from datetime import date
from pathlib import Path

import pytest

from caller.brief import NeedMore
from caller.places import credit, number, pasted, search
from scripts.get_places import save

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
    got = pasted("Blue Kite PG - 12345 00001\n+91 12345 00002\nno number here\n1) Paper Boat: 01234500003\nagain 1234500001")
    assert [(p["name"], p["phone"]) for p in got] == [("Blue Kite PG", "+911234500001"), ("No name given", "+911234500002"), ("Paper Boat", "+911234500003")]


def test_the_list_can_not_be_committed():
    root = Path(__file__).parent.parent
    assert "data/" in (root / ".gitignore").read_text().split()
    assert not subprocess.run(["git", "ls-files", "data"], cwd=root, capture_output=True, text=True).stdout
