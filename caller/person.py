"""A real person taking one of the calls in their browser, on their own phone or computer."""
import asyncio
import json
import re
import time
import wave
from pathlib import Path

from starlette.websockets import WebSocketDisconnect

from .agent import STOP, Place
from .lines import VOICES
from .sarvam import RATE, LostLine, OverBudget
from .sounds import FILLER, NO, alike, after_ours, echo_of, tokens

CLOSED = (RuntimeError, WebSocketDisconnect, OSError)      # what sending to a page that is gone can raise
PICK_UP = 15 * 60        # seconds the link waits for someone
COME_BACK = 25           # seconds a dropped connection may take to return
LONGEST = 10 * 60        # a call cannot run longer than this, whatever happens
QUIET = 12               # seconds without an answer before we ask again
REPEAT = 4               # the same, when all we heard was our own line
TRAIL = 0.6              # how long after our line its last words may still be on their way back
YES = re.compile(r"yes|yeah|yep|ok|okay|sure|haan?|ha|han|ji|हाँ|हां|हा|जी|ठीक|पक्का|అవును|సరే|ఖాయం", re.I)
PAUSE = 0.35             # after a sentence, how long we wait to see if they go on


def save_wav(path: Path, pcm: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
        w.writeframes(pcm)


class PersonLine:
    kind = "person"

    def __init__(self, hunt, place: Place):
        self.hunt, self.place = hunt, place
        self.taken, self.seat = False, None  # one person per call, on one page
        self.knows_ai = False                # their page showed, above its button, that an AI is calling and it is recorded
        self.trouble: Exception | None = None
        self.answered = asyncio.Event()
        self.here = asyncio.Event()          # connected right now
        self.gone = asyncio.Event()          # not coming back
        self.why_gone = "They hung up"
        self.finals: asyncio.Queue[tuple[str, bool]] = asyncio.Queue()      # what they said, and if our own voice may be in it
        self.mixed = False                   # the same for the whole of their last turn
        self.interrupted = asyncio.Event()
        self.speaking = self.over = self.talking = False
        self.saying = ""                     # our line, to tell its echo in their microphone from their own words
        self.ends_at = 0.0
        self.over_us = False                 # what we are hearing now began while we were still talking
        self.said_from = self.said_to = 0.0  # when our last line was playing, in seconds of their microphone
        self.unsure = False                  # we heard only our own words: them repeating us, or their loudspeaker
        self.recording = bytearray()
        self.fed = 0                         # bytes sent so far: word times count from the start of the call
        self.before = 0                      # bytes sent before the current transcription link
        self.heard_words: list[dict] = []
        self.timing: list[dict] = []
        self.turn = 0
        self.socket = None
        self.waiting: asyncio.TimerHandle | None = None      # until a dropped connection counts as gone
        self.cutoff: asyncio.TimerHandle | None = None       # the end of the longest call

    async def connect(self) -> None:
        stops = [asyncio.create_task(self.answered.wait()), asyncio.create_task(self.gone.wait())]
        try:
            await asyncio.wait(stops, timeout=PICK_UP, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for stop in stops:
                stop.cancel()
        if self.gone.is_set():
            raise ConnectionError(self.why_gone)
        if not self.answered.is_set():
            self.over = True
            raise ConnectionError("Nobody picked up")
        self.cutoff = asyncio.get_running_loop().call_later(LONGEST, self._leave, "The call reached its time limit")

    def decline(self) -> None:
        if not self.answered.is_set():
            self._leave("They declined the call")

    def hang_up(self, seat: str) -> None:
        """From the page that took the call, also when its connection is down."""
        if self.taken and seat == self.seat:
            self._leave("They hung up")

    def _leave(self, why: str) -> None:
        if not self.gone.is_set():
            self.why_gone = why
            self.gone.set()
            self.finals.put_nowait(("", False))
            if self.socket:                  # nothing more is listened to, or paid for
                closing = asyncio.ensure_future(self._shut(self.socket))
                closing.add_done_callback(lambda _: None)

    async def _shut(self, socket) -> None:
        try:
            await socket.send_text(json.dumps(dict(type="ended")))
            await socket.close()
        except CLOSED:
            pass

    async def serve(self, socket) -> None:
        """Runs for as long as the person's page is connected. After a dropped connection the same page comes back here."""
        if self.over or self.gone.is_set():
            return await self._shut(socket)
        if self.waiting:
            self.waiting.cancel()
        old, self.socket = self.socket, socket
        if old:
            try:
                await old.close()
            except CLOSED:
                pass
        hung_up = False
        try:
            async with self.hunt.client.listen(self.place.lang) as ear:
                self.before, self.talking = self.fed, False
                self.here.set()
                self.answered.set()
                reader = asyncio.create_task(self._read(ear))
                try:
                    while not self.over and not self.gone.is_set() and self.socket is socket:       # once the call ends, stop listening (and paying)
                        if reader.done():
                            reader.result()
                            raise LostLine("Sarvam transcription stopped early")
                        message = await socket.receive()
                        if message["type"] == "websocket.disconnect" or self.gone.is_set():
                            break
                        if pcm := message.get("bytes"):
                            self.recording += pcm
                            self.fed += len(pcm)
                            await ear.feed(pcm)
                        elif message.get("text") == "hangup":
                            hung_up = True
                            break
                finally:
                    reader.cancel()
        except (OverBudget, LostLine) as error:
            self.trouble = error
        finally:
            if self.socket is socket:        # not when a newer connection has taken over
                self.socket = None
                self.here.clear()
                if hung_up or self.over or self.trouble:
                    self._leave("They hung up")
                else:
                    self.waiting = asyncio.get_running_loop().call_later(COME_BACK, self._leave, "The connection dropped")

    def _new_words(self, text: str) -> int:
        """How many words are not our own line coming back through their microphone."""
        ours = tokens(self.saying)
        return sum(not any(alike(w, o) for o in ours) for w in tokens(text))

    def _only_ours(self, text: str) -> bool:
        """A long echo, perhaps heard twice after a lost connection, with one word misheard. A yes, a no, a number
        or "stop" is theirs, and so is anything after the last word of our line, also that word again: "no other charge, no?" "No"."""
        words = tokens(text)
        others = [w for w in words if not any(alike(w, o) for o in tokens(self.saying))]
        return len(words) >= 8 * max(1, len(others)) and alike(words[-1], tokens(self.saying)[-1]) and not alike(words[-1], words[-2]) and not any(NO.fullmatch(w) or YES.fullmatch(w) or any(c.isdigit() for c in w) for w in others) and not STOP.search(text)

    def _heard(self, text: str, over_us: bool) -> tuple[str, bool]:
        """What they said, without our whole line if that came back first, and whether our own voice may still be in it. Empty if every word was our own line coming back."""
        theirs = after_ours(text, self.saying)
        if theirs != text and echo_of(theirs, self.saying) != "all":
            return theirs, False
        echo = echo_of(text, self.saying)
        if echo == "all" and over_us or over_us and self._only_ours(text):
            self.unsure = True
            return "", False
        return text, echo != "none" and over_us or echo == "all" and len(tokens(text)) > 3

    def _during_ours(self, words: list[dict]) -> bool:
        return any(w["start"] < self.said_to + 0.1 and w["end"] > self.said_from for w in words)

    async def _read(self, ear) -> None:
        shift = self.before / 2 / RATE
        async for event in ear.events():
            text = "" if self.over else event.get("text", "").strip()
            if event["event"] == "transcript.partial" and text:
                if self.speaking or time.monotonic() < self.ends_at + TRAIL and not self.talking:
                    self.over_us = True
                    if self._new_words(text) < max(2, len(tokens(text)) / 4):       # a long echo always has a word or two misheard
                        continue
                self.talking = True
                self.hunt.tell("partial", self.place.id, text=text)
                if self.speaking:
                    self.interrupted.set()
            elif event["event"] == "transcript.final":
                words = [{**w, "start": w["start"] + shift, "end": w["end"] + shift} for w in event.get("words") or []]
                over_us = self.over_us or self.speaking or self._during_ours(words)
                self.talking = self.over_us = False
                said, mixed = self._heard(text, over_us)
                if not tokens(said) or over_us and all(FILLER.fullmatch(w) or any(alike(w, o) for o in tokens(self.saying)) for w in tokens(said)) and self.speaking and not self.interrupted.is_set():
                    continue                 # our own voice, or a "hmm" while we were talking
                if said and len(words) == len(text.split()):
                    words = words[len(words) - len(said.split()):]
                self.heard_words += words
                self.finals.put_nowait((said, mixed))

    async def _back(self) -> None:
        """Wait for them to be connected, or raise."""
        while not self.here.is_set() and not self.gone.is_set():
            stops = [asyncio.create_task(self.here.wait()), asyncio.create_task(self.gone.wait())]
            await asyncio.wait(stops, return_when=asyncio.FIRST_COMPLETED)
            for stop in stops:
                stop.cancel()
        self._check_line()

    async def send(self, **message) -> None:
        if self.socket:
            try:
                await self.socket.send_text(json.dumps(message, ensure_ascii=False))
            except CLOSED:
                pass

    async def say(self, text: str) -> str | None:
        self.interrupted.clear()
        self.saying, self.over_us, self.unsure, sound = text, False, False, bytearray()
        self.said_from = self.fed / 2 / RATE
        voice = self.hunt.client.speak(text, self.place.lang, VOICES[self.place.lang])
        for _ in range(3):                   # a line cut off by a lost connection is said again
            await self._back()
            self.speaking = True
            try:
                await self.send(type="say", text=text)
                if await self._play(sound, voice):
                    break
            finally:
                self.speaking = False
                self.ends_at = min(self.ends_at, time.monotonic())
                self.said_to = self.fed / 2 / RATE
        self._check_line()
        if self.interrupted.is_set():
            await self.send(type="hush")
        self.recording = self.recording[-RATE:] if self.interrupted.is_set() else bytearray()
        if not sound:
            return None
        self.turn += 1
        name = f"{self.place.id}-{self.turn:02d}-us.wav"
        save_wav(self.hunt.folder / name, bytes(sound))
        return name

    async def _play(self, sound: bytearray, voice) -> bool:
        """Send our line. False if the connection was lost before the end."""
        socket, started, sent = self.socket, time.monotonic(), 0

        async def pieces():
            if sound:
                yield bytes(sound)
            async for pcm in voice:
                sound.extend(pcm)
                yield pcm
        try:
            async for pcm in pieces():
                if self.interrupted.is_set() or self.gone.is_set():
                    return True
                await socket.send_bytes(pcm)
                if not sent:
                    started = time.monotonic()
                sent += len(pcm)
                self.ends_at = started + sent / 2 / RATE
        except CLOSED as error:
            if "Sarvam" in str(error):
                raise
            async for pcm in voice:          # keep the rest of the line for when they are back
                sound.extend(pcm)
            self.here.clear() if self.socket in (socket, None) else None
            if self.socket is socket:
                self.socket = None
            return False
        stops = [asyncio.create_task(self.interrupted.wait()), asyncio.create_task(self.gone.wait())]
        while (left := self.ends_at - time.monotonic()) > 0 and not self.interrupted.is_set() and not self.gone.is_set():
            await asyncio.wait(stops, timeout=min(left, 0.2), return_when=asyncio.FIRST_COMPLETED)
            if self.socket is not socket:
                break
        for stop in stops:
            stop.cancel()
        return self.socket is socket or self.interrupted.is_set() or self.gone.is_set()

    def _check_line(self) -> None:
        if self.trouble:
            raise self.trouble
        if self.gone.is_set():
            raise ConnectionError(self.why_gone)

    async def hear(self) -> tuple[str, str | None]:
        words, self.mixed = "", False
        quiet = time.monotonic() + QUIET
        while not words and (time.monotonic() < quiet or self.talking and time.monotonic() < quiet + 30):
            try:
                words, self.mixed = await asyncio.wait_for(self.finals.get(), 0.5)
            except TimeoutError:
                pass
            if self.unsure and not words:    # if that was them repeating us, they are waiting for an answer
                self.unsure, quiet = False, min(quiet, time.monotonic() + REPEAT)
            if self.gone.is_set() or self.trouble:
                break
            if not words and not self.here.is_set():
                await self._back()
                quiet = time.monotonic() + QUIET
        self._check_line()
        if words:                            # they may only have paused for breath
            until = time.monotonic() + 20
            await asyncio.sleep(PAUSE)
            while (self.talking or not self.finals.empty()) and time.monotonic() < until and not self.gone.is_set():
                try:
                    more, mixed = await asyncio.wait_for(self.finals.get(), 0.5)
                    words, self.mixed = f"{words} {more}", self.mixed or mixed
                except TimeoutError:
                    pass
        self.turn += 1
        name = f"{self.place.id}-{self.turn:02d}-them.wav"
        save_wav(self.hunt.folder / name, bytes(self.recording))
        starts = (self.fed - len(self.recording)) / 2 / RATE
        self.timing = [{**w, "start": round(w["start"] - starts, 3), "end": round(w["end"] - starts, 3)}
                       for w in self.heard_words if w["end"] > starts]
        self.heard_words = []
        self.recording = bytearray()
        return words.strip(), name

    async def close(self) -> None:
        self.over = True
        for timer in (self.waiting, self.cutoff):
            if timer:
                timer.cancel()
        if self.socket:
            await self.send(type="ended")
            try:
                await self.socket.close()
            except CLOSED:
                pass
