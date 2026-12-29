"""The public page: a recording and the app's screens, with no server, and nothing private in it."""
import importlib.util
import json
import re
import subprocess
import sys
import wave
from dataclasses import asdict
from pathlib import Path

import pytest

from caller.agent import Brief, Facts

ROOT = Path(__file__).parent.parent
LATEST = ROOT / "web" / "replays" / "latest"


def script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    found = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(found)
    return found


make, page = script("make_replay"), script("build_page")


@pytest.fixture
def site(tmp_path):
    page.build(tmp_path / "site")
    return tmp_path / "site"


def test_the_readme_matches_the_current_example_and_buttons():
    readme = (ROOT / "README.md").read_text()
    recording = json.loads((LATEST / "replay.json").read_text())
    count = len(recording["search"]["rounds"][0]["calls"])
    assert f"{count} practice calls" in readme
    for path in ("README.md", "web/index.html", "docs/phone.md", "app/app.js"):
        content = (ROOT / path).read_text()
        assert "It phones several places at the same time" in content
        assert "PG room" not in content
    for file, label in (("app.js", "Hear a recorded run"), ("roman.js", "Show in English letters")):
        assert label in (ROOT / "app" / file).read_text() and label in readme
    assert not re.search(r"pytest.*\d[\d,]* tests", readme)


def test_the_published_recording_has_nothing_private():
    data = json.loads((LATEST / "replay.json").read_text())
    assert make.problems(data) == []
    assert not data["search"]["details"].get("budget") and not data["search"]["details"].get("limit")
    assert all(c["kind"] == "practice" for c in data["search"]["rounds"][0]["calls"])
    raw = json.dumps(data)
    assert set(re.findall(r"replays/latest/([\w-]+\.mp3)", raw)) == {p.name for p in LATEST.glob("*.mp3")}


def test_the_recording_shows_the_point_soon():
    """A price that came down on one call is used on another, which comes down too."""
    data = json.loads((LATEST / "replay.json").read_text())
    s, calls = data["story"][0], {c["id"]: c for c in data["search"]["rounds"][0]["calls"]}
    assert s["amount"] < s["was"] and s["after"] < s["before"] and s["dropped"] < s["used"] < s["answered"] and s["used"] <= 40        # she asks her questions first, and bargains when there is a price to use
    assert any(x.get("rival") and x["rival"]["name"] == calls[s["from"]]["name"] for x in calls[s["to"]]["lines"])
    said = {(e["place"], e["line"]) for e in data["events"] if "line" in e}
    assert said == {(c, x["n"]) for c in calls for x in calls[c]["lines"]}


@pytest.mark.parametrize("leak", [dict(budget=7000), dict(plan=dict(limit=1)), dict(own_quote={}), dict(address="12 MG Road"), "/home/someone/x.wav", "write to someone@example.org", "ring 98480 12345", "नमस्ते", "నమస్తే", "sk_abc123", dict(search=dict(details=dict(who="me")))])
def test_what_is_private_is_noticed(leak):
    assert make.problems(leak if isinstance(leak, dict) else dict(a=[leak]))


def test_prices_and_numbers_of_lines_are_not_taken_for_phones():
    assert make.problems(dict(a=["₹6,500 a month", "deposit 15000", "10:30 PM to 6:30 AM"], n=9848012345)) == []


SECRETS = ("6543", "6,543", "7654", "7,654", "8765", "8,765", "Secret", "98480", "xyz-run", "abc-search", str(ROOT.parent))
NATIVE = "नमस्ते, 6200 में दे दूँगा।"


