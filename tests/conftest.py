"""The app asks for one until prices for several have had their own check (GROUP_DEALS), and the tests run it like that. The tests of prices for several switch it on."""
import pytest

from caller import group


@pytest.fixture
def groups_on(monkeypatch):
    monkeypatch.setattr(group, "ENABLED", True)
