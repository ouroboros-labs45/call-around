"""Live talk: the visitor plays the owner of a PG, she calls about a room, out loud, both ways at once.

Tap once and talk. The microphone stays open. She answers out loud, in 3 to 10 words, reacting first. He can cut her off
mid-line: on the first sound of his voice her volume drops at once; one stop word ("ruko", "nahi", "ek minute"...) or
two real words stop her, and her memory keeps only the part he heard. "haan", "hmm", "achha" never stop her; if it was
only noise her volume comes back. A short "hmm" covers thinking that takes long, never the same one twice, not every turn.

Her lines go through caller/talk.py and caller/write.py: the same money rules and honesty checks, in front of the voice.
No audio is saved. The page says she is an AI and nothing is recorded before the microphone opens. One talk holds a
few rupees and lasts at most three minutes.

Messages, page to here: binary = microphone, 16-bit 16 kHz mono; {"type": "start"}, {"type": "tap"} (cut her off),
{"type": "played", "id", "s"} (how much of her line was heard when it stopped or ended), {"type": "bye"}.
Here to page: {"type": "her", "id", "text", "en"}, {"type": "audio", "id", "pcm": base64}, {"type": "flush", "id"}
(no more audio for this line), {"type": "duck"}, {"type": "unduck"}, {"type": "stop", "id"}, {"type": "him", "text",
"final"}, {"type": "thinking"}, {"type": "end", "why"}, {"type": "took", ...}.
"""
import asyncio
import base64
import json
import math
import random
import re
import time
import urllib.parse
from pathlib import Path

import websockets
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse

from . import talk as T
from .lines import ASKS_RECORDED, ASKS_WHO, VOICES
from .sarvam import RATE, STT_PER_SECOND, TTS_PER_CHAR, OverBudget
from .sarvam import setting

HOLD = 4.0                     # rupees held for one talk
LONGEST = 180                  # seconds
SILENCE_MS = 400               # his pause that ends a turn
FILL_AFTER = 0.6               # seconds of thinking before a "hmm" may cover it
WRITE_BUDGET = 3.0             # seconds she may take to write and check a line
APP = Path(__file__).resolve().parent.parent / "app"
LANG = "hi-IN"

NEED = "a room in a PG in Ameerpet for a working woman, from 1 January, with food"
OPEN = (
    "हैलो, Ameerpet में working ladies के लिए PG room चाहिए, 1 January से, food के साथ। कोई खाली है?",
    "Hello, looking for a PG room in Ameerpet for a working woman, from 1 January, with food. Is anything free?",
)
ITEMS = lambda: [
    T.Item("rent", "rent: how much a month, and what it includes", ("महीने का rent कितना है?", "What is the rent a month?")),
    T.Item("room", "rooms: sharing or single, free from when", ("room sharing है या single?", "Is the room sharing or single?")),
    T.Item("food", "food: which meals, every day or not", ("खाना कौन-कौन से time मिलता है?", "Which meals do you give?")),
    T.Item("electricity", "electricity: meter or fixed, how it is charged", ("बिजली का कैसे है, meter अलग है?", "How is electricity, is there a separate meter?")),
    T.Item("water", "water: hours, drinking water", ("पानी चौबीस घंटे रहता है?", "Is there water all day?")),
    T.Item("gate", "gate time and coming back late", ("रात को gate कब बंद होता है?", "When does the gate close at night?")),
    T.Item("deposit", "deposit: how much and how it comes back, notice", ("deposit वापस कैसे मिलता है?", "How does the deposit come back?")),
    T.Item("extras", "other charges: maintenance, wifi, anything on top", ("और कोई charge ऊपर से लगता है?", "Is there any other charge on top?")),
    T.Item("visit", "visit time: when someone can come see the room", ("देखने के लिए किस time आना ठीक रहेगा?", "What time is good to come see the room?")),
]
# Thinking covers: short, nothing in them can agree to anything. Never the same twice running, not every turn.
FILLS = ["हम्म…", "अच्छा…", "अच्छा, हम्म…", "हाँ…", "ओह, अच्छा…"]
AM_AI = ("मैं AI assistant हूँ, किसी के लिए room पूछ रही हूँ।", "I'm an AI assistant, asking about a room for someone.")
BIGGEST_FRAME = 64_000           # bytes: a mic chunk is 3,200
BIGGEST_TEXT = 2_000
BYE = ("बढ़िया, सारी details note कर ली हैं, फिर बताती हूँ।", "Great, noted all the details, will get back to you.")

