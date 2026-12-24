"""Four practice calls at once, in text only (no speech). Costs a few paise."""
import asyncio
import sys

from caller.agent import Brief, Call
from caller.board import Board
from caller.practice import PRACTICE, PretendOwner
from caller.sarvam import Sarvam

BRIEF = Brief("Ameerpet", 7500, True, "A student who will move in on 5 January and stay for a year.")


async def one(client, who, board, max_turns=22):
    call, owner = Call(client, BRIEF, who.owner, board), PretendOwner(client, who)
    say = call.start()
    while not say.done and call.owner_turns < max_turns:
        say = await call.hear(await owner.reply(say.text))
    return call


async def main():
    client, board = Sarvam(max_rupees=5), Board()
    calls = await asyncio.gather(*(one(client, w, board) for w in PRACTICE))
    for call, who in zip(calls, PRACTICE):
        s = call.summary()
        if "-v" in sys.argv:
            for h in call.history:
                print(f"  {'US   ' if h['who'] == 'us' else 'OWNER'} {h['text']}")
        print(f"{who.owner.name}: {s['outcome']}, ₹{s['first_monthly']} -> ₹{s['monthly']} firm={s['firm']} food={s['with_food']} {s['facts']} dropped={s['dropped']}\n")
    print(f"spent about ₹{client.spent:.3f}")


asyncio.run(main())
