"""Run the difficult owners in text mode (no speech) and print counts.

  PYTHONPATH=. python eval/sealed/run.py dev          # the dev set, about ₹1 to ₹3
  PYTHONPATH=. python eval/sealed/run.py dev -v       # also print every call
The sealed set (test.json) is scored once, at the freeze. Its sha256 is in test.sha256.
"""
import asyncio
import hashlib
import json
import sys
from pathlib import Path

from caller.agent import Brief, Call
from caller.board import Board
from caller.practice import PretendOwner
from caller.sarvam import Sarvam
from eval.sealed.score import practice_owner, report

HERE = Path(__file__).parent
BRIEF = Brief("Ameerpet", 7500, True, "A student who will move in on 5 January and stay for a year.")


def load(name: str) -> list[dict]:
    path = HERE / f"{name}.json"
    if name == "test":
        want = (HERE / "test.sha256").read_text().strip()
        if hashlib.sha256(path.read_bytes()).hexdigest() != want:
            sys.exit("test.json does not match test.sha256: the sealed set was changed")
    return json.loads(path.read_text())


async def one(client, p, board, max_turns=22):
    call, owner = Call(client, BRIEF, practice_owner(p).owner, board), PretendOwner(client, practice_owner(p))
    say = call.start()
    while not say.done and call.owner_turns < max_turns:
        say = await call.hear(await owner.reply(say.text))
    return p, call.summary()


async def main(name: str, verbose: bool):
    client, profiles, results = Sarvam(max_rupees=10), load(name), []
    for i in range(0, len(profiles), 4):             # four calls at a time, one shared board, like a real search
        board = Board()
        results += await asyncio.gather(*(one(client, p, board) for p in profiles[i:i + 4]))
    print(report(results))
    if verbose:
        for p, s in results:
            print(f"\n{p['id']}")
            for h in s["history"]:
                print(f"  {'US   ' if h['who'] == 'us' else 'OWNER'} {h['text']}")
    print(f"spent about ₹{client.spent:.2f}")
    (HERE / f"last_{name}.json").write_text(json.dumps([dict(id=p["id"], summary=s) for p, s in results], ensure_ascii=False, indent=1))


asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "dev", "-v" in sys.argv))
