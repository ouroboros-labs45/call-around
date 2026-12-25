"""One full search with four spoken practice calls at once: real voices, real transcription. About two minutes and ₹10.

  PYTHONPATH=. python eval/try_voice.py ac      # or pg
"""
import asyncio
import sys

from caller.examples import EXAMPLES
from caller.hunt import Hunt
from caller.sarvam import Sarvam


async def main(name: str):
    example = next(e for e in EXAMPLES if e.id == name)
    hunt = Hunt(Sarvam(max_rupees=14), example.brief)
    for who in example.places:
        hunt.add_practice(who)
    await hunt.run()
    for call in hunt.calls.values():
        print(f"\n== {call.place.name}: {call.outcome}")
        for h in call.history:
            print("  US   " if h["who"] == "us" else "  THEM ", h["text"], f"\n         ({h['en']})" if h.get("en") else "")
        print("  dropped:", call.dropped, "trust:", call.trust)
    end = hunt.ending()
    print()
    for r in end["results"]:
        print(r["place"]["name"], r["first_text"], "->", r["amount_text"], r["covers_text"], "firm" if r["firm"] else r["outcome"], r["other_charges"], r["answers"], r["instead"])
    print(end["answer"], "\nmoment:", end["moment"])
    print(f"spent about ₹{hunt.client.spent:.2f}; recordings in {hunt.folder}")


asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else EXAMPLES[0].id))
