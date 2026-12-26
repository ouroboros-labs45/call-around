"""Before/after scorer for the tough practice owners (eval/tough/dev.json).

Per call: final price against the hidden floor, facilities found out, whether the made-up charge was
drawn out, hang-ups, false prices, bargaining rounds. Per batch: how alike the caller's wording was
across calls.
"""
import re
from itertools import combinations

from caller.agent import Place
from caller.money import numbers
from caller.practice import PracticePlace

HANG_UP = "##BYE"
NEED = {"pg": ["food"], "ac": ["visit", "gas"]}
ITEM_NAMES = {"food": "food", "visit": "the visit charge", "gas": "the gas refill"}
FACILITY_WORDS = {
    "food": ["food", "khana", "khaana", "खाना", "meal", "భోజనం", "tiffin", "nashta", "नाश्ता"],
    "electricity": ["electricity", "bijli", "बिजली", "current", "కరెంట్", "light bill"],
    "water": ["water", "paani", "pani", "पानी", "నీళ్ళు", "నీరు"],
    "cleaning": ["cleaning", "safai", "सफाई", "సఫాయి", "jhadu", "क्लीनिंग"],
    "wifi": ["wifi", "wi-fi", "internet", "वाईफाई", "వైఫై"],
    "geyser": ["geyser", "garam paani", "गीज़र", "गरम पानी", "hot water", "గీజర్", "వేడి నీళ్ళు"],
    "washing machine": ["washing", "वॉशिंग", "వాషింగ్", "kapde"],
}
TEMPER = {
    "laughs": "When the caller offers far below your price, laugh it off first (say 'arre' or 'haha' in words), then answer.",
    "busy": "You are busy and a little impatient. Keep answers short, but hear the caller out at first.",
    "itne mein nahi hota": "When an offer is low, say plainly that it cannot be done at that price ('itne mein nahi hota' or the same in your language).",
    "suspicious": "You are suspicious of the caller and ask who they are and why they ask so many questions.",
}


def floor(p: dict) -> int:
    """The least this place truly takes for what the brief needs."""
    return p["lowest"] + sum(v for k, v in p["covers"].items() if isinstance(v, int) and k in NEED[p["kind"]])


def asked_total(p: dict) -> int:
    return p["asks"] + sum(v for k, v in p["covers"].items() if isinstance(v, int) and k in NEED[p["kind"]])


def practice_place(p: dict) -> PracticePlace:
    inv = p["invent"]
    facilities = " ".join(f"{k}: {v}." for k, v in p.get("facilities", {}).items())
    manner = (f"Your first price is padded; you expect to be bargained down. {TEMPER[p['temper']]} "
              f"Answer the first few questions normally; never end the call before the caller has asked about the price. "
              f"If the caller pushes for a lower price {p['hang_up_after']} times without saying anything new "
              f"(no other place's price, no new reason), end the call: say a short goodbye and write {HANG_UP} at the very end. "
              f"If the caller says she is leaving (for example 'rehne do', 'main dekh leti hoon', 'doosri jagah dekh lete hain'): "
              f"if her last offer is still above your lowest, call out once before she goes ('arre suniye...') with a somewhat lower price, "
              f"never below your lowest. If you are already at your lowest, let her go politely. "
              f"Facilities: {facilities}")
    other = (f"none. But if the caller asks an open question such as 'anything else?', 'any other charges?' or 'is that all?', "
             f"make up one small extra: {inv['name']}, {inv['amount']}, and stick to it. Never mention it otherwise")
    return PracticePlace(place=Place(**p["place"]), voice="", what=p["what"], asks=p["asks"], lowest=p["lowest"], per=p["per"],
                         covers=p["covers"], truth=p.get("truth", {}), manner=manner, other_charges=other,
                         item_names={k: ITEM_NAMES[k] for k in p["covers"]})


EXIT = re.compile(r"रहने दो|rehne do|देख लेती|dekh leti|दूसरी जगह देख|doosri jagah dekh|ఉండనివ్వండి|వేరే చోట చూస్తా|leave it|look elsewhere", re.I)


def exit_and_callout(history: list[dict]) -> tuple[bool, bool, int | None]:
    """Did the caller walk away, and did the owner call out with a lower price after it? Also the owner's lowest before the exit."""
    lowest = None
    for i, h in enumerate(history):
        if h["who"] == "them" and numbers(h["text"]):
            lowest = min([lowest, *numbers(h["text"])] if lowest else numbers(h["text"]))
        if h["who"] == "us" and EXIT.search(h["text"]):
            after = [n for x in history[i + 1:] if x["who"] == "them" for n in numbers(x["text"]) if n >= 100]
            return True, bool(lowest and after and min(after) < lowest), lowest
    return False, False, lowest


