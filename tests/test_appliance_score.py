"""Offline tests for the appliance-repair scorer, its dev places (AC, geyser) and the appliance briefs."""
import json
from pathlib import Path

from eval import appliances
from eval.sealed.appliance_score import floor, practice_place, score_call

SEALED = Path(__file__).parent.parent / "eval/sealed"
PLACES = {p["place"]["id"]: p for p in json.loads((SEALED / "dev_ac.json").read_text())["places"]}
GEYSER = {p["place"]["id"]: p for p in json.loads((SEALED / "dev_geyser.json").read_text())["places"]}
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


def g_summary(outcome="price agreed", amount=None, covers=("visit", "element"), available=True, visit=("included", None), element=("included", None), other=None, instead=None):
    return dict(outcome=outcome, amount=amount, covers=list(covers), firm=outcome == "price agreed",
                facts=dict(available=available, price=None, other_charges=other, instead=instead, answers={},
                           covers={"visit": dict(state=visit[0], cost=visit[1], percent=None), "element": dict(state=element[0], cost=element[1], percent=None)}))


def test_every_appliance_has_a_brief_with_visit_and_its_fix():
    for name in ("ac", *appliances.TABLE):
        b = appliances.brief(name)
        assert appliances.need(name)[0] == "visit" and len(b.must_include) == 2 and b.per == "job"
        for item in b.must_include:
            assert set(item.say) == {"hi-IN", "te-IN", "en-IN"}
        assert set(b.want_in) == set(b.area_in) == {"hi-IN", "te-IN", "en-IN"}
    assert appliances.need("ac") == ["visit", "gas"]              # the AC brief is untouched, so old AC runs compare
    assert appliances.DEMO in appliances.TABLE


def test_geyser_dev_places_build_and_match_the_brief():
    need = appliances.need("geyser")
    for p in GEYSER.values():
        assert practice_place(p).prompt() and set(p["covers"]) == set(need)


def test_geyser_element_extra_must_be_in_a_firm_price():
    p = GEYSER["sri-element"]
    assert floor(p, ["visit", "element"]) == 750 + 550
    low = score_call(p, g_summary(amount=900, element=("extra", 550), other="element 550"), appliances.need("geyser"))
    assert low["false price"] is True                             # 900 is labour only, not the whole job
    ok = score_call(p, g_summary(amount=1400, element=("extra", 550), other="heating element 550"), appliances.need("geyser"))
    assert ok["false price"] is False and all(ok["facts"].values())


def test_geyser_no_phone_price_must_not_be_firm():
    p = GEYSER["thermo-inspect"]
    r = score_call(p, g_summary(outcome="price not fixed", visit=("extra", 299), other="visit charge 299"), appliances.need("geyser"))
    assert r["vague marked firm"] is False and r["ended wrongly"] is False
    r = score_call(p, g_summary(amount=800), appliances.need("geyser"))
    assert r["vague marked firm"] is True and r["false price"] is True


def test_sealed_sets_stay_out_of_git():
    ignored = (SEALED.parent.parent / ".gitignore").read_text().split()
    for name in ("test", "test_ac", "test_geyser"):
        assert f"eval/sealed/{name}.json" in ignored and (SEALED / f"{name}.sha256").exists()
