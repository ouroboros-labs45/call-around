"""The app when it is open to everyone: who sees what, who may do how much, and what happens to it afterwards."""
import asyncio
import hashlib
import os
import re
import subprocess
import sys
import threading
import time

import pytest
from starlette.testclient import TestClient

import server
from caller import hunt as hunts
from caller import search as searches
from caller.search import Search
from caller.visitors import Visitors
from tests.test_app import ASKED, Pretend

HOST = "calls.example.org"


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


def crowd(tmp_path, **kw):
    clock = Clock()
    return Visitors(tmp_path / "v.db", now=clock, **kw), clock


def solve(q: dict) -> dict:
    n = 0
    while int.from_bytes(hashlib.sha256(f"{q['challenge']}:{n}".encode()).digest(), "big") >> (256 - q["bits"]):
        n += 1
    return dict(challenge=q["challenge"], answer=str(n))


def person(v, name="a"):
    who = v.session(name * 43)[0]
    v._do("insert or replace into humans values (?, ?)", who, v.now())
    return who


# ---- the rules ----

def test_a_cookie_is_kept_and_only_its_hash_is_stored(tmp_path):
    v, _ = crowd(tmp_path)
    who, cookie = v.session(None)
    assert v.session(cookie) == (who, None) and cookie not in who
    assert v.session("short")[1], "a made-up cookie gets a new one"
    v._do("insert into humans values (?, 0)", who)
    v.db.execute("pragma wal_checkpoint(full)")
    assert cookie.encode() not in (tmp_path / "v.db").read_bytes()


def test_one_ipv6_home_is_one_network(tmp_path):
    v, _ = crowd(tmp_path)
    assert v.network("2001:db8:1:2::1") == v.network("2001:db8:1:2:ffff::9") != v.network("2001:db8:1:3::1")
    assert v.network("::ffff:10.0.0.1") == v.network("10.0.0.1") != v.network("10.0.0.2")


def test_the_check_takes_work_and_is_only_for_one_visitor(tmp_path):
    v, clock = crowd(tmp_path)
    a, b = v.session("a" * 43)[0], v.session("b" * 43)[0]
    done = solve(v.question(a))
    assert not v.passed(b, **done) and not v.passed(a, done["challenge"], "no") and not v.passed(a, "1.x", "0")
    assert v.start(a, "r", "n", searches=1, rupees=1) == "human"
    assert v.passed(a, **done) and v.is_human(a)
    clock.t += 700
    assert not v.passed(a, **done), "an old one no longer counts"
    clock.t += 86400
    assert not v.is_human(a)


def test_three_searches_and_one_link_a_day_until_midnight_in_india(tmp_path):
    v, clock = crowd(tmp_path, visitor_rupees=100, daily_rupees=100)
    a = person(v)
    for n in range(3):
        assert v.start(a, f"r{n}", "n", searches=1, links=int(n == 0), rupees=4) is None
        v.finished(f"r{n}", 1)
    assert v.start(a, "r4", "n", searches=1, rupees=4) == "daily_searches" and v.start(a, "r5", "n", links=1, rupees=4) == "daily_links"
    assert v.usage(a)["searches_left"] == 0
    clock.t = v.usage(a)["resets_at"] + 1
    person(v)
    assert v.start(a, "r6", "n", searches=1, links=1, rupees=4) is None


def test_the_daily_money_is_held_first_and_settled_after(tmp_path):
    v, _ = crowd(tmp_path, daily_rupees=10, network_rupees=10)
    a, b, c = (person(v, x) for x in "abc")
    assert v.start(a, "1", "n", searches=1, rupees=4) is None and v.start(b, "2", "n", searches=1, rupees=4) is None
    assert v.start(c, "3", "n", searches=1, rupees=4) == "budget"
    v.finished("1", 1.5)
    v.finished("1", 99)                      # only once
    assert v.spent_today() == 5.5 and v.start(c, "3", "n", searches=1, rupees=4) is None


def test_many_at_the_same_moment_cannot_pass_the_limit(tmp_path):
    v, _ = crowd(tmp_path, daily_rupees=20, network_rupees=20, running_max=100)
    people, got = [person(v, x) for x in "abcdefghijklmnop"], []
    threads = [threading.Thread(target=lambda p=p, n=n: got.append(v.start(p, f"r{n}", "n", searches=1, rupees=4))) for n, p in enumerate(people)]
    [t.start() for t in threads], [t.join() for t in threads]
    assert got.count(None) == 5 and v.spent_today() == 20


