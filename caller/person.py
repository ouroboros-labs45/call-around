"""A real person taking one of the calls in their browser, on their own phone or computer."""
import asyncio
import json
import time
import wave
from pathlib import Path

from starlette.websockets import WebSocketDisconnect

from .agent import Place
from .lines import VOICES
from .sarvam import RATE, LostLine, OverBudget
from .sounds import DECIDES, FILLER, NO, alike, echo_of, not_ours, tokens
from .spoken import aloud

CLOSED = (RuntimeError, WebSocketDisconnect, OSError)      # what sending to a page that is gone can raise
PICK_UP = 15 * 60        # seconds the link waits for someone
COME_BACK = 25           # seconds a dropped connection may take to return
LONGEST = 10 * 60        # a call cannot run longer than this, whatever happens
QUIET = 12               # seconds without an answer before we ask again
REPEAT = 4               # the same, when all we heard was our own line
ROOM = 0.1               # how long our voice may still ring in their room after our line
LAG = 2.5                # how far behind us their loudspeaker can be
CLEAR = 3                # new words that make a cut-in an answer and not an echo
TRAIL = 0.6              # how long after our line its last words may still be on their way back
SETTLED = 0.25           # no new words for so long: work on an answer begins, in case that was all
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
        self.tongue: tuple[str | None, float | None] = (None, None)      # the language of their last sentence, and how sure the transcription is
        self.mixed = False                   # the same for the whole of their last turn
        self.interrupted = asyncio.Event()
        self.speaking = self.over = self.talking = False
        self.words = ""                      # our line as it is spoken
        self.saying = ""                     # our line, to tell its echo in their microphone from their own words
        self.ends_at = 0.0
        self.loud = False                    # our line is still coming out of their loudspeaker
        self.over_us = False                 # what we are hearing now began while we were still talking
        self.said_from = self.said_to = 0.0  # when our last line was playing, in seconds of their microphone
        self.unsure = False                  # we heard only our own words: them repeating us, or their loudspeaker
        self.recording = bytearray()
        self.fed = 0                         # bytes sent so far: word times count from the start of the call
        self.before = 0                      # bytes sent before the current transcription link
        self.heard_words: list[dict] = []
        self.timing: list[dict] = []
        self.wait_for_end: float | None = None       # seconds from their last word until we took it as the end
        self.first_sound: float | None = None        # when the first of our line went out
        self.turn = 0
        self.socket = None
        self.guess = None                    # told what they have said so far when they seem to have finished
        self.guessing: asyncio.TimerHandle | None = None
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
            async with self.hunt.client.listen("auto") as ear:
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
                        elif message.get("text") == "quiet" and not self.speaking:      # their page has played the last of our line. It comes in step with the microphone
                            self.loud, self.said_to = False, self.fed / 2 / RATE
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
        ours = tokens(f"{self.saying} {self.words}")
        return sum(not any(alike(w, o) for o in ours) for w in tokens(text))

    def _heard(self, text: str, over_us: bool) -> tuple[str, bool]:
        """What they said, and whether it is unclear. Two voices at once are never taken apart: if anything but our own line
        is in it, all of it is kept, and unclear. Empty if it was only our line coming back, or a "hmm" while we were talking."""
        if over_us:
            theirs = min((not_ours(text, line) for line in (self.saying, self.words or self.saying)), key=len)
            if all(FILLER.fullmatch(w) for w in theirs):
                self.unsure = True
                return "", False
            if self.interrupted.is_set() and len(real := [w for w in theirs if not FILLER.fullmatch(w)]) >= CLEAR and len(real) * 2 >= len(tokens(text)):
                return self._past_echo(text), False         # they cut in and stopped us, in mostly new words: that is their answer, not an echo
            return text, True
        return text, "all" in (echo_of(text, self.saying), echo_of(text, self.words or self.saying)) and len(tokens(text)) > 3

    def _past_echo(self, text: str) -> str:
        """Their own words as they said them, with at most a clean start of our line coming back cut off the front.
        The tokens only decide; what is kept is the original text, so "7.5", "7000-8000", "food" and "?" survive."""
        raw = text.split()
        best = 0
        for line in {self.saying, self.words or self.saying}:
            ours = tokens(line)
            for start in range(len(ours)):
                k, i = 0, 0                     # k raw words of theirs that are, token for token, our line from `start`
                while k < len(raw) and (got := tokens(raw[k])) and all(start + i + j < len(ours) and alike(w, ours[start + i + j]) for j, w in enumerate(got)):
                    i += len(got)
                    k += 1
                if k == 1 and (NO.fullmatch(tokens(raw[0])[0]) or DECIDES.fullmatch(tokens(raw[0])[0]) or any(c.isdigit() for c in raw[0])):
                    k = 0                       # one "no", "yes" or number alone is theirs, even if our line has it
                best = max(best, k)
        return " ".join(raw[best:]) if best < len(raw) else text

    def _during_ours(self, words: list[dict]) -> bool:
        """Did any of it begin before our line was over? Also words from before it: they do not answer it."""
        return self._still_loud() or any(w["start"] < self.said_to + ROOM for w in words)

    def _still_loud(self) -> bool:
        return self.speaking or self.loud and time.monotonic() < self.ends_at + LAG       # a page that never says it is quiet

    async def _read(self, ear) -> None:
        shift = self.before / 2 / RATE
        async for event in ear.events():
            text = "" if self.over else event.get("text", "").strip()
            if event["event"] == "transcript.partial" and text:
                if self.speaking or self.loud and time.monotonic() < self.ends_at + TRAIL and not self.talking:      # once their page says our line is over, what follows is theirs
                    self.over_us = True
                    if self._new_words(text) < max(2, len(tokens(text)) / 4):       # a long echo always has a word or two misheard
                        continue
                self.talking = True
                self.hunt.tell("partial", self.place.id, text=text)
                self._maybe_done(text)
                if self.speaking:
                    self.interrupted.set()
            elif event["event"] == "transcript.final":
                words = [{**w, "start": w["start"] + shift, "end": w["end"] + shift} for w in event.get("words") or []]
                over_us = self._during_ours(words) or not words and self.over_us
                self.talking = self.over_us = False
                said, mixed = self._heard(text, over_us)
                if not tokens(said):
                    continue
                self.heard_words += words
                self.tongue = event.get("language"), float(event.get("language_confidence") or 0)
                self.finals.put_nowait((said, mixed))

    def _maybe_done(self, text: str) -> None:
        """No new words for a moment: probably all of it."""
        if self.guessing:
            self.guessing.cancel()
        if self.guess and not self.over_us and not self._still_loud():
            self.guessing = asyncio.get_running_loop().call_later(SETTLED, self.guess, text)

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
        self.first_sound = None
        self.saying, self.over_us, self.unsure, sound = text, False, False, bytearray()
        self.said_from = self.fed / 2 / RATE
        self.words = aloud(text, self.place.lang, self.hunt.brief.per)       # with amounts in words. Transcription may write them either way
        voice = self.hunt.client.speak(self.words, self.place.lang, VOICES[self.place.lang])
        for _ in range(3):                   # a line cut off by a lost connection is said again
            await self._back()
            self.speaking = self.loud = True
            try:
                await self.send(type="say", text=self.words)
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
                    self.first_sound = self.first_sound or started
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
        words, self.mixed, self.wait_for_end = "", False, None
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
            if self.guess and not self.mixed:
                self.guess(words)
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
        if self.heard_words:
            self.wait_for_end = round(self.fed / 2 / RATE - self.heard_words[-1]["end"], 2)
        self.timing = [{**w, "start": round(w["start"] - starts, 3), "end": round(w["end"] - starts, 3)}
                       for w in self.heard_words if w["end"] > starts]
        self.heard_words = []
        self.recording = bytearray()
        return words.strip(), name

    async def close(self) -> None:
        self.over = True
        for timer in (self.waiting, self.cutoff, self.guessing):
            if timer:
                timer.cancel()
        if self.socket:
            await self.send(type="ended")
            try:
                await self.socket.close()
            except CLOSED:
                pass
