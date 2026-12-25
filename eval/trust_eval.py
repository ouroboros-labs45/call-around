"""How well does caller/trust.py tell what the owner really said? Uses eval/trust_dev.jsonl.

  PYTHONPATH=. python eval/trust_eval.py            # asks Prism, saves eval/trust_last.json, prints counts
  PYTHONPATH=. python eval/trust_eval.py --saved    # recount from the saved answers, no Sarvam calls

Each line is asked twice: in the owner's language, and as an English gloss of the owner's words,
because Prism's own docs show lower confidence in Indian languages. A few lines are asked 5 times
over to see how much the probabilities drift between identical calls.
"""
import asyncio
import json
import sys
from collections import Counter
from pathlib import Path

from caller.sarvam import Sarvam
from caller.trust import NOT_SUPPORTED, NOT_SURE, SUPPORTED, code_check, decide, prism_question

HERE = Path(__file__).parent
THRESHOLDS = [0.5, 0.6, 0.7, 0.8, 0.9]
DRIFT_IDS, REPEATS = ["r04", "h04", "h05", "t02", "e06"], 5


def load() -> list[dict]:
    return [json.loads(line) for line in (HERE / "trust_dev.jsonl").open()]


async def ask(client, gate, item, words):
    state = {"caller asked": item["question"], "owner's words": words, "owner's later words": item["later"] or "none"}
    async with gate:
        answers = await client.decide(state, prism_question(item["claim"]))
    return answers["said"]["probabilities"]


async def collect() -> dict:
    client, gate, items = Sarvam(max_rupees=2), asyncio.Semaphore(4), load()
    out = {}

    async def one(item):
        code, why = code_check(item["value"], item["words"], item["later"], item["question"])
        row = dict(code=code, why=why)
        if code != "no":
            row["source"], row["gloss"] = await asyncio.gather(ask(client, gate, item, item["words"]), ask(client, gate, item, item["gloss"]))
        out[item["id"]] = row

    await asyncio.gather(*(one(i) for i in items))
    by_id = {i["id"]: i for i in items}
    drift = {}
    for k in DRIFT_IDS:
        drift[k] = await asyncio.gather(*(ask(client, gate, by_id[k], by_id[k]["words"]) for _ in range(REPEATS)))
    saved = dict(answers=out, drift=drift, spent=client.spent)
    (HERE / "trust_last.json").write_text(json.dumps(saved, ensure_ascii=False, indent=1))
    return saved


def verdict(row, mode, t):
    if row["code"] == "no":
        return NOT_SUPPORTED
    return decide(row[mode], row["code"], t)[0]


def count(items, answers, mode, t, keep=lambda i: True):
    c = Counter()
    for i in items:
        if not keep(i):
            continue
        v, truth = verdict(answers[i["id"]], mode, t), i["label"]
        c["n"] += 1
        c["decided"] += v != NOT_SURE
        c["right"] += v != NOT_SURE and v == truth
        c["false supported"] += v == SUPPORTED and truth != SUPPORTED     # the dangerous mistake
        c["false rejected"] += v == NOT_SUPPORTED and truth == SUPPORTED
    return c


def report(saved) -> str:
    items, a = load(), saved["answers"]
    lab = Counter(i["label"] for i in items)
    lines = [f"{len(items)} labelled lines ({sum(i['source'] == 'run' for i in items)} from a real run, the rest hand-written); "
             f"labels: {dict(lab)}. Code alone said 'not supported' to {sum(r['code'] == 'no' for r in a.values())} "
             f"and capped {sum(r['code'] == 'unsure' for r in a.values())} at 'not sure'.",
             "threshold | mode   | decided | right | false supported | false rejected"]
    for t in THRESHOLDS:
        for mode in ("source", "gloss"):
            c = count(items, a, mode, t)
            lines.append(f"{t:9} | {mode:6} | {c['decided']:2}/{c['n']}   | {c['right']:2}/{c['decided']:<2} | {c['false supported']:15} | {c['false rejected']}")
    lines.append(f"by language at {0.7} (source / gloss): decided, right, false supported")
    for lang in ("hi", "te", "en"):
        s, g = (count(items, a, m, 0.7, lambda i: i["lang"] == lang) for m in ("source", "gloss"))
        lines.append(f"  {lang}: {s['decided']}/{s['n']}, {s['right']}, {s['false supported']}  /  {g['decided']}/{g['n']}, {g['right']}, {g['false supported']}")
    lines.append(f"drift over {REPEATS} identical calls (yes probability, min to max):")
    for k, runs in saved["drift"].items():
        ys = [r["yes"] for r in runs]
        lines.append(f"  {k}: {min(ys):.3f} to {max(ys):.3f} (spread {max(ys) - min(ys):.3f})")
    lines.append(f"spent about ₹{saved['spent']:.3f}")
    return "\n".join(lines)


if __name__ == "__main__":
    data = json.loads((HERE / "trust_last.json").read_text()) if "--saved" in sys.argv else asyncio.run(collect())
    print(report(data))
