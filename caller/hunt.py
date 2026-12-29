"""Runs several calls at once and tells the page what is happening."""
import asyncio
import json
import secrets
import time
from array import array
from dataclasses import replace
from pathlib import Path

from .agent import Brief, Call, Facts, Place
from .answer import answer, best_moment, money, rank, row
from .board import Board, Quote
from .brief import brief_in_language, in_language
from .charges import Charge, beside_it
from .haggle import OFFERS, STYLES
from .lines import VOICES
from .own import as_quote
from .person import PersonLine, save_wav
from .practice import PracticePlace, PretendPlace
from .sarvam import RATE, STATE, LostLine, OverBudget, Sarvam
from .spoken import aloud

RUNS = STATE / "runs" if STATE else Path("runs")
MAX_TURNS = 25
NO_ENGLISH = "(could not be translated)"
STILL_THERE = 5           # seconds after a line was played, in which their page asks for the next one


class PracticeLine:
    """A pretend place with a real voice: their speech is made, then really transcribed."""
    kind, knows_ai = "practice", True

    def __init__(self, hunt: "Hunt", who: PracticePlace):
        self.hunt, self.who = hunt, who
        self.mind = PretendPlace(hunt.client, who)
        self.turn = 0
        self.timing: list[dict] = []         # [{text, start, end}] in seconds, for the latest clip
        self.guess = None                    # told what we heard so far when they have finished speaking
        self.wait_for_end = self.first_sound = None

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
        pcm = await self.hunt.client.speak_all(aloud(text, lang, self.hunt.brief.per), lang, VOICES[lang])
        self.first_sound = time.monotonic()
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
            self.hung_up = reply.hung_up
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

        latest, ended = [""], [None]

        async def feed():
            """At the speed they speak, going by the clock so that small delays do not add up."""
            sound = [pcm[i:i + step] for i in range(0, len(pcm), step)]
            for n, part in enumerate(sound + [bytes(step)] * 20, 1):      # then silence, so the transcriber knows they stopped
                await ear.feed(part)
                await asyncio.sleep(max(0, began + n / 10 - clock()))
                if n == len(sound):
                    all_said.set()
                    ended[0] = clock()
                    if self.guess and latest[0]:
                        self.guess(latest[0])

        async def read():
            async for event in ear.events():
                if event["event"] == "transcript.partial":
                    latest[0] = " ".join([*finals, event.get("text", "")])
                    self.hunt.tell("partial", place.id, text=latest[0])
                    if self.guess and all_said.is_set():
                        self.guess(latest[0])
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
        self.wait_for_end = round(clock() - ended[0], 2)
        return " ".join(t for t in finals if t).strip()


class TextLine:
    """A practice owner who answers in writing. Nothing is spoken, so it costs little."""
    kind, knows_ai = "practice", True

    def __init__(self, hunt: "Hunt", who: PracticePlace, messages: list[dict] | None = None):
        self.hunt, self.mind, self.timing = hunt, PretendPlace(hunt.client, who), []
        if hunt.brief.find_out:
            # A school has no single asking price. Its individual fees are answers.
            prompt = self.mind.messages[0]
            prompt["content"] = prompt["content"].replace("You never give a price on the phone.",
                                                          "Answer each fee question using the information below.")
        if messages:                         # we have spoken before
            self.mind.messages = [*messages, dict(role="system", content="The call ended. Later the same caller rings you again. You remember everything you said.")]

    async def connect(self) -> None:
        await asyncio.sleep(0.5 if self.hunt.real_time else 0)

    async def close(self) -> None:
        pass

    async def say(self, text: str) -> None:
        self._last = text
        if self.hunt.real_time:
            await asyncio.sleep(min(2.0, 0.5 + len(text) / 80))      # long enough to read

    async def hear(self) -> tuple[str, None]:
        reply = await self.mind.reply(self._last)
        self.hung_up = reply.hung_up
        return str(reply), None


