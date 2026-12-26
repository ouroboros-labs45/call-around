"""Run the difficult owners in text mode (no speech) and print counts.

  PYTHONPATH=. python eval/sealed/run.py dev          # the dev set, about ₹1 to ₹3
  PYTHONPATH=. python eval/sealed/run.py dev -v       # also print every call
  PYTHONPATH=. python eval/sealed/run.py dev_ac       # the AC-repair dev places
  PYTHONPATH=. python eval/sealed/run.py dev_geyser   # the geyser-repair dev places (any dev_<appliance>)
  PYTHONPATH=. python eval/sealed/run.py dev --real   # open as on a real call, with the AI and recording line
The owners here are AI, so by default the calls run in practice mode, as the app runs them.
The sealed sets (test.json for PG, test_<appliance>.json for repairs) are scored once, at the freeze.
Their sha256 are in the matching .sha256 files.
"""
import asyncio
import hashlib
import json
import sys
from pathlib import Path

from caller.agent import Call
from caller.board import Board
from caller.examples import PG
from caller.practice import PretendPlace
from caller.sarvam import Sarvam
from eval.sealed.pg_view import pg_view
from eval import appliances
from eval.sealed import appliance_score
from eval.sealed.score import practice_owner, report

HERE = Path(__file__).parent


def appliance(name: str) -> str | None:
    """dev_geyser -> geyser; dev / test (PG) -> None."""
    return name.split("_", 1)[1] if "_" in name else None


def load(name: str) -> list[dict]:
    path = HERE / f"{name}.json"
    if name.startswith("test"):
        want = (HERE / f"{name}.sha256").read_text().strip()
        if hashlib.sha256(path.read_bytes()).hexdigest() != want:
            sys.exit(f"{name}.json does not match {name}.sha256: the sealed set was changed")
    data = json.loads(path.read_text())
    return data["places"] if appliance(name) else data


async def one(client, p, board, ac=None, practice=True, max_turns=22):
    """ac: the appliance name for a repair set (any appliance, the name is kept from the AC days), None for PG."""
    who = appliance_score.practice_place(p) if ac else practice_owner(p)
    call, owner = Call(client, appliances.brief(ac) if ac else PG.brief, who.place, board, practice=practice), PretendPlace(client, who)
    say = call.start()
    while not say.done and call.place_turns < max_turns:
        say = await call.hear(await owner.reply(say.text))
    return p, (call.summary() if ac else pg_view(call.summary()))


async def main(name: str, verbose: bool, practice: bool = True):
    client, profiles, results, ac = Sarvam(max_rupees=10), load(name), [], appliance(name)
    for i in range(0, len(profiles), 4):             # four calls at a time, one shared board, like a real search
        board = Board()
        results += await asyncio.gather(*(one(client, p, board, ac, practice) for p in profiles[i:i + 4]))
    print(appliance_score.report(results, appliances.need(ac)) if ac else report(results))
    if verbose:
        for p, s in results:
            print(f"\n{p['place']['id'] if ac else p['id']}")
            for h in s["history"]:
                print(f"  {'US   ' if h['who'] == 'us' else 'THEM '} {h['text']}")
    print(f"mode: {'practice' if practice else 'real-call opener'}. spent about ₹{client.spent:.2f}")
    (HERE / f"last_{name}{'' if practice else '_real'}.json").write_text(json.dumps([dict(id=p["place"]["id"] if ac else p["id"], summary=s) for p, s in results], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    names = [a for a in sys.argv[1:] if not a.startswith("-")]
    asyncio.run(main(names[0] if names else "dev", "-v" in sys.argv, "--real" not in sys.argv))
