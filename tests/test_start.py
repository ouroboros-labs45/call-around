"""The app starts even when a saved search has lost its file."""
from fastapi.testclient import TestClient

import server
from caller import search as searches


def test_a_saved_search_without_its_file_does_not_stop_the_app(tmp_path, monkeypatch):
    (tmp_path / "searches" / "gone").mkdir(parents=True)
    monkeypatch.setattr(searches, "FOLDER", tmp_path / "searches")
    monkeypatch.setattr(searches, "stored", lambda: [tmp_path / "searches" / "gone"])
    monkeypatch.setattr(server, "open_searches", {})
    monkeypatch.setenv("LIVE", "0")
    with TestClient(server.app, base_url="http://localhost:8000") as web:
        assert web.get("/").status_code == 200
