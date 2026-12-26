"""The tough owners in voice: both sides speak (Bulbul) and the caller really transcribes the owner (Saaras).

  PYTHONPATH=. python eval/tough/voice.py OUT_DIR [--voices]

Writes into OUT_DIR, per call: <place>.mp3 (the whole call stitched with the real pauses), <place>.txt (what was said
and what was heard), and report.txt + report.json for all calls. --voices first makes caller voice samples.
Practice mode only: nothing rings a real phone.
"""
import asyncio
import json
import sys
import time
import wave
from pathlib import Path

import lameenc

import caller.hunt as hunt_mod
import caller.sarvam as sarvam_mod
from caller.examples import AC, PG
from caller.hunt import Hunt
from caller.money import numbers
from caller.sarvam import RATE, Sarvam
from eval.tough.score import practice_place, report, sameness, score_call

HERE = Path(__file__).parent

# a different voice for every owner, so the recordings are easy to tell apart
OWNER_VOICES = {
    "t-pg-saraswati": "roopa_hi_conversational", "t-pg-krishna": "srinath_te_customer",
    "t-pg-maruti": "ashutosh_hi_conversational", "t-pg-sunrise": "dev_en_conversational",
    "t-ac-cooltech": "amit_hi_conversational", "t-ac-sri-sai": "charan_te_companion",
    "t-ac-frosty": "deven_en_conversation", "t-ac-balaji": "mohit_hi_conversational",
}
# the caller: a mature, firm woman
CALLER = {"hi-IN": ("aparna_hi_customer", dict(pace=0.95, temperature=0.6)),
          "te-IN": ("kavitha_te_conversation", dict(pace=0.95)),
          "en-IN": ("sanchita_en_insurance", dict(pace=0.95))}
SAMPLE_LINES = ["ये ज़्यादा है। खाना, पानी और सफ़ाई, सब इसी में है ना?",
                "दूसरी जगह खाना मिलाकर ₹8,500 महीना बोला है। आप उससे कम कीजिए।",
                "तो खाना मिलाकर ₹7,200 महीना, पक्का ना?"]
SAMPLE_VOICES = [("aparna_hi_customer", 0.95), ("aparna_hi_customer", 1.1), ("ritu_hi_conversation", 0.95),
                 ("ritu_hi_conversation", 1.1), ("simran_enhi_customer", 1.05)]


def mp3(pcm: bytes) -> bytes:
    enc = lameenc.Encoder()
    enc.set_bit_rate(64)
    enc.set_in_sample_rate(RATE)
    enc.set_channels(1)
    enc.set_quality(2)
    return enc.encode(pcm) + enc.flush()


def silence(seconds: float) -> bytes:
    return bytes(int(max(0.0, seconds) * RATE) * 2)


def read_wav(path: Path) -> bytes:
    with wave.open(str(path)) as w:
        return w.readframes(w.getnframes())


async def samples(client: Sarvam, out: Path):
    """The same three lines in each candidate voice and pace, one MP3 per voice."""
    for voice, pace in SAMPLE_VOICES:
        parts = []
        for line in SAMPLE_LINES:
            body_style = dict(pace=pace)
            sarvam_mod.STYLE[voice] = body_style
            parts += [await client.speak_all(line, "hi-IN", voice), silence(0.8)]
        (out / f"caller-voice-{voice}-pace{pace}.mp3").write_bytes(mp3(b"".join(parts)))


def install_voices():
    hunt_mod.VOICES = {lang: v for lang, (v, _) in CALLER.items()}
    for v, style in CALLER.values():
        sarvam_mod.STYLE[v] = style


