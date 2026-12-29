"""Outbound Vobiz calls. Only the local app can start one. The public door handles its media."""
import asyncio
import base64
import json
import re
import secrets
import sqlite3
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs

import httpx
from fastapi import HTTPException, Request, Response, WebSocket, WebSocketDisconnect

from .agent import NO_AI, STOP, Call, Place
from .person import CLOSED, LONGEST, PersonLine
from .sarvam import PRISM_IN, RATE, Part

INDIA = timezone(timedelta(hours=5, minutes=30))
MOBILE = re.compile(r"\+91[6-9][0-9]{9}")
RING = 30
SPEECH = 10   # rupees reserved for Sarvam per call
RECORDING = "did not want the call recorded"
API = "https://api.vobiz.ai/api/v1/Account"
pending = {}


class PhoneBudget(Part):
    async def decide(self, state, questions):
        # Prism reports its token count after the request. Hold a generous allowance
        # for the input and instructions while other calls are spending in parallel.
        hold = (len(json.dumps([state, questions])) + 4096) * PRISM_IN
        self._check(hold)
        self.spent += hold
        try:
            return await super().decide(state, questions)
        finally:
            self.spent -= hold


def now():
    return datetime.now(INDIA)


def allowed_time():
    return 10 <= now().hour < 19


@dataclass(frozen=True)
class Settings:
    account: str
    token: str = field(repr=False)
    source: str
    base: str
    ledger: Path
    cost: int
    slots: int
    daily: int
    rupees: int

    @property
    def per_call(self):
        return self.cost + SPEECH

    def check(self, numbers):
        if not allowed_time():
            raise ValueError("Call from 10 am to 7 pm India time.")
        if not 1 <= len(numbers) <= self.slots or pending:
            raise ValueError(f"Choose up to {self.slots} places and wait for other calls to end.")
        if any(not MOBILE.fullmatch(n) for n in numbers):
            raise ValueError("Use an Indian mobile number.")
        if len(set(numbers)) != len(numbers):
            raise ValueError("Use each number once.")

    def reserve(self, numbers):
        """One transaction for the whole search. Charge attempts even if the network fails."""
        self.check(numbers)
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.ledger)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS blocked (number TEXT PRIMARY KEY)")
            db.execute("CREATE TABLE IF NOT EXISTS attempts (day TEXT, number TEXT, cost INTEGER, PRIMARY KEY(day, number))")
            db.execute("BEGIN IMMEDIATE")
            day = now().date().isoformat()
            for number in numbers:
                if db.execute("SELECT 1 FROM blocked WHERE number=?", (number,)).fetchone():
                    raise ValueError("This number asked us to stop.")
                if db.execute("SELECT 1 FROM attempts WHERE day=? AND number=?", (day, number)).fetchone():
                    raise ValueError("We already tried this number today.")
            count, spent = db.execute("SELECT count(*), coalesce(sum(cost),0) FROM attempts WHERE day=?", (day,)).fetchone()
            if count + len(numbers) > self.daily:
                raise ValueError("Daily call limit reached.")
            if spent + len(numbers) * self.per_call > self.rupees:
                raise ValueError("Daily rupee limit reached.")
            db.executemany("INSERT INTO attempts VALUES (?,?,?)", [(day, n, self.per_call) for n in numbers])

    def block(self, number):
        self.ledger.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.ledger)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS blocked (number TEXT PRIMARY KEY)")
            db.execute("INSERT OR IGNORE INTO blocked VALUES (?)", (number,))


