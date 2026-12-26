"""Answering sooner must never change what is understood: work begun early counts only if the question stayed the same."""
import asyncio

import httpx
import pytest

from caller.sarvam import Part, Sarvam
from tests.test_calls import ALL, KNOWN, Fake, call, settled


class Slow(Fake):
    """Counts what it is asked. Each answer takes a moment."""

    def __init__(self, *notes, **kw):
        super().__init__(*notes, **kw)
        self.forms, self.asked_mood = [], []

    async def chat(self, messages, schema, **more):
        self.forms.append(messages[-1]["content"])
        got = await super().chat(messages, schema, **more)
        await asyncio.sleep(0.02)
        return got

    async def decide(self, state, questions):
        if "price" in questions:
            self.asked_mood.append(state["price in question"])
        await asyncio.sleep(0.01)
        return await super().decide(state, questions)


def slow(*notes):
    c = call(*notes)
    c.client = Slow(*notes)
    return c


FIRST = dict(available="yes", price=9000, item_1="included") | ALL


@pytest.mark.parametrize("early, asked", [(KNOWN, 1), (KNOWN + ".", 1), (KNOWN[:20], 2), (KNOWN + "?", 2)])
def test_notes_begun_early_are_used_only_for_the_same_words(early, asked):
    async def go():
        c = slow(*[FIRST] * asked)
        c.guess(early)
        await asyncio.sleep(0)
        say = await c.hear(KNOWN)
        await c.settle()
        assert len(c.client.forms) == asked and c.amount == 9000 and say.move not in ("again", "available") and not c.early and not c.unused
    asyncio.run(go())


def test_at_most_two_guesses_a_turn_and_none_after_the_end():
    async def go():
        c = slow(*[FIRST] * 9)
        for words in ("Yes", "Yes, 9000", "Yes, 9000 with", KNOWN):
            c.guess(words)
        assert len(c.early) == 2
        await c.hear(KNOWN)
        c.guess("No")
        assert len(c.early) == 1, "a new turn"
        c.outcome = "they hung up"
        c.guess("Nothing")
        assert len(c.early) == 1
        await c.settle()
    asyncio.run(go())


def test_how_sure_they_are_is_asked_about_the_price_as_it_is_now():
    async def go():
        c = slow(FIRST, dict(price=8500), {})
        await c.hear(KNOWN)
        await c.hear("Okay, 8500")
        assert c.client.asked_mood == [9000, 9000, 8500], "the early one was about 9000, so it was asked again"
        await c.hear("No, 8500")
        assert c.client.asked_mood[3:] == [8500], "once, and early"
        await c.settle()
    asyncio.run(go())


def test_an_early_answer_that_failed_is_asked_for_again():
    class Broken(Slow):
        async def chat(self, *a, **k):
            if not self.forms:
                self.forms.append("failed")
                raise RuntimeError("500")
            return await super().chat(*a, **k)

    async def go():
        c = slow()
        c.client = Broken(FIRST)
        c.guess(KNOWN)
        await c.hear(KNOWN)
        assert c.amount == 9000
    asyncio.run(go())


def test_a_line_is_made_and_paid_for_once_in_each_voice():
    made = []

    def answer(request):
        made.append(request.content)
        return httpx.Response(200, content=b"\x01\x02" * 9000)

    async def go():
        client = Sarvam("none", max_rupees=50)
        client.http = httpx.AsyncClient(base_url="https://x.test", transport=httpx.MockTransport(answer))
        first = await client.speak_all("ठीक है।", "hi-IN", "a")
        paid = client.spent
        assert await Part(client, 50).speak_all("ठीक है।", "hi-IN", "a") == first and client.spent == paid > 0 and len(made) == 1
        await client.speak_all("ठीक है।", "hi-IN", "b")
        assert len(made) == 2
        for n in range(100):
            await client.speak_all(f"line {n}", "en-IN", "a")
        assert len(client.made) <= 80
        await client.http.aclose()
    asyncio.run(go())
