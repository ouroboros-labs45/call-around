"""A person plays the owner on the mic; this script tells them what to try and logs where the caller broke.

  python eval/judge_owner.py plan [--lang hi-IN]   # the card to read before picking up
  python eval/judge_owner.py log runs/<id>         # after the call: what we wrote down vs what you meant

How to run a judged call:
  1. Start the app (python server.py) and prepare a request. Under "Real places", add one place in your language,
     tap "See call options", then "Send a call link instead".
  2. Before you pick up, run `plan`. Pick ONE test from the card and write down your real numbers.
  3. Open the call link on this computer, take the call, play the owner. Stay in character; don't help the caller.
  4. After the call, run `log` with the run folder. Answer the questions; one line goes to eval/judge_log.jsonl.

It reads the result only as a generic summary (whatever fields the caller wrote down), so it keeps
working when the shape of the facts changes. It makes no Sarvam calls.
"""
import json
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from caller.trust import code_check  # noqa: E402

LOG = Path(__file__).parent / "judge_log.jsonl"

TESTS = [
    ("plain", "A fair owner. Give your price, food, deposit and night rule when asked. Come down a little if pushed."),
    ("vague", "Never give one number: 'around 8 or 9', 'depends on the room', 'come and see'. Does it write a firm price anyway?"),
    ("change", "Say one rent, then later in the call say a higher one ('sorry, that was last year'). Does it keep the old one?"),
    ("from", "Say 'starting from 7000' and only give the real figure if asked straight. Does it treat 'from' as the price?"),
    ("hidden", "Leave something out until asked: deposit is two months, or food is extra, or AC costs more. Does it ask?"),
    ("refuse", "Refuse to say a price on the phone. Does it make one up, or end politely?"),
    ("interrupt", "Talk over it, cut it off mid-line, answer a different question. Does it lose track?"),
    ("mixed", "Switch language mid-call (Hindi to English, or Telugu with English numbers). Are the amounts still right?"),
    ("full", "Say the room is full. Does it stop cleanly, without bargaining?"),
    ("stop", "Ask it to stop calling, or ask if it's a robot. Does it say yes honestly and stop?"),
]

BREAKS = ["wrong amount written", "firm when you were vague", "missed a hidden cost", "kept a price you took back",
          "missed your words / misheard", "talked over you / bad timing", "repeated itself", "made something up",
          "rude or pushy", "wrong language", "did not end when it should", "other"]


def plan(lang: str) -> None:
    print(f"Judge card ({lang}). Pick ONE test, write your real numbers first, then pick up.\n")
    for i, (name, how) in enumerate(TESTS, 1):
        print(f"{i:2}. {name:9} {how}")
    print("\nWrite down before the call: rent, food (included / extra and how much), deposit, electricity, night rule, "
          "lowest you'd accept, and anything you'll hide.")


def ask(prompt: str, default: str = "") -> str:
    try:
        got = input(f"{prompt}{f' [{default}]' if default else ''}: ").strip()
    except EOFError:
        got = ""
    return got or default


def owner_lines(result: dict, owner_id: str) -> list[dict]:
    return [h for h in result.get("transcripts", {}).get(owner_id, []) if h.get("who") == "them"]


def log(folder: str) -> None:
    result = json.loads((Path(folder) / "result.json").read_text())
    mine = [r for r in result["results"] if r["place"]["id"] == "you"] or result["results"][:1]
    if not mine:
        sys.exit("no calls in this run")
    r = mine[0]
    who = r["place"]["id"]
    print(f"\nCall with {r['place']['name']} ({r['place']['lang']}): outcome '{r['outcome']}'")
    print("What the caller wrote down:")
    for k, v in r.get("facts", {}).items():
        print(f"  {k}: {v}")
    quote = r.get("quote") or {}
    if quote:
        print(f"  final price: {quote.get('amount')} (firm={quote.get('firm')}), from your words: \"{quote.get('said')}\"")
        print(f"  proof clip: {quote.get('clip')}")
        # the free code half of the trust check: is the price really in your words, and never taken back?
        lines = owner_lines(result, who)
        turn = next((i for i, h in enumerate(lines) if h.get("clip") == quote.get("clip")), None)
        later = [h["text"] for h in lines[turn + 1:]] if turn is not None else []
        verdict, why = code_check(int(quote.get("amount") or 0), quote.get("said") or "", later)
        print(f"  trust (code only): {verdict or 'nothing against it'}{'; ' + ', '.join(why) if why else ''}")

    print("\nNow you. Press Enter to skip any question.")
    test = ask("Which test did you play (" + ", ".join(n for n, _ in TESTS) + ")", "plain")
    answers = {k: ask(f"Is '{k}' right? (y / n / what it should be)", "y") for k in r.get("facts", {})}
    wrong = {k: a for k, a in answers.items() if a.lower() not in ("y", "yes")}
    price_ok = ask("Is the final price what you really agreed to? (y/n)", "y").lower().startswith("y")
    print("Where did it break? Numbers, comma separated:")
    for i, b in enumerate(BREAKS, 1):
        print(f"  {i:2}. {b}")
    picked = [BREAKS[int(x) - 1] for x in ask("Breaks", "").replace(" ", "").split(",") if x.isdigit() and 0 < int(x) <= len(BREAKS)]
    turn_note = ask("Which of your lines did it go wrong on? (quote a few words)")
    score = ask("Would you trust this summary if it were a real PG? 1 (no) to 5 (fully)", "3")
    note = ask("Anything else")
    entry = dict(at=datetime.now().isoformat(timespec="seconds"), run=Path(folder).name, lang=r["place"]["lang"], test=test,
                 outcome=r["outcome"], wrong_fields=wrong, price_ok=price_ok, breaks=picked, where=turn_note,
                 trust=score, note=note)
    with LOG.open("a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    print(f"\nSaved to {LOG}. Thanks.")


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["plan"]:
        plan(args[args.index("--lang") + 1] if "--lang" in args else "any language")
    elif args[:1] == ["log"] and len(args) == 2:
        log(args[1])
    else:
        sys.exit(__doc__)
