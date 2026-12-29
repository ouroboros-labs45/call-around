"""Navigation through the normal browser routes with the offline service."""
import pytest
from tests.test_app import ASKED, folders, web  # noqa: F401
from tests.test_place_picker import fake_page


@pytest.mark.parametrize("width,height", [(390, 844), (1280, 800)])
def test_shell(web, monkeypatch, tmp_path, width, height):
    import server

    monkeypatch.setattr(server.places, "DATA", tmp_path / "none.sqlite")        # the same with or without the real list on this computer
    search = web.post("/api/searches", json=dict(request=ASKED)).json()
    with fake_page(web, width, height) as page:
        page.goto("http://localhost:8000/watch")
        nav = page.get_by_role("navigation")
        nav.wait_for()
        assert not nav.get_by_text("Past searches").count()
        nav.get_by_text("Searches", exact=True).click()
        assert page.url.endswith("#/searches")
        page.reload()
        row = page.locator("#sheet .past li")
        assert "Kondapur" in row.inner_text()
        row.get_by_role("button").click()
        page.get_by_role("dialog").get_by_text("Delete", exact=True).click()
        page.locator("#sheet .history .main").wait_for()
        assert not web.get("/api/searches").json()
        nav.get_by_text("Places", exact=True).click()
        assert page.url.endswith("#/places")
        page.locator(".place-tools label", has_text="Name").wait_for()
        assert page.locator(".place-tools label", has_text="Phone number").is_visible()
        assert page.get_by_label("Name", exact=True).evaluate("el => parseFloat(getComputedStyle(el).borderTopWidth) >= 1 && getComputedStyle(el).borderRadius === '0px'")
        page.get_by_label("Name", exact=True).fill("My shop")
        page.get_by_label("Phone number").fill("9000000001")
        page.get_by_text("Add place", exact=True).click()
        page.reload()
        page.get_by_text("My shop").wait_for()
        page.get_by_text("Remove", exact=True).click()
        assert not page.get_by_text("My shop").count()
        page.go_back()
        page.get_by_role("heading", name="Searches", exact=True).wait_for()
        nav.get_by_text("New", exact=True).click()
        assert page.url.endswith("#/")
        assert page.locator("#work").evaluate("el => el.scrollWidth <= el.clientWidth")
        if width >= 900:
            page.get_by_text("Recorded run, AI owners").wait_for()
            assert page.locator(".preview").get_attribute("href") == "example/#/s/recorded"
        assert web.get("/api/searches/" + search["id"]).status_code == 404


def test_home_voice_controls_and_first_request(web, monkeypatch):
    import server

    with fake_page(web, 390, 844) as page:
        page.goto("http://localhost:8000/watch")
        page.locator(".preview-row").first.wait_for()
        assert page.get_by_text("Dictate in").is_visible()
        assert page.get_by_label("Go", exact=True).is_disabled()
        page.get_by_label("What do you need?").fill(ASKED)
        assert page.get_by_label("Go", exact=True).is_enabled()
        assert not page.get_by_role("navigation").is_visible()
        page.get_by_label("Go", exact=True).click()
        page.wait_for_url("**/watch#/s/*")
        page.go_back()
        page.get_by_text("Movers", exact=True).wait_for()
        assert page.locator(".try button:visible").count() == 6
        page.get_by_role("button", name="More ideas").click()
        assert page.locator(".try button:visible").count() == 12
        assert page.get_by_text("Room to rent").is_visible()
        assert page.get_by_label("What do you need?").get_attribute("placeholder").startswith("Movers")
        page.get_by_text("Movers", exact=True).click()
        assert page.get_by_label("What do you need?").input_value().startswith("Movers")
        assert page.get_by_label("Go", exact=True).evaluate("el => el === document.activeElement")
        assert page.url.endswith("/watch")
        monkeypatch.setattr(server, "live", lambda: False)
        page.reload()
        page.get_by_text("Calls are off.").wait_for()
        assert page.get_by_label("Language you will speak").is_disabled()
        assert page.get_by_label("Speak", exact=True).is_disabled()


def test_home_rotates_examples_only_with_motion(web):
    with fake_page(web, 390, 844) as page:
        page.clock.install()
        page.goto("http://localhost:8000/watch")
        box = page.get_by_label("What do you need?")
        box.wait_for()
        page.clock.fast_forward(7000)
        assert box.get_attribute("placeholder").startswith("Movers")
        page.emulate_media(reduced_motion="no-preference")
        page.clock.fast_forward(7000)
        assert box.get_attribute("placeholder").startswith("Cake")
        box.fill("A request")
        page.clock.fast_forward(7000)
        assert box.input_value() == "A request"
        assert box.get_attribute("placeholder").startswith("Cake")


