"""One full search with four spoken practice calls at once: real voices, real transcription.

Takes about a minute: owners talk at normal speed. Costs about ₹10.
"""
import asyncio

from caller.agent import Brief
from caller.hunt import Hunt
from caller.practice import PRACTICE
from caller.sarvam import Sarvam


async def main():
    hunt = Hunt(Sarvam(max_rupees=20), Brief("Ameerpet", 7500, True, "A student who will move in on 5 January and stay for a year.",
                                             [], {"hi-IN": "अमीरपेट", "te-IN": "అమీర్‌పేట్"}), real_time=False)
    for who in PRACTICE:
        hunt.add_practice(who)
    await hunt.run()
    for call in hunt.calls.values():
        print(f"\n== {call.owner.name}: {call.outcome}")
        for h in call.history:
            print("  US   " if h["who"] == "us" else "  OWNER", h["text"])
    print()
    for r in hunt.results():
        print(r["owner"]["name"], r["first_monthly"], "->", r["monthly"], "firm" if r["firm"] else "not fixed", r["facts"])
    print(f"spent about ₹{hunt.client.spent:.2f}; recordings in {hunt.folder}")


asyncio.run(main())
