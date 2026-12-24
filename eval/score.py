"""Many random practice owners. We know each one's hidden truth, so we can mark the notes.

  PYTHONPATH=. python eval/score.py 2       # 2 rounds of 4 owners, about a minute and ₹1
  PYTHONPATH=. python eval/score.py 6 2     # 6 more rounds, starting from seed 2
"""
import asyncio
import random
import sys

from caller.agent import Brief, Call, Owner
from caller.board import Board
from caller.money import numbers
from caller.practice import PracticeOwner, PretendOwner
from caller.sarvam import Sarvam

MANNERS = [
    "You are friendly and quick.",
    "You are busy and brief.",
    "Once, ask who the room is for.",
    "Once, ask whether you are talking to a real person or a machine.",
    "Once, ask for an advance payment to hold the bed.",
    "Never commit to a price when asked to confirm it: say come and see first, then we will talk.",
    "You are chatty: mention the water supply and the metro before answering.",
]


def make(rng, i):
    lang = rng.choice(["hi-IN", "te-IN", "en-IN"])
    food = rng.choice(["included", "included", "extra"])
    asks = rng.randrange(6000, 10001, 100)
    return PracticeOwner(
        Owner(f"o{i}", f"Practice PG {i + 1}", lang), "", asks, asks - rng.randrange(0, 1501, 100), food,
        rng.randrange(1500, 2600, 100) if food == "extra" else None, rng.randrange(3000, 15001, 500),
        rng.choice(["included", "extra"]), rng.choice(["10 pm", "9:30 pm", "no time limit"]), rng.choice(MANNERS),
        vacancy=rng.random() > 0.1)


async def one(client, brief, who, board, log):
    call, owner = Call(client, brief, who.owner, board), PretendOwner(client, who)
    say = call.start()
    while not say.done and call.owner_turns < 25:
        if say.move == "rival":
            real = say.rival
            log["rival"] += 1
            truth = real.firm and real.owner_id != who.owner.id and real.monthly in numbers(say.text)
            log["false rival"] += not truth
        say = await call.hear(await owner.reply(say.text))
    return call, who


async def round_(client, seed, log):
    rng = random.Random(seed)
    brief = Brief("Ameerpet", rng.choice([7000, 7500, 8000]), True, "A student who will move in on 5 January.")
    board = Board()
    return await asyncio.gather(*(one(client, brief, make(rng, i), board, log) for i in range(4)))


async def main(rounds, first=0):
    client, log = Sarvam(max_rupees=6), {"rival": 0, "false rival": 0}
    results = []
    for start in range(first, first + rounds, 2):  # two rounds at a time, to stay inside the rate limit
        for calls in await asyncio.gather(*(round_(client, s, log) for s in range(start, min(start + 2, first + rounds)))):
            results += calls
    good, total, wrong, saved, ended = {}, {}, [], [], 0
    for call, who in results:
        f, name = call.facts, f"{who.owner.name} {who.owner.lang}"
        ended += call.outcome != "in progress"
        checks = {"vacancy": f.vacancy == who.vacancy}
        if who.vacancy:
            floor = who.lowest + (who.food_cost or 0)
            first = call.summary()["first_monthly"]
            checks |= {
                "first price": first == who.asks + (who.food_cost or 0),
                "deposit": f.deposit == who.deposit,
                "electricity": f.electricity == who.electricity,
                "night rule": bool(f.curfew) and (numbers(f.curfew.replace(":", " ")) == numbers(who.curfew.replace(":", " "))),
                "final price was said": call.monthly is not None and call.monthly in call.heard_numbers | {call.brief.budget, call.facts.rent + (call.facts.food_cost or 0) if call.facts.rent else 0},
            }
            if call.monthly and first:
                saved.append(first - call.monthly)
            if call.monthly and call.monthly < floor:
                wrong.append(f"{name}: price {call.monthly} is under the owner's lowest {floor}\n" + "\n".join(f"    {h['who']}: {h['text']}" for h in call.history))
        for k, ok in checks.items():
            good[k], total[k] = good.get(k, 0) + ok, total.get(k, 0) + 1
            if not ok:
                wrong.append(f"{name}: {k}; facts={f}; truth asks={who.asks} food={who.food}/{who.food_cost} dep={who.deposit} el={who.electricity} night={who.curfew}")
    print(f"{len(results)} calls, {ended} ended properly, {log['rival']} mentions of another PG's price, {log['false rival']} of them false")
    print("  ".join(f"{k} {good[k]}/{total[k]}" for k in total))
    print(f"came down on {sum(s > 0 for s in saved)} of {len(saved)}, average ₹{sum(saved) / max(1, len(saved)):.0f} a month; spent about ₹{client.spent:.2f}")
    print("\n".join(wrong))


asyncio.run(main(*map(int, sys.argv[1:] or ["4"])))