def settings(folder: Path):
    """Read only the project's .env. Require a confirmed rate and channel count."""
    try:
        values = {}
        for raw in Path(".env").read_text().splitlines():
            key, _, value = raw.partition("=")
            values[key.strip()] = value.strip().strip("'\"")
        if values.get("REAL_CALLS") != "1" or values.get("PUBLIC_HOST") or values.get("PUBLIC"):
            return None
        account, token = values["VOBIZ_AUTH_ID"], values["VOBIZ_AUTH_TOKEN"]
        source, base = values["VOBIZ_FROM"], values["PHONE_URL"].rstrip("/")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", account) or not re.fullmatch(r"[!-~]+", token):
            return None
        if not re.fullmatch(r"\+91[1-9][0-9]{9}", source) or not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]+)?", base):
            return None
        cost = int(values["PHONE_COST"])
        slots = min(4, int(values["PHONE_SLOTS"]))
        daily = int(values.get("PHONE_DAILY") or 4)
        rupees = int(values.get("PHONE_RUPEES") or 80)
        if not all(0 < x <= 100000 for x in (cost, slots, daily, rupees)):
            return None
        return Settings(account, token, source, base, folder / "phone.sqlite3", cost, slots, daily, rupees)
    except (OSError, KeyError, ValueError):
        return None


# Check the original words even during a cut-in or if they hang up before the model replies.
REFUSAL = re.compile(
    r"\b(?:no|stop|never|don't|do not|not|turn off|quit|without) (?:the |any |this )?(?:record\w*|ai\b|bot\b|robot\b)"
    r"|\b(?:record\w*|ai|bot|robot)\b.{0,32}\b(?:stop|no|not|don't|do not|off|refuse|object|against|unacceptable)\b"
    r"|\b(?:don't|do not|won't|will not|can't|cannot|refuse to|object to|against|no consent|dislike|hate)\b.{0,40}\b(?:record\w*|ai|bot|robot)\b"
    r"|\b(?:talk|speak) to (?:a |an )?(?:human|person)\b"
    r"|(?:रिकॉर्ड|रिकार्ड|रिकॉर्डिंग|एआई|AI|record).{0,15}(?:मत|नहीं|बंद|వద్దు|చేయక)"
    r"|(?:मत|नहीं|వద్దు).{0,12}(?:रिकॉर्ड|రికార్డ్|record|AI)", re.I)


def refusal(words):
    words = words.replace("’", "'")
    if STOP.search(words) or re.search(r"\b(?:no more calls|remove my number|never ring|don't ring|don't ever call|never phone)\b", words, re.I):
        return "asked us to stop"
    if REFUSAL.search(words):
        return RECORDING if re.search(r"record|रिकॉर्ड|रिकार्ड|రికార్డ్", words, re.I) else NO_AI
    return None


class Refused(Exception):
    pass


class PhoneCall(Call):
    """Keep the bargaining rules, but skip the second attempt to persuade a reluctant person."""
    def start(self):
        return self._say("available", prefix=self._fixed("am_ai"))

    async def _listen(self, words):
        heard = await super()._listen(words)
        reason = refusal(heard.get("english") or "")
        if heard["wants_no_calls"] or heard["refuses_ai"] or heard.get("refuses_recording") or reason:
            self.line.refuse(reason or (RECORDING if heard.get("refuses_recording") else
                                        NO_AI if heard["refuses_ai"] else "asked us to stop"))
            raise Refused
        return heard

    async def hear(self, words, clip=None, timing=None, mixed=False, tongue=(None, None)):
        try:
            if reason := refusal(words):
                self.line.refuse(reason)
            if self.line.refused:
                raise Refused
            if words and mixed:  # a mixed turn can still contain a request to stop
                await self._listen(words)
            return await super().hear(words, clip, timing, mixed, tongue)
        except Refused:
            self.board.withdraw(self.place.id)
            self.outcome = self.line.refused
            return self._say("bye_stop" if self.outcome == "asked us to stop" else "bye_ai", done=True)