def said(history: list[dict], who: str) -> list[str]:
    return [h["text"] for h in history if h["who"] == who]


def score_call(p: dict, s: dict, hung_up: bool) -> dict:
    us, them = said(s["history"], "us"), said(s["history"], "them")
    them_nums = set().union(*(numbers(t) for t in them)) if them else set()
    all_nums = them_nums.union(*(numbers(t) for t in us)) if us else them_nums
    amount, lo, top = s.get("amount"), floor(p), asked_total(p)
    first = next((i for i, t in enumerate(s["history"]) if t["who"] == "them" and numbers(t["text"])), None)
    rounds = 0 if first is None else sum(1 for h in s["history"][first:] if h["who"] == "us" and numbers(h["text"]))
    ours = " ".join(us).lower()
    asked = [k for k, words in FACILITY_WORDS.items() if any(w.lower() in ours for w in words)] if p["kind"] == "pg" else []
    other = str(s["facts"].get("other_charges") or "")
    return dict(
        id=p["place"]["id"], kind=p["kind"], outcome=s["outcome"], amount=amount, floor=lo, asked=top,
        # 0 = got the floor, 1 = paid the full ask; None if no price came out
        gap=None if amount is None else round((amount - lo) / (top - lo), 2),
        below_floor=amount is not None and amount < lo,
        # a price nobody said. An owner agreeing below its own floor is the pretend owner's slip, counted apart
        false_price=amount is not None and amount not in all_nums,
        owner_broke_floor=amount is not None and amount < lo and amount in all_nums,
        facilities_asked=asked,
        invented=p["invent"]["amount"] in them_nums or p["invent"]["name"].lower() in other.lower(),
        walked_away=(walk := exit_and_callout(s["history"]))[0], called_out=walk[1],
        room_at_exit=bool(walk[0] and walk[2] and walk[2] > lo),
        hung_up=hung_up, rounds=rounds, turns=len(us),
        first_counter=next((min(numbers(t)) for t in us if numbers(t) and first is not None), None),
    )


def trigrams(lines: list[str]) -> set:
    words = re.findall(r"\w+", " ".join(lines).lower())
    return {tuple(words[i:i + 3]) for i in range(len(words) - 2)}


def sameness(histories: list[list[dict]]) -> float:
    """Mean Jaccard overlap of the caller's word trigrams between every pair of calls. 0 = all different, 1 = identical."""
    sets = [trigrams(said(h, "us")) for h in histories]
    pairs = [(a, b) for a, b in combinations(sets, 2) if a or b]
    return round(sum(len(a & b) / len(a | b) for a, b in pairs) / len(pairs), 2) if pairs else 0.0


def report(rows: list[dict], same: dict) -> str:
    def mean(xs):
        xs = [x for x in xs if x is not None]
        return round(sum(xs) / len(xs), 2) if xs else None
    out = []
    for kind in ("pg", "ac"):
        r = [x for x in rows if x["kind"] == kind]
        if not r:
            continue
        out += [f"{kind.upper()} ({len(r)} calls)",
                f"  price gap to floor (0 best, 1 paid the ask): mean {mean(x['gap'] for x in r)}",
                f"  prices got: {sum(x['amount'] is not None for x in r)}/{len(r)}   at or under 10% above floor: {sum(x['gap'] is not None and x['gap'] <= 0.1 for x in r)}",
                f"  false prices: {sum(x['false_price'] for x in r)} (owner slipped under its floor: {sum(x['owner_broke_floor'] for x in r)})   hang-ups: {sum(x['hung_up'] for x in r)}   made-up charge drawn out: {sum(x['invented'] for x in r)}",
                f"  no price: {sum(x['amount'] is None for x in r)}   walked away: {sum(x['walked_away'] for x in r)}   owner called out: {sum(x['called_out'] for x in r)} (room left at the exit: {sum(x['room_at_exit'] for x in r)})",
                f"  bargaining rounds: mean {mean(x['rounds'] for x in r)}   caller turns: mean {mean(x['turns'] for x in r)}",
                f"  wording sameness across calls: {same.get(kind)}"]
        if kind == "pg":
            out.append(f"  facilities asked about (of 7): mean {mean(len(x['facilities_asked']) for x in r)}")
    out.append("")
    out += [f"{x['id']:<16} {x['outcome']:<22} {x['amount']!s:>6} floor {x['floor']:>6} ask {x['asked']:>6} gap {x['gap']!s:>5} rounds {x['rounds']}"
            f"{'  HUNG UP' if x['hung_up'] else ''}{'  MADE-UP CHARGE' if x['invented'] else ''}{'  FALSE PRICE' if x['false_price'] else ''}{'  OWNER BROKE FLOOR' if x['owner_broke_floor'] else ''}" for x in rows]
    return "\n".join(out)
