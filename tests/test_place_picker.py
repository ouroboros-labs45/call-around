"""Exercise the real picker and HTTP routes with fake speech and a recording phone stub."""
import os
from contextlib import contextmanager
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
import server
from tests.test_app import ASKED, folders, web  # noqa: F401
from tests.test_places import place, save


@contextmanager
def fake_page(web, width, height):
    browser = pytest.importorskip("playwright.sync_api")

    def serve(route):
        req = route.request
        target = urlsplit(req.url)
        if target.netloc != "localhost:8000":
            return route.abort()
        response = web.request(req.method, target.path + "?" + target.query, content=req.post_data_buffer,
                               headers={"content-type": "application/json"})
        route.fulfill(status=response.status_code, body=response.content, content_type=response.headers.get("content-type"))

    with browser.sync_playwright() as pw:
        executable = os.getenv("PICKER_CHROMIUM")
        if not Path(executable or pw.chromium.executable_path).exists():
            pytest.skip("Chromium is not installed")
        chrome = pw.chromium.launch(executable_path=executable)
        page = chrome.new_page(viewport=dict(width=width, height=height), reduced_motion="reduce", has_touch=width < 900)
        page.set_default_timeout(4000)
        page.route("**/*", serve)
        page.route_web_socket("**/ws/searches/**", lambda socket: None)
        yield page
        chrome.close()


@pytest.mark.parametrize("width", [390, 1280])
@pytest.mark.parametrize("phone", [False, True])
def test_picker(web, monkeypatch, tmp_path, width, phone):
    path = tmp_path / "places.sqlite"
    save([place(1, "Old Tailors", "tailor", confidence=0.5, phone="+919000000001"),
          place(2, "Desk Tailors", "tailor"), *[place(i, "Shop", "shop") for i in range(3, 6)]], path)
    monkeypatch.setattr(server.places, "DATA", path)
    monkeypatch.setattr(server, "phone_settings", lambda: SimpleNamespace(slots=2, per_call=18) if phone else None)
    calls = []
    monkeypatch.setattr(server.phone, "start", lambda s, client, people, config: calls.append(people))
    search = web.post("/api/searches", json=dict(request=ASKED)).json()
    url = "/api/searches/" + search["id"]
    web.put(url + "/saved", json=dict(places=[dict(name="Saved", phone="+919000000002")]))
    web.put(url + "/details", json=search["details"])

    with fake_page(web, width, 850) as page:
        page.goto("http://localhost:8000/watch#/s/" + search["id"])
        page.get_by_text("Real places", exact=True).click()
        box = page.locator(".call-choice")
        assert box.get_by_label("Kind of place").input_value() == "tailor"
        assert box.get_by_label("Area").input_value() == "Kondapur"
        find = box.get_by_text("Find places", exact=True)
        find.click()
        box.get_by_text("where Kondapur is", exact=False).wait_for()
        box.get_by_label("Area").fill("Ameerpet")
        box.get_by_label("Kind of place").fill("tailors")
        find.click()
        box.get_by_text("may be out of date").wait_for()
        assert "Overture Maps" in box.inner_text() and "about " in box.inner_text()
        assert "your request" in box.inner_text() and "on the call" in box.inner_text()
        assert box.evaluate("el => el.scrollWidth <= el.clientWidth")
        box.get_by_text("Add your own", exact=True).click()
        box.get_by_label("Name", exact=True).fill("Mine")
        box.get_by_label("Phone number").fill("90000 00003")
        box.get_by_text("Add place", exact=True).click()
        assert box.get_by_label("Select Mine").is_checked()         # typed in by hand, so already chosen, and in view
        assert box.get_by_label("Select Mine").evaluate("el => { const r = el.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; }")
        box.get_by_label("Select Mine").uncheck()
        box.get_by_text("Paste several lines").click()
        box.get_by_label("Your own numbers").fill("One 9000000004\nTwo 9000000005\nBad 12345678")
        box.get_by_text("Read the numbers").click()
        box.get_by_text("Could not read").wait_for()
        assert box.get_by_label("Select Two").is_visible()
        box.get_by_label("Select Saved").check()
        box.get_by_label("Select Old Tailors").check()
        box.get_by_label("Language for all").select_option("hi-IN")
        box.get_by_label("Language for Saved").select_option("te-IN")
        assert not calls and not web.get(url).json()["rounds"]
        assert box.get_by_label("Language for Old Tailors").input_value() == "hi-IN"
        assert len(web.get(url).json()["saved"]) == 1
        if phone:
            assert box.get_by_label("Select Mine").is_disabled()
            assert box.get_by_label("Ring Desk Tailors").get_attribute("href").startswith("tel:")
            assert "Landline" in box.inner_text()
            page.get_by_text("Call 2 numbers", exact=True).click()
            confirm = page.get_by_role("dialog", name="Call these places?")
            confirm.get_by_text("Up to ₹36").wait_for()
            assert not calls
            with page.expect_response(lambda res: res.url.endswith("/phone")) as response:
                confirm.get_by_text("Call now").click()
            assert response.value.ok and [p.lang for p in calls[0]] == ["te-IN", "hi-IN"]
        else:
            box.get_by_label("Select Mine").check()
            box.get_by_label("Select One").check()
            assert box.get_by_label("Select Two").is_disabled()
            page.get_by_text("See call options").click()
            dialog = page.get_by_role("dialog")
            dialog.get_by_text("Nothing was called").wait_for()
            assert not web.get(url).json()["rounds"]
            dialog.get_by_text("Call them yourself").click()
            assert dialog.locator("a[href^='tel:']").count() == 4
            assert dialog.locator("ol li").count()
            with page.expect_response(lambda res: res.url.endswith("/calls")) as response:
                dialog.get_by_text("Send a call link instead").click()
            assert response.value.ok
            body = response.value.request.post_data_json
            assert not body["practice"] and [p["lang"] for p in body["people"]] == ["te-IN", "hi-IN", "hi-IN", "hi-IN"]
        if not phone:
            monkeypatch.setattr(server.places, "DATA", tmp_path / "missing.sqlite")
            page.goto("http://localhost:8000/watch")
            page.get_by_label("What do you need?").fill(ASKED)
            page.get_by_label("Go", exact=True).click()
            page.get_by_text("Real places", exact=True).click()
            box.get_by_text("Add the shops you want called.").wait_for()
            assert not box.get_by_text("Hyderabad list").count()
            assert not find.count()
            box.get_by_label("Name", exact=True).fill("Another")
            box.get_by_label("Phone number").fill("9000000006")
            box.get_by_text("Add place", exact=True).click()
            assert box.get_by_label("Select Another").is_checked()
            page.get_by_text("See call options").click()
            page.get_by_text("Try it with practice owners").click()
            page.get_by_text("Practice owners are AI.", exact=False).wait_for()
            assert page.get_by_text("Call 5 practice owners").is_enabled()