def test_review_edits_and_practice_choices(web):
    search = web.post("/api/searches", json=dict(request=ASKED)).json()
    with fake_page(web, 390, 844) as page:
        page.goto("http://localhost:8000/watch#/s/" + search["id"])
        page.get_by_text("Call 5 practice owners").wait_for()
        choice_box = page.locator(".call-choice").bounding_box()
        summary_box = page.locator(".summary").bounding_box()
        go_box = page.locator("#go").bounding_box()
        assert summary_box["y"] < choice_box["y"]
        assert page.locator(".brief").get_by_text("Kondapur", exact=False).is_visible()
        assert page.locator("#action .practice-notice").is_visible()
        page.get_by_role("button", name="Edit", exact=True).click()
        assert choice_box["y"] + choice_box["height"] <= go_box["y"] + 8
        assert page.get_by_text("Your top price (kept private)").is_visible()
        assert not page.get_by_text("I already have a quote").is_visible()
        page.locator(".summary-more summary").click()
        assert page.locator(".summary-more").get_by_text("Add a question", exact=True).is_visible()
        assert page.locator(".summary-more").get_by_text("I already have a quote", exact=True).is_visible()
        assert page.locator(".summary-more").get_by_text("About you", exact=True).is_visible()
        page.locator(".summary-more summary").click()
        page.get_by_text("Where", exact=True).click()
        page.get_by_label("Area", exact=True).fill("Ameerpet")
        page.get_by_role("dialog").get_by_text("Done").click()
        page.locator(".brief").get_by_text("Ameerpet", exact=False).wait_for()
        page.get_by_text("Choose practice owners").click()
        page.locator(".people .switch").first.uncheck()
        assert page.get_by_text("Call 4 practice owners").is_enabled()
        assert page.locator("#go").bounding_box()["y"] >= page.locator("#work").bounding_box()["height"]
        page.get_by_text("Real places", exact=True).click()
        assert page.get_by_text("Choose who to call").is_disabled()
        page.get_by_text("Practice owners (AI, free to try)").click()
        assert page.get_by_text("Call 4 practice owners").is_enabled()


@pytest.mark.parametrize("width", [390, 1280])
def test_live_calls_show_real_progress_and_open_transcripts(web, width):
    import json

    search = web.post("/api/searches", json=dict(request=ASKED)).json()
    with fake_page(web, width, 844) as page:
        sockets = []
        page.route_web_socket("**/ws/searches/**", sockets.append)
        page.goto("http://localhost:8000/watch#/s/" + search["id"])
        page.get_by_text("Call 5 practice owners").click()
        rows = page.locator(".call-row")
        rows.first.wait_for()
        assert rows.count() == 5
        assert "null" not in rows.first.inner_text()
        assert "false" not in rows.first.inner_text()
        assert not page.get_by_role("navigation").is_visible()
        assert page.get_by_text("Stop all").is_visible()
        call = web.get("/api/searches/" + search["id"]).json()["rounds"][0]["calls"][1]
        call.update(state="live", facts=dict(first_amount=1500, to_compare=1300),
                    lines=[dict(who="them", text="మీరు ఏం చదువుతున్నారు? ఎక్కడ job చేస్తున్నారు?", en=None, n=1)])
        sockets[0].send(json.dumps(dict(type="call", call=call)))
        row = rows.nth(1)
        row.get_by_text("మీరు ఏం చదువుతున్నారు?").wait_for()
        assert "…" not in row.inner_text()
        call.update(state="live", facts=dict(first_amount=1500, to_compare=1300),
                    lines=[dict(who="us", text="Can you do it for less?", n=1, offer=1200)])
        sockets[0].send(json.dumps(dict(type="call", call=call)))
        row = rows.nth(1)
        row.get_by_text("Bargaining").wait_for()
        assert "₹1,500" in row.inner_text() and "₹1,300" in row.inner_text()
        assert "₹1,200" not in row.inner_text()
        assert "Lowest so far ₹1,300" in page.locator("#lead").text_content()
        assert row.evaluate("el => el.scrollHeight <= el.clientHeight + 1")
        source = web.get("/api/searches/" + search["id"]).json()["rounds"][0]["calls"][0]
        call["lines"].append(dict(who="us", text="Can you match this?", n=2,
                                  rival=dict(name=source["name"], amount_text="₹1,000")))
        sockets[0].send(json.dumps(dict(type="call", call=call)))
        page.get_by_text("₹1,000 at", exact=False).wait_for()
        assert rows.first.evaluate("el => el.classList.contains('quoted')")
        assert row.evaluate("el => el.classList.contains('quoted')")
        assert "₹1,000" not in row.inner_text()
        source.update(state="ended", outcome="not available",
                      lines=[dict(who="us", text="Thank you, bye.", n=1)])
        sockets[0].send(json.dumps(dict(type="call", call=source)))
        rows.first.get_by_text("No deal").wait_for()
        assert rows.first.locator(".latest").inner_text() == "AI Thank you, bye."
        assert not any(word in rows.first.inner_text() for word in ("false", "null", "undefined"))
        row.click()
        assert page.get_by_text("Listen", exact=True).is_visible()
        assert page.get_by_placeholder("Also ask…").is_visible()
        assert page.locator(".lines").get_by_text("Can you do it for less?").is_visible()
        if width < 800:
            assert "/call/" in page.url
            page.go_back()
            rows.first.wait_for()
        else:
            page.set_viewport_size(dict(width=1280, height=800))
            board_box = page.locator("#board").bounding_box()
            last_box = rows.nth(4).bounding_box()
            assert last_box["y"] + last_box["height"] <= board_box["y"] + board_box["height"] + 2
        assert rows.first.is_visible()