# Said over her: one of these stops her even alone. Partials come in Devanagari, finals in mixed script.
STOP = re.compile(r"रुक|रूक|ruk|नहीं|नही|nahi|nahin|एक\s*(?:मिनट|minute)|ek\s*min|सुन|sun(?:o|iye|ie)\b|सॉरी|sorry|what\??$|क्या\?|wait|वेट|हैलो|hello", re.I)
# These never stop her: he is only listening.
BACK = re.compile(r"^(?:हाँ|हां|हा|हम्म*|हम|हूँ|हूं|अच्छा|अच्छ|जी|ओके|ok|okay|ठीक|है|haan|han|hmm+|hm|achha|acha|ji|theek|right|yes|ya|हाँजी|हांजी)$", re.I)
# "Are you a robot?" in the ways ASKS_WHO may miss: answered with the fixed honest line, never by the model.
ROBOT = re.compile(r"\bbot\b|बॉट|robot|रोबोट|इंसान|insaan|insan\b|machine|मशीन|\bAI\b|ए\s?आई|असली|asli|computer|कंप्यूटर|\bhuman\b|real person|"
                   r"మనిషి|మనిషివా|రోబో|బాట్|యంత్ర|నిజమైన|माणूस|यंत्र|மனித|மனுஷ|ரோபோ|இயந்திர|মানুষ|রোবট|যন্ত্র|ಮನುಷ್ಯ|ರೋಬೋ|ಯಂತ್ರ", re.I)
WORD = re.compile(r"[\w\u0900-\u097F]+")


def words(text: str) -> list[str]:
    return [w.lower() for w in WORD.findall(text)]


def over_her(text: str, hers: str) -> str:
    """What in this partial is not her own line coming back, and not a "haan": 'stop', 'talk' or ''."""
    if STOP.search(text):
        return "stop"
    mine = set(words(hers))
    real = [w for w in words(text) if w not in mine and not BACK.match(w)]
    return "talk" if len(real) >= 2 else ""


class Voice:
    """One line of hers, made sentence by sentence over Bulbul's WebSocket. Closing the socket is the only way to stop it."""

    URL = "wss://api.sarvam.ai/text-to-speech/ws?model=bulbul:v4-flash&send_completion_event=true"

    def __init__(self, client, voice: str):
        self.client, self.voice, self.ws = client, voice, None

    async def open(self):
        self.ws = await websockets.connect(self.URL, additional_headers=self.client._headers, open_timeout=5)
        try:
            await self._config()
        except BaseException:
            await self.ws.close()                  # cancelled or failed half way: nothing stays open
            raise
        return self

    async def _config(self):
        await self.ws.send(json.dumps(dict(type="config", data=dict(
            language_code=LANG, speaker=self.voice, pace=1.1, temperature=0.8, speech_sample_rate=RATE,
            output_audio_codec="linear16", min_buffer_size=30, max_chunk_length=150, enable_preprocessing=True))))

    async def say(self, text: str):
        """Yield PCM as it is made."""
        self.client._check(len(text) * TTS_PER_CHAR)
        self.client.spent += len(text) * TTS_PER_CHAR
        await self.ws.send(json.dumps(dict(type="text", data=dict(text=text))))
        await self.ws.send(json.dumps(dict(type="flush")))
        async for raw in self.ws:
            got = json.loads(raw)
            if got.get("type") == "audio":
                yield base64.b64decode(got["data"]["audio"])
            elif got.get("type") == "event" and got.get("data", {}).get("event_type") == "final":
                return
            elif got.get("type") == "error":
                raise RuntimeError(f"Sarvam voice: {str(got)[:200]}")

    async def close(self):
        if self.ws:
            await self.ws.close()


def close_later(task: asyncio.Task | None) -> None:
    """A Bulbul socket being opened when nobody wants it any more: close it whenever it is ready."""
    if not task:
        return
    def shut(t):
        if not t.cancelled() and not t.exception():
            asyncio.ensure_future(t.result().close())
    task.add_done_callback(shut) if not task.done() else shut(task)


