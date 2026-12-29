"""Turns one saved practice search into the recording on the public page (web/replays/latest/).

    python scripts/make_replay.py data/searches/ID --app http://localhost:8000

It needs the search folder and the run it belongs to (runs/ID, found by itself, or --runs FOLDER): the run holds the time of every event and the sound.
Nothing is sent anywhere, except that --app asks your own running app for lines in English letters. That uses Sarvam and costs a little.
Instead, or as well, --roman FILE takes them from a JSON file: {"the line in its own script": "the same in English letters"}.

Left out: your target, your limit, your own quote, what you wrote about yourself, phone numbers, real places you saved, what the owners were told, and all paths and ids.
A search where your caller names your target or limit, or a call repeats what you wrote about yourself, is refused unless you add --checked.
A search with a real person in it is refused: their voice and words are not ours to publish.
For sound, open the finished search in the app, read a call and press Play on its lines, and press "Listen to the answer" in English. Lines that were never spoken have no Play button on the page."""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
import unicodedata
import urllib.request
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from caller.lines import LANGUAGES                    # noqa: E402
from caller.search import Search                     # noqa: E402
from server import aloud, same_numbers, shown        # noqa: E402

OUT = ROOT / "web" / "replays" / "latest"
INDIC = re.compile("[\u0900-\u0dff]")
PRIVATE = {"budget", "limit", "target", "own_quote", "own_quote_note", "budget_text", "budget_for_all", "limit_text", "bargain_text", "request", "about", "basics", "shares", "saved", "phone", "address", "minds", "trust", "quote", "quotes", "link", "since", "created", "left_out"}      # keys that never reach the page's data
LEAKS = re.compile(r"/home/|/Users/|/tmp/|localhost|SARVAM|api[_-]?key|\bsk_\w+|[\w.+-]+@[\w-]+\.\w+|\+91[\s-]?\d|(?<![\d,])[6-9]\d{4}[\s-]?\d{5}(?!\d)", re.I)


def without(x):
    """The same without private keys, at any depth."""
    return {k: without(v) for k, v in x.items() if k not in PRIVATE} if isinstance(x, dict) else [without(v) for v in x] if isinstance(x, list) else x


def problems(data) -> list[str]:
    """What must not be on a public page. The page's test uses this too."""
    found = []

    def walk(x, at=""):
        if isinstance(x, dict):
            for k, v in x.items():
                found.extend([f"{at}/{k} is private"] if k in PRIVATE else [])
                walk(v, f"{at}/{k}")
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(v, f"{at}/{i}")
        elif isinstance(x, str):
            found.extend([f"{at} looks private: {x[:80]}"] if LEAKS.search(x) else [])
            found.extend([f"{at} is not in English letters: {x[:80]}"] if INDIC.search(x) else [])
    walk(data)
    return found + (["search/details/who is private"] if "who" in data.get("search", {}).get("details", {}) else [])