def test_one_visitor_one_run_and_a_share_of_the_day(tmp_path):
    v, _ = crowd(tmp_path, visitor_rupees=9, running_max=2)
    a, b, c = (person(v, x) for x in "abc")
    assert v.start(a, "1", "n", searches=1, rupees=4) is None and v.start(a, "2", "n", searches=1, rupees=4) == "busy"
    assert v.start(a, "p", "n", prepares=1, rupees=.7) is None, "changing details goes on during calls"
    assert v.start(b, "3", "n", searches=1, rupees=4) is None and v.start(c, "4", "n", searches=1, rupees=4) == "busy"
    v.finished("1", 4), v.finished("p", .7)
    assert v.start(a, "5", "n", searches=1, rupees=5) == "share"


def test_calls_that_never_happened_do_not_count_but_money_does(tmp_path):
    v, _ = crowd(tmp_path)
    a = person(v)
    v.start(a, "1", "n", searches=1, links=1, rupees=4)
    v.finished("1", 0.2, refund=True)
    assert v.usage(a)["searches_left"] == 3 and v.usage(a)["links_left"] == 1 and v.spent_today() == 0.2


def test_a_new_cookie_does_not_help_past_the_network_limit(tmp_path):
    v, _ = crowd(tmp_path, network_searches_per_day=2, daily_rupees=100)
    for n, x in enumerate("ab"):
        assert v.start(person(v, x), f"{n}", "home", searches=1, rupees=1) is None
    assert v.start(person(v, "c"), "9", "home", searches=1, rupees=1) == "network" and v.start(person(v, "c"), "10", "other", searches=1, rupees=1) is None


def test_new_cookies_from_one_network_cannot_use_up_the_day(tmp_path):
    v, _ = crowd(tmp_path, daily_rupees=30)
    got = []
    for n, x in enumerate("abcdefgh"):
        for k in range(20):
            got.append(v.start(person(v, x), f"{n}-{k}", "home", prepares=1, rupees=.7))
            v.finished(f"{n}-{k}", .5)
    assert "network" in got and 14 < v.spent_today() <= 15
    assert v.start(person(v, "z"), "x", "home", searches=1, rupees=4) == "network" and v.start(person(v, "y"), "y", "other", searches=1, rupees=4) is None
    v.forget(person(v, "a"))
    assert v.start(person(v, "a"), "w", "home", prepares=1, rupees=.7) == "daily_prepares"
    assert v.start(person(v, "a"), "w", "home", rupees=.7) == "network", "deleting does not give the network a new share"


def test_after_a_restart_what_was_held_counts_as_spent(tmp_path):
    v, clock = crowd(tmp_path)
    a = person(v)
    v.start(a, "1", "n", searches=1, rupees=4)
    again = Visitors(tmp_path / "v.db", now=clock)
    again.recover()
    assert again.spent_today() == 4 and again.start(a, "2", "n", searches=1, rupees=4) is None, "and nobody stays busy"


def test_forgetting_keeps_todays_limits_until_midnight(tmp_path):
    v, clock = crowd(tmp_path)
    a = person(v)
    v.add(a, "s1")
    v.start(a, "1", "n", searches=1, links=1, rupees=4)
    v.finished("1", 2)
    v.start(a, "2", "n", prepares=1, rupees=.7)
    assert v.forget(a) == ["s1"] and not v.owns(a, "s1") and not v.is_human(a) and v.spent_today() == 2.7
    assert person(v) == a and not v.still(a, "2")
    assert v.start(a, "3", "n", links=1, rupees=4) == "daily_links"
    assert v._used(a) == dict(searches=1, links=1, prepares=1, rupees=2.7)
    v.finished("2", .1)
    assert v.spent_today() == 2.1
    v.forget(a)
    clock.t = v.usage(a)["resets_at"]
    v.sweep()
    assert v.usage(a)["links_left"] == 1
    v.db.execute("pragma wal_checkpoint(truncate)")
    assert a not in str(list(v.db.iterdump()))


def test_a_day_later_it_is_gone_and_the_off_switch_works_across_processes(tmp_path):
    v, clock = crowd(tmp_path)
    a = person(v)
    v.add(a, "old")
    clock.t += 23 * 3600
    v.add(a, "new")
    assert v.sweep() == []
    clock.t += 3601
    assert v.sweep() == ["old"] and v.owned(a) == ["new"]
    Visitors(tmp_path / "v.db", now=clock).set_enabled(False)
    assert not v.enabled() and v.start(a, "x", "n", searches=1, rupees=1) == "off"


# ---- the app ----

