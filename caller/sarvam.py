"""Thin client for the Sarvam APIs we use, with a spending limit."""
import asyncio
import base64
import json
import os
import urllib.parse
from pathlib import Path

import httpx
import websockets

from .lines import STYLE

BASE = "https://api.sarvam.ai"
RATE = 16000                       # 16-bit mono PCM everywhere

LISTEN_MODEL = "sarvam-105b-conversations"
PRETEND_MODEL = "gemma4"            # plays the practice owners, so we are not testing a model against itself

# Rupees, from docs.sarvam.ai/api/pricing (December 2026)
TTS_PER_CHAR = 2 / 1000
STT_PER_SECOND = 0.49 / 60
DICTATE_PER_SECOND = 0.50 / 60
PAGE_PRICE = 1.0                    # Document AI, Extract, basic mode: one page
CHAT_PRICE = {LISTEN_MODEL: (10 / 1e6, 25 / 1e6), PRETEND_MODEL: (35 / 1e6, 90 / 1e6)}
PRISM_IN = 4 / 1e6
ROMAN_PER_CHAR = 2 / 1000


def setting(name: str, default: str = "") -> str:
    """From the environment, or else from .env."""
    if value := os.environ.get(name):
        return value
    for path in (Path(".env"), Path.home() / ".config/sarvam/env"):
        if path.exists():
            for line in path.read_text().splitlines():
                key, _, value = line.partition("=")
                if key.strip() == name and value.strip():
                    return value.strip().strip("'\"")
    return default


STATE = Path(setting("STATE_DIR")) if setting("STATE_DIR") else None       # on a server: the one folder where everything is kept


def load_key() -> str:
    if key := setting("SARVAM_API_KEY"):
        return key
    raise RuntimeError("Set SARVAM_API_KEY, or put it in .env")


LINES_KEPT = 80                     # about 15 MB
DOC_POLL = 2                        # seconds between asking whether a document has been read


class Pace:
    """Keeps one model under its per-minute limit without failing calls."""

    def __init__(self, per_minute: float, burst: int = 8):
        self.gap, self.burst = 60 / per_minute, burst
        self.next = 0.0

    async def wait(self) -> None:
        now = asyncio.get_running_loop().time()
        self.next = max(self.next, now - self.gap * self.burst) + self.gap
        if self.next > now:
            await asyncio.sleep(self.next - now)


class OverBudget(RuntimeError):
    pass


class LostLine(ConnectionError):
    pass