class Hunt:
    def __init__(self, client: Sarvam, brief: Brief, real_time: bool = True):
        self.client, self.brief = client, brief
        self.real_time = real_time           # False: do not wait while our own lines play (for tests)
        self.id = secrets.token_urlsafe(8)
        self.folder = RUNS / self.id
        self.folder.mkdir(parents=True, exist_ok=True)
        self.board = Board()                 # what practice places said
        self.people = Board()                # what real people said. Kept apart: a person is never told a practice price
        if own := as_quote(brief):           # the user's own quote is a real one: both may hear of it
            self.board.add(own)
            self.people.add(own)
        self.lines: dict[str, tuple[Place, PracticeLine | PersonLine]] = {}
        self.calls: dict[str, Call] = {}
        self.log: list[dict] = []            # everything so far, so a late page can catch up
        self.tape: list[dict] = []           # the same with sounds, captions and times, to replay later
        self.began: float | None = None
        self.watcher = None                  # called with every event
        self.task: asyncio.Task | None = None
        self.tongues: dict[str, asyncio.Future] = {}        # the brief in other languages
        self.listening: dict[str, tuple[int, float]] = {}   # calls someone is listening to: the last line they asked for, and when it has been played
        self.running: dict[str, asyncio.Task] = {}
        self.stopped: set[str] = set()
        self.stop_reason: str = "you stopped this call"
        self.begun: set[str] = set()
        self.known: dict[str, Facts] = {}    # places we have spoken to before
        self.offers: dict[str, str] = {}     # "price agreed" and so on, from last time

    def add_practice(self, who: PracticePlace) -> None:
        self.lines[who.place.id] = (who.place, PracticeLine(self, who))

    def add_person(self, place: Place) -> None:
        self.lines[place.id] = (place, PersonLine(self, place))

    def add_text(self, who: PracticePlace, messages: list[dict] | None = None) -> None:
        self.lines[who.place.id] = (who.place, TextLine(self, who, messages))

    def spoke_before(self, place_id: str, facts: Facts, quote: Quote | None) -> None:
        """We ring this place again: start from what they said last time."""
        self.known[place_id] = facts
        if quote:
            self.board_for(place_id).add(quote)

    def board_for(self, place_id: str) -> Board:
        return self.people if self.lines[place_id][1].kind == "person" else self.board

    def stop(self, place_id: str | None = None, reason: str = "you stopped this call") -> None:
        self.stop_reason = reason
        for key in self.lines:
            task = self.running.get(key)
            if place_id in (None, key) and not (task and task.done()):
                self.stopped.add(key)
                if key in self.begun:        # one that has not begun sees it when it does
                    task.cancel()

    def listened(self, place_id: str, n: int, seconds: float) -> None:
        """Someone is playing line `n` of this written call, and it lasts that long."""
        before, until = self.listening.get(place_id, (n, 0))
        self.listening[place_id] = max(n, before), max(until, time.monotonic()) + seconds

    async def _keep_pace(self, place_id: str, n: int) -> None:
        """A written call runs faster than speech. While someone listens, wait until they have heard line `n`. If they stopped listening, go on."""
        while (heard := self.listening.get(place_id)) and (now := time.monotonic()) < heard[1] + STILL_THERE:
            if heard[0] >= n and now >= heard[1]:
                break
            await asyncio.sleep(0.1)

    def going(self, place_id: str | None = None) -> list[str]:
        """The calls that have not ended."""
        return [k for k in self.lines if place_id in (None, k) and k not in self.stopped and not (self.running.get(k) and self.running[k].done())]

    def tell(self, kind: str, place: str | None = None, **more) -> None:
        event = dict(type=kind, place=place, **more)
        self.began = self.began or time.monotonic()
        self.tape.append(dict(at=round(time.monotonic() - self.began, 2), **event))
        if kind not in ("partial", "sound"):
            self.log.append(event)
        if self.watcher:
            self.watcher(event)

    def clip(self, name: str | None) -> str | None:
        return f"/clips/{self.id}/{name}" if name else None

    async def run(self, *, defer_people=False) -> None:
        # connections opened in one burst can be refused, so they start a moment apart
        initial = [(p, line) for p, line in self.lines.values() if not defer_people or line.kind != "person"]
        tasks = {p.id: asyncio.create_task(self._one(p, line, i * 0.4)) for i, (p, line) in enumerate(initial)}
        self.running.update(tasks)
        await asyncio.gather(*tasks.values())
        if not defer_people:
            self.write_result()

    def write_result(self) -> None:
        self.tell("done", **self.ending())
        if not self.folder.exists():
            return                           # deleted meanwhile
        (self.folder / "result.json").write_text(json.dumps(
            dict(want=self.brief.want, area=self.brief.area, budget=self.brief.budget, results=[row(c) | {"facts": c.summary()["facts"]} for c in self.calls.values()],
                 quotes=self.board.as_dicts() + self.people.as_dicts(), transcripts={k: c.history for k, c in self.calls.items()}, spent=round(self.client.spent, 2)),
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
                call = self.calls[r["place"]["id"]]
                source = call.quote_source(call.board.latest(call.place.id))
                r["quote"]["en"] = call.history[source].get("en") if source is not None else None
                r["quote"]["clip"] = self.clip(r["quote"]["clip"])
        return dict(results=results, answer=answer(self.brief, results), moment=moment, spent=round(self.client.spent, 2))

    async def _think(self, line, work):
        """Work out what to say, but no longer than the call itself lasts."""
        gone = getattr(line, "gone", None)
        if gone is None:
            return await work
        thinking, left = asyncio.ensure_future(work), asyncio.ensure_future(gone.wait())
        try:
            await asyncio.wait({thinking, left}, return_when=asyncio.FIRST_COMPLETED)
            if thinking.done():
                return thinking.result()
            raise ConnectionError(line.why_gone)
        finally:
            left.cancel()
            if not thinking.done():
                thinking.cancel()

    async def _translate(self, brief: Brief, lang: str) -> Brief:
        """Asked for once, however many calls need it. A call may have questions of its own, added while it was going on."""
        if lang not in self.tongues:
            self.tongues[lang] = asyncio.ensure_future(in_language(self.client, replace(self.brief, limit=None), lang))
        try:
            whole = await asyncio.shield(self.tongues[lang])
        except Exception:
            self.tongues.pop(lang, None)
            raise
        if [q.label for q in brief.questions] != [q.label for q in whole.questions] or brief.about != whole.about:
            return await in_language(self.client, brief, lang)
        return replace(whole, budget=brief.budget)

    def _too_much(self, amount: int) -> bool:
        """All a call may know about the private limit: yes or no, for one amount."""
        return bool(self.brief.limit and amount > self.brief.limit)

    async def _one(self, place: Place, line, delay: float = 0) -> None:
        board = self.board_for(place.id)
        client = getattr(line, "client", None) or self.client
        make_call = getattr(line, "make_call", Call)
        call = self.calls[place.id] = make_call(client, replace(self.brief, limit=None), place, board, practice=line.kind == "practice", too_much=self._too_much, translate=self._translate)
        self.tell("state", place.id, state="waiting" if line.kind == "person" and not line.taken else "ringing")
        try:
            self.begun.add(place.id)
            if place.id in self.stopped:
                raise asyncio.CancelledError
            await asyncio.sleep(delay if self.real_time else 0)
            if not brief_in_language(self.brief, place.lang):
                await call.speak_in(place.lang)
                if not call.switched and place.lang not in self.brief.want_in:                # better a language everyone here knows than half a sentence
                    call.place = place = line.place = replace(place, lang="en-IN")
            await line.connect()
            self.tell("state", place.id, state="live", style=STYLES[call.style].name)
            say = call.start_again(self.known[place.id], self.brief.budget) if place.id in self.known else call.start()
            n, heard_at = 0, None
            while True:
                if isinstance(line, TextLine):
                    await self._keep_pace(place.id, n - 1)
                rival = say.rival and dict(name=say.rival.place_name, amount_text=beside_it(money(self.brief, say.rival.amount), [Charge(*x) for x in say.rival.separate], "en-IN"), clip=self.clip(say.rival.clip))
                self.tell("line", place.id, n=n, who="us", text=say.caption, en=say.english, move=say.move, lang=call.place.lang, rival=rival, offer=call.offer + call.extra if say.move in OFFERS and call.offer else None)
                ready, ours = time.monotonic(), call.history[-1]
                if line.kind == "person":
                    line.english = say.english
                if clip := await line.say(say.text):
                    ours["clip"] = clip
                if heard_at and getattr(line, "first_sound", None):          # where the silence before our line went, in seconds
                    ours["took"] = dict(end=line.wait_for_end, think=round(ready - heard_at, 2), voice=round(line.first_sound - ready, 2))
                if say.done:
                    break
                if call.place_turns >= MAX_TURNS:
                    say = call.finish()
                    if say.text:
                        n += 1
                        self.tell("line", place.id, n=n, who="us", text=say.caption, en=say.english, move=say.move, lang=call.place.lang, rival=None, offer=None)
                        if line.kind == "person":
                            line.english = say.english
                        if clip := await line.say(say.text):
                            call.history[-1]["clip"] = clip
                    break
                if hasattr(line, "guess"):
                    line.guess = call.guess
                words, clip = await line.hear()
                heard_at = time.monotonic()
                n += 2
                if isinstance(line, TextLine):
                    await self._keep_pace(place.id, n - 2)
                if words:
                    self.tell("line", place.id, n=n - 1, who="them", lang=call.place.lang, text=words, clip=self.clip(clip))
                quotes = len(board.quotes)
                say = await self._think(line, call.hear(words, clip, line.timing, getattr(line, "mixed", False), getattr(line, "tongue", (None, None))))
                if call.switched:
                    line.place = call.place
                    self.tell("language", place.id, n=n - 1, lang=call.place.lang)
                theirs = next((h for h in reversed(call.history) if h["who"] == "them"), {}) if words else {}
                if theirs.get("en") or theirs.get("untranslated"):
                    self.tell("gloss", place.id, n=n - 1, en=theirs.get("en") or NO_ENGLISH, missing="en" not in theirs)
                latest = board.latest(place.id) if len(board.quotes) > quotes else None
                now = row(call)
                self.tell("facts", place.id, n=n - 1, firm=latest.firm if latest else None, **{k: now[k] for k in (
                    "available", "instead", "amount", "amount_text", "first_amount", "first_text", "covers_text", "other_charges", "answers", "to_compare", "charges_clear", "went_up_from", "usual")})
                if getattr(line, "hung_up", False):
                    call.they_hung_up()
                    break
        except asyncio.CancelledError:
            if place.id not in self.stopped:
                raise
            call.outcome = self.stop_reason
        except OverBudget:
            call.outcome = "stopped at the spending limit"
        except ConnectionError as error:
            call.outcome = str(error)
        except Exception as error:  # one bad call must not end the others
            call.outcome = "the call broke"
            print("call failed", place.id, type(error).__name__, flush=True)
        finally:
            if call.outcome != "price agreed":
                board.withdraw(place.id)       # a call that broke or never settled backs no quote
            await line.close()
            await call.settle()
            self.tell("state", place.id, state="ended", outcome=call.outcome)

    def results(self) -> list[dict]:
        return sorted((row(call) | dict(kind=self.lines[key][1].kind) for key, call in self.calls.items()), key=rank)
