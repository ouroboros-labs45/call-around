"""The shopkeeper game: you are the owner, she rings you and bargains, the same way as on a real call. All typed, nothing spoken."""

import asyncio
import secrets
import time
from dataclasses import replace

from caller.agent import Place
from caller.answer import row
from caller.examples import PG
from caller.hunt import Hunt

WAIT = 60.0              # seconds of silence from the player before the call ends
KEEP = 15 * 60           # a game is forgotten this long after it started
YOU = Place("you", "Your PG", "en-IN")
BRIEF = replace(PG.brief, questions=[], reason={}, who="", about="", limit=None)       # a short call: the price and what it covers
SHOWN = ("line", "gloss", "state", "facts")


class PlayerLine:
    """The other end of the call is the player, typing."""
    kind, knows_ai = "practice", True

    def __init__(self, place: Place):
        self.place, self.timing, self.hung_up = place, [], False
        self.inbox: asyncio.Queue = asyncio.Queue()

    async def connect(self) -> None:
        pass

    async def close(self) -> None:
        pass

    async def say(self, text: str) -> None:
        return None

    async def hear(self) -> tuple[str, None]:
        try:
            words = await asyncio.wait_for(self.inbox.get(), WAIT)
        except asyncio.TimeoutError:
            words = None
        if words is None:                    # hung up, or gone quiet
            self.hung_up = True
            return "Sorry, I have to go. Bye.", None
        return words, None


def verdict(first: int | None, got: int | None, agreed: bool) -> dict:
    """How the player did, in one dry line."""
    if not agreed or not first or not got:
        return dict(first=first, got=None, off=0, line="No deal. She’ll find another place.")
    off = max(0, first - got)
    line = "Told you." if off >= 0.15 * first else "Keep going." if off else "You held. Most don’t."
    return dict(first=first, got=got, off=off, line=line)


class Game:
    def __init__(self, client, real_time: bool = True):
        self.id, self.started = secrets.token_urlsafe(9), time.monotonic()
        self.hunt = Hunt(client, BRIEF, real_time=real_time)
        self.line = PlayerLine(YOU)
        self.hunt.lines[YOU.id] = (YOU, self.line)
        self.events: list[dict] = []
        self.end: dict | None = None
        self.hunt.watcher = self._seen
        self.task: asyncio.Task | None = None

    def _seen(self, event: dict) -> None:
        if event["type"] in SHOWN:
            keep = {k: v for k, v in event.items() if k in ("type", "n", "who", "text", "en", "state", "outcome", "amount_text", "first_text")}
            self.events.append(keep)

    def begin(self) -> None:
        self.task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        try:
            await self.hunt.run()
        finally:
            call = self.hunt.calls.get(YOU.id)
            r = row(call) if call else {}
            self.end = verdict(r.get("first_amount"), r.get("amount"), r.get("outcome") == "price agreed") | dict(outcome=r.get("outcome"))
            self.events.append(dict(type="end", **self.end))

    def say(self, words: str) -> None:
        if self.end is None:
            self.line.inbox.put_nowait(words.strip()[:300])

    def hang_up(self) -> None:
        if self.end is None:
            self.line.inbox.put_nowait(None)

    def since(self, after: int) -> dict:
        return dict(events=self.events[after:], next=len(self.events), over=self.end is not None)

    def old(self) -> bool:
        return time.monotonic() - self.started > KEEP