def told(data: dict, amounts: set[int], about: str) -> list[str]:
    """Lines where a call gives away what the user kept to themselves: their target or limit, unless an owner named that amount, or words from what they wrote about themselves."""
    figures = lambda t: {int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", t)}
    words = lambda t: {w for w in re.findall(r"[^\W\d_]{4,}", t.lower())}
    d = data["search"].get("details", {})
    own = words(about) - words(" ".join(str(d.get(k, "")) for k in ("want", "area", "when", "place_type"))) - {"they", "their", "them", "this", "that", "with", "from", "have", "want", "wants", "need", "needs", "will", "looking"}
    lines = [(c["name"], x, f"{x['text']} {x.get('en') or ''}") for c in data["search"]["rounds"][0]["calls"] for x in c["lines"]]
    owners = set().union(*(figures(t) for _, x, t in lines if x["who"] == "them"))
    found = [f"{name}, line {x['n']}, says your target or limit: {t.strip()[:120]}" for name, x, t in lines if x["who"] == "us" and (figures(t) | {x.get("offer")}) & (amounts - owners)]
    return found + [f"{name}, line {x['n']}, may say something about you: {t.strip()[:120]}" for name, x, t in lines if own & words(t)]


def native(x) -> set[str]:
    return set().union(*map(native, x.values() if isinstance(x, dict) else x)) if isinstance(x, (dict, list)) and x else {x} if isinstance(x, str) and INDIC.search(x) else set()


def letters(x, roman: dict):
    return {k: letters(v, roman) for k, v in x.items()} if isinstance(x, dict) else [letters(v, roman) for v in x] if isinstance(x, list) else roman.get(x, x) if isinstance(x, str) else x


def ask_app(address: str, texts: list[str]) -> dict:
    got = {}
    for t in texts:                 # one line at a time: the app takes only so much at once
        r = urllib.request.Request(address.rstrip("/") + "/api/roman", json.dumps(dict(texts=[t])).encode(), {"Content-Type": "application/json"})
        got[t] = json.load(urllib.request.urlopen(r, timeout=60))["roman"][0]
    return {k: v for k, v in got.items() if v}


def events(tape: list[dict], calls: dict) -> list[dict]:
    """When everything happened. The words themselves are in the calls; here is only the number of the line."""
    out, last = [], {}
    translated = {(e["place"], e["n"]) for e in tape if e["type"] == "gloss"}
    for e in tape:
        key, kind, n = e.get("place"), e["type"], e.get("n")
        if key not in calls:
            continue
        if kind == "state":
            out.append(dict(at=e["at"], place=key, state=e["state"]) | ({"outcome": e["outcome"]} if e.get("outcome") else {}))
        elif kind == "line":
            out.append(dict(at=e["at"], place=key, line=n) | ({"waits": 1} if (key, n) in translated else {}))
        elif kind == "gloss":
            out.append(dict(at=e["at"], place=key, english=n))
        elif kind == "language":
            out.append(dict(at=e["at"], place=key, lang=e["lang"], n=n))
        elif kind == "facts":
            facts = {k: e.get(k) for k in ("available", "amount", "to_compare", "first_amount")}
            if last.get(key) != facts:
                last[key] = facts
                out.append(dict(at=e["at"], place=key, n=n, facts=facts))
    return sorted(out, key=lambda e: e["at"])


def story(timed: list[dict], calls: dict) -> list[dict]:
    """The one thing to see: a price that came down on one call, was used on another, and brought that one down. Taken from the recording, or empty."""
    price, drops, found = {}, {}, []
    for e in timed:
        now = e.get("facts", {}).get("to_compare")
        if now:
            was = price.get(e["place"])
            if was and now < was:
                drops[e["place"], now] = (e["at"], was)
                for f in found:
                    if f["to"] == e["place"] and "after" not in f:
                        f |= dict(after=now, answered=e["at"])
            price[e["place"]] = now
        rival = "line" in e and next(x for x in calls[e["place"]]["lines"] if x["n"] == e["line"]).get("rival")
        if rival:
            amount = int(re.sub(r"\D", "", rival["amount_text"].split(" ")[0]))
            source = next((k for k, c in calls.items() if c["name"] == rival["name"]), None)
            if (source, amount) in drops:
                at, was = drops[source, amount]
                found.append({"from": source, "to": e["place"], "was": was, "amount": amount, "dropped": at, "used": e["at"], "before": price.get(e["place"])})
    return [f for f in found if "after" in f and f["after"] < f["before"]][:1]       # a call that only went back to its own price shows nothing


def fresh(folder: Path, run: Path, roman: dict, ask=None, checked=False) -> tuple[dict, list[tuple[Path, str]]]:
    """The recording, and the sounds that go with it."""
    s = Search.load(folder)
    if len(s.rounds) != 1:
        raise SystemExit("Pick a search that rang everyone once, with no second round.")
    if any(c["kind"] != "practice" for c in s.rounds[0]["calls"].values()):
        raise SystemExit("There is a real person in this search. Only practice searches can be published.")
    day, d = time.localtime(s.rounds[0]["at"]), s.details
    amounts = {round(x) for x in (s.brief.budget, s.brief.limit, d.get("budget"), d.get("limit")) if x}
    about = " ".join([s.brief.about or "", s.brief.who or "", d.get("about") or "", d.get("who") or "", *(str(b.get("answer") or "") for b in d.get("basics") or [])])
    s.brief = replace(s.brief, budget=None, limit=None)              # before the answer is written, so that no sentence compares with them
    s.details = {k: v for k, v in d.items() if k not in PRIVATE and k != "who"} | dict(budget=None, limit=None)
    s.id = "recorded"
    calls = {c["id"]: c for c in s.rounds[0]["calls"].values()}
    sounds = []
    for key, c in calls.items():
        for line in c["lines"]:
            wav = next((p for p in (run / Path(line["clip"]).name if line.get("clip") else None, run / f"{key}-{line['n']:03d}-said.wav") if p and p.exists()), None)
            line["clip"] = f"replays/latest/{key}-{line['n']:02d}.mp3" if wav else None
            sounds += [(wav, Path(line["clip"]).name)] if wav else []
    view = shown(s)
    heard = {(c["id"], line["n"]) for c in calls.values() for line in c["lines"] if line["clip"]}
    view["plan"] |= dict(opening={}, asks=[dict(label=a["label"], optional=a["optional"], text={"en-IN": a["text"]["en-IN"]}) for a in view["plan"]["asks"]])
    view["rounds"][0] |= dict(id="recorded", at=0)
    for p in (view.get("before") or {}).get("places", []):            # no Play button where there is no sound
        for t in p["tea"]:
            t["line"] = t.get("line") if t.get("line") and (t["line"]["place"], t["line"]["n"]) in heard else None
        for x in p["leaves"]:
            x["lines"] = [m for m in x.get("lines") or [] if (m["place"], m["n"]) in heard]
    timed = events(json.loads((run / "tape.json").read_text()), calls)
    need = d.get("want", "") + (f" in {d['area']}" if d.get("area") and d["area"].lower() not in d.get("want", "").lower() else "") + (f" {d['when']}" if d.get("when") else "") + (", with " + " and ".join(d["must"]) if d.get("must") else "")
    data = dict(recorded=f"{day.tm_mday} {time.strftime('%B %Y', day)}", need=need[:1].upper() + need[1:], asks=[q.label.lower() for q in s.brief.questions], languages={x["lang"]: LANGUAGES[x["lang"]] for c in calls.values() for x in [c, *c["lines"]]},
                seconds=round(timed[-1]["at"]), voiced=len(heard) == sum(len(c["lines"]) for c in calls.values()), story=story(timed, calls), events=timed, search=without(view))
    best = s.best()             # the answer read out in English, if it was played in the app. Its name holds its words, so one that spoke of your target is not found here
    row = best and next((r for r in s.results() if r["place"]["id"] == best["place"]), None)
    text = best and aloud(s.brief, best, row, row and s.rounds[0]["facts"].get(best["place"]), "en-IN")
    if text and (wav := run / f"answer-{hashlib.sha256(f'en-IN {text}'.encode()).hexdigest()[:16]}.wav").exists():
        data["aloud"] = "replays/latest/answer.mp3"
        sounds.append((wav, "answer.mp3"))
    texts = sorted(native(data))
    plain = {unicodedata.normalize("NFC", k): v for k, v in roman.items()}
    known = {t: plain[n] for t in texts if plain.get(n := unicodedata.normalize("NFC", t))}
    if ask and (missing := [t for t in texts if t not in known]):
        known |= ask(missing)
    if wrong := [t for t in texts if t not in known or INDIC.search(known[t]) or not same_numbers(t, known[t])]:
        raise SystemExit("These lines have no English letters yet, or a number in them changed. Give --app or --roman:\n" + json.dumps({t: known.get(t, "") for t in wrong}, ensure_ascii=False, indent=1))
    data = letters(data, known)
    if not checked and (bad := told(data, amounts, about)):
        raise SystemExit("Not written. Pick another search or, if you have read and heard these lines and they may be public, add --checked:\n" + "\n".join(bad))
    return data, sounds


def write(data: dict, sounds, out: Path) -> None:
    if bad := problems(data):
        raise SystemExit("Not written:\n" + "\n".join(bad))
    new = out.with_name(out.name + ".new")
    shutil.rmtree(new, ignore_errors=True)
    new.mkdir(parents=True)
    for wav, name in sounds:
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-map_metadata", "-1", "-ac", "1", "-b:a", "32k", str(new / name)], check=True)
    (new / "replay.json").write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")))
    shutil.rmtree(out, ignore_errors=True)
    new.rename(out)


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("search", type=Path, help="the folder of a saved search")
    p.add_argument("--runs", type=Path, help="where the runs are, if not found by itself")
    p.add_argument("--roman", type=Path, help="lines in English letters, as JSON")
    p.add_argument("--app", help="the address of your own running app, for lines that are not in --roman")
    p.add_argument("--checked", action="store_true", help="publish even though a call names your target or limit, or something about you: only after reading and hearing those lines")
    p.add_argument("--out", type=Path, default=OUT, help="where to write the recording (default: web/replays/latest)")
    a = p.parse_args()
    run_id = json.loads((a.search / "search.json").read_text())["rounds"][0]["id"]
    tried = [a.runs] if a.runs else [a.search.parent.parent / "runs", a.search.parent.parent.parent / "runs", ROOT / "runs"]
    run = next((r / run_id for r in tried if (r / run_id / "tape.json").exists()), None)
    if not run:
        raise SystemExit(f"No runs/{run_id}/tape.json found. Give --runs.")
    data, sounds = fresh(a.search, run, json.loads(a.roman.read_text()) if a.roman else {}, a.app and (lambda texts: ask_app(a.app, texts)), a.checked)
    write(data, sounds, a.out)
    size = sum(f.stat().st_size for f in a.out.iterdir())
    print(f"Written to {a.out}: {len(data['events'])} events in {data['seconds']} s, {len(sounds)} sounds, {size / 1024:.0f} KB.")
    if not data["story"]:
        print("Careful: no price that came down was used on another call and brought that one down. That is what the page is for. Pick another search.")
    else:
        t = data["story"][0]
        print(f"A price that came down is used on another call after {t['used']:.0f} s, and that call comes down after {t['answered']:.0f} s." + (" That is late: people should see it within 15 s." if t["used"] > 15 else ""))
    if not data["voiced"]:
        print("Some lines have no sound, so their Play button is left out.")


if __name__ == "__main__":
    main()
