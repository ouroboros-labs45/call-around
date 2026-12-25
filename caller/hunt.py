"""Runs several calls at once and tells the page what is happening."""
import asyncio
import json
import secrets
import time
import wave
from pathlib import Path

from .agent import Brief, Call, Owner
from .board import Board
from .lines import VOICES
from .practice import PracticeOwner, PretendOwner
from .sarvam import RATE, LostLine, OverBudget, Sarvam

RUNS = Path("runs")
MAX_TURNS = 25


def save_wav(path: Path, pcm: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE)
        w.writeframes(pcm)


class PracticeLine:
    """A pretend owner with a real voice: their speech is made, then really transcribed."""

    def __init__(self, hunt: "Hunt", who: PracticeOwner):
        self.hunt, self.who = hunt, who
        self.mind = PretendOwner(hunt.client, who)
        self.turn = 0
        self.timing: list[dict] = []         # [{text, start, end}] in seconds, for the latest clip

    async def connect(self) -> None:
        await asyncio.sleep(0.4)

    async def close(self) -> None:
        pass

    async def _play(self, who: str, text: str, pcm: bytes) -> str:
        """Save one spoken line and show it. The page plays it if this call is being listened to."""
        self.turn += 1
        name = f"{self.who.owner.id}-{self.turn:02d}-{who}.wav"
        save_wav(self.hunt.folder / name, pcm)
        self.hunt.tell("sound", self.who.owner.id, url=f"/clips/{self.hunt.id}/{name}")
        return name

    async def say(self, text: str) -> None:
        lang = self.who.owner.lang
        pcm = await self.hunt.client.speak_all(text, lang, VOICES[lang])
        await self._play("us", text, pcm)
        self._last = text
        if self.hunt.real_time:
            await asyncio.sleep(len(pcm) / 2 / RATE)

    async def hear(self) -> tuple[str, str]:
        owner = self.who.owner
        reply = await self.mind.reply(self._last)
        pcm = await self.hunt.client.speak_all(reply, owner.lang, self.who.voice)
        clip = await self._play("owner", reply, pcm)
        return await self._transcribe(pcm, owner), clip

    async def _transcribe(self, pcm: bytes, owner: Owner) -> str:
        finals: list[str] = []
        self.timing = []
        async with self.hunt.client.listen(owner.lang) as ear:
            step = RATE // 10 * 2  # a tenth of a second

            all_said = asyncio.Event()

            async def feed():
                for i in range(0, len(pcm), step):
                    await ear.feed(pcm[i:i + step])
                    await asyncio.sleep(0.1)
                all_said.set()
                for _ in range(20):      # silence, so the transcriber knows they stopped
                    await ear.feed(bytes(step))
                    await asyncio.sleep(0.1)

            async def read():
                async for event in ear.events():
                    if event["event"] == "transcript.partial":
                        self.hunt.tell("partial", owner.id, text=" ".join([*finals, event.get("text", "")]))
                    elif event["event"] == "transcript.final":
                        finals.append(event.get("text", ""))
                        self.timing += event.get("words") or []
                        if all_said.is_set():
                            return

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
    """A real person playing the owner from a browser, with their own microphone."""

    def __init__(self, hunt: "Hunt", owner: Owner):
        self.hunt, self.owner = hunt, owner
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
        async with self.hunt.client.listen(self.owner.lang) as self.ear:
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
                self.hunt.tell("partial", self.owner.id, text=text)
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
            async for pcm in self.hunt.client.speak(text, self.owner.lang, VOICES[self.owner.lang]):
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
            raise ConnectionError("The owner hung up") from error
        finally:
            self.speaking = False
        self.recording = self.recording[-RATE:] if self.interrupted.is_set() else bytearray()

    def _check_line(self) -> None:
        if self.trouble:
            raise self.trouble
        if self.gone.is_set():
            raise ConnectionError("The owner hung up")

    async def hear(self) -> tuple[str, str]:
        try:
            words = await asyncio.wait_for(self.finals.get(), 12)
        except TimeoutError:
            words = ""
        self._check_line()
        while not self.finals.empty():
            words = f"{words} {self.finals.get_nowait()}"
        self.turn += 1
        name = f"{self.owner.id}-{self.turn:02d}-owner.wav"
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
        self.lines: dict[str, tuple[Owner, PracticeLine | PersonLine]] = {}
        self.calls: dict[str, Call] = {}
        self.log: list[dict] = []            # everything so far, so a late page can catch up
        self.watchers: set[asyncio.Queue] = set()
        self.task: asyncio.Task | None = None

    def add_practice(self, who: PracticeOwner) -> None:
        self.lines[who.owner.id] = (who.owner, PracticeLine(self, who))

    def add_person(self, owner: Owner) -> None:
        self.lines[owner.id] = (owner, PersonLine(self, owner))

    def tell(self, kind: str, owner: str | None = None, **more) -> None:
        event = dict(type=kind, owner=owner, **more)
        if kind not in ("partial", "sound"):
            self.log.append(event)
        for queue in self.watchers:
            queue.put_nowait(event)

    async def run(self) -> None:
        async def later(delay, owner, line):
            await asyncio.sleep(delay)   # connections opened in one burst can be refused
            await self._one(owner, line)

        await asyncio.gather(*(later(i * 0.4, o, l) for i, (o, l) in enumerate(self.lines.values())))
        results = self.results()
        (self.folder / "result.json").write_text(json.dumps(
            dict(area=self.brief.area, budget=self.brief.budget, results=results, quotes=self.board.as_dicts(),
                 transcripts={owner: call.history for owner, call in self.calls.items()}, spent=round(self.client.spent, 2)),
            ensure_ascii=False, indent=1))
        self.tell("done", results=results, spent=round(self.client.spent, 2))

    async def _one(self, owner: Owner, line) -> None:
        call = self.calls[owner.id] = Call(self.client, self.brief, owner, self.board)
        self.tell("state", owner.id, state="ringing")
        try:
            await line.connect()
            self.tell("state", owner.id, state="live")
            say = call.start()
            while True:
                rival = say.rival and dict(name=say.rival.owner_name, monthly=say.rival.monthly, clip=say.rival.clip)
                self.tell("line", owner.id, who="us", text=say.text, move=say.move, rival=rival)
                await line.say(say.text)
                if say.done or call.owner_turns >= MAX_TURNS:
                    break
                words, clip = await line.hear()
                if words:
                    self.tell("line", owner.id, who="owner", text=words, clip=clip)
                quotes = len(self.board.quotes)
                say = await call.hear(words, clip, line.timing)
                latest = self.board.latest(owner.id) if len(self.board.quotes) > quotes else None
                self.tell("facts", owner.id, facts=call.summary()["facts"], monthly=call.monthly if call.price_is_clear else None,
                          with_food=call.with_food, firm=latest.firm if latest else None)
        except ConnectionError as error:
            call.outcome = str(error)
        except OverBudget as error:
            call.outcome = str(error)
        except Exception as error:  # one bad call must not end the others
            call.outcome = f"The call broke: {type(error).__name__}"
            print("call failed", owner.id, repr(error)[:400], flush=True)
        finally:
            await line.close()
            self.tell("state", owner.id, state="ended", outcome=call.outcome)

    def results(self) -> list[dict]:
        rows = []
        for call in self.calls.values():
            row = call.summary()
            row["fits_budget"] = bool(row["monthly"] and row["monthly"] <= self.brief.budget and (row["with_food"] or not self.brief.need_food))
            row["clear"] = call.price_is_clear and row["outcome"] != "no room"
            del row["history"], row["dropped"]
            rows.append(row)
        return sorted(rows, key=rank)


def rank(row: dict) -> tuple:
    """Best first. Same price: electricity included wins, then the smaller deposit."""
    facts = row["facts"]
    return (not row["clear"], not row["fits_budget"], not row["firm"], row["monthly"] or 0,
            facts["electricity"] != "included", facts["deposit"] if facts["deposit"] is not None else 10**9)
