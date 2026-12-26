"""What the page adds to a result: every must-have with what was said about it, the answer read out, and what a visitor sees when a limit is reached."""
import hashlib
import json
import re
import shutil
import subprocess

import pytest
import server
from caller import search as searches
from caller.aloud import SAY, aloud, must_haves
from caller.lines import LANGUAGES
from test_app import web, called                                      # noqa: F401
from test_visitors import open_app, prepared, visitor                 # noqa: F401


def told(web, amount=7200, state="included", firm=True, other="none", answers=None, first=9000):
    """A finished practice search with one price."""
    s, who = called(web)
    s.rounds[0]["calls"].pop("link1", None)
    ids = [i.id for i in s.brief.must_include]
    s.rounds[0]["facts"][who] = dict(covers={i: dict(state=state, cost=None, percent=None) for i in ids})
    s.rounds[0]["results"] = [dict(suits=True, place=dict(id=who, name="Blue Door", lang="hi-IN", phone=""), kind="practice", outcome="price agreed" if firm else "price not fixed", available=True, instead=None, amount=amount, amount_text=f"₹{amount} a month",
        first_amount=first, first_text="", came_down=True, covers=ids if state == "included" else [], covers_text="", covers_all=state == "included", clear=True, firm=firm, other_charges=other, answers=answers or {}, extra_text="", charges_clear=True, to_compare=amount, usual=[], went_up_from=None, news=True)]
    return s, who


def test_every_must_have_is_shown_with_what_was_said(web):
    s, who = told(web, state=None)
    row = web.get(f"/api/searches/{s.id}").json()["results"][0]
    assert [m["label"] for m in row["must"]] == [i.label for i in s.brief.must_include] and row["must"]
    assert all(m["state"] is None for m in row["must"]), "nothing said is not the same as not included"
    assert must_haves(s.brief, None)[0]["state"] is None


@pytest.mark.parametrize("lang", LANGUAGES)
def test_the_answer_aloud_has_only_what_is_in_the_result(web, lang):
    s, who = told(web)
    best, row, facts = s.best(), s.results()[0], s.rounds[0]["facts"][who]
    text = aloud(s.brief, best, row, facts, lang)
    assert "Blue Door" in text and "7,200" in text and text.endswith(SAY[lang]["practice"]) and "{" not in text
    assert set(re.findall(r"\d+(?:,\d+)*", text)) == {"7,200"}
    assert all(q.label.lower() in text for q in s.brief.questions), "what they did not answer is said"
    assert len(text) < 420                                             # about 20 seconds
    assert set(SAY[lang]) == set(SAY["en-IN"]) and all(sorted(re.findall(r"{\w+}", SAY[lang][k])) == sorted(re.findall(r"{\w+}", v)) for k, v in SAY["en-IN"].items())


def test_the_answer_aloud_never_promises_what_was_not_agreed(web):
    s, who = told(web, firm=False, state="none", other="maintenance ₹300")
    text = aloud(s.brief, s.best(), s.results()[0], s.rounds[0]["facts"][who], "en-IN")
    assert text.startswith("No one promised a price.") and "agreed" not in text and "Included" not in text and "Not in this price: " in text and "maintenance ₹300" in text
    assert aloud(s.brief, dict(title="None of them can do it.", kind="person", place=None), None, None, "en-IN") == "No one said yes this time."
    s.rounds[0]["results"][0] |= dict(amount=7000, to_compare=7300)
    text = aloud(s.brief, s.best(), s.results()[0], s.rounds[0]["facts"][who], "en-IN")
    assert "₹7,300" in text and "Extra charges are counted in it: maintenance ₹300." in text


def test_the_answer_is_spoken_once_and_goes_with_the_search(web, monkeypatch):
    said = []

    async def speak_all(self, text, lang, voice):
        said.append((lang, text))
        return bytes(640)
    monkeypatch.setattr(type(server.app.state.sarvam), "speak_all", speak_all, raising=False)
    monkeypatch.setattr(server, "RUNS", searches.hunts.RUNS)
    s, _ = told(web)
    url = f"/api/searches/{s.id}/aloud"
    first = web.post(url, json=dict(lang="hi-IN")).json()
    assert web.post(url, json=dict(lang="hi-IN")).json() == first and len(said) == 1
    assert web.post(url, json=dict(lang="te-IN")).json()["clip"] != first["clip"] and len(said) == 2
    assert web.get(first["clip"]).status_code == 200 and web.post(url, json=dict(lang="xx")).status_code == 422
    path = server.RUNS / first["clip"].removeprefix("/clips/")
    assert path.exists() and web.delete(f"/api/searches/{s.id}").status_code == 200 and not path.exists() and web.get(first["clip"]).status_code == 404


