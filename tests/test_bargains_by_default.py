"""She bargains unless the request itself is about not bargaining: one wrong "false" from the model would switch off every call."""
import asyncio
import json

import pytest

from caller.brief import draft
from tests.test_app import ASKED, DRAFT


class Says:
    def __init__(self, **change):
        self.got = DRAFT | change

    async def chat(self, *a, **k):
        return json.dumps(self.got)


def bargains(request, **change):
    return asyncio.run(draft(Says(**change), request))["bargain"]


@pytest.mark.parametrize("request_", [ASKED, "PG room in Ameerpet with food from 5 January, around 7500 a month. Ask about the deposit and night timing.",
                                      "अमीरपेट में PG room चाहिए, 7500 तक", "అమీర్‌పేట్‌లో PG room కావాలి, 7500 లోపు"])
def test_a_plain_request_is_bargained_whatever_the_model_says(request_):
    assert bargains(request_, bargain=False) is True


@pytest.mark.parametrize("request_", ["PG room in Ameerpet around 7500, don't bargain", "PG room, no negotiation please", "Just find out the price of a PG room",
                                      "PG room चाहिए, मोल भाव मत करना", "PG room కావాలి, బేరం వద్దు"])
def test_no_bargaining_when_they_ask_for_none(request_):
    assert bargains(request_, bargain=False) is False


def test_no_price_means_no_bargaining():
    assert bargains("Is the tailor in Kondapur open on Sunday?", ask_price=False, bargain=True) is False
