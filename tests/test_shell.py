"""Navigation through the normal browser routes with the offline service."""
import pytest
from tests.test_app import ASKED, folders, web  # noqa: F401
from tests.test_place_picker import fake_page


@pytest.mark.parametrize("width,height", [(390, 844), (1280, 800)])
def test_shell(web, width, height):
    search = web.post("/api/searches", json=dict(request=ASKED)).json()
    with fake_page(web, width, height) as page:
        page.goto("http://localhost:8000/watch")
        nav = page.get_by_role("navigation")
        nav.wait_for()
        assert nav.get_by_text("Past searches").is_visible() == (width >= 900)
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
        page.get_by_label("Name", exact=True).fill("My shop")
        page.get_by_label("Phone number").fill("9000000001")
        page.get_by_text("Add", exact=True).click()
        page.reload()
        page.get_by_text("My shop").wait_for()
        page.get_by_text("Remove", exact=True).click()
        assert not page.get_by_text("My shop").count()
        page.go_back()
        page.get_by_role("heading", name="Searches", exact=True).wait_for()
        nav.get_by_text("New", exact=True).click()
        assert page.url.endswith("#/")
        assert page.locator("#work").evaluate("el => el.scrollWidth <= el.clientWidth")
        assert web.get("/api/searches/" + search["id"]).status_code == 404
