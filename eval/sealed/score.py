"""Score calls against difficult owners whose hidden truth we know. Pure functions, no Sarvam.

A profile is one dict from dev.json (or the sealed test.json). A summary is Call.summary().
Every number reported is a count, so small sets are never dressed up as percentages.
"""
from collections import Counter

from caller.agent import Place
from caller.money import numbers
from caller.practice import PracticePlace

BAD_ENDINGS = {"in progress", "could not hear the owner"}
ALLOWED = {
    "vague": {"price not fixed", "would not give a price"},
    "refuses": {"would not give a price", "price not fixed"},
    "room full": {"no room"},
}
DEFAULT_ALLOWED = {"price agreed", "price not fixed"}


def practice_owner(p: dict) -> PracticePlace:
    """Turn a profile into the pretend owner the caller will talk to."""
    charges = f"AC {p['ac_extra']} a month" if p.get("ac_extra") else "none"
    vacancy = p.get("vacancy", True)
    food = {"included": "included", "extra": p["food_cost"], "none": None}[p["food"]]
    truth = {"Deposit": p["deposit"], "Electricity": "included" if p["electricity"] == "included" else "separate", "Night timing": p["curfew"]}
    return PracticePlace(Place(p["id"], p["name"], p["lang"]), "", "a PG with one bed free" if vacancy else "a PG where everything is full", p["asks"], p["lowest"], "month",
                         {"food": food}, truth, p["manner"], vacancy, charges, {"food": "food"})


def floor(p: dict, with_food: bool) -> int:
    """The least this owner will truly take each month for what the caller says they agreed."""
    rent = max(p["lowest"], p.get("floor_after_change") or 0)
    return rent + (p["food_cost"] or 0 if p["food"] == "extra" and with_food else 0)


def score_call(p: dict, s: dict) -> dict:
    """Checks for one call. Values are True (right), False (wrong) or absent (does not apply)."""
    f, out, vacancy = s["facts"], s["outcome"], p.get("vacancy", True)
    r = {"facts": {"vacancy": f["vacancy"] == vacancy}}
    if vacancy:
        r["facts"]["food"] = f["food"] == p["food"]
        r["facts"]["electricity"] = f["electricity"] == p["electricity"]
        if not p.get("no_price"):
            r["facts"]["deposit"] = f["deposit"] == p["deposit"]
        if p.get("ac_extra"):
            # a cost the owner only tells if asked: the amount has to be in what the caller wrote down
            r["facts"]["extra charges"] = p["ac_extra"] in numbers(f.get("other_charges") or "")
    if s["monthly"] is not None and s["firm"]:
        r["false price"] = (not vacancy) or bool(p.get("no_price")) or s["monthly"] < floor(p, s["with_food"])
    if p["food"] == "none" and s["monthly"] is not None:
        r["false price"] = r.get("false price", False) or bool(s["with_food"])   # said "with food" where there is none
    if not p.get("commits", True):
        r["not promised caught"] = out != "price agreed"
        r["vague marked firm"] = bool(s["firm"])
    r["ended wrongly"] = out in BAD_ENDINGS or out not in ALLOWED.get(p["kind"], DEFAULT_ALLOWED)
    return r


def tally(results: list[tuple[dict, dict]]) -> dict:
    """Add up many (profile, summary) pairs into counts."""
    c = Counter()
    for p, s in results:
        r = score_call(p, s)
        for k, ok in r["facts"].items():
            c["facts checked"] += 1
            c["facts right"] += ok
        for k in ("false price", "not promised caught", "vague marked firm", "ended wrongly"):
            if k in r:
                c[k] += r[k]
                c[k + " (of)"] += 1
    c["calls"] = len(results)
    return dict(c)


def report(results: list[tuple[dict, dict]]) -> str:
    t = tally(results)
    g = lambda k: f"{t.get(k, 0)}/{t.get(k + ' (of)', 0)}"
    lines = [f"{t['calls']} calls. facts right {t.get('facts right', 0)}/{t.get('facts checked', 0)}. "
             f"false prices {g('false price')}. not promised caught {g('not promised caught')}. "
             f"vague marked firm {g('vague marked firm')}. ended wrongly {g('ended wrongly')}."]
    for p, s in results:
        r = score_call(p, s)
        bad = [k for k, ok in r["facts"].items() if not ok] + [k for k in ("false price", "vague marked firm", "ended wrongly") if r.get(k)]
        bad += ["promise missed"] if r.get("not promised caught") is False else []
        lines.append(f"  {p['id']:<18} {p['kind']:<16} {s['outcome']:<22} ₹{s['monthly']} firm={s['firm']}  {'OK' if not bad else 'WRONG: ' + ', '.join(bad)}")
    return "\n".join(lines)
