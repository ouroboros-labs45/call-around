"""The shopkeeper game: the player is the owner, she bargains as on a real call, and the end says how much she took off."""
import asyncio
import shutil
import subprocess
from pathlib import Path

import pytest

from caller import game as games
from caller import hunt as hunts
from tests.test_calls import Fake

BASE = dict(available="yes", item_1="included", other_charges="none")


def fake(*prices):
    f = Fake(*[BASE | dict(price=p) for p in prices], *[BASE | dict(price=prices[-1])] * 20)
    f.spent = 0.0
    return f


async def play(g, *replies):
    g.begin()
    for words in replies:
        await asyncio.sleep(0.05)
        if g.end:
            break
        g.say(words)
    for _ in range(200):
        if g.end:
            break
        g.say("Okay, final.")
        await asyncio.sleep(0.02)
    return g.end


def test_she_bargains_and_the_end_says_what_she_took_off(tmp_path, monkeypatch):
    monkeypatch.setattr(hunts, "RUNS", tmp_path)
    g = games.Game(fake(9500, 8800, 8000), real_time=False)
    end = asyncio.run(play(g, "It's 9500, food included.", "Okay, 8800.", "Fine, 8000, final."))
    assert end["first"] == 9500 and end["got"] and end["got"] < 9500
    assert end["off"] == 9500 - end["got"]
    assert end["line"] in ("Told you.", "Keep going.")
    said = [e for e in g.events if e["type"] == "line"]
    assert said[0]["who"] == "us" and any(e["who"] == "them" for e in said)
    assert g.events[-1]["type"] == "end"


def test_hanging_up_is_no_deal(tmp_path, monkeypatch):
    monkeypatch.setattr(hunts, "RUNS", tmp_path)
    g = games.Game(fake(9500), real_time=False)

    async def run():
        g.begin()
        await asyncio.sleep(0.05)
        g.hang_up()
        for _ in range(100):
            if g.end:
                break
            await asyncio.sleep(0.02)
        return g.end

    end = asyncio.run(run())
    assert end["got"] is None and end["line"].startswith("No deal")


def test_verdict_lines():
    assert games.verdict(10000, 8000, True)["line"] == "Told you."
    assert games.verdict(10000, 9500, True)["line"] == "Keep going."
    assert games.verdict(10000, 10000, True)["line"] == "You held. Most don’t."
    assert games.verdict(10000, None, False)["off"] == 0


def test_only_what_the_page_needs_is_kept_and_old_games_go():
    g = games.Game.__new__(games.Game)
    g.events, g.end = [], None
    g._seen(dict(type="line", n=0, who="us", text="Hello", lang="en-IN", rival={"name": "x"}, offer=1))
    g._seen(dict(type="sound", data="..."))
    assert g.events == [dict(type="line", n=0, who="us", text="Hello")]
    g.started = 0
    assert g.old()


def test_the_routes_start_answer_and_read_a_game(tmp_path, monkeypatch):
    import time
    import server
    from starlette.testclient import TestClient
    monkeypatch.setattr(hunts, "RUNS", tmp_path)
    monkeypatch.setenv("LIVE", "1")
    monkeypatch.setenv("SARVAM_API_KEY", "none")
    class Client:
        def __new__(cls, **_):
            f = fake(9500, 8500)
            f.http = type("H", (), {"aclose": staticmethod(lambda: asyncio.sleep(0))})()
            return f
    monkeypatch.setattr(server, "Sarvam", Client)
    monkeypatch.setattr(server, "games", {})
    with TestClient(server.app, base_url="http://localhost:8000") as web:
        g = web.post("/api/games").json()
        for _ in range(50):
            seen = web.get(f"/api/games/{g['id']}").json()
            if any(e["type"] == "line" for e in seen["events"]):
                break
            time.sleep(0.05)
        assert seen["events"][0]["type"] in ("state", "line")
        assert web.post(f"/api/games/{g['id']}", json=dict(hang_up=True)).json() == dict(ok=True)
        for _ in range(100):
            seen = web.get(f"/api/games/{g['id']}", params=dict(after=0)).json()
            if seen["over"]:
                break
            time.sleep(0.05)
        assert seen["over"] and seen["events"][-1]["type"] == "end"
        assert web.get("/api/games/nope").status_code == 404


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_failed_reply_stays_in_the_box():
    script = """
    const h = (tag, props, ...kids) => ({...props, kids, focus() {}, append(k) { kids.push(k); }});
    const api = async path => {
      if (path === "games") return {id:"mine", events:[]};
      if (path === "games/mine") throw Error("lost connection");
      return {events:[]};
    };
    const requestAnimationFrame = () => {};
    """ + (Path("app/game.js").read_text().split("\n", 1)[1]) + """
    let page;
    const leave = game((words, body) => page = body[0], () => true);
    await Promise.resolve();
    const [,, lines, dock] = page.kids;
    const form = dock.kids[1], box = form.kids[0];
    box.value = "My price";
    form.onsubmit({preventDefault() {}});
    await Promise.resolve();
    leave();
    if (box.value !== "My price" || lines.kids.length) throw Error("shown as sent");
    if (page.kids[1].kids[0].textContent !== "lost connection") throw Error("no error shown");
    """
    subprocess.run(["node", "--input-type=module"], input=script, text=True, check=True)


def test_when_time_runs_out_her_best_price_counts_but_is_not_agreed():
    v = games.verdict(10000, 9000, False, timed_out=True)
    assert v["got"] == 9000 and v["off"] == 1000 and v["agreed"] is False and "not agreed" in v["line"]
    assert games.verdict(10000, 10000, False, timed_out=True)["got"] is None     # nothing came off: plain no deal
    assert games.verdict(10000, 9000, True)["agreed"] is True


def test_the_clock_starts_at_her_first_line_and_ends_the_call(monkeypatch):
    monkeypatch.setattr(games, "LIMIT", 0.05)
    line = games.PlayerLine(games.YOU)

    async def go():
        line.inbox.put_nowait("₹9,500 a month.")
        first = await line.hear()
        second = await line.hear()                 # nothing typed, the clock runs out
        return first, second
    first, second = asyncio.run(go())
    assert first[0] == "₹9,500 a month." and line.timed_out and line.hung_up and second[0].startswith("Sorry")


def test_she_caught_you_is_the_headline_moment():
    from caller.game import caught
    r = {"changed": [{"what": "Food", "before": "included", "after": "₹1,500 extra"}, {"what": "Price", "before": "₹9,500", "after": "₹11,000"}]}
    assert caught(r) == ["She caught you: food was included, then ₹1,500 extra.", "She caught you: the price was ₹9,500, then ₹11,000."]
    assert caught({}) == []


def test_score_is_on_the_full_monthly_total():
    """9,500 with food, then 8,800 + 1,500 for food: the total went up to 10,300, so nothing came off."""
    v = games.verdict(9500, 10300, True)
    assert (v["off"], v["got"], v["line"]) == (0, 10300, "You held. The total even went up.")
    assert games.verdict(9500, 8800, True)["off"] == 700


def test_she_walks_away_from_an_absurd_price(tmp_path, monkeypatch):
    monkeypatch.setattr(hunts, "RUNS", tmp_path)
    g = games.Game(fake(50000), real_time=False)
    end = asyncio.run(play(g, "It is 50000 a month, food included.", "Final 50000, not a rupee less."))
    assert end["walked"] is True and end["agreed"] is False and "walked" in end["line"]