class Sarvam:
    def __init__(self, key: str | None = None, max_rupees: float | None = None):
        self._headers = {"api-subscription-key": key or load_key()}
        self.http = httpx.AsyncClient(base_url=BASE, headers=self._headers, timeout=30)
        self.max_rupees = max_rupees if max_rupees is not None else float(setting("MAX_RUPEES", "20"))
        self.spent = 0.0
        self.made: dict[tuple[str, str, str], bytes] = {}       # spoken lines, to play again at once
        # Pay-as-you-go limits: 60 a minute for sarvam-105b, 50 for hosted open models, 120 for Prism
        self.pace = {LISTEN_MODEL: Pace(56), PRETEND_MODEL: Pace(46), "sarvam-prism": Pace(110), "transliterate": Pace(56)}

    def _check(self, cost: float = 0) -> None:
        """Called before anything is sent, with what it will cost at most."""
        if self.spent >= self.max_rupees or self.spent + cost > self.max_rupees:
            raise OverBudget(f"Stopped: spent about ₹{self.spent:.2f} of the ₹{self.max_rupees:.0f} limit")

    async def _post(self, path: str, body: dict, paid: bool = False) -> dict:
        if not paid:
            self._check()
        for attempt in range(5):
            await self.pace[body["model"]].wait()
            r = await self.http.post(path, json=body)
            if r.status_code in (429, 500, 503) and attempt < 4:
                await asyncio.sleep(1.5 * 2**attempt)
                continue
            if r.status_code != 200:
                raise RuntimeError(f"Sarvam {path} {r.status_code}: {r.text[:300]}")
            return r.json()
        raise AssertionError

    async def chat(self, messages: list[dict], schema: dict | None = None, temperature=0.2, max_tokens=400,
                   model: str = LISTEN_MODEL, **more) -> str:
        body = dict(model=model, messages=messages, temperature=temperature, max_tokens=max_tokens, **more)
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "reply", "strict": True, "schema": schema}}
        price_in, price_out = CHAT_PRICE[model]
        held = len(json.dumps(body, ensure_ascii=False)) * price_in + max_tokens * price_out     # at least one character a token
        self._check(held)
        self.spent += held                      # so that calls running together cannot pass the limit between them
        real = 0
        try:
            out = await self._post("/v2/chat/completions", body, paid=True)
            use = out.get("usage") or {}
            real = use.get("prompt_tokens", 0) * price_in + use.get("completion_tokens", 0) * price_out
        finally:
            self.spent += real - held
        return out["choices"][0]["message"]["content"] or ""

    async def decide(self, state, questions: dict) -> dict:
        out = await self._post("/v2/systemone", dict(model="sarvam-prism", state=state, questions=questions))
        use = out.get("usage") or {}
        self.spent += (use.get("prompt_tokens") or use.get("input_tokens") or 0) * PRISM_IN
        return out["answers"]

    async def roman(self, text: str, lang: str = "auto") -> str:
        """Indian script in English letters (Hinglish, Romanised Telugu). Digits stay digits, so prices read the same."""
        self._check(len(text) * ROMAN_PER_CHAR)
        self.spent += len(text) * ROMAN_PER_CHAR
        for attempt in range(4):
            await self.pace["transliterate"].wait()
            r = await self.http.post("/transliterate", json=dict(input=text, source_language_code=lang, target_language_code="en-IN", numerals_format="international"))
            if r.status_code in (429, 500, 503) and attempt < 3:
                await asyncio.sleep(1.5 * 2**attempt)
                continue
            if r.status_code != 200:
                raise RuntimeError(f"Sarvam /transliterate {r.status_code}: {r.text[:300]}")
            return r.json()["transliterated_text"]
        raise AssertionError

    async def speak(self, text: str, lang: str, voice: str):
        """Yield PCM as it is made. The same line in the same voice is made, and paid for, once."""
        if made := self.made.get(key := (text, lang, voice)):
            self.made[key] = self.made.pop(key)      # used last
            for at in range(0, len(made), RATE // 5):
                yield made[at:at + RATE // 5]
            return
        self._check(len(text) * TTS_PER_CHAR)
        self.spent += len(text) * TTS_PER_CHAR
        body = dict(text=text, language_code=lang, model="bulbul:v4-flash", speaker=voice,
                    speech_sample_rate=RATE, output_audio_codec="linear16", enable_preprocessing=True, **STYLE.get(voice, {}))
        async with self.http.stream("POST", "/text-to-speech/stream", json=body) as r:
            if r.status_code != 200:
                raise RuntimeError(f"Sarvam speech {r.status_code}: {(await r.aread())[:300]!r}")
            odd, whole = b"", bytearray()
            async for chunk in r.aiter_bytes():
                chunk = odd + chunk
                cut = len(chunk) & ~1
                odd = chunk[cut:]
                if cut:
                    whole += chunk[:cut]
                    yield chunk[:cut]
        if whole:                                    # only a line that came to its end
            self.made[key] = bytes(whole)
            while len(self.made) > LINES_KEPT:
                self.made.pop(next(iter(self.made)))

    async def speak_all(self, text: str, lang: str, voice: str) -> bytes:
        return b"".join([c async for c in self.speak(text, lang, voice)])

    def listen(self, lang: str, silence_ms: int = 600, mode: str = "codemix") -> "Listener":
        self._check()
        return Listener(self, lang, silence_ms, mode)

    def dictation(self, lang: str) -> "Dictation":
        self._check()
        return Dictation(self, lang)

    async def extract(self, name: str, kind: str, data: bytes, schema: dict) -> dict | None:
        """The fields of a one-page document, or None if it could not be read. The file is sent on and not kept here."""
        self._check(PAGE_PRICE)
        self.spent += PAGE_PRICE                    # before it is sent. A job that fails later stays counted, to be safe
        r = await self.http.post("/doc-ai/v1/job/extract", files=dict(file=(name, data, kind)), data=dict(schema=json.dumps(schema), mode="basic"))
        if r.status_code not in (200, 201, 202):
            self.spent -= PAGE_PRICE                # it was not taken, so nothing is billed
            raise RuntimeError(f"Sarvam document {r.status_code}: {r.text[:300]}")
        job = f"/doc-ai/v1/job/{r.json()['job_id']}"
        async with asyncio.timeout(90):
            while (status := await self._get(f"{job}/status"))["status"] not in ("completed", "partially_completed", "failed", "rejected"):
                await asyncio.sleep(DOC_POLL)
        return (await self._get(f"{job}/results"))["result"] if status["status"] == "completed" else None

    async def _get(self, path: str) -> dict:
        for attempt in range(4):
            r = await self.http.get(path)
            if r.status_code not in (429, 500, 503) or attempt == 3:
                break
            await asyncio.sleep(1.5 * 2**attempt)
        if r.status_code != 200:
            raise RuntimeError(f"Sarvam document {r.status_code}: {r.text[:300]}")
        return r.json()


class Part(Sarvam):
    """The same connection with a spending limit of its own: one visitor's calls. What it spends also counts for the whole."""

    def __init__(self, whole: Sarvam, max_rupees: float):
        self.whole, self.max_rupees, self._spent = whole, max_rupees, 0.0
        self._headers, self.http, self.pace = whole._headers, whole.http, whole.pace
        self.made = whole.made

    @property
    def spent(self) -> float:
        return self._spent

    @spent.setter
    def spent(self, now: float) -> None:
        self.whole.spent += now - self._spent
        self._spent = now

    def _check(self, cost: float = 0) -> None:
        super()._check(cost)
        self.whole._check(cost)


def heard_as(lang: str) -> str:
    """Live listening calls Odia or-IN."""
    return "or-IN" if lang == "od-IN" else lang


class Listener:
    """Live transcription for one call. Feed PCM, read events. With "auto", each finished sentence says which language it was in."""

    FINAL, tail = "transcript.final", 0.9          # the event with the words to keep, and how long to wait for the last one

    def __init__(self, client: Sarvam, lang: str, silence_ms: int = 600, mode: str = "codemix"):
        self.client = client
        query = urllib.parse.urlencode(dict(
            language_code=heard_as(lang), model="saaras:v4", stream_type="fast", mode=mode,
            silence_duration_ms=silence_ms, timestamp_granularity="word"))
        self.url = f"wss://api.sarvam.ai/speech-to-text-realtime/ws?{query}"

    async def __aenter__(self):
        self.ws = await websockets.connect(self.url, additional_headers=self.client._headers)
        return self

    async def __aexit__(self, *_):
        await self.ws.close()

    async def feed(self, pcm: bytes) -> None:
        cost = len(pcm) / 2 / RATE * STT_PER_SECOND
        self.client._check(cost)
        self.client.spent += cost
        await self.ws.send(json.dumps(dict(event="audio_input", audio=base64.b64encode(pcm).decode())))

    async def end(self) -> None:
        """Nothing to say: a pause ends the turn."""

    async def events(self):
        try:
            async for raw in self.ws:
                event = json.loads(raw)
                if event.get("event") == "error":
                    raise LostLine(f"Sarvam transcription: {str(event)[:200]}")
                yield event
        except websockets.ConnectionClosedError as error:
            raise LostLine("Sarvam transcription disconnected") from error


class Dictation:
    """Sarvam Dictate, live: what the person meant to write, without "um" and corrected words, in Latin letters."""

    FINAL, tail = "dictation.final", 6

    def __init__(self, client: Sarvam, lang: str):
        self.client = client
        query = urllib.parse.urlencode(dict(language_code=heard_as(lang), model="dictate-v1", mode="translit", encoding="linear16", sample_rate=RATE))
        self.url = f"wss://api.sarvam.ai/v2/dictate/ws?{query}"

    async def __aenter__(self):
        async with asyncio.timeout(6):
            self.ws = await websockets.connect(self.url, additional_headers=self.client._headers)
            try:
                if json.loads(await self.ws.recv()).get("event") != "session.begin":
                    raise LostLine("Sarvam dictation did not start")
            except BaseException:
                await self.ws.close()
                raise
        return self

    async def __aexit__(self, *_):
        await self.ws.close()

    async def feed(self, pcm: bytes) -> None:
        cost = len(pcm) / 2 / RATE * DICTATE_PER_SECOND
        self.client._check(cost)
        self.client.spent += cost
        await self.ws.send(json.dumps(dict(event="audio_input", audio=base64.b64encode(pcm).decode())))

    async def end(self) -> None:
        await self.ws.send(json.dumps(dict(event="end")))

    async def events(self):
        try:
            async for raw in self.ws:
                event = json.loads(raw)
                if event.get("event") == "session.end":
                    return
                if event.get("event") == "error" and event.get("is_fatal"):
                    raise LostLine(f"Sarvam dictation: {str(event)[:200]}")
                yield event
        except websockets.ConnectionClosedError as error:
            raise LostLine("Sarvam dictation disconnected") from error