def saved(tmp_path, kind="practice"):
    """A finished search with everything in it that must not get out."""
    def line(n, who, text, **more):
        return dict(n=n, who=who, lang="en-IN", text=text, en=None, clip=None, rival=None, move=None, offer=None) | more

    def call(id, name, lines):
        return dict(id=id, name=name, lang="en-IN", language="Indian English", kind=kind, state="ended", outcome="price agreed", partial="", facts={}, lines=lines, seconds=9)

    def row(id, name, price):
        return dict(place=dict(id=id, name=name, lang="en-IN", phone="98480 12345"), kind=kind, outcome="price agreed", available=True, instead=None, amount=price, amount_text=f"₹{price:,} a month", first_amount=7000, first_text="₹7,000 a month", came_down=True,
                    total_text=f"₹{price:,} a month", covers=[], covers_text="", covers_all=True, clear=True, firm=True, suits=True, other_charges="none", answers={}, extra_text="", charges_clear=True, to_compare=price, news=True, usual=[], quote=dict(said="Secret"), trust=dict(reasons=["Secret"]))
    calls = {"p1": call("p1", "One", [line(0, "us", "Do you have a room?"), line(1, "them", "7000."), line(2, "them", NATIVE, lang="hi-IN", en="Hello, I can give it for 6200.")]),
             "p2": call("p2", "Two", [line(0, "them", "6500."), line(1, "us", "Another place says 6200.", rival=dict(name="One", amount_text="₹6,200 a month")), line(2, "them", "5800.")])}
    details = dict(want="PG room", place_type="PG", area="Ameerpet", when="from 5 January", per="month", ask_price=True, bargain=True, budget=6543, limit=7654, must=[], questions=[], kind="thing", about="I am Secretname", who="Secretname", basics=[dict(ask="What do you do?", answer="Secretjob")], own_quote=dict(amount=8765, text="from Secretshop"))
    brief = Brief(want="PG room", area="Ameerpet", budget=6543, limit=7654, per="month", place_type="PG", about="I am Secretname", who="Secretname", when="from 5 January")
    done = dict(id="xyz-run", target=6543, at=1.7e9, done=True, calls=calls, results=[row("p2", "Two", 5800), row("p1", "One", 6200)], quotes={}, facts={k: asdict(Facts(available=True, price=v)) for k, v in dict(p1=6200, p2=5800).items()})
    folder, run = tmp_path / "searches" / "abc-search", tmp_path / "runs" / "xyz-run"
    folder.mkdir(parents=True)
    run.mkdir(parents=True)
    (folder / "search.json").write_text(json.dumps(dict(id="abc-search", created=1.7e9, request="My name is Secretname, a room under 6543", details=details, brief=asdict(brief), left_out=[dict(label="Budget", text="6543", why="Secret")], practice=[], saved=[dict(name="Secretshop", phone="98480 12345")], rounds=[done], minds=dict(p1=["Secret"]))))
    fact = lambda at, place, n, price: dict(at=at, type="facts", place=place, n=n, available=True, amount=price, to_compare=price, first_amount=7000, target=6543)
    talk = lambda at, place, n: dict(at=at, type="line", place=place, n=n, text="Secret")
    tape = [dict(at=0, type="state", place=p, state="live") for p in calls] + [talk(1, "p1", 0), talk(2, "p1", 1), fact(2.1, "p1", 1, 7000), talk(2.2, "p2", 0), fact(2.3, "p2", 0, 6500), talk(3, "p1", 2), dict(at=3.2, type="gloss", place="p1", n=2, en="x"), fact(3.1, "p1", 2, 6200), talk(4, "p2", 1), talk(5, "p2", 2), fact(5.1, "p2", 2, 5800)] + [dict(at=6, type="state", place=p, state="ended", outcome="price agreed") for p in calls]
    (run / "tape.json").write_text(json.dumps(tape))
    return folder, run


