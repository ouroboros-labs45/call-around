"""The app asks for one until prices for several have had their own check (GROUP_DEALS). Most tests here ask for two blouses, so they run with it on;
tests/test_for_one.py is the app as it starts."""
import pytest

from caller import group


@pytest.fixture(autouse=True)
def groups_on(monkeypatch):
    monkeypatch.setattr(group, "ENABLED", True)
