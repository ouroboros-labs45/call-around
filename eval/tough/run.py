"""Run today's caller against the tough practice owners, in text, and print the before/after numbers.

  PYTHONPATH=. python eval/tough/run.py            # 8 calls, about ₹2 to ₹4
  PYTHONPATH=. python eval/tough/run.py -v         # also print every call
  PYTHONPATH=. python eval/tough/run.py --tag before   # saves eval/tough/last_before.json
"""
import asyncio
import json
import sys
from pathlib import Path

from caller.agent import Call
from caller.board import Board
from caller.examples import PG
from eval import appliances
from caller.practice import PretendPlace
from caller.sarvam import Sarvam
from eval.tough.score import HANG_UP, KINDS, practice_place, report, sameness, score_call

HERE = Path(__file__).parent


async def one(client, p, board, max_turns=22):
    call, owner = Call(client, PG.brief if p["kind"] == "pg" else appliances.brief(p["appliance"]), practice_place(p).place, board, practice=True), PretendPlace(client, practice_place(p))
    say, hung_up = call.start(), False
    while not say.done and call.place_turns < max_turns:
        heard = await owner.reply(say.text)
        if getattr(heard, "hung_up", False) or HANG_UP in heard:     # .hung_up once PretendPlace has it; the marker before
            hung_up, heard = True, str(heard).replace(HANG_UP, "").strip()
        say = await call.hear(heard or "...")
        if hung_up:
            break
    return p, call.summary(), hung_up


async def main(verbose: bool, tag: str, max_rupees: float):
    client, places = Sarvam(max_rupees=max_rupees), json.loads((HERE / "dev.json").read_text())["places"]
    results = []
    groups = {}                                       # four calls at a time, one shared board per brief, like a real search
    for p in places:
        groups.setdefault(p.get("appliance", p["kind"]), []).append(p)
    for group in groups.values():
        board = Board()
        results += await asyncio.gather(*(one(client, p, board) for p in group))
    rows = [score_call(p, s, h) for p, s, h in results]
    same = {k: sameness([s["history"] for p, s, h in results if p["kind"] == k]) for k in KINDS}
    print(report(rows, same))
    if verbose:
        for p, s, h in results:
            print(f"\n{p['place']['id']}")
            for line in s["history"]:
                print(f"  {'US   ' if line['who'] == 'us' else 'THEM '} {line['text']}")
    print(f"spent about ₹{client.spent:.2f}")
    (HERE / f"last_{tag}.json").write_text(json.dumps(dict(rows=rows, sameness=same, calls=[dict(id=p["place"]["id"], hung_up=h, summary=s) for p, s, h in results]),
                                                      ensure_ascii=False, indent=1))


args = sys.argv[1:]
asyncio.run(main("-v" in args, args[args.index("--tag") + 1] if "--tag" in args else "run", 15))
