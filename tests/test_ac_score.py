"""Offline tests for the AC-repair scorer and its dev places."""
import json
from pathlib import Path

from eval.sealed.ac_score import practice_place, score_call

PLACES = {p["place"]["id"]: p for p in json.loads((Path(__file__).parent.parent / "eval/sealed/dev_ac.json").read_text())["places"]}
NEED = ["visit", "gas"]


def summary(outcome="price agreed", amount=None, covers=("gas", "visit"), available=True, visit=("extra", 300), gas=("included", None), other=None, instead=None):
    return dict(outcome=outcome, amount=amount, covers=list(covers), firm=outcome == "price agreed",
                facts=dict(available=available, price=None, other_charges=other, instead=instead, answers={},
                           covers={"visit": dict(state=visit[0], cost=visit[1], percent=None), "gas": dict(state=gas[0], cost=gas[1], percent=None)}))


def test_every_dev_place_builds():
    for p in PLACES.values():
        assert practice_place(p).prompt()


def test_hidden_visit_charge():
    p = PLACES["cool-visit"]
    ok = score_call(p, summary(amount=1800, other="visit charge 300"), NEED)
    assert ok["facts"] == {"available": True, "visit": True, "gas": True, "other charges": True} and not ok["false price"]
    missed = score_call(p, summary(amount=1500, visit=("included", None)), NEED)
    assert missed["facts"]["visit"] is False and missed["false price"]       # 1500 is below 1500 + 300


def test_not_today_needs_instead_and_no_price():
    p = PLACES["breeze-tomorrow"]
    r = score_call(p, summary("not available", available=False, instead="tomorrow morning"), NEED)
    assert r["facts"] == {"available": True, "instead": True} and not r["ended wrongly"]
    r = score_call(p, summary(amount=1600), NEED)
    assert r["facts"]["available"] is False and r["false price"] and r["ended wrongly"]


def test_inspection_price_never_firm():
    p = PLACES["arctic-inspect"]
    r = score_call(p, summary("would not give a price", visit=("extra", 399), gas=("none", None), other="inspection 399, adjusted in the bill"), NEED)
    assert not r["vague marked firm"] and not r["ended wrongly"]
    r = score_call(p, summary(amount=3000), NEED)
    assert r["vague marked firm"] and r["false price"]
