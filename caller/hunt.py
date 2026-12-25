"""Runs several calls at once and tells the page what is happening."""
import asyncio
import json
import secrets
import time
import wave
from array import array
from pathlib import Path

from .agent import Brief, Call, Place
from .answer import answer, best_moment, money, rank, row
from .board import Board
from .lines import VOICES
from .practice import PracticePlace, PretendPlace
from .sarvam import RATE, LostLine, OverBudget, Sarvam

RUNS = Path("runs")
MAX_TURNS = 25


def save_wav(path: Path, pcm: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
        w.writeframes(pcm)


class PracticeLine:
    """A pretend place with a real voice: their speech is made, then really transcribed."""

    def __init__(self, hunt: "Hunt", who: PracticePlace):
        self.hunt, self.who = hunt, who
        self.mind = PretendPlace(hunt.client, who)
        self.turn = 0
        self.timing: list[dict] = []         # [{text, start, end}] in seconds, for the latest clip

    async def connect(self) -> None:
        await asyncio.sleep(0.4)

    async def close(self) -> None:
        pass

    async def _play(self, who: str, text: str, pcm: bytes) -> str:
        """Save one spoken line and show it. The page plays it if this call is being listened to."""
        self.turn += 1
        name = f"{self.who.place.id}-{self.turn:02d}-{who}.wav"
        save_wav(self.hunt.folder / name, pcm)
        self.hunt.tell("sound", self.who.place.id, url=f"/clips/{self.hunt.id}/{name}", seconds=round(len(pcm) / 2 / RATE, 2))
        return name

    async def say(self, text: str) -> str:
        lang = self.who.place.lang
        pcm = await self.hunt.client.speak_all(text, lang, VOICES[lang])
        clip = await self._play("us", text, pcm)
        self._last = text
        if self.hunt.real_time:
            await asyncio.sleep(len(pcm) / 2 / RATE)
        return clip

    async def hear(self) -> tuple[str, str]:
        place = self.who.place
        ear = self.hunt.client.listen(place.lang, 300)
        opening = asyncio.create_task(ear.__aenter__())       # listening before they speak: opening the link can take seconds
        try:
            reply = await self.mind.reply(self._last)
            pcm = await self.hunt.client.speak_all(reply, place.lang, self.who.voice)
            await opening
            clip = await self._play("them", reply, pcm)
            return await self._transcribe(ear, pcm, place), clip
        finally:
            if opening.done() and not opening.cancelled() and not opening.exception():
                await ear.__aexit__(None, None, None)
            opening.cancel()

    async def _transcribe(self, ear, pcm: bytes, place: Place) -> str:
        finals: list[str] = []
        self.timing = []
        step = RATE // 10 * 2  # a tenth of a second
        all_said, clock = asyncio.Event(), asyncio.get_running_loop().time
        loud = [i for i, level in enumerate(array("h", pcm[:len(pcm) & ~1])) if abs(level) > 500]
        last_sound = loud[-1] / RATE if loud else 0
        began = clock()

        async def feed():
            """At the speed they speak, going by the clock so that small delays do not add up."""
            sound = [pcm[i:i + step] for i in range(0, len(pcm), step)]
            for n, part in enumerate(sound + [bytes(step)] * 20, 1):      # then silence, so the transcriber knows they stopped
                await ear.feed(part)
                await asyncio.sleep(max(0, began + n / 10 - clock()))
                if n == len(sound):
                    all_said.set()

        async def read():
            async for event in ear.events():
                if event["event"] == "transcript.partial":
                    self.hunt.tell("partial", place.id, text=" ".join([*finals, event.get("text", "")]))
                elif event["event"] == "transcript.final":
                    finals.append(event.get("text", ""))
                    self.timing += (words := event.get("words") or [])
                    if all_said.is_set() and (not words or words[-1]["end"] > last_sound - 0.6):
                        return              # else it is an earlier part, and their last words are still coming

        tasks = {asyncio.create_task(feed()), asyncio.create_task(read())}
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in tasks:
            task.cancel()
        for result in await asyncio.gather(*tasks, return_exceptions=True):
            if isinstance(result, Exception):
                raise result            # never treat half a sentence as the whole answer
        if not all_said.is_set():
            raise LostLine("Sarvam transcription stopped early")
        return " ".join(t for t in finals if t).strip()


class PersonLine:
    """A real person playing one of the places from a browser, with their own microphone."""

    def __init__(self, hunt: "Hunt", place: Place):
        self.hunt, self.place = hunt, place
        self.taken = False                   # one person per call
        self.trouble: Exception | None = None
        self.answered = asyncio.Event()
        self.gone = asyncio.Event()
        self.finals: asyncio.Queue[str] = asyncio.Queue()
        self.interrupted = asyncio.Event()
        self.speaking = self.over = False
        self.recording = bytearray()
        self.fed = 0                         # bytes sent so far: word times count from the start of the call
        self.heard_words: list[dict] = []
        self.timing: list[dict] = []
        self.turn = 0
        self.socket = self.ear = None

    async def connect(self) -> None:
        try:
            await asyncio.wait_for(self.answered.wait(), 180)
        except TimeoutError:
            raise ConnectionError("Nobody picked up") from None

    async def serve(self, socket) -> None:
        """Runs for as long as the person's page is connected."""
        self.socket = socket
        async with self.hunt.client.listen(self.place.lang) as self.ear:
            self.answered.set()
            reader = asyncio.create_task(self._read())
            try:
                while not self.over:       # once the call ends, stop listening (and paying)
                    if reader.done():
                        reader.result()
                        raise LostLine("Sarvam transcription stopped early")
                    message = await socket.receive()
                    if message["type"] == "websocket.disconnect":
                        break
                    if pcm := message.get("bytes"):
                        self.recording += pcm
                        self.fed += len(pcm)
                        await self.ear.feed(pcm)
            except (OverBudget, LostLine) as error:
                self.trouble = error
            finally:
                reader.cancel()
                self.gone.set()
                self.finals.put_nowait("")

    async def _read(self) -> None:
        async for event in self.ear.events():
            text = "" if self.over else event.get("text", "").strip()
            if event["event"] == "transcript.partial" and text:
                self.hunt.tell("partial", self.place.id, text=text)
                if self.speaking and len(text.split()) >= 2:
                    self.interrupted.set()
            elif event["event"] == "transcript.final" and text:
                self.heard_words += event.get("words") or []
                self.finals.put_nowait(text)

    async def say(self, text: str) -> None:
        self.speaking = True
        self.interrupted.clear()
        started, sent = None, 0
        try:
            async for pcm in self.hunt.client.speak(text, self.place.lang, VOICES[self.place.lang]):
                started = started or time.monotonic()
                if self.interrupted.is_set() or self.gone.is_set():
                    break
                await self.socket.send_bytes(pcm)
                sent += len(pcm)
            remaining = sent / 2 / RATE - (time.monotonic() - (started or time.monotonic()))
            stops = {asyncio.create_task(self.interrupted.wait()), asyncio.create_task(self.gone.wait())}
            await asyncio.wait(stops, timeout=max(0, remaining), return_when=asyncio.FIRST_COMPLETED)
            for stop in stops:
                stop.cancel()
            self._check_line()
            if self.interrupted.is_set():
                await self.socket.send_text(json.dumps({"type": "hush"}))
        except RuntimeError as error:
            if "Sarvam" in str(error):
                raise
            raise ConnectionError("They hung up") from error
        finally:
            self.speaking = False
        self.recording = self.recording[-RATE:] if self.interrupted.is_set() else bytearray()

    def _check_line(self) -> None:
        if self.trouble:
            raise self.trouble
        if self.gone.is_set():
            raise ConnectionError("They hung up")

    async def hear(self) -> tuple[str, str]:
        try:
            words = await asyncio.wait_for(self.finals.get(), 12)
        except TimeoutError:
            words = ""
        self._check_line()
        while not self.finals.empty():
            words = f"{words} {self.finals.get_nowait()}"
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
        if self.socket and not self.gone.is_set():
            try:
                await self.socket.send_text(json.dumps({"type": "ended"}))
            except RuntimeError:
                pass


class Hunt:
    def __init__(self, client: Sarvam, brief: Brief, real_time: bool = True):
        self.client, self.brief = client, brief
        self.real_time = real_time           # False: do not wait while our own lines play (for tests)
        self.id = secrets.token_urlsafe(8)
        self.folder = RUNS / self.id
        self.folder.mkdir(parents=True, exist_ok=True)
        self.board = Board()
        self.lines: dict[str, tuple[Place, PracticeLine | PersonLine]] = {}
        self.calls: dict[str, Call] = {}
        self.log: list[dict] = []            # everything so far, so a late page can catch up
        self.tape: list[dict] = []           # the same with sounds, captions and times, to replay later
        self.began: float | None = None
        self.watchers: set[asyncio.Queue] = set()
        self.task: asyncio.Task | None = None

    def add_practice(self, who: PracticePlace) -> None:
        self.lines[who.place.id] = (who.place, PracticeLine(self, who))

    def add_person(self, place: Place) -> None:
        self.lines[place.id] = (place, PersonLine(self, place))

    def tell(self, kind: str, place: str | None = None, **more) -> None:
        event = dict(type=kind, place=place, **more)
        self.began = self.began or time.monotonic()
        self.tape.append(dict(at=round(time.monotonic() - self.began, 2), **event))
        if kind not in ("partial", "sound"):
            self.log.append(event)
        for queue in self.watchers:
            queue.put_nowait(event)

    def clip(self, name: str | None) -> str | None:
        return f"/clips/{self.id}/{name}" if name else None

    async def run(self) -> None:
        async def later(delay, place, line):
            await asyncio.sleep(delay)   # connections opened in one burst can be refused
            await self._one(place, line)

        await asyncio.gather(*(later(i * 0.4, p, l) for i, (p, l) in enumerate(self.lines.values())))
        self.tell("done", **self.ending())
        (self.folder / "result.json").write_text(json.dumps(
            dict(want=self.brief.want, area=self.brief.area, budget=self.brief.budget, results=[row(c) | {"facts": c.summary()["facts"]} for c in self.calls.values()],
                 quotes=self.board.as_dicts(), transcripts={k: c.history for k, c in self.calls.items()}, spent=round(self.client.spent, 2)),
            ensure_ascii=False, indent=1))
        (self.folder / "tape.json").write_text(json.dumps(self.tape, ensure_ascii=False))

    def ending(self) -> dict:
        results = self.results()
        moment = best_moment(self.brief, list(self.calls.values()))
        for side in ("rival", "place") if moment else ():
            moment[side]["clip"] = self.clip(moment[side]["clip"])
        if moment:
            moment["line_clip"] = self.clip(moment["line_clip"])
        for r in results:
            if r["reply"]:
                r["reply"]["clip"] = self.clip(r["reply"]["clip"])
            if r["quote"]:
                r["quote"]["en"] = next((h.get("en") for h in self.calls[r["place"]["id"]].history if h.get("clip") == r["quote"]["clip"]), None)
                r["quote"]["clip"] = self.clip(r["quote"]["clip"])
        return dict(results=results, answer=answer(self.brief, results), moment=moment, spent=round(self.client.spent, 2))

    async def _one(self, place: Place, line) -> None:
        call = self.calls[place.id] = Call(self.client, self.brief, place, self.board)
        self.tell("state", place.id, state="ringing")
        try:
            await line.connect()
            self.tell("state", place.id, state="live")
            say = call.start()
            n = 0
            while True:
                rival = say.rival and dict(name=say.rival.place_name, amount_text=money(self.brief, say.rival.amount), clip=self.clip(say.rival.clip))
                self.tell("line", place.id, n=n, who="us", text=say.text, en=say.english, move=say.move, rival=rival)
                if clip := await line.say(say.text):
                    call.history[-1]["clip"] = clip
                if say.done or call.place_turns >= MAX_TURNS:
                    break
                words, clip = await line.hear()
                n += 2
                if words:
                    self.tell("line", place.id, n=n - 1, who="them", text=words, clip=self.clip(clip))
                quotes = len(self.board.quotes)
                say = await call.hear(words, clip, line.timing)
                if words and (english := next(h for h in reversed(call.history) if h["who"] == "them").get("en")):
                    self.tell("gloss", place.id, n=n - 1, en=english)
                latest = self.board.latest(place.id) if len(self.board.quotes) > quotes else None
                now = row(call)
                self.tell("facts", place.id, firm=latest.firm if latest else None, **{k: now[k] for k in (
                    "available", "instead", "amount", "amount_text", "first_amount", "first_text", "covers_text", "other_charges", "answers")})
        except (ConnectionError, OverBudget) as error:
            call.outcome = str(error)
        except Exception as error:  # one bad call must not end the others
            call.outcome = f"The call broke: {type(error).__name__}"
            print("call failed", place.id, repr(error)[:400], flush=True)
        finally:
            if call.outcome != "price agreed":
                self.board.withdraw(place.id)       # a call that broke or never settled backs no quote
            await line.close()
            self.tell("state", place.id, state="ended", outcome=call.outcome)

    def results(self) -> list[dict]:
        return sorted((row(call) for call in self.calls.values()), key=rank)