@pytest.fixture
def open_app(tmp_path, monkeypatch):
    monkeypatch.setattr(searches, "FOLDER", tmp_path / "searches")
    monkeypatch.setattr(hunts, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(server, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(server, "open_searches", {})
    monkeypatch.setattr(server, "PUBLIC", HOST)
    monkeypatch.setattr(server, "OURS", {HOST})
    monkeypatch.setattr(server, "visitors", Visitors(tmp_path / "v.db"))
    monkeypatch.setattr(server, "Sarvam", lambda **_: Pretend())
    monkeypatch.setattr(server, "Part", lambda whole, most: Pretend())
    monkeypatch.setenv("LIVE", "1")
    monkeypatch.setenv("SARVAM_API_KEY", "none")
    searches.links.clear()
    with TestClient(server.app, base_url=f"https://{HOST}") as first:
        yield first


def visitor(web, human=True, ip="1.1.1.1"):
    """Another browser."""
    new = TestClient(server.app, base_url=f"https://{HOST}", headers={"x-forwarded-for": f"6.6.6.6, {ip}"})
    new.portal = web.portal             # the same running app
    assert new.get("/").status_code == 200
    if human:
        assert new.post("/api/human", json=solve(new.get("/api/human").json())).status_code == 200
    return new


def prepared(web):
    s = web.post("/api/searches", json=dict(request=ASKED)).json()
    return web.put(f"/api/searches/{s['id']}/details", json=s["details"]).json()


def test_nothing_that_costs_money_before_the_check(open_app):
    web = visitor(open_app, human=False)
    r = web.post("/api/searches", json=dict(request=ASKED))
    assert r.status_code == 429 and r.json()["code"] == "human" and r.json()["example"] == "/example/"
    assert web.get("/example/").status_code == 200 and web.get("/api/searches").json() == []


def test_the_cookie_is_safe_and_comes_only_with_the_page(open_app):
    r = open_app.get("/")
    c = r.headers["set-cookie"]
    assert c.startswith("__Host-visit=") and all(x in c for x in ("Secure", "HttpOnly", "SameSite=Lax", "Path=/"))
    assert "set-cookie" not in open_app.get("/").headers
    bare = TestClient(server.app, base_url=f"https://{HOST}")
    assert "set-cookie" not in bare.get("/api/status").headers


def test_one_visitor_never_reaches_the_search_of_another(open_app, tmp_path):
    mine, other = visitor(open_app), visitor(open_app, ip="2.2.2.2")
    s = prepared(mine)
    key = s["id"]
    server.open_searches[key].rounds.append(dict(id="run1", target=None, at=0, done=True, calls={}, results=[], facts={}, quotes={}))
    (tmp_path / "runs/run1").mkdir(parents=True)
    (tmp_path / "runs/run1/a-01-us.wav").write_bytes(b"RIFF")
    assert mine.get(f"/api/searches/{key}").status_code == 200 and mine.get("/clips/run1/a-01-us.wav").status_code == 200
    assert [x["id"] for x in mine.get("/api/searches").json()] == [key] and other.get("/api/searches").json() == []
    assert other.get("/clips/run1/a-01-us.wav").status_code == 404
    tried = 0
    for route in server.app.routes:                       # every address that names a search, also ones added later
        if "{search_id}" in getattr(route, "path", "") and hasattr(route, "methods"):
            path = re.sub(r"\{(\w+)\}", lambda m: key if m[1] == "search_id" else "0", route.path)
            for method in route.methods - {"HEAD"}:
                body = dict(want="x", text="hello", practice=["p1"], target=5, places=["p1"], place=None, lang="hi-IN") if method != "GET" else None
                if route.path.endswith("/saved"):
                    body = dict(places=[])
                assert other.request(method, path, json=body).status_code == 404, (method, path)
                tried += 1
    assert tried >= 7
    with pytest.raises(Exception), other.websocket_connect(f"/ws/searches/{key}") as ws:
        ws.receive_json()
    assert mine.get(f"/api/searches/{key}").status_code == 200, "and nothing was deleted"


def run_calls(web, key, **body):
    r = web.post(f"/api/searches/{key}/calls", json=dict(practice=["p1"]) | body)
    if r.status_code == 200:
        server.open_searches[key].hunt.real_time = False
        for _ in range(200):
            if not server.open_searches[key].busy:
                break
            time.sleep(0.05)
        assert not server.open_searches[key].busy
        time.sleep(0.1)
    return r


def test_calls_are_counted_settled_and_stop_at_the_limit(open_app):
    web = visitor(open_app)
    assert web.get("/api/status").json()["public"]["searches_left"] == 3 and web.get("/api/status").json()["spent"] == 0
    for n in range(3):
        assert run_calls(web, prepared(web)["id"]).status_code == 200
        with server.visitors.lock:
            assert server.visitors._one("select count(*) from runs where spent is null") == 0, "what was held is settled"
    s = server.open_searches
    server.visitors._do("update runs set searches=1 where held>=4")     # the pretend Sarvam costs nothing, which would not count
    r = run_calls(web, prepared(web)["id"])
    assert r.status_code == 429 and r.json()["code"] == "daily_searches" and len(s) == 4


def test_a_link_counts_and_two_are_refused(open_app):
    web = visitor(open_app)
    key = prepared(web)["id"]
    people = [dict(name="A", lang="en-IN"), dict(name="B", lang="en-IN")]
    assert web.post(f"/api/searches/{key}/calls", json=dict(people=people)).json()["code"] == "daily_links"
    assert not server.open_searches[key].rounds
    assert web.post(f"/api/searches/{key}/calls", json=dict(practice=["p1"], spoken=True)).status_code == 422
    r = web.post(f"/api/searches/{key}/calls", json=dict(people=people[:1]))
    assert r.status_code == 200 and web.get("/api/status").json()["public"]["links_left"] == 0
    assert not r.json()["busy"] and r.json()["rounds"][0]["calls"][0]["state"] == "waiting"
    assert server.visitors._one("select count(*) from runs where spent is null") == 0
    assert server.visitors._one("select held from runs where links=1") == 0
    web.post(f"/api/searches/{key}/stop", json=dict(place=None))


def test_a_run_can_spend_only_what_was_held(open_app):
    from caller.sarvam import OverBudget, Part, Sarvam
    whole = Sarvam("none", max_rupees=100)
    a, b = Part(whole, 1.0), Part(whole, 1.0)
    a.spent += 0.75
    b.spent += 0.5
    assert whole.spent == 1.25 and a.spent == 0.75
    with pytest.raises(OverBudget):
        a._check(0.5)
    b._check(0.5)
    asyncio.run(whole.http.aclose())


def test_only_the_player_can_read_or_change_a_game(open_app, monkeypatch):
    monkeypatch.setattr(server, "games", {})
    player, other = visitor(open_app), visitor(open_app)
    key = player.post("/api/games").json()["id"]
    path = f"/api/games/{key}"
    folder = server.games[key].hunt.folder
    assert player.get(path).status_code == 200
    assert other.get(path).status_code == 404
    assert other.post(path, json=dict(words="hello")).status_code == 404
    assert other.post(path, json=dict(hang_up=True)).status_code == 404
    assert player.delete("/api/me").status_code == 200
    assert key not in server.games and not folder.exists()


def test_delete_everything_now(open_app, tmp_path):
    web = visitor(open_app)
    key = prepared(web)["id"]
    cookie = web.cookies[server.COOKIE]
    who = server.visitors.session(cookie)[0]
    server.visitors._do("update runs set links=1 where visitor=?", who)
    assert (tmp_path / "searches" / key).exists()
    r = web.delete("/api/me")
    assert r.status_code == 200 and web.cookies[server.COOKIE] == cookie
    assert web.get("/api/status").json()["public"]["links_left"] == 0
    assert not web.get("/api/status").json()["public"]["human"]
    assert not (tmp_path / "searches" / key).exists() and key not in server.open_searches


@pytest.mark.parametrize("step", ["create", "details"])
def test_what_was_still_being_worked_out_is_not_kept_after_deleting(open_app, tmp_path, monkeypatch, step):
    web = visitor(open_app)
    s = web.post("/api/searches", json=dict(request=ASKED)).json() if step == "details" else None
    name = "draft" if step == "create" else "finish"
    real, seen = getattr(server, name), []

    async def slow(*a, **k):
        got = await real(*a, **k)
        seen.append((await server.forget()).status_code)          # the same visitor, in another request
        return got
    monkeypatch.setattr(server, name, slow)
    r = web.post("/api/searches", json=dict(request=ASKED)) if step == "create" else web.put(f"/api/searches/{s['id']}/details", json=s["details"])
    assert seen == [200] and r.status_code == (409 if step == "create" else 404)
    assert not server.open_searches and not list((tmp_path / "searches").glob("*")) and server.visitors._one("select count(*) from owned") == 0


def test_off_means_off(open_app):
    web = visitor(open_app)
    key = prepared(web)["id"]
    server.visitors.set_enabled(False)
    assert web.post(f"/api/searches/{key}/calls", json=dict(practice=["p1"])).json()["code"] == "off"
    assert web.get(f"/api/searches/{key}").status_code == 200 and web.get("/api/status").json()["public"]["enabled"] is False


def test_off_stops_calls_that_are_going_on(open_app, tmp_path):
    web = visitor(open_app)
    key = prepared(web)["id"]
    assert web.post(f"/api/searches/{key}/calls", json=dict(practice=["p1"])).status_code == 200
    s = server.open_searches[key]
    assert s.busy
    Visitors(tmp_path / "v.db").set_enabled(False)          # as `python -m caller.visitors off` does, from another process
    for _ in range(100):
        if not s.busy:
            break
        time.sleep(0.05)
    assert not s.busy
    time.sleep(0.1)
    with server.visitors.lock:
        assert server.visitors._one("select count(*) from runs where spent is null") == 0


def test_the_switch_from_a_terminal(tmp_path):
    def run(*words):
        env = {k: v for k, v in os.environ.items() if k != "PUBLIC_HOST"} | dict(STATE_DIR=str(tmp_path), DAILY_RUPEES="30")
        return subprocess.run([sys.executable, "-m", "caller.visitors", *words], env=env, capture_output=True, text=True)
    assert run("status").stdout == "Calls are on. Today: ₹0.00 of ₹30.\n" and (tmp_path / "visitors.db").exists()
    assert run("off").stdout.startswith("Calls are off.") and run("status").stdout.startswith("Calls are off.")
    assert run("on").stdout.startswith("Calls are on.") and run().returncode and run("of").returncode


@pytest.mark.parametrize("trusted, headers, address", [
    ("", {"x-forwarded-for": "6.6.6.6", "cf-connecting-ip": "6.6.6.6"}, "testclient"),
    ("cf-connecting-ip", {"cf-connecting-ip": "1.1.1.1", "x-forwarded-for": "6.6.6.6"}, "1.1.1.1"),
    ("X-Forwarded-For", {"x-forwarded-for": "6.6.6.6, 1.1.1.1"}, "1.1.1.1"),
    ("cf-connecting-ip", {"x-forwarded-for": "6.6.6.6"}, "testclient"),
])
def test_an_address_in_a_header_counts_only_when_we_trust_that_header(open_app, monkeypatch, trusted, headers, address):
    monkeypatch.setenv("IP_HEADER", trusted)
    web = visitor(open_app)
    seen = []
    known = server.visitors.network
    monkeypatch.setattr(server.visitors, "network", lambda a: seen.append(a.strip()) or known(a))
    web.headers.pop("x-forwarded-for")
    web.get("/api/status", headers=headers)
    assert seen == [address]


def test_answers_are_marked_for_https_and_long_bodies_refused(open_app):
    web = visitor(open_app)
    r = web.get("/api/status")
    assert r.headers["strict-transport-security"] and r.headers["x-content-type-options"] == "nosniff" and r.headers["cache-control"] == "no-store"
    assert web.post("/api/searches", content=b"x" * 100_001, headers={"content-type": "application/json"}).status_code == 413
    assert web.get("/healthz").json() == dict(ok=True)


def test_a_call_link_still_needs_no_session(open_app):
    web = visitor(open_app)
    key = prepared(web)["id"]
    s = web.post(f"/api/searches/{key}/calls", json=dict(people=[dict(name="A", lang="en-IN")])).json()
    link = s["rounds"][0]["calls"][0]["link"]
    assert link.startswith(f"https://{HOST}/c/")
    guest = TestClient(server.front, base_url=f"https://{HOST}")
    guest.portal = open_app.portal
    assert guest.get(link.replace(f"https://{HOST}", "") + "/info").status_code == 200
    assert guest.get("/c/x/../../api/searches").json() == []
    web.post(f"/api/searches/{key}/stop", json=dict(place=None))


def test_at_home_nothing_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "open_searches", {"x": Search("x", {})})
    assert server.visitors is None and server.mine("x") and not server.mine("y")


def test_practice_and_link_started_together_hold_only_practice_up_front(open_app):
    web = visitor(open_app)
    key = prepared(web)["id"]
    r = web.post(f"/api/searches/{key}/calls", json=dict(practice=["p1"], people=[dict(name="A", lang="en-IN")]))
    assert r.status_code == 200
    assert server.visitors._one("select held from runs where links=1") == server.CALLS_HOLD
    web.post(f"/api/searches/{key}/stop", json=dict(place=None))