def test_a_search_becomes_a_recording_without_its_secrets(tmp_path):
    folder, run = saved(tmp_path)
    before = (folder / "search.json").read_text()
    with wave.open(str(run / "p1-001-said.wav"), "wb") as w:
        w.setparams((1, 2, 8000, 0, "NONE", ""))
        w.writeframes(bytes(1600))
    data, sounds = make.fresh(folder, run, {NATIVE: "Namaste, 6200 mein de doonga."})
    assert make.problems(data) == []
    text = json.dumps(data, ensure_ascii=False)
    assert [x for x in SECRETS if x in text] == []
    assert data["story"] == [{"from": "p1", "to": "p2", "was": 7000, "amount": 6200, "dropped": 3.1, "used": 4, "before": 6500, "after": 5800, "answered": 5.1}]
    assert [name for _, name in sounds] == ["p1-01.mp3"]
    lines = data["search"]["rounds"][0]["calls"][0]["lines"]
    assert [x["clip"] for x in lines] == [None, "replays/latest/p1-01.mp3", None] and [x["who"] for x in lines] == ["us", "them", "them"]
    assert lines[2]["text"] == "Namaste, 6200 mein de doonga."
    assert (folder / "search.json").read_text() == before


@pytest.mark.parametrize("who, said, offer, refused", [("us", "Can you do ₹6,543?", None, True), ("us", "Up to 7654 is fine.", None, True), ("us", "Can you do it?", 6543, True), ("us", "It is for Secretname.", None, True), ("them", "So you are Secretname?", None, True), ("them", "6543 is my price.", None, False), ("us", "Can you do 5500?", 5500, False)])
def test_a_call_that_gives_away_the_target_or_the_user_is_refused(tmp_path, who, said, offer, refused):
    folder, run = saved(tmp_path)
    kept = json.loads((folder / "search.json").read_text())
    kept["rounds"][0]["calls"]["p1"]["lines"][0] |= dict(who=who, text=said, offer=offer)
    (folder / "search.json").write_text(json.dumps(kept))
    roman = {NATIVE: "Namaste, 6200 mein de doonga."}
    if refused:
        with pytest.raises(SystemExit, match="--checked"):
            make.fresh(folder, run, roman)
    assert make.fresh(folder, run, roman, checked=refused)[0]["story"]


def test_a_line_without_english_letters_stops_it(tmp_path):
    for roman in ({}, {NATIVE: "Namaste, 6300 mein de doonga."}):
        with pytest.raises(SystemExit, match="no English letters"):
            make.fresh(*saved(tmp_path / str(len(roman))), roman)


def test_a_call_with_a_real_person_is_never_published(tmp_path):
    with pytest.raises(SystemExit, match="real person"):
        make.fresh(*saved(tmp_path, "person"), {})


def test_the_page_asks_for_nothing_outside(site):
    """Everything it loads is its own. Links to the code and the video are only followed when pressed."""
    html = (site / "index.html").read_text()
    # Link previews need full addresses. The page itself never loads them.
    body = re.sub(r'<meta property="og:(?:url|image)" content="https://ouroboros-labs45\.github\.io/call-around/[\w.]*">', "", html)
    outside = set(re.findall(r"https?://[^\s\"'`<)]+", body))
    assert outside <= {"https://github.com/ouroboros-labs45/call-around", "https://ouroboros-labs45.github.io/call-around/demo.mp4"}
    assert not re.search(r"""(?:src|import|fetch)\s*[=(]\s*["'`]https?:""", html)
    for f in (site / "app").glob("*.*"):
        assert not re.search(r"""(?:src=|fetch\(|import\(|from |url\()\s*["'`]?https?://""", f.read_text()), f.name


def test_everything_the_page_uses_is_there(site):
    for f in (site / "app").glob("*.js"):
        for name in re.findall(r"""["']\./([\w-]+\.(?:js|json))["']""", f.read_text()):
            assert (site / "app" / name).exists(), f"{f.name} needs {name}"
    for name in re.findall(r"\$\{ROOT\}([\w./-]+)", (site / "index.html").read_text()) + re.findall(r'ROOT \+ "([\w.]+)"', (site / "index.html").read_text()):
        assert (site / "app" / name).exists(), name
    assert all(isinstance(w, str) for w in json.loads((site / "app" / "words.json").read_text()).values())
    assert not (site / "answer.html").exists() and not (site / "config.json").exists()
    assert sum(p.stat().st_size for p in site.rglob("*") if p.is_file() and p.name != "demo.mp4") < 1_500_000      # the video loads only when opened