def test_there_is_nothing_to_read_out_before_a_result(web):
    made = web.post("/api/searches", json=dict(request="A PG room in Gachibowli with food")).json()
    assert web.post(f"/api/searches/{made['id']}/aloud", json=dict(lang="hi-IN")).status_code == 409


def test_on_a_server_the_answer_aloud_is_private_and_counted(open_app, monkeypatch):
    held, real = [], server.hold
    monkeypatch.setattr(server, "hold", lambda rupees, **k: held.append((rupees, k)) or real(rupees, **k))

    async def speak_all(self, text, lang, voice):
        return bytes(640)
    monkeypatch.setattr(type(server.app.state.sarvam), "speak_all", speak_all, raising=False)
    me, other = visitor(open_app), visitor(open_app, ip="2.2.2.2")
    s = server.open_searches[prepared(me)["id"]]
    s.rounds.append(dict(id="r9", target=None, at=0, done=True, results=[dict(place=dict(id="p1", name="A"), suits=True, outcome="they hung up", kind="practice", available=None, instead=None, clear=False, covers_all=False, firm=False, to_compare=None, other_charges=None, first_amount=None, first_text=None, amount=None, news=True)],
                         facts={}, quotes={}, calls=dict(p1=dict(id="p1", state="ended", kind="practice", lines=[], name="A", lang="hi-IN"))))
    url = f"/api/searches/{s.id}/aloud"
    assert other.post(url, json=dict(lang="hi-IN")).status_code == 404
    held.clear()
    assert me.post(url, json=dict(lang="hi-IN")).status_code == 200 and held == [(0.9, dict(prepares=0))]
    server.visitors.set_enabled(False)
    assert me.post(url, json=dict(lang="te-IN")).json()["code"] == "off"


def test_a_visitor_is_told_before_trying_and_never_about_keys(open_app, monkeypatch):
    me = visitor(open_app)
    now = me.get("/api/status").json()
    assert now["public"]["closed"] is None and now["live"] and now["key"] is None
    monkeypatch.setattr(server.visitors, "searches_per_day", 0)
    assert me.get("/api/status").json()["public"]["closed"] == dict(code="daily_searches", detail=server.SORRY["daily_searches"], example="/example/")
    server.visitors.set_enabled(False)
    now = me.get("/api/status").json()
    assert now["public"]["closed"]["code"] == "off" and now["live"] is False
    monkeypatch.delenv("SARVAM_API_KEY")
    monkeypatch.setenv("LIVE", "")
    server.visitors.set_enabled(True)
    now = me.get("/api/status").json()
    assert now["public"]["closed"]["code"] == "off" and now["key"] is None


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_the_browser_finds_an_answer_the_server_accepts(tmp_path):
    (tmp_path / "proof.mjs").write_text((server.APP / "proof.js").read_text())
    (tmp_path / "run.mjs").write_text("import { sha256, solve } from './proof.mjs';\n"
        "const hex = t => [...sha256(t)].map(x => (x >>> 0).toString(16).padStart(8, '0')).join('');\n"
        "console.log(JSON.stringify({ hashes: ['', 'abc', 'x'.repeat(55), 'x'.repeat(56), 'x'.repeat(200)].map(hex), answer: solve({ challenge: '1.abc', bits: 12 }) }));")
    got = json.loads(subprocess.run(["node", str(tmp_path / "run.mjs")], capture_output=True, text=True, check=True).stdout)
    assert got["hashes"] == [hashlib.sha256(t.encode()).hexdigest() for t in ("", "abc", "x" * 55, "x" * 56, "x" * 200)]
    assert int.from_bytes(hashlib.sha256(f"1.abc:{got['answer']}".encode()).digest(), "big") >> 244 == 0