@pytest.mark.parametrize("real", [False, True])
def test_answer_keeps_the_full_name_and_only_real_offers_get_follow_up(web, real):
    from tests.test_answer_page import _pair

    search = _pair(web, dict(firm=False, outcome="price not fixed"))
    search.rounds[0]["results"][0]["answers"] = {"night timing": "back by 10 pm"}
    if real:
        result = search.rounds[0]["results"][0]
        result.update(kind="person")
        result["place"]["phone"] = "+919000000001"
        search.rounds[0]["calls"][result["place"]["id"]].update(kind="person")
    with fake_page(web, 390, 844) as page:
        page.goto("http://localhost:8000/watch#/s/" + search.id)
        page.get_by_text("All places", exact=True).wait_for()
        assert page.locator("#say.won").is_visible()
        assert page.locator(".winning-sign").evaluate("el => getComputedStyle(el).backgroundColor") == "rgb(255, 200, 0)"
        assert page.locator("#say.won .acts").is_visible()
        assert page.locator("#say h1").inner_text() == "Sri Sai PG"
        assert "First asked ₹8,500" in page.locator("#say").inner_text()
        assert page.get_by_text("Best answer", exact=True).is_visible()
        assert page.get_by_text("₹1,000 less than first asked").is_visible()
        assert page.locator(".price-bar").first.get_attribute("aria-label") == "First asked ₹8,500, last price ₹7,500"
        assert page.get_by_text("Send on WhatsApp").is_visible() == real
        assert page.get_by_text("Call them").is_visible() == real
        if not real:
            assert page.locator("#say .acts .main").inner_text().startswith("Find real places")
            assert page.locator("#say .acts").get_by_text("Share", exact=True).is_visible()
        else:
            assert page.locator("#say .acts .main").inner_text() == "Send on WhatsApp"
        rows = page.locator(".comparison .pick")
        assert rows.count() == 2
        assert "Night timing: back by 10 pm" in " ".join(rows.all_inner_texts())
        assert "Price not promised" in rows.nth(1).inner_text()
        for text in rows.all_inner_texts():
            for line in text.splitlines():
                if line.startswith("Includes "):
                    assert line[len("Includes "):] == line[len("Includes "):].lower()
        rows.first.click()
        page.get_by_text("Read the call").wait_for()
        page.reload()
        page.get_by_text("Read the call").click()
        page.get_by_role("dialog").wait_for()
        page.keyboard.press("Escape")
        page.go_back()
        page.get_by_text("More options").click()
        page.get_by_text("Listen to the answer").wait_for()


