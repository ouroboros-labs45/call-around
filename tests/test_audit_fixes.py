"""Regression tests for bugs found during the app audit."""
import sqlite3
from pathlib import Path

import pytest
from pydantic import ValidationError

import server
from caller import answer, before, phone, places
from caller.brief import NeedMore
from tests.test_before import brief as make_brief


def test_old_places_db_without_cities_table_gives_clear_error(tmp_path):
    db_path = tmp_path / "places.sqlite"
    with sqlite3.connect(db_path) as db:
        db.execute("CREATE TABLE places (name TEXT, category TEXT, address TEXT, city TEXT, lat REAL, lon REAL, phone TEXT, confidence REAL, source TEXT, updated TEXT)")
    with pytest.raises(NeedMore, match="out of date"):
        places.search("bakery", "Indiranagar", data=db_path)


def test_phone_block_works_before_first_reserve(tmp_path):
    ledger = tmp_path / "nested" / "phone.sqlite3"
    cfg = phone.Settings("MA_test", "fake", "+914012345678", "https://phone.example", ledger, 8, 4, 20, 200)
    cfg.block("+919000000001")
    with sqlite3.connect(ledger) as db:
        assert db.execute("SELECT number FROM blocked").fetchall() == [("+919000000001",)]


@pytest.mark.parametrize("text", ["   ", "\n\t  ", " a "])
def test_ask_rejects_whitespace_only_requests(text):
    with pytest.raises(ValidationError, match="short request"):
        server.Ask(request=text)


def test_ask_strips_surrounding_whitespace():
    assert server.Ask(request="  PG room  ").request == "PG room"


@pytest.mark.parametrize("area", ["अमीरपेट", "అమీర్‌పేట్", "इंदिरानगर"])
def test_indian_script_area_gives_helpful_english_message(tmp_path, area):
    db_path = tmp_path / "places.sqlite"
    with sqlite3.connect(db_path) as db:
        db.execute("CREATE TABLE places (name TEXT, category TEXT, address TEXT, city TEXT, lat REAL, lon REAL, phone TEXT, confidence REAL, source TEXT, updated TEXT)")
        db.execute("CREATE TABLE cities (name TEXT, lat REAL, lon REAL)")
    with pytest.raises(NeedMore, match="English letters"):
        places.search("PG", area, data=db_path)


def test_app_closed_outcome_not_blamed_on_user():
    brief = make_brief()
    row = dict(
        place=dict(id="p1", name="Blue Door", lang="en-IN", phone=""),
        kind="practice", outcome="the app was closed during this call",
        available=None, instead=None, amount=None, amount_text="",
        first_amount=None, first_text="", came_down=False,
        covers=[], covers_text="", covers_all=False, clear=False, firm=False,
        other_charges="", answers={}, extra_text="", charges_clear=True,
        to_compare=None, usual=[], went_up_from=None, news=False,
    )
    assert before.skip_reason(row) == "App closed during call"
    got = answer.answer(brief, [row])
    assert got["title"] == "The app closed during these calls."
    assert "no one said yes" not in got["title"].lower()

    row_yes = row | dict(available=True)
    got_yes = answer.answer(brief, [row_yes])
    assert got_yes["title"] == "The app closed before getting a price."
    assert "you stopped" not in got_yes["title"].lower()