class Media:
    """Adapt Vobiz JSON events to the socket used by PersonLine. Both sides use raw 16 kHz PCM."""
    def __init__(self, socket, stream, line):
        self.socket, self.stream, self.line = socket, stream, line
        self.checkpoint = 0
        self.played = asyncio.Event()

    async def send_bytes(self, pcm):
        for offset in range(0, len(pcm), RATE // 5):
            await self.socket.send_json(dict(event="playAudio", streamId=self.stream, media=dict(
                contentType="audio/x-l16", sampleRate=RATE, payload=base64.b64encode(pcm[offset:offset + RATE // 5]).decode())))

    async def send_text(self, raw):
        event = json.loads(raw)["type"]
        if event == "hush":
            await self.socket.send_json(dict(event="clearAudio", streamId=self.stream))
        elif event == "ended":
            await self.socket.send_json(dict(event="stop", streamId=self.stream))

    async def mark(self):
        self.checkpoint += 1
        self.played.clear()
        await self.socket.send_json(dict(event="checkpoint", streamId=self.stream, name=str(self.checkpoint)))

    async def receive(self):
        while True:
            try:
                data = await self.socket.receive_json()
                if data["event"] == "media":
                    pcm = base64.b64decode(data["media"]["payload"], validate=True)
                    if len(pcm) % 2:
                        raise ValueError
                    return {"type": "websocket.receive", "bytes": pcm}
                if data["event"] == "playedStream" and data.get("name") == str(self.checkpoint):
                    # The next inbound frame may already be their answer, before the
                    # task waiting for playback gets a chance to run.
                    self.line.speaking = self.line.loud = False
                    self.played.set()
                    return {"type": "websocket.receive", "text": "quiet"}
            except (WebSocketDisconnect, ValueError, KeyError, TypeError):
                return {"type": "websocket.receive", "text": "hangup"}

    async def close(self):
        await self.socket.close()


class PhoneLine(PersonLine):
    def __init__(self, hunt, place, number, config):
        super().__init__(hunt, place)
        self.number, self.config = number, config
        self.taken = True
        self.secret = secrets.token_urlsafe(32)
        self.url = f"{config.base}/phone/{self.secret}"
        self.api = f"{API}/{config.account}/Call/"
        self.headers = {"X-Auth-ID": config.account, "X-Auth-Token": config.token}
        self.uuid = None
        self.refused = None
        self.protected = True
        self.ready = asyncio.Event()

    def make_call(self, *args, **kwargs):
        call = PhoneCall(*args, **kwargs)
        call.line = self
        call.schema["properties"]["refuses_recording"] = {"type": "boolean"}
        call.schema["required"].append("refuses_recording")
        call.prompt += "\nSet refuses_recording if they object to being recorded, even indirectly. A question alone is not an objection."
        return call

    def refuse(self, reason):
        if not self.refused:
            self.config.block(self.number)
            self.refused = reason

    def transcript(self, text):
        if reason := refusal(text):
            self.refuse(reason)

    async def connect(self):
        if not allowed_time():
            raise ConnectionError("Call from 10 am to 7 pm India time.")
        self.cutoff = asyncio.get_running_loop().call_later(LONGEST, self._leave, "The call reached its time limit")
        try:
            async with httpx.AsyncClient(timeout=8) as http:
                response = await http.post(self.api, headers=self.headers, json={
                    "from": self.config.source[1:], "to": self.number[1:], "answer_url": self.url + "/answer",
                    "hangup_url": self.url + "/hangup", "machine_detection": "hangup",
                    "ring_timeout": RING, "time_limit": LONGEST})
                response.raise_for_status()
                uid = response.json()["request_uuid"]
                if not isinstance(uid, str) or not re.fullmatch(r"[0-9a-fA-F-]{36}", uid):
                    raise ValueError
                self.uuid = uid
                self.ready.set()
            async with asyncio.timeout(RING + 15):
                await super().connect()
        except TimeoutError:
            raise ConnectionError("Nobody picked up") from None
        except (httpx.HTTPError, KeyError, ValueError):
            raise ConnectionError("The phone service could not start the call") from None

    async def say(self, text):
        self.protected = not self.turn or self.hunt.calls[self.place.id].said_bye
        return await super().say(text)

    async def _play(self, sound, voice):
        if not await super()._play(sound, voice):
            self._leave("The connection dropped")
            return True
        if self.gone.is_set() or self.interrupted.is_set():
            return True
        if not sound:
            raise ConnectionError("No audio from the voice service")
        socket = self.socket
        if not socket:
            self._leave("The connection dropped")
            return True
        await socket.mark()
        stops = [asyncio.create_task(event.wait()) for event in (socket.played, self.gone, self.interrupted)]
        try:
            done, _ = await asyncio.wait(stops, timeout=4, return_when=asyncio.FIRST_COMPLETED)
            if not done:
                self._leave("The phone did not confirm playback")
        finally:
            for task in stops:
                task.cancel()
        return True

    async def close(self):
        pending.pop(self.secret, None)
        await super().close()
        if self.uuid:
            try:
                async with httpx.AsyncClient(timeout=5) as http:
                    await http.delete(self.api + self.uuid + "/", headers=self.headers)
            except httpx.HTTPError:
                pass  # the provider's time_limit also applies if the connection fails


def start(search, client, places, config):
    """One phone-only round, sharing the same real board and a single speech allowance."""
    search.check_names([p.name for p in places])
    config.reserve([p.phone for p in places])
    hunt = search._hunt(PhoneBudget(client, SPEECH * len(places)), search.brief, None)
    lines = []
    for index, p in enumerate(places, 1):
        place = Place(f"phone{index}", p.name, p.lang)
        line = PhoneLine(hunt, place, p.phone, config)
        hunt.lines[place.id] = (place, line)
        search._card(place, "person", phone=p.phone, dialled=True)
        lines.append(line)
    search.save()
    for line in lines:
        pending[line.secret] = line
    hunt.task = asyncio.create_task(search.run())


def install(door, enabled):
    async def find(secret):
        line = pending.get(secret)
        if not enabled() or not line or line.over or line.gone.is_set():
            raise HTTPException(404)
        if not line.ready.is_set():
            try:
                await asyncio.wait_for(line.ready.wait(), 8)
            except TimeoutError:
                raise HTTPException(404)
        return line

    @door.post("/phone/{secret}/answer")
    async def answer(secret: str, request: Request):
        line = await find(secret)
        form = parse_qs((await request.body()).decode())
        if form.get("Event") != ["StartApp"] or form.get("CallUUID") != [line.uuid]:
            raise HTTPException(403)
        stream = line.url.replace("https://", "wss://", 1) + "/media"
        return Response(f'<Response><Stream bidirectional="true" keepCallAlive="true" '
                        f'contentType="audio/x-l16;rate={RATE}" streamTimeout="{LONGEST}">{stream}</Stream></Response>',
                        media_type="application/xml")

    @door.post("/phone/{secret}/hangup")
    async def hangup(secret: str, request: Request):
        line = await find(secret)
        form = parse_qs((await request.body()).decode())
        if form.get("Event") != ["Hangup"] or form.get("CallUUID") != [line.uuid]:
            raise HTTPException(403)
        code = form.get("HangupCauseCode", [""])[0]
        reason = {"3010": "Busy", "3100": "Busy", "3000": "Nobody picked up",
                  "6010": "Nobody picked up", "9100": "Voicemail"}.get(code)
        line._leave(reason or ("They hung up" if line.answered.is_set() else "The call ended before pickup"))
        return Response()

    @door.websocket("/phone/{secret}/media")
    async def media(socket: WebSocket, secret: str):
        try:
            line = await find(secret)
            await socket.accept()
            data = await asyncio.wait_for(socket.receive_json(), 5)
            start = data["start"]
            fmt = start["mediaFormat"]
            if (data["event"] != "start" or start["callId"] != line.uuid or not line.uuid
                    or fmt["encoding"] != "audio/x-l16" or fmt["sampleRate"] != RATE
                    or line.socket or line.answered.is_set() or line.gone.is_set()):
                raise ValueError
            await line.serve(Media(socket, start["streamId"], line))
        except (HTTPException, ValueError, KeyError, TypeError, TimeoutError, WebSocketDisconnect):
            try:
                await socket.close(code=1008)
            except CLOSED:
                pass
