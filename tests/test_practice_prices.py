import asyncio
import json
from dataclasses import replace

import pytest

from caller.agent import Question
from caller.brief import draft, finish
from caller.practice import invent_places
from tests.test_app import DRAFT, Pretend, WORDS
from tests.test_calls import call, hear


class Reader(Pretend):
    def __init__(self, **change):
        super().__init__()
        self.details = DRAFT | dict(budget=None, basics=[], must=[], questions=[], when="") | change

    async def chat(self, messages, schema=None, **kwargs):
        fields = schema["properties"]
        if "refuse" in fields:
            return json.dumps(self.details)
        if "want_in" in fields:
            ask = json.loads(messages[1]["content"])
            want = ask["want"]
            return json.dumps(WORDS | dict(want_in=dict(hi=want + " चाहिए", te=want + " కావాలి"),
                                           must=[], questions=WORDS["questions"][:len(ask["questions"])]))
        return json.dumps({k: ["yes"] * fields[k]["minItems"] if k.startswith("q") else 0 for k in fields})


def read(request, **change):
    client = Reader(**change)
    prices = []
    details = asyncio.run(draft(client, request, practice_prices=prices))
    brief, _ = asyncio.run(finish(client, details))
    places = asyncio.run(invent_places(client, brief, seed=7, prices=prices))
    return details, brief, places


def test_stock_check_and_name():
    details, brief, places = read(
        "Is the Prestige Svachh 5 litre pressure cooker in stock in Kukatpally? I want to buy it today. Ask the price and if they have it now.",
        want="prestige svachh 5 litre pressure cooker", kind="thing", area="Kukatpally", per="piece",
        questions=["Can you tell me if in stock now?", "Do you have it now?"], to_ask=["if they have it now"],
        usual_low=1800, usual_high=2500)
    assert len(brief.questions) == 1
    assert brief.want_in["en-IN"].startswith("Prestige Svachh")
    assert not brief.bargain
    assert all(1800 <= p.asks <= 2500 for p in places)
    assert "usual_low" not in details and "usual_high" not in details
    assert "1800" not in str(brief) and "2500" not in str(brief)


@pytest.mark.parametrize("budget", [None, 100, 100000])
def test_range_for_one_month_even_with_an_outlying_budget(budget):
    _, _, places = read(f"Gym fees per month in Kondapur, budget {budget}", want="gym membership",
                        per="month", budget=budget, usual_low=1500, usual_high=2500)
    assert all(1500 <= p.asks <= 2500 for p in places)


def test_normal_budget_and_explicit_bargaining():
    _, brief, places = read("Negotiate the price of a repair around 1200", budget=1200,
                            bargain=False, usual_low=1800, usual_high=2500)
    assert brief.bargain
    assert all(p.asks < 2000 for p in places)
    assert read("Ask for a lower price", bargain=False)[1].bargain


def test_bad_estimates_fall_back_and_no_price_means_no_quote():
    _, brief, places = read("What is the repair price?", usual_low=0, usual_high=100000)
    assert all(p.asks >= 500 for p in places)
    assert not brief.bargain
    assert all(p.asks is None for p in asyncio.run(invent_places(None, replace(brief, ask_price=False))))


def test_a_refusal_does_not_change_availability():
    stock = Question("Stock check", "yes_no", {"en-IN": "Do you have it now?"})
    c = call(dict(available="yes", price=4500, answer_1="yes"), dict(available="no", answer_1="no"),
             questions=[stock], per="job", must_include=[], budget=4000)
    hear(c, "Yes, 4500 rupees")
    reply = hear(c, "I cannot reduce even a rupee below 4500")
    assert c.facts.answers == {"Stock check": "yes"}
    assert c.facts.available and not reply.move.startswith("changed:")


def test_one_clear_total_is_enough():
    c = call(dict(available="yes", price=4000), dict(total=4500, other_charges="total 4500"), dict(total=4500),
             want="Dell laptop screen repair", per="job", must_include=[], questions=[], budget=None, bargain=False)
    assert hear(c, "4000 plus 500 visit fee").move == "all_in"
    assert hear(c, "Yes, total 4500 rupees").move == "confirm"
    assert hear(c, "Yes, total 4500 rupees").done
    assert c.total == 4500


def test_disclosure_only_repeated_if_asked_again():
    c = call(*[dict(asks_who_is_calling=True)] * 3)
    assert "AI" in hear(c, "Are you a robot?").text
    assert "AI" not in hear(c, "Okay, you're a robot").text
    assert "AI" in hear(c, "Are you a robot?").text


@pytest.mark.parametrize("request_text, change", [
    ("Is the Prestige Svachh 5 litre pressure cooker in stock in Kukatpally? I want to buy it today. Ask the price and if they have it now.",
     dict(want="prestige svachh 5 litre pressure cooker", kind="thing", area="Kukatpally", per="piece",
          questions=["Can you tell me if in stock now?", "Do you have it now?"], usual_low=1800, usual_high=2500)),
    ("Ask the price of a Dell laptop screen repair in Kondapur",
     dict(want="Dell laptop screen repair", usual_low=3500, usual_high=5500)),
    ("Get a tailor in Kondapur to stitch a blouse for 1200", dict(budget=1200, usual_low=900, usual_high=1500)),
    ("Are you open in Kondapur and what are the fees?",
     dict(want="gym membership", per="month", questions=["Are you open now?"], usual_low=1200, usual_high=1900)),
])
def test_private_prices_through_app(request_text, change, monkeypatch, tmp_path):
    import random
    from tests.test_app import TestClient, server, searches, hunts

    monkeypatch.setattr(searches, "FOLDER", tmp_path / "searches")
    monkeypatch.setattr(hunts, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(server, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(server, "open_searches", {})
    monkeypatch.setenv("SARVAM_API_KEY", "none")
    monkeypatch.setenv("LIVE", "1")
    monkeypatch.setattr(server, "Sarvam", lambda *args, **kwargs: Reader(**change))
    with TestClient(server.app, base_url="http://localhost:8765") as web:
        made = web.post("/api/searches", json=dict(request=request_text))
        s = made.json()
        monkeypatch.setattr("caller.practice.random.Random", lambda seed, rng=random.Random(7): rng)
        result = web.put(f"/api/searches/{s['id']}/details", json=s["details"])
        assert result.status_code == 200
        search = server.open_searches[s["id"]]
        assert search.brief.bargain == bool(change.get("budget"))
        if change.get("want", "").startswith("Dell"):
            assert search.brief.want_in["en-IN"].startswith("Dell")
        assert all(change["usual_low"] <= p.asks <= change["usual_high"] for p in search.practice)
        assert "usual_low" not in made.text + result.text and "usual_high" not in made.text + result.text