def test_practice_answer_in_public_mode_offers_real_places(web):
    from tests.test_answer_page import _pair

    search = _pair(web, dict(firm=False, outcome="price not fixed"))
    with fake_page(web, 1280, 800) as page:
        def status(route):
            data = web.get("/api/status").json()
            data["public"] = dict(searches_left=1, keep_hours=12, human=True)
            route.fulfill(json=data)

        page.route("**/api/status", status)
        page.goto("http://localhost:8000/watch#/s/" + search.id)
        page.locator("#say.won").wait_for()
        share_btn = page.locator("#say .acts .main")
        assert share_btn.inner_text().startswith("Find real places") and page.locator("#say .acts").get_by_text("Share").is_visible()
        assert share_btn.bounding_box()["width"] < page.locator("#say").bounding_box()["width"] * 0.5
        table = page.get_by_role("table", name="All places")
        assert table.locator("tbody tr").count() == 2
        assert table.locator(".best-row").get_by_text("₹7,500", exact=True).is_visible()
        table.get_by_role("button", name="Sri Sai PG").click()
        page.get_by_text("Read the call").wait_for()
        assert not page.locator("#say").is_visible()


def test_manifest_and_icons_are_served_on_the_app_only(web):
    import struct
    from starlette.testclient import TestClient
    import server

    manifest = web.get("/app/manifest.webmanifest")
    assert manifest.headers["content-type"] == "application/manifest+json"
    data = manifest.json()
    assert data["display"] == "standalone" and data["start_url"] == "/watch#/"
    assert web.get(data["start_url"].split("#")[0]).status_code == 200
    assert "manifest.webmanifest" in web.get("/watch").text
    with TestClient(server.door) as door:
        assert door.get("/app/manifest.webmanifest").status_code == 404
    purposes = set()
    for icon in data["icons"]:
        image = web.get("/app/" + icon["src"])
        assert image.headers["content-type"] == "image/png"
        assert struct.unpack(">II", image.content[16:24]) == tuple(map(int, icon["sizes"].split("x")))
        purposes.add(icon.get("purpose"))
    assert "maskable" in purposes


def test_recorded_page_can_play_and_reach_the_answer(web):
    with fake_page(web, 390, 844) as page:
        page.goto("http://localhost:8000/example/")
        page.get_by_text("It phones several places at the same time").wait_for()
        page.get_by_text("Watch it call").click()
        page.get_by_text("Skip to answer").click()
        page.get_by_text("That was a recorded run").wait_for()
        assert page.get_by_text("Watch again").is_visible()
        assert page.locator(".comparison .pick").count() > 0


def test_call_link_page_keeps_the_ai_and_recording_notice(web):
    from starlette.testclient import TestClient
    import server

    search = web.post("/api/searches", json=dict(request=ASKED)).json()
    url = "/api/searches/" + search["id"]
    web.put(url + "/details", json=search["details"])
    result = web.post(url + "/calls", json=dict(people=[dict(name="A shop", lang="en-IN")])).json()
    path = "/c/" + result["rounds"][0]["calls"][0]["link"].split("/c/")[1]
    with TestClient(server.door, base_url="http://localhost:8000") as door, fake_page(door, 360, 640) as page:
        page.goto("http://localhost:8000" + path)
        page.get_by_text("Take the call").wait_for()
        assert page.get_by_text("The caller is an AI, and the call is recorded.").is_visible()
        assert page.locator("#work").evaluate("el => el.scrollWidth <= el.clientWidth")


def test_game_opens_and_returns_home(web):
    with fake_page(web, 844, 390) as page:
        page.goto("http://localhost:8000/watch")
        page.get_by_role("button", name="More ideas").click()
        page.get_by_text("Play the owner").click()
        page.get_by_text("You be the owner").wait_for()
        assert page.locator("#work").evaluate("el => el.scrollWidth <= el.clientWidth")
        assert page.get_by_text("She’s an AI").is_visible()
        assert page.get_by_text("You rent out a room").is_visible()
        page.go_back()
        page.get_by_text("What do you need?").wait_for()


def test_short_questions_use_topic_names_and_wrap():
    import subprocess
    from pathlib import Path

    src = (Path(__file__).resolve().parent.parent / "app" / "request.js").read_text()
    fn = src[src.index("function shortQuestions"):src.index("\nexport function summary")]
    script = fn + '\nconsole.log(shortQuestions(["Do you charge a deposit?", "When can someone come and see it?", "What are the night timings?"]));'
    out = subprocess.run(["node", "--input-type=module"], input=script, capture_output=True, text=True, check=True).stdout.strip()
    assert out == "Deposit, visit time, night timings"


