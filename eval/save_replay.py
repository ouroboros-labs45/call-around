"""Turn one recorded run into plain files the page can play without a server or a key.

  PYTHONPATH=. python eval/save_replay.py runs/<id> pg "25 December 2026"

Needs ffmpeg, but no key. Put corrected translations in runs/<id>/english.json, as {"clip name": "English"}: machine
translation gets lines wrong, so read every one against the original before publishing. An answer noted wrongly goes in
runs/<id>/answers.json, as {"place id": {"question label": "answer"}}. Say so in the README. The words heard never change.
"""
import json
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from caller.answer import answer, best_moment, last_reply, rank, shown_answers, shown_charges
from caller.board import Quote
from caller.brief import plan
from caller.examples import EXAMPLES

WEB = Path(__file__).parent.parent / "web"


def in_order(tape: list[dict], transcripts: dict) -> list[tuple[dict, dict]]:
    """Each spoken event with its transcript entry. Silence leaves a gap in e["n"], so the two are matched in order."""
    entries, pairs = {place: iter(lines) for place, lines in transcripts.items()}, []
    for e in tape:
        if e["type"] == "line":
            h = next(entries[e["place"]])
            assert (h["who"], h["text"]) == (e["who"], e["text"]), "the tape and the transcript differ"
            pairs.append((e, h))
    return pairs


def main(run: Path, name: str, recorded: str):
    example, result, tape = next(e for e in EXAMPLES if e.id == name), json.loads((run / "result.json").read_text()), json.loads((run / "tape.json").read_text())
    out = WEB / "replays" / name
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*"):
        old.unlink()
    for clip in run.glob("*.wav"):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", clip, "-map_metadata", "-1", "-fflags", "+bitexact", "-ac", "1", "-b:a", "40k", out / f"{clip.stem}.mp3"], check=True)

    english, fixed = (json.loads((run / f).read_text()) if (run / f).exists() else {} for f in ("english.json", "answers.json"))
    calls = []
    for r in result["results"]:
        lines = result["transcripts"][r["place"]["id"]]
        for n, h in enumerate(lines):
            h.setdefault("clip", f"{r['place']['id']}-{n + 1:02d}-{h['who']}.wav")
            if h["clip"] in english and h["who"] == "us":
                h["en"] = english[h["clip"]]
            if h["who"] == "them" and r["place"]["lang"] != "en-IN":
                h["en"] = english.get(h["clip"]) or h.get("en")
                assert h["en"], f"no English for {h['clip']}"
        r["other_charges"] = shown_charges(r["other_charges"])
        r["answers"] = shown_answers(example.brief, r["answers"] | fixed.get(r["place"]["id"], {}))
        if r["quote"]:
            r["quote"]["en"] = next((h.get("en") for h in lines if h.get("clip") == r["quote"]["clip"]), None)
        r["reply"] = last_reply(lines)
        calls.append(SimpleNamespace(history=lines, place=SimpleNamespace(**r["place"]), outcome=r["outcome"], facts=SimpleNamespace(available=r["available"], other_charges=r["other_charges"]),
                                     board=SimpleNamespace(quotes=[Quote(**q) for q in result["quotes"]])))
        r.pop("facts", None)
    rows = sorted(result["results"], key=rank)
    end = dict(type="done", place=None, results=rows, answer=answer(example.brief, rows), moment=best_moment(example.brief, calls), spent=result["spent"])

    events, entry = [], {id(e): h for e, h in in_order(tape, result["transcripts"])}
    for e in tape:
        if e["type"] == "facts":
            e["other_charges"] = shown_charges(e["other_charges"])
            e["answers"] |= {k: v for k, v in fixed.get(e["place"], {}).items() if k in e["answers"]}
        if e["type"] == "gloss":
            continue                     # added again below, so none is missing
        if e["type"] == "line":
            h = entry[id(e)]
            if e["who"] == "us" and e.get("en"):
                e["en"] = h["en"]
        events.append(e if e["type"] != "done" else dict(at=e["at"], **end))
        if e["type"] == "line" and e["who"] == "them":
            if h.get("en"):
                events.append(dict(at=e["at"], type="gloss", place=e["place"], n=e["n"], en=h["en"]))
    whole = dict(id=name, request=example.text, recorded=recorded, plan=plan(example.brief), places=[dict(id=p.place.id, name=p.place.name, lang=p.place.lang) for p in example.places], events=events)
    text = json.dumps(whole, ensure_ascii=False, separators=(",", ":"))
    text = re.sub(r"(?:/clips/[\w-]+/)?([\w-]+)\.wav", rf"replays/{name}/\1.mp3", text)
    (out / "replay.json").write_text(text)
    (WEB / "config.json").write_text(json.dumps(dict(live=False, examples=[dict(id=e.id, label=e.label, text=e.text, note=e.note, replay=(WEB / "replays" / e.id / "replay.json").exists()) for e in EXAMPLES]), ensure_ascii=False, indent=1) + "\n")
    print(end["answer"], end["moment"], [r["place"]["name"] for r in rows], sep="\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]), sys.argv[2], sys.argv[3])
