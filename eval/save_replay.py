"""Turn one recorded run into plain files the page can play without a server or a key.

  PYTHONPATH=. python eval/save_replay.py runs/<id> pg "25 December 2026"

Needs ffmpeg. Lines that got no English translation during the call are translated now, for a few paise.
"""
import asyncio
import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from caller.agent import is_english
from caller.answer import answer, best_moment, rank, shown_answers
from caller.board import Quote
from caller.brief import plan
from caller.examples import EXAMPLES
from caller.sarvam import Sarvam

WEB = Path(__file__).parent.parent / "web"


async def translate(client, want: str, before: str, text: str) -> str:
    return (await client.chat([dict(role="system", content=f"Translate this line from a phone call about {want} into plain English, word for word where you can. A bed is a single bed, not a bedroom. Reply with the translation only. Just before it, the caller said: {before}"), dict(role="user", content=text)], temperature=0)).strip()


async def main(run: Path, name: str, recorded: str):
    example, result, tape = next(e for e in EXAMPLES if e.id == name), json.loads((run / "result.json").read_text()), json.loads((run / "tape.json").read_text())
    out = WEB / "replays" / name
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*"):
        old.unlink()
    for clip in run.glob("*.wav"):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", clip, "-map_metadata", "-1", "-fflags", "+bitexact", "-ac", "1", "-b:a", "40k", out / f"{clip.stem}.mp3"], check=True)

    client, calls = None, []
    for r in result["results"]:
        lines = result["transcripts"][r["place"]["id"]]
        for n, h in enumerate(lines):
            if h["who"] == "them" and r["place"]["lang"] != "en-IN" and not is_english(h.get("en")):
                client = client or Sarvam(max_rupees=1)
                h["en"] = await translate(client, example.brief.want, lines[n - 1].get("en", ""), h["text"])
            if h.get("en"):
                h["en"] = h["en"][0].upper() + h["en"][1:]
        r["answers"] = shown_answers(example.brief, r["answers"])
        if r["quote"]:
            r["quote"]["en"] = next((h.get("en") for h in lines if h.get("clip") == r["quote"]["clip"]), None)
        calls.append(SimpleNamespace(history=lines, place=SimpleNamespace(**r["place"]), outcome=r["outcome"], facts=SimpleNamespace(available=r["available"]),
                                     board=SimpleNamespace(quotes=[Quote(**q) for q in result["quotes"]])))
        r.pop("facts", None)
    rows = sorted(result["results"], key=rank)
    end = dict(type="done", place=None, results=rows, answer=answer(example.brief, rows), moment=best_moment(example.brief, calls), spent=result["spent"])

    events = []
    for e in tape:
        if e["type"] == "gloss":
            continue                     # added again below, so none is missing
        events.append(e if e["type"] != "done" else dict(at=e["at"], **end))
        if e["type"] == "line" and e["who"] == "them":
            h = [x for x in result["transcripts"][e["place"]] if x["who"] == "them"][(e["n"] - 1) // 2]
            if h.get("en"):
                events.append(dict(at=e["at"], type="gloss", place=e["place"], n=e["n"], en=h["en"]))
    whole = dict(id=name, request=example.text, recorded=recorded, plan=plan(example.brief), places=[dict(id=p.place.id, name=p.place.name, lang=p.place.lang) for p in example.places], events=events)
    text = json.dumps(whole, ensure_ascii=False, separators=(",", ":"))
    text = re.sub(r"(?:/clips/[\w-]+/)?([\w-]+)\.wav", rf"replays/{name}/\1.mp3", text)
    (out / "replay.json").write_text(text)
    (WEB / "config.json").write_text(json.dumps(dict(live=False, examples=[dict(id=e.id, label=e.label, text=e.text, note=e.note, replay=(WEB / "replays" / e.id / "replay.json").exists()) for e in EXAMPLES]), ensure_ascii=False, indent=1) + "\n")
    print(end["answer"], end["moment"], [r["place"]["name"] for r in rows], sep="\n")
    print(f"spent about ₹{client.spent if client else 0:.2f}")


asyncio.run(main(Path(sys.argv[1]), sys.argv[2], sys.argv[3]))