def test_places_work_on_the_public_service(web):
    with fake_page(web, 390, 844) as page:
        def status(route):
            data = web.get("/api/status").json()
            data["public"] = dict(searches_left=1, keep_hours=12, human=True)
            data["places"] = True
            route.fulfill(json=data)

        page.route("**/api/status", status)
        page.goto("http://localhost:8000/watch#/places")
        page.get_by_role("navigation").get_by_text("Places").wait_for()
        page.get_by_role("button", name="Find places").wait_for()
        page.goto("http://localhost:8000/watch")
        page.get_by_label("What do you need?").fill(ASKED)
        page.get_by_label("Go", exact=True).click()
        page.get_by_text("Real places", exact=True).click()
        page.get_by_text("Choose real shops").wait_for()
        assert page.get_by_role("button", name="Find places").is_visible()
        assert page.get_by_text("Phone calls aren’t connected here.", exact=False).is_visible()
        page.get_by_text("Add your own", exact=True).click()
        page.get_by_label("Name", exact=True).fill("My shop")
        page.get_by_label("Phone number").fill("9000000001")
        page.get_by_text("Add place", exact=True).click()
        page.get_by_text("See call options").click()
        page.get_by_text("Nothing was called").wait_for()
        page.get_by_text("Call them yourself").click()
        assert page.locator("dialog a[href='tel:+919000000001']").is_visible()


def test_failed_preparation_is_readable_above_the_action(web):
    search = web.post("/api/searches", json=dict(request=ASKED)).json()
    with fake_page(web, 390, 844) as page:
        def error(route):
            route.fulfill(status=422, json={"detail": "Check the request and try again."})

        page.route("**/details", error)
        page.goto("http://localhost:8000/watch#/s/" + search["id"])
        alert = page.get_by_text("Check the request and try again.")
        alert.wait_for()
        rect = alert.bounding_box()
        assert rect["y"] + rect["height"] <= page.locator("#go").bounding_box()["y"]
        assert page.locator("#go").is_disabled()
        page.unroute("**/details")
        page.get_by_text("Try again", exact=True).click()
        page.locator("#go:enabled").wait_for()


def test_calendar_uses_only_an_explicit_owner_slot(web):
    from tests.test_answer_page import told

    search, who = told(web, answers={"Visit time": "At 6 pm"})
    row = search.rounds[0]["results"][0]
    with fake_page(web, 390, 844) as page:
        page.goto("http://localhost:8000/watch#/s/" + search.id)
        page.get_by_text("All places", exact=True).wait_for()
        button = page.get_by_text("Add to calendar")
        assert not button.count()
        row["answers"]["Visit time"] = "On 5 January 2027 at 6:30 pm"
        page.reload()
        with page.expect_download() as download:
            button.click()
        data = download.value.path().read_text()
        assert "DTSTART:20270105T130000Z" in data
        assert "SUMMARY:Practice owner - Blue Door" in data
        assert "BEGIN:VEVENT" in data and "END:VCALENDAR" in data
        row["answers"]["Visit time"] = "Tomorrow at 6 pm"
        call = search.rounds[0]["calls"][who]
        call.update(since=1799107200, seconds=60)  # 5 January 2027, 5:30 am in India
        page.reload()
        with page.expect_download() as download:
            button.click()
        assert "DTSTART:20270106T123000Z" in download.value.path().read_text()
        call.update(seconds=86400)
        for ambiguous in ["Tomorrow at 6 pm", "5 January at 6 pm", "5 January 2027", "31 February 2027 at 6 pm",
                          "5 January 2027 around 6 pm", "5 January 2027 at 6 pm or 7 pm"]:
            row["answers"]["Visit time"] = ambiguous
            page.reload()
            page.get_by_text("All places", exact=True).wait_for()
            assert not button.count()


def test_calendar_offers_each_owners_time(web):
    from tests.test_answer_page import _pair

    search = _pair(web, dict(answers={"Visit time": "7 January 2027 at 4 pm"}))
    search.rounds[0]["results"][0]["answers"] = {"Visit time": "6 January 2027 at 4 pm"}
    for row, name in zip(search.rounds[0]["results"], ["Blue Door", "Neem Tree"]):
        row["place"]["name"] = name
        search.rounds[0]["calls"][row["place"]["id"]]["name"] = name
    with fake_page(web, 1280, 800) as page:
        page.goto("http://localhost:8000/watch#/s/" + search.id)
        page.get_by_text("Add to calendar").click()
        choices = page.get_by_role("dialog")
        with page.expect_download() as download:
            choices.get_by_text("Neem Tree").click()
        assert "DTSTART:20270107T103000Z" in download.value.path().read_text()
