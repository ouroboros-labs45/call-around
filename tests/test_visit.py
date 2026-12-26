"""Something rented by the month ends with a time to see it, unless the user takes that question out."""
import asyncio
import json

import pytest

from caller.brief import draft, finish
from caller.lines import COME_AND_SEE
from tests.test_app import DRAFT, WORDS, Pretend


class Rent(Pretend):
    more = {}

    async def chat(self, messages, schema=None, **_):
        fields = (schema or {}).get("properties", {})
        if "refuse" in fields:
            return json.dumps(DRAFT | dict(want="PG room", kind="thing", place_type="PG", per="month", when="", must=[], questions=[], basics=[], budget=None) | self.more)
        if "want_in" in fields:
            n = len(json.loads(messages[-1]["content"])["questions"])
            return json.dumps(WORDS | dict(want_in=dict(hi="PG room", te="PG room"), when_in=dict(hi="", te=""), must=[], questions=[dict(kind="yes_no", label="Seen", hi="कब देखा जा सकता है?", te="ఎప్పుడు చూడాలి?")] * n))
        return await super().chat(messages, schema, **_)


def drafted(**more):
    client = Rent()
    client.more = more
    return client, asyncio.run(draft(client, "PG room in Kondapur"))


def test_a_room_is_seen_first_in_words_we_wrote():
    client, d = drafted()
    assert d["questions"] == [COME_AND_SEE["en-IN"]]
    q = asyncio.run(finish(client, d))[0].questions[0]
    assert (q.label, q.kind, q.ask) == ("Visit time", "text", COME_AND_SEE)
    assert not asyncio.run(finish(client, d | dict(questions=[])))[0].questions, "taken out by the user"


@pytest.mark.parametrize("more", [dict(kind="service"), dict(per="job"), dict(ask_price=False), dict(questions=["Can I visit the room today?"])])
def test_not_for_other_things_and_not_twice(more):
    assert COME_AND_SEE["en-IN"] not in drafted(**more)[1]["questions"]


@pytest.mark.parametrize("question", ["Can I see photos of the room?", "Can you show me the menu?", "Can I see the kitchen?", "Can I see the rules?", "Can I see the owner's ID?", "Is there a TV to see movies?", "Can you show me the WiFi speed?"])
def test_a_question_about_photos_does_not_replace_it(question):
    assert drafted(questions=[question])[1]["questions"] == [question, COME_AND_SEE["en-IN"]]