def test_no_indian_script_on_the_page(site):
    assert not make.INDIC.search((site / "index.html").read_text())
    assert not make.INDIC.search((site / "replays/latest/replay.json").read_text())
    for f in (site / "app").glob("*.*"):
        if f.suffix in (".js", ".json", ".css"):
            assert not make.INDIC.search(f.read_text()), f.name


def test_the_page_works_under_a_subpath(site):
    """No root-absolute asset or data paths that break under a GitHub Pages sub-path."""
    html = (site / "index.html").read_text()
    assert not re.search(r"""(?:href|src|fetch\()\s*[=(]?\s*["'`]/(?:app|replays|api)/""", html)
    raw = (site / "replays/latest/replay.json").read_text()
    assert not re.search(r'"/(?:replays|clips|api)/', raw)


def test_the_page_says_it_is_a_recorded_practice_run(site):
    """Rule 3: clear disclaimer of recorded run, AI owners and made-up prices; nothing claiming live calls."""
    html = (site / "index.html").read_text()
    assert "A recorded run" in html
    assert "played by AI" in html and "made up" in html
    assert "live: false" in html
    assert not re.search(r"/home/|/Users/|/tmp/|localhost|SARVAM_API_KEY|api[_-]?key|\bsk_\w+|[\w.+-]+@[\w-]+\.\w+|\+91[\s-]?\d|(?<![\d,])[6-9]\d{4}[\s-]?\d{5}(?!\d)", html, re.I)


def test_swap_script_refuses_bad_recordings_and_keeps_existing_folder(tmp_path):
    """Rule 7: write() refuses rule 4/5 violations without clobbering an existing recording, and swaps cleanly when valid."""
    out = tmp_path / "latest"
    out.mkdir()
    (out / "old.mp3").write_bytes(b"old")
    (out / "replay.json").write_text('{"old":true}')
    for bad in (dict(search=dict(details=dict(budget=5000))), dict(need="call 98480 12345"), dict(need="नमस्ते")):
        with pytest.raises(SystemExit, match="Not written"):
            make.write(bad, [], out)
        assert (out / "old.mp3").exists() and json.loads((out / "replay.json").read_text()) == {"old": True}
    make.write(dict(need="PG room", search=dict(details={})), [], out)
    assert not (out / "old.mp3").exists()
    assert json.loads((out / "replay.json").read_text())["need"] == "PG room"


def test_swap_script_help_documents_the_command():
    out = subprocess.run([sys.executable, str(ROOT / "scripts" / "make_replay.py"), "--help"], capture_output=True, text=True, check=True).stdout
    assert "make_replay.py" in out and "web/replays/latest/" in out


def test_replay_notice_stays_separate_from_changing_prices(site):
    html = (site / "index.html").read_text()
    assert 'class: "notice small mute"' in html
    assert '"Recorded"' in html and "AI owners, made-up prices." in html
    assert 'querySelector(".mute.small")?.replaceWith(notice)' in html


def test_board_updates_prices_directly_without_rolling_intermediate_numbers(site):
    stage = (site / "app" / "stage.js").read_text()
    app = (site / "app" / "app.js").read_text()
    assert not re.search(r"\broll\(", stage) and not re.search(r"\brollTo\(", app)
    assert "rupees(value)" in stage and "c.facts?.to_compare" in stage
    assert "c.facts?.first_amount" in stage and "c.lines.at(-1)" in stage


def test_missing_clip_reports_an_error_instead_of_failing_silently(site):
    sound = (site / "app" / "sound.js").read_text()
    words = json.loads((site / "app" / "words.json").read_text())
    assert "can’t be played" in words["no_sound"] or "can't be played" in words["no_sound"]
    assert "sound.onerror = end" not in sound
    assert "sound.onerror = () => fail()" in sound
    assert 'toast(message("no_sound"))' in sound