class Live:
    def __init__(self, page: WebSocket, client):
        self.page, self.client = page, client
        self.talk = T.Talk(ITEMS(), NEED, LANG, max_turns=12)
        self.voice = VOICES.get(LANG, "ritu_hi_conversation")
        self.started = time.monotonic()
        self.line = None             # {"id", "text", "en", "sent": seconds of audio sent, "done": all sent}
        self.playing = False         # the page is still playing her line
        self.ducked = False
        self.heard: list[str] = []   # his finals since her last line
        self.thinking: asyncio.Task | None = None
        self.speaking: asyncio.Task | None = None
        self.cut = ""                # what he heard of her last line, if he cut her off
        self.last_fill = ""
        self.fill_turns = 0
        self.fills: list[int] = []
        self.ear = None
        self.quiet_at = 0.0
        self.his_voice = False
        self.early: list[bytes] = []   # microphone before Saaras is ready
        self.n = 0
        self.over = False
        self.ready_voice: asyncio.Task | None = None
        self.failed: BaseException | None = None

    async def send(self, **message):
        try:
            await self.page.send_text(json.dumps(message, ensure_ascii=False))
        except Exception:
            self.over = True

    # ---- her side ----

    def _voice(self) -> asyncio.Task:
        """A Bulbul socket opened ahead, so that it is ready when the line is."""
        if not self.ready_voice or self.ready_voice.done() and self.ready_voice.exception():
            self.ready_voice = asyncio.create_task(Voice(self.client, self.voice).open())
        return self.ready_voice

    async def speak(self, text: str, en: str, kind: str, source: str = "fixed"):
        self.n += 1
        line = self.line = dict(id=self.n, text=text, en=en, sent=0.0, done=False, kind=kind)
        T.add(self.talk, "her", text, en, source=source, kind=kind)
        await self.send(type="her", id=line["id"], text=text, en=en, kind=kind)
        task, self.ready_voice = self._voice(), None
        try:
            voice = await asyncio.shield(task)
        except asyncio.CancelledError:
            close_later(task)
            raise
        self.playing = True
        try:
            first = None
            async for pcm in voice.say(text):
                if first is None:
                    first = time.monotonic()
                line["sent"] += len(pcm) / 2 / RATE
                await self.send(type="audio", id=line["id"], pcm=base64.b64encode(pcm).decode())
            line["done"] = True
            await self.send(type="flush", id=line["id"])
            return first
        finally:
            await voice.close()
            if self.line is line and not self.over:
                self._voice()                      # the next one opens now, while he talks

    async def fill(self):
        """A short "hmm" while she thinks: not every turn, never the same as last time. Made once, kept."""
        if self.fill_turns or random.random() < 0.35:
            self.fill_turns = max(0, self.fill_turns - 1)
            return
        self.fill_turns = 1                       # at most every other turn
        word = random.choice([f for f in FILLS if f != self.last_fill])
        self.last_fill = word
        pcm = await self.client.speak_all(word, LANG, self.voice)
        self.n += 1
        self.fills.append(self.n)
        await self.send(type="her", id=self.n, text=word, en="", kind="fill")
        self.playing = True
        await self.send(type="audio", id=self.n, pcm=base64.b64encode(pcm).decode())
        await self.send(type="flush", id=self.n)

    async def reply(self):
        """His turn is over: she writes a line, a "hmm" covering a long think, then speaks it."""
        heard, self.heard = " ".join(self.heard).strip(), []
        if not heard:
            return
        began = time.monotonic()
        T.add(self.talk, "him", heard)
        if ASKS_WHO.search(heard) or ASKS_RECORDED.search(heard) or ROBOT.search(heard):
            self.cut = ""
            await self.speak(*AM_AI, kind="fixed")    # who she is is never written by the model
            return
        noting = asyncio.create_task(T.note(self.client, self.talk, (self.talk.her or [{"line": ""}])[-1]["line"], heard))
        self._voice()
        bye = time.monotonic() - self.started > LONGEST - 20
        if bye:
            self.talk.max_turns = len(self.talk.her)
        writing = None
        try:
            done, _ = await asyncio.wait({noting}, timeout=FILL_AFTER)
            filled = False
            if not done:
                await self.fill()
                filled = True
            try:
                asked, told = await asyncio.wait_for(asyncio.shield(noting), 1.2)
                T.tick(self.talk, asked, told)
            except (asyncio.TimeoutError, ValueError, KeyError, TypeError):
                pass
            writing = asyncio.create_task(T.next_line(self.client, self.talk, heard, time.monotonic() + WRITE_BUDGET, live=True, cut=self.cut))
            if not filled:
                done, _ = await asyncio.wait({writing}, timeout=max(0.05, FILL_AFTER - (time.monotonic() - began)))
                if not done:
                    await self.fill()
            written = await writing
            wrote = time.monotonic() - began
        finally:
            for t in (writing, noting):
                if t and not t.done():
                    t.cancel()
            await asyncio.gather(*(t for t in (writing, noting) if t), return_exceptions=True)     # gone before we go on, nothing left running
        self.cut = ""
        waited = time.monotonic()
        while self.his_voice and time.monotonic() - waited < 3:
            await asyncio.sleep(0.05)              # he started again: let him finish (his next words replace this turn)
        leaving = T.closing(self.talk) or bye
        first = await self.speak(written.line, written.en, "leave" if leaving else "talk", written.source)
        await self.send(type="took", write=round(wrote, 2), voice=round((first or time.monotonic()) - began - wrote, 2),
                        total=round((first or time.monotonic()) - began, 2), source=written.source, broke=written.broke[:2])
        if leaving:
            await asyncio.sleep(0.5)
            await self.end("She said goodbye")

    async def end(self, why: str):
        if not self.over:
            found = [dict(key=i.key, said=i.value) for i in self.talk.items if i.value]      # his own words, shown only to him
            await self.send(type="end", why=why, score=T.score(self.talk), found=found)
        self.over = True

    # ---- his side ----

    def stop_her(self, how: str):
        """Cut her off: no more audio, and the page stops what it has. Her memory keeps what he heard (see played)."""
        line = self.line
        if self.speaking and not self.speaking.done():
            self.speaking.cancel()
        if line:
            asyncio.create_task(self.send(type="stop", id=line["id"], how=how))
        self.playing, self.ducked = False, False

    def played(self, n: int, s: float, ended: bool):
        """How much of her line he heard. A line cut short is kept only that far, in her memory."""
        self.quiet_at = time.monotonic()
        line = self.line
        if line and n != line["id"] and n < self.n and n not in self.fills[-1:]:
            return                                 # an old line
        if line and n in self.fills and line["id"] > n:
            return                                 # a "hmm" ended and her line has begun
        self.playing = False
        if not line or line["id"] != n or ended and line["done"]:
            return
        total = max(line["sent"], 0.1) if line["done"] else max(line["sent"], len(line["text"]) / 13)
        keep = int(len(line["text"]) * min(1.0, s / total))
        part = line["text"][:keep].rsplit(" ", 1)[0] if keep < len(line["text"]) else line["text"]
        self.cut = part
        for x in reversed(self.talk.log):
            if x["who"] == "her" and x["line"] == line["text"]:
                x["line"], x["en"], x["kind"] = (part + "—") if part else "—", f"(cut off) {x['en']}", x.get("kind", "talk")
                break

    async def ears(self):
        """Saaras, live, with its voice detector. Partials while she speaks decide whether he is cutting her off."""
        query = urllib.parse.urlencode(dict(language_code=LANG, model="saaras:v4", stream_type="fast", mode="codemix",
                                            silence_duration_ms=SILENCE_MS))
        self.ear = await websockets.connect(f"wss://api.sarvam.ai/speech-to-text-realtime/ws?{query}",
                                            additional_headers=self.client._headers, open_timeout=5)
        async for raw in self.ear:
            e = json.loads(raw)
            kind, text = e.get("event"), (e.get("text") or "").strip()
            her = self.line["text"] if self.line else ""
            if kind in ("vad.speech_start", "vad.speech_end"):
                self.his_voice = kind == "vad.speech_start"
            if kind == "vad.speech_start":
                if self.thinking and not self.thinking.done() and not self.speaking:
                    pass                               # he goes on: what she was about to say may no longer fit, see final
                if self.playing:
                    self.ducked = True
                    await self.send(type="duck")
            elif kind == "transcript.partial" and text:
                if self.playing:
                    how = over_her(text, her)
                    if how:
                        self.stop_her(how)
                if not self.playing:
                    await self.send(type="him", text=text, final=False)
            elif kind == "vad.speech_end":
                if self.ducked and self.playing:
                    self.ducked = False
                    await self.send(type="unduck")
            elif kind == "transcript.final" and text:
                if self.playing and not over_her(text, her):
                    continue                           # a "haan" or her own voice coming back
                if all(BACK.match(w) for w in words(text)) and time.monotonic() - self.quiet_at < 1.5:
                    continue                           # a "haan" as she finished: he is listening, not taking a turn
                await self.send(type="him", text=text, final=True)
                self.heard.append(text)
                if self.thinking and not self.thinking.done():
                    self.thinking.cancel()             # he said more before she spoke: answer all of it
                    if self.talk.log and self.talk.log[-1]["who"] == "him":
                        self.heard.insert(0, self.talk.log.pop()["line"])
                self.thinking = asyncio.create_task(self._turn())
            elif kind == "error":
                raise RuntimeError(f"Sarvam listening: {str(e)[:200]}")

    async def _turn(self):
        while self.playing and not self.over:          # a line still playing (he spoke over the end of it): let it end
            await asyncio.sleep(0.05)
        self.speaking = asyncio.current_task()
        try:
            await self.reply()
        except asyncio.CancelledError:
            pass
        except BaseException as error:              # OverBudget, a voice that failed: the talk ends, see run()
            self.failed = error
        finally:
            if self.speaking is asyncio.current_task():
                self.speaking = None

    async def run(self):
        ears = asyncio.create_task(self.ears())
        try:
            await self.send(type="ready")
            self.thinking = asyncio.create_task(self._opening())
            while not self.over:
                if ears.done():
                    ears.result()
                    break
                if self.failed:
                    raise self.failed
                if time.monotonic() - self.started > LONGEST:
                    await self.end("Three minutes are up")
                    break
                try:
                    message = await asyncio.wait_for(self.page.receive(), max(0.05, min(1, LONGEST - (time.monotonic() - self.started))))
                except asyncio.TimeoutError:
                    continue
                if message["type"] == "websocket.disconnect":
                    break
                if len(message.get("bytes") or b"") > BIGGEST_FRAME or len(message.get("text") or "") > BIGGEST_TEXT:
                    await self.end("That was too much at once")
                    break
                if pcm := message.get("bytes"):
                    cost = len(pcm) / 2 / RATE * STT_PER_SECOND
                    self.client._check(cost)
                    self.client.spent += cost
                    if self.ear is None:
                        self.early.append(pcm)
                        continue
                    for chunk in self.early + [pcm]:
                        await self.ear.send(json.dumps(dict(event="audio_input", audio=base64.b64encode(chunk).decode())))
                    self.early = []
                elif text := message.get("text"):
                    got = json.loads(text)
                    if not isinstance(got, dict):
                        continue
                    if got.get("type") == "tap":
                        self.stop_her("tap")
                    elif got.get("type") == "played":
                        try:
                            n, s = int(got.get("id", 0)), float(got.get("s", 0))
                        except (TypeError, ValueError):
                            continue
                        if math.isfinite(s) and s >= 0:
                            self.played(n, s, bool(got.get("ended")))
                    elif got.get("type") == "bye":
                        await self.end("You ended the talk.")       # he hung up: he still sees what she had on him
                        break
        except OverBudget:
            await self.end("This talk has used what it may spend")
        finally:
            self.over = True
            for t in (ears, self.thinking, self.speaking):
                if t and not t.done():
                    t.cancel()
            close_later(self.ready_voice)
            self.ready_voice = None
            if self.ear is not None:
                await self.ear.close()

    async def _opening(self):
        await asyncio.sleep(0.4)
        self.speaking = asyncio.current_task()
        try:
            await self.speak(*OPEN, kind="fixed")
        except asyncio.CancelledError:
            pass
        except BaseException as error:
            self.failed = error
        finally:
            self.speaking = None


