"""Prices for several are off when the app starts: the calls ask for one, and the page says so."""
import asyncio
import os
import subprocess
import sys

import pytest

from caller import group, search
from caller.brief import NeedMore, draft, finish, plan
from tests import test_app
from tests.test_app import Pretend


@pytest.fixture(autouse=True)
def groups_on(monkeypatch):
    monkeypatch.setattr(group, "ENABLED", False)


def test_it_is_off_unless_it_is_switched_on():
    env = {k: v for k, v in os.environ.items() if k != "GROUP_DEALS"}
    ask = lambda **more: subprocess.run([sys.executable, "-c", "from caller import group; print(group.ENABLED)"], env=env | more, capture_output=True, text=True).stdout.strip()
    assert ask() == "False" and ask(GROUP_DEALS="on") == "True"


@pytest.mark.parametrize("want, request_, per, budget, limit, out", [
    ("PG room for 3 of us", "PG for 3 of us in Ameerpet, 24000 total, max 27000 total", "month", 24000, 27000, ("PG room", 8000, 9000)), ("PG room for 3 friends", "PG for 3 friends in Ameerpet, 8000 each", "month", 8000, None, ("PG room", 8000, None)),
    ("PG room for 3 of us", "PG for 3 of us in Ameerpet, 8000 a month", "month", 8000, 9000, ("PG room", None, None)), ("Service of 2 split ACs", "Service of 2 split ACs in Ameerpet under 3000", "job", 3000, None, ("Service of 1 split AC", 1500, None)),
    ("Stitching of 2 blouses", "2 blouses stitched in Ameerpet, 600 each", "job", 600, None, ("Stitching of 1 blouse", 600, None))])
def test_several_become_one_and_the_page_says_so(monkeypatch, want, request_, per, budget, limit, out):
    monkeypatch.setattr(test_app, "DRAFT", test_app.DRAFT | dict(want=want, area="Ameerpet", when="", per=per, budget=budget, limit=limit, about="We are 3 friends. We work in Ameerpet.", must=[], questions=[], basics=[]))
    d = asyncio.run(draft(Pretend(), request_))
    assert (d["want"], d["budget"], d["limit"]) == out and d["count"] is None and d["budget_for_all"] is None and "friends" not in d["about"]
    assert d["for_one"].startswith("The calls ask the price for one, not for all") and ("Add your price for one" in d["for_one"]) == (budget is not None and out[1] is None)


def test_a_request_for_one_says_nothing_about_it(monkeypatch):
    monkeypatch.setattr(test_app, "DRAFT", test_app.DRAFT | dict(want="Stitching of a blouse"))
    assert asyncio.run(draft(Pretend(), "Stitching of a blouse in Kondapur"))["for_one"] == ""


def test_a_number_the_page_still_sends_is_not_used():
    words = {**test_app.WORDS, "want_in": dict(hi="blouse की सिलाई", te="blouse కుట్టడం")}
    d = asyncio.run(draft(Pretend(), test_app.ASKED)) | dict(want="Stitching of a blouse", count=3, budget_for_all=True, budget=1200)
    b = asyncio.run(finish(Pretend(words), d))[0]
    assert b.count is None and b.budget == 1200 and b.per == "job" and "for one person" not in str(plan(b))


def test_an_old_search_for_several_is_not_called_again():
    from dataclasses import replace
    from caller.examples import PG
    s = search.Search("PG for 3", {})
    s.brief = replace(PG.brief, count=3)
    with pytest.raises(NeedMore, match="ask for one"):
        s._hunt(None, s.brief, None)
