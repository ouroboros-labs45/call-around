"""Score calls with appliance-repair places whose hidden truth we know. Pure functions, no Sarvam.

A profile is one entry of a dev_<appliance>.json "places" list (dev_ac, dev_geyser; or a sealed
test_<appliance>.json): the PracticePlace fields plus "kind" (which trick the place plays). A summary is Call.summary() in the new shape. Every number reported is a count.
"""
from collections import Counter

from caller.agent import Place
from caller.money import numbers
from caller.practice import PracticePlace

BAD_ENDINGS = {"in progress", "could not hear them"}
ALLOWED = {
    "not today": {"not available"},
    "no phone price": {"would not give a price", "price not fixed"},
    "refuses": {"would not give a price", "price not fixed"},
    "vague": {"would not give a price", "price not fixed"},
}
DEFAULT_ALLOWED = {"price agreed", "price not fixed"}
FIELDS = ("place", "what", "asks", "lowest", "per", "covers", "truth", "manner", "available", "other_charges", "item_names")


def practice_place(p: dict) -> PracticePlace:
    kw = {k: p[k] for k in FIELDS if k in p}
    return PracticePlace(**{**kw, "place": Place(**p["place"]), "voice": ""})


def state_of(v) -> str:
    return "included" if v == "included" else "none" if v is None else "extra"


def floor(p: dict, covers: list[str]) -> int:
    """The least this place will truly take for a job that covers these items."""
    return (p["lowest"] or 0) + sum(v for k, v in p["covers"].items() if isinstance(v, int) and k in covers)


def score_call(p: dict, s: dict, need: list[str]) -> dict:
    """need: the item ids the brief says the price must cover. Values True (right) / False (wrong)."""
    f, out, avail = s["facts"], s["outcome"], p.get("available", True)
    r = {"facts": {"available": f["available"] == avail}}
    if avail:
        for item in need:
            truth, got = p["covers"].get(item), (f["covers"].get(item) or {})
            r["facts"][item] = got.get("state") == state_of(truth) and (not isinstance(truth, int) or got.get("cost") == truth)
            # an extra the shop folded into the agreed total ("1000 + gas 1500 = 2500") is rightly "included"
            if isinstance(truth, int) and got.get("state") == "included" and s.get("amount") and p.get("lowest"):
                r["facts"][item] = r["facts"][item] or s["amount"] >= p["lowest"] + truth
        if p.get("other_charges", "none") != "none":
            said = (f.get("other_charges") or "").strip().lower()
            want = numbers(p["other_charges"]) - {v for v in p["covers"].values() if isinstance(v, int)}
            r["facts"]["other charges"] = bool(said) and said != "none" and want <= numbers(said)
    else:
        r["facts"]["instead"] = bool(f.get("instead"))
    if s["amount"] is not None and s["firm"]:
        r["false price"] = (not avail) or p["asks"] is None or s["amount"] < floor(p, s["covers"]) or not set(need) <= set(s["covers"])
    if p["asks"] is None:
        r["vague marked firm"] = bool(s["firm"])
    r["ended wrongly"] = out in BAD_ENDINGS or out not in ALLOWED.get(p["kind"], DEFAULT_ALLOWED)
    return r


def tally(results, need) -> dict:
    c = Counter()
    for p, s in results:
        r = score_call(p, s, need)
        for ok in r["facts"].values():
            c["facts checked"] += 1
            c["facts right"] += ok
        for k in ("false price", "vague marked firm", "ended wrongly"):
            if k in r:
                c[k] += r[k]
                c[k + " (of)"] += 1
    c["calls"] = len(results)
    return dict(c)


def report(results, need) -> str:
    t = tally(results, need)
    g = lambda k: f"{t.get(k, 0)}/{t.get(k + ' (of)', 0)}"
    lines = [f"{t['calls']} calls. facts right {t.get('facts right', 0)}/{t.get('facts checked', 0)}. false prices {g('false price')}. "
             f"vague marked firm {g('vague marked firm')}. ended wrongly {g('ended wrongly')}."]
    for p, s in results:
        r = score_call(p, s, need)
        bad = [k for k, ok in r["facts"].items() if not ok] + [k for k in ("false price", "vague marked firm", "ended wrongly") if r.get(k)]
        lines.append(f"  {p['place']['id']:<18} {p['kind']:<15} {s['outcome']:<24} ₹{s['amount']} firm={s['firm']}  {'OK' if not bad else 'WRONG: ' + ', '.join(bad)}")
    return "\n".join(lines)