NOT_NOW = {"human": "One moment, checking your browser. Tap again.", "network": "Your network has used its share for today. Come back tomorrow.",
           "share": "Today's share is used up. Come back tomorrow.", "daily_searches": "You've used today's tries. Come back tomorrow.","daily_links": "You've had today's talk. Come back tomorrow.", "off": "Talking is off right now.",
           "budget": "Today's talks are used up. Come back tomorrow.", "busy": "She's on another call. Try again in a minute."}


def router(hold) -> APIRouter:
    """hold(rupees) -> (run, client): money set aside for one talk, and a client that can spend no more than that.
    Whoever gives hold settles the run when the socket closes (server.py: Private, through visit.run)."""
    r = APIRouter()
    if setting("LIVE_TALK", "") != "1":
        return r                                  # off unless LIVE_TALK=1

    @r.get("/live")
    async def page():
        return FileResponse(APP / "live.html", media_type="text/html", headers={"Cache-Control": "no-cache"})

    @r.websocket("/live/ws")
    async def talk(socket: WebSocket):
        await socket.accept()
        try:
            _, client = hold(HOLD)
        except Exception as error:
            why = NOT_NOW.get(getattr(error, "why", ""), "Not now. Try again later.")
            await socket.send_text(json.dumps(dict(type="end", why=why)))
            return await socket.close()
        try:
            await Live(socket, client).run()
        except WebSocketDisconnect:
            pass
        except Exception as error:
            print("live talk ended by", type(error).__name__, flush=True)      # never the error text: it can carry his words
            try:
                await socket.send_text(json.dumps(dict(type="end", why="The line dropped")))
            except Exception:
                pass
        finally:
            try:
                await socket.close()
            except Exception:
                pass

    return r
