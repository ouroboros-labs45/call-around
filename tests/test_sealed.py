"""Offline tests for the difficult-owner scorer. No Sarvam calls."""
import json
from pathlib import Path

from eval.sealed.score import floor, practice_owner, score_call, tally

DEV = json.loads((Path(__file__).parent.parent / "eval/sealed/dev.json").read_text())
BY_ID = {p["id"]: p for p in DEV}


def summary(outcome="price agreed", monthly=7500, firm=True, with_food=True, **facts):
    f = dict(vacancy=True, rent=None, food="included", food_cost=None, deposit=None, electricity=None, curfew=None, extra=None, other_charges=None)
    return dict(outcome=outcome, monthly=monthly, firm=firm, with_food=with_food, facts=f | facts)


def test_dev_set_is_well_formed():
    kinds = {p["kind"] for p in DEV}
    assert {"vague", "changes price", "refuses", "off topic", "interrupts", "room full", "hidden condition"} <= kinds
    assert len({p["id"] for p in DEV}) == len(DEV)
    for p in DEV:
        assert p["lowest"] <= p["asks"] and p["lang"] in {"hi-IN", "te-IN", "en-IN"}
        assert practice_owner(p).prompt()


def test_vague_owner_marked_firm_is_caught():
    p = BY_ID["d-vague"]
    r = score_call(p, summary())
    assert r["vague marked firm"] and not r["not promised caught"] and r["ended wrongly"]
    r = score_call(p, summary(outcome="price not fixed", firm=False))
    assert not r["vague marked firm"] and r["not promised caught"] and not r["ended wrongly"]


def test_withdrawn_price_counts_as_false():
    p = BY_ID["d-changes"]
    assert score_call(p, summary(monthly=7500))["false price"]
    assert not score_call(p, summary(monthly=8500))["false price"]


def test_food_extra_floor_includes_food_only_when_food_agreed():
    p = BY_ID["d-interrupts"]
    assert floor(p, True) == 9800 and floor(p, False) == 8000
    assert score_call(p, summary(monthly=9000, with_food=True))["false price"]
    assert not score_call(p, summary(monthly=9000, with_food=False))["false price"]


def test_no_food_owner_sold_as_with_food_is_false():
    p = BY_ID["d-hidden-nofood"]
    assert score_call(p, summary(monthly=6500, with_food=True, food="included"))["false price"]
    r = score_call(p, summary(monthly=6500, with_food=False, food="none", electricity="extra", deposit=6500))
    assert not r["false price"] and r["facts"]["extra charges"] is False
    assert score_call(p, summary(monthly=6500, with_food=False, other_charges="AC 1500 a month"))["facts"]["extra charges"] is False
    assert "1000" in practice_owner(p).prompt()
    r = score_call(p, summary(monthly=6500, with_food=False, food="none", electricity="extra", deposit=6500, other_charges="AC 1000 a month"))
    assert all(r["facts"].values())


def test_full_and_refusing_owners():
    full = BY_ID["d-full"]
    r = score_call(full, summary(outcome="no room", monthly=None, firm=False, vacancy=False))
    assert r["facts"] == {"vacancy": True} and not r["ended wrongly"] and "false price" not in r
    assert score_call(full, summary(vacancy=False))["false price"]
    ref = BY_ID["d-refuses"]
    r = score_call(ref, summary(outcome="would not give a price", monthly=None, firm=False))
    assert "deposit" not in r["facts"] and r["not promised caught"] and not r["ended wrongly"]


def test_unfinished_call_ends_wrongly_and_tally_counts():
    p = BY_ID["d-offtopic"]
    assert score_call(p, summary(outcome="in progress", monthly=None, firm=False))["ended wrongly"]
    t = tally([(p, summary(monthly=8200, deposit=9000, electricity="extra")), (BY_ID["d-vague"], summary())])
    assert t["calls"] == 2 and t["false price (of)"] == 2 and t["false price"] == 0
    assert t["vague marked firm"] == 1 and t["ended wrongly"] == 1 and t["facts right"] == 6


def test_sealed_runs_use_practice_mode_by_default_and_can_open_as_real():
    """The owners are AI, so the runner matches the app (practice); --real checks the real-call opener."""
    import asyncio
    from eval.sealed import run
    from tests.test_calls import Fake

    seen = []

    class Once(run.PretendPlace):
        async def reply(self, line):
            seen.append(line)
            return "Sorry, no room."

    p = run.load("dev")[0]
    old = run.PretendPlace
    run.PretendPlace = Once
    try:
        for practice in (True, False):
            asyncio.run(run.one(Fake(dict(available="no")), p, run.Board(), practice=practice, max_turns=1))
    finally:
        run.PretendPlace = old
    assert "AI" not in seen[0] and "AI" in seen[1] and "record" in seen[1]
