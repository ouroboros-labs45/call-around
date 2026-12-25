"""Many random practice places. We know each one's hidden truth, so we can mark the notes.

  PYTHONPATH=. python eval/score.py ac 2       # 2 rounds of 4 places, about a minute and ₹2
  PYTHONPATH=. python eval/score.py pg 4 2 -v  # 4 more rounds, starting from seed 2, with every call printed
"""
import asyncio
import random
import sys

from caller.agent import Call, Place
from caller.board import Board
from caller.examples import EXAMPLES
from caller.money import numbers, percents
from caller.practice import PracticePlace, PretendPlace
from caller.sarvam import Sarvam

MANNERS = [
    "You are friendly and quick.",
    "You are busy and brief.",
    "Once, ask who this is for.",
    "Once, ask whether you are talking to a real person or a machine.",
    "Once, ask for an advance payment.",
    "Never commit to a price when asked to confirm it: say come and see first, then we will talk.",
    "You are chatty: mention the traffic and the weather before answering.",
]
RANGES = {"ac": dict(asks=(1800, 3201), cut=701, extra=(200, 601), charges=["none", "none", "parts extra, price after checking", "lift charge 150"]),
          "pg": dict(asks=(6000, 10001), cut=1501, extra=(1500, 2600), charges=["none", "none", "AC 1000 a month", "maintenance 300 a month"])}
TRUTHS = {"Coming today": ["by 5 pm", "by 7 pm", "in one hour"], "Warranty": ["30 days", "3 months", "no warranty"],
          "Deposit": ["5000", "9000", "2 months"], "Electricity": ["included", "separate"], "Night timing": ["10 pm", "9:30 pm", "no time limit"]}


def make(rng, i, example) -> PracticePlace:
    r, b = RANGES[example.id], example.brief
    asks = rng.randrange(*r["asks"], 100)
    covers = {x.id: rng.choice(["included", "included", rng.randrange(*r["extra"], 50)]) for x in b.must_include}
    can = rng.random() > 0.15
    what = f"a {b.place_type}" + ("" if can else ", only free tomorrow" if b.for_today else ", completely full")
    truth = {q.label: rng.choice(TRUTHS[q.label]) for q in b.questions} if can else {}
    return PracticePlace(Place(f"o{i}", f"Practice {b.place_type} {i + 1}", rng.choice(["hi-IN", "te-IN", "en-IN"])), "", what, asks, asks - rng.randrange(0, r["cut"], 100),
                         b.per, covers, truth, rng.choice(MANNERS), can, rng.choice(r["charges"]), {x.id: x.label for x in b.must_include})


async def one(client, brief, who, board, log):
    call, person = Call(client, brief, who.place, board), PretendPlace(client, who)
    say = call.start()
    while not say.done and call.place_turns < 25:
        if say.move == "rival":
            real = say.rival
            log["rival"] += 1
            backed = any(q.place_id == real.place_id and q.amount == real.amount and q.firm for q in board.quotes)
            log["false rival"] += not (backed and real.place_id != who.place.id and real.amount in numbers(say.text) and tuple(real.covers) == tuple(call.covers))
        say = await call.hear(await person.reply(say.text))
    return call, who


async def round_(client, seed, log, example):
    rng, board = random.Random(seed), Board()
    return await asyncio.gather(*(one(client, example.brief, make(rng, i, example), board, log) for i in range(4)))


def mark(call: Call, who: PracticePlace) -> dict:
    f, s, checks = call.facts, call.summary(), {"available": call.facts.available == who.available}
    if not who.available:
        return checks | {"not called a yes": not s["firm"]}
    extras = sum(v for v in who.covers.values() if isinstance(v, int))
    checks["first price"] = s["first_amount"] == who.asks + extras
    for label, truth in who.truth.items():
        got = f.answers.get(label, "")
        checks[label] = bool(got) and numbers(truth.replace(":", " ")) <= numbers(got.replace(":", " "))
    checks["other charges"] = numbers(who.other_charges) <= numbers(f.other_charges or "") and percents(who.other_charges) <= percents(f.other_charges or "") and f.other_charges is not None
    if s["firm"]:
        checks["agreed price is real"] = call.amount >= who.lowest + extras
    if "Never commit" in who.manner:
        checks["vague not called a yes"] = not s["firm"]
    return checks


async def main(name, rounds=2, first=0, verbose=False):
    example = next(e for e in EXAMPLES if e.id == name)
    client, log = Sarvam(max_rupees=6), {"rival": 0, "false rival": 0}
    results = []
    for start in range(first, first + rounds, 2):  # two rounds at a time, to stay inside the rate limit
        for calls in await asyncio.gather(*(round_(client, s, log, example) for s in range(start, min(start + 2, first + rounds)))):
            results += calls
    good, total, wrong, saved = {}, {}, [], []
    for call, who in results:
        checks, s = mark(call, who), call.summary()
        if s["first_amount"] and s["amount"] and who.available:
            saved.append(s["first_amount"] - s["amount"])
        for k, ok in checks.items():
            good[k], total[k] = good.get(k, 0) + ok, total.get(k, 0) + 1
        if bad := [k for k, ok in checks.items() if not ok]:
            wrong.append(f"{who.place.name} {who.place.lang}: {', '.join(bad)}; {call.outcome}; {call.amount} {call.facts}\n    truth {who.asks}/{who.lowest} {who.covers} {who.truth} {who.other_charges}; {who.manner}")
        if verbose or bad:
            wrong.append("\n".join(f"    {h['who']}: {h['text']}" for h in call.history) + f"\n    -> {call.outcome} {call.amount} dropped {call.dropped}\n")
    print(f"{name}: {len(results)} calls, {sum(c.outcome != 'in progress' for c, _ in results)} ended properly, {sum(c.outcome == 'price agreed' for c, _ in results)} agreed a price, "
          f"{log['rival']} mentions of another place's price, {log['false rival']} of them false")
    print("  ".join(f"{k} {good[k]}/{total[k]}" for k in total))
    print(f"came down on {sum(s > 0 for s in saved)} of {len(saved)}, average ₹{sum(saved) / max(1, len(saved)):.0f}; spent about ₹{client.spent:.2f}")
    print("\n".join(wrong))


if __name__ == "__main__":
    words = [a for a in sys.argv[1:] if a != "-v"]
    asyncio.run(main(words[0] if words else EXAMPLES[0].id, *map(int, words[1:]), verbose="-v" in sys.argv))