async def one_search(client: Sarvam, kind: str, places: list[dict], out: Path):
    example = PG if kind == "pg" else AC
    h = Hunt(client, example.brief)
    said: dict[str, list[dict]] = {}
    t0 = time.monotonic()
    original_play = hunt_mod.PracticeLine._play

    async def play(line, who, text, pcm):
        name = await original_play(line, who, text, pcm)
        said.setdefault(line.who.place.id, []).append(
            dict(who=who, text=text, clip=name, at=time.monotonic() - t0, seconds=len(pcm) / 2 / RATE))
        return name

    hunt_mod.PracticeLine._play = play
    try:
        for p in places:
            who = practice_place(p)
            who.voice = OWNER_VOICES[p["place"]["id"]]
            h.add_practice(who)
        await h.run()
    finally:
        hunt_mod.PracticeLine._play = original_play
    rows = []
    for p in places:
        pid = p["place"]["id"]
        call, line = h.calls.get(pid), h.lines[pid][1]
        lines = said.get(pid, [])
        heard = [x["text"] for x in (call.history if call else []) if x["who"] == "them"]
        theirs = [x for x in lines if x["who"] == "them"]
        misheard, gaps, waits = [], [], []
        for spoken, got in zip(theirs, heard):
            a, b = numbers(spoken["text"]), numbers(got)
            if a != b:
                misheard.append(dict(said=spoken["text"], heard=got, said_numbers=sorted(a), heard_numbers=sorted(b)))
        for prev, nxt in zip(lines, lines[1:]):
            pause = nxt["at"] - (prev["at"] + prev["seconds"])
            (waits if prev["who"] == "us" else gaps).append(round(pause, 2))
        # stitch: the real pause before each line, never below a quarter second
        audio = []
        for i, x in enumerate(lines):
            if i:
                audio.append(silence(max(0.25, x["at"] - (lines[i - 1]["at"] + lines[i - 1]["seconds"]))))
            audio.append(read_wav(h.folder / x["clip"]))
        (out / f"{pid}.mp3").write_bytes(mp3(b"".join(audio)))
        text = [f"{pid}  owner voice {OWNER_VOICES[pid]}  caller voice {hunt_mod.VOICES[p['place']['lang']]}", ""]
        for x in lines:
            text.append(("US    " if x["who"] == "us" else "THEM  ") + x["text"])
        text += ["", "What the caller heard from the owner:"] + [f"  {t}" for t in heard]
        (out / f"{pid}.txt").write_text("\n".join(text) + "\n")
        hung_up = bool(getattr(line, "hung_up", False))
        score = score_call(p, call.summary(), hung_up) if call else None
        rows.append(dict(place=pid, kind=kind, outcome=call.outcome if call else "no call", score=score, misheard=misheard, history=call.history if call else [],
                         owner_pause=waits, caller_pause=gaps, run=str(h.folder)))
    return rows


async def main(out: Path, with_samples: bool):
    out.mkdir(parents=True, exist_ok=True)
    client = Sarvam(max_rupees=40)
    if with_samples:
        await samples(client, out)
        print(f"voice samples done, spent about ₹{client.spent:.2f}", flush=True)
    install_voices()
    places = json.loads((HERE / "dev.json").read_text())["places"]
    rows = []
    for kind in ("pg", "ac"):
        rows += await one_search(client, kind, [p for p in places if p["kind"] == kind], out)
        print(f"{kind} done, spent about ₹{client.spent:.2f}", flush=True)
    same = {k: sameness([r["history"] for r in rows if r["kind"] == k]) for k in ("pg", "ac")}
    summary = report([r["score"] for r in rows if r["score"]], same)
    lines = [summary, ""]
    for r in rows:
        s = r["score"] or {}
        lines.append(f"{r['place']:16} {r['outcome']:22} gap {s.get('gap')}  false {s.get('false_price')}  hung up {s.get('hung_up')}"
                     f"  misheard {len(r['misheard'])}  owner pause {r['owner_pause']}  caller pause {r['caller_pause']}")
        for m in r["misheard"]:
            lines.append(f"    said {m['said_numbers']} heard {m['heard_numbers']}: {m['said']!r} -> {m['heard']!r}")
    lines.append(f"spent about ₹{client.spent:.2f}")
    (out / "report.txt").write_text("\n".join(lines) + "\n")
    (out / "report.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1, default=str))
    print("\n".join(lines))


if __name__ == "__main__":
    asyncio.run(main(Path(sys.argv[1]), "--voices" in sys.argv))
