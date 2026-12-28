"""Offline Vobiz server. All HTTP goes through mock or ASGI transports."""
import asyncio
import base64
import json
import uuid
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import httpx
import pytest

import server
from caller import person, phone, search
from caller.board import Board
from caller.agent import Place
from tests.test_app import Pretend, ready
from tests.test_calls import ALL, KNOWN, PLAIN, Fake, rival, settled

NUMBERS = ["+919876543210", "+918765432109", "+917654321098", "+916543210987"]
CONFIG = """REAL_CALLS=1
VOBIZ_AUTH_ID=MA_test
VOBIZ_AUTH_TOKEN=fake
VOBIZ_FROM=+914012345678
PHONE_URL=https://phone.example
PHONE_COST=8
PHONE_SLOTS=4
"""


@pytest.fixture
def setup(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(search, "FOLDER", tmp_path / "searches")
    monkeypatch.setattr(search.hunts, "RUNS", tmp_path / "runs")
    monkeypatch.setattr(server, "open_searches", {})
    monkeypatch.setattr(server, "PUBLIC", "")
    monkeypatch.setattr(server, "live", lambda: True)
    monkeypatch.setattr(phone, "now", lambda: datetime(2026, 12, 28, 10, tzinfo=phone.INDIA))
    monkeypatch.setattr(person, "PAUSE", 0.01)
    monkeypatch.setattr(person, "QUIET", 0.4)
    monkeypatch.setattr(phone, "PhoneBudget", lambda client, limit: client)
    monkeypatch.setattr(phone, "pending", {})
    Path(".env").write_text(CONFIG)
    return server.phone_settings()


def test_disabled(setup, monkeypatch):
    for env in ("", CONFIG.replace("=1", "=0"), CONFIG + "PUBLIC_HOST=test\n",
                CONFIG.replace("https://", "http://"), CONFIG.replace("PHONE_COST=8", "PHONE_COST=0")):
        Path(".env").write_text(env)
        assert server.phone_settings() is None
    for line in CONFIG.splitlines():
        Path(".env").write_text(CONFIG.replace(line, ""))
        assert server.phone_settings() is None
    Path(".env").write_text(CONFIG)
    monkeypatch.setattr(server, "PUBLIC", "public.example")
    assert server.phone_settings() is None
    with pytest.raises(server.HTTPException) as err:
        asyncio.run(server.dial("unused", None))
    assert err.value.status_code == 403


@pytest.mark.parametrize("number", ["112", "100", "+911800123456", "+919001", "+911400123456",
                                    "+441234567890", "+914012345678", "+91987654321９", "+919876543210<91100"])
def test_numbers(setup, number):
    with pytest.raises(ValueError, match="mobile"):
        setup.reserve([number])


def test_limits(setup, monkeypatch):
    clock = phone.now()
    for hour in (9, 19, 23):
        monkeypatch.setattr(phone, "now", lambda: clock.replace(hour=hour, minute=59))
        with pytest.raises(ValueError, match="India time"):
            setup.reserve(NUMBERS)
    monkeypatch.setattr(phone, "now", lambda: clock.replace(hour=18, minute=59))
    for batch in ([], NUMBERS + ["+919000000000"], [NUMBERS[0]] * 2):
        with pytest.raises(ValueError):
            setup.reserve(batch)
    with pytest.raises(ValueError, match="up to 1"):
        replace(setup, slots=1).reserve(NUMBERS)
    with pytest.raises(ValueError, match="rupee"):
        replace(setup, rupees=71).reserve(NUMBERS)
    setup.reserve(NUMBERS)
    with pytest.raises(ValueError, match="today"):
        setup.reserve(NUMBERS)
    with pytest.raises(ValueError, match="call limit"):
        setup.reserve(["+919000000000"])
    setup.block(NUMBERS[0])
    monkeypatch.setattr(phone, "now", lambda: clock + timedelta(days=1))
    with pytest.raises(ValueError, match="stop"):
        server.phone_settings().reserve(NUMBERS)
    setup.reserve(NUMBERS[1:])


def test_confirmation(setup):
    body = dict(places=[dict(name="Shop", phone=NUMBERS[0], lang="en-IN")], maximum=18)
    for flag in ({}, dict(confirmed=False)):
        with pytest.raises(ValueError):
            server.Dial(**body, **flag)
    s = asyncio.run(ready(Pretend()))
    server.open_searches[s.id] = s
    with pytest.raises(server.HTTPException, match="cost"):
        asyncio.run(server.dial(s.id, server.Dial(**(body | dict(maximum=1, confirmed=True)))))
    assert not s.rounds


class Speech(Pretend):
    def __init__(self):
        super().__init__()
        self.spoken = []
        self.pcm = []

    async def speak(self, words, *_):
        self.spoken.append(words)
        yield b"\x01\x02" * 160

    def listen(self, *_):
        ear = super().listen("auto")
        feed = ear.feed

        async def audio(pcm):
            self.pcm.append(pcm)
            await feed(pcm.rstrip(b"\0"))
        ear.feed = audio
        return ear


class Provider:
    """Accept a REST call, request the XML, and run the carrier's end of the WebSocket."""
    def __init__(self, cause=None, reply="Don't call again", cut_in=False):
        self.cause, self.reply = cause, reply
        self.cut_in = cut_in
        self.tasks, self.played, self.deleted = [], [], []

    async def request(self, req):
        if req.method == "DELETE":
            self.deleted.append(req.url.path)
            return httpx.Response(204)
        assert req.url.host == "api.vobiz.ai"
        assert req.headers["X-Auth-Token"] == "fake"
        call = json.loads(req.content)
        assert call["to"] in [n[1:] for n in NUMBERS]
        assert call["time_limit"] == phone.LONGEST and call["machine_detection"] == "hangup"
        uid = str(uuid.uuid4())
        self.tasks.append(asyncio.create_task(self.call(call, uid)))
        return httpx.Response(200, json={"request_uuid": uid})

    async def call(self, call, uid):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.door)) as door:
            if self.cause:
                result = await door.post(call["hangup_url"], data=dict(Event="Hangup", CallUUID=uid, HangupCauseCode=self.cause))
                assert result.status_code == 200
                return
            result = await door.post(call["answer_url"], data=dict(Event="StartApp", CallUUID=uid))
            assert result.status_code == 200 and "audio/x-l16;rate=16000" in result.text
            url = urlsplit(result.text.split(">")[2].split("<")[0])
            assert url.scheme == "wss"
            queue = asyncio.Queue()
            queue.put_nowait(dict(type="websocket.connect"))

            def frame(**data):
                queue.put_nowait(dict(type="websocket.receive", text=json.dumps(data)))

            frame(event="start", start=dict(callId=uid, streamId="s", mediaFormat=dict(encoding="audio/x-l16", sampleRate=16000)))
            turns = 0

            def speak(text):
                pcm = text.encode()
                frame(event="media", media=dict(payload=base64.b64encode(pcm + bytes(len(pcm) % 2)).decode()))

            async def send(event):
                nonlocal turns
                if event["type"] == "websocket.close":
                    queue.put_nowait(dict(type="websocket.disconnect", code=1000))
                if event["type"] != "websocket.send":
                    return
                data = json.loads(event["text"])
                self.played.append(data)
                if data["event"] == "playAudio":
                    turns += 1
                    if self.cut_in and turns == 2:
                        speak("~Please stop recording")
                        speak("Please stop recording")
                if data["event"] == "checkpoint":
                    frame(event="playedStream", name=data["name"])
                    if data["name"] == "1":
                        if self.reply is None:
                            queue.put_nowait(dict(type="websocket.disconnect", code=1000))
                        elif isinstance(self.reply, dict):
                            speak(self.reply[call["to"]][0])
                        else:
                            speak(self.reply)
                    elif isinstance(self.reply, dict):
                        script = self.reply[call["to"]]
                        index = int(data["name"]) - 1
                        if index < len(script):
                            speak(script[index])
                        else:
                            queue.put_nowait(dict(type="websocket.disconnect", code=1000))
            await server.door(dict(type="websocket", path=url.path, headers=[], query_string=b"", scheme="wss"),
                              queue.get, send)


async def run_call(monkeypatch, provider, count=1):
    client = Speech()
    monkeypatch.setattr(server.app.state, "sarvam", client, raising=False)
    monkeypatch.setattr(phone, "httpx", SimpleNamespace(AsyncClient=lambda **_: httpx.AsyncClient(
        transport=httpx.MockTransport(provider.request)), HTTPError=httpx.HTTPError))
    s = await ready(client)
    server.open_searches[s.id] = s
    places = [dict(name=f"Shop {n}", phone=number, lang="en-IN") for n, number in enumerate(NUMBERS[:count])]
    response = await server.dial(s.id, server.Dial(places=places, maximum=18 * count, confirmed=True))
    assert response["busy"]
    await asyncio.wait_for(s.hunt.task, 3)
    await asyncio.wait_for(asyncio.gather(*provider.tasks), 1)
    assert not phone.pending and provider.deleted
    return client, s.rounds[0]["calls"]["phone1"] if count == 1 else s


@pytest.mark.parametrize(("cause", "expected"), [("3010", "Busy"), ("6010", "Nobody picked up"), ("9100", "Voicemail")])
def test_ended_before_stream(setup, monkeypatch, cause, expected):
    client, card = asyncio.run(run_call(monkeypatch, Provider(cause)))
    assert card["outcome"] == expected and not client.spoken


def test_hangup(setup, monkeypatch):
    client, card = asyncio.run(run_call(monkeypatch, Provider(reply=None)))
    assert card["outcome"] == "They hung up"


def test_time_limit(setup, monkeypatch):
    monkeypatch.setattr(phone, "LONGEST", 0.1)
    provider = Provider(reply="Hello")
    _, card = asyncio.run(run_call(monkeypatch, provider))
    assert card["outcome"] == "The call reached its time limit"
    assert provider.played[-1]["event"] == "stop"


def test_cut_in(setup, monkeypatch):
    provider = Provider(reply="Yes, we do that", cut_in=True)
    client, card = asyncio.run(run_call(monkeypatch, provider))
    assert any(p["event"] == "clearAudio" for p in provider.played)
    assert "Thank you" in client.spoken[-1]
    assert card["outcome"] == phone.RECORDING


@pytest.mark.parametrize("flag", ["refuses_ai", "refuses_recording", "wants_no_calls"])
def test_model_refusal(setup, flag):
    line = phone.PhoneLine(None, Place("a", "Shop", "en-IN"), NUMBERS[0], setup)
    setup.reserve(NUMBERS[:1])
    call = line.make_call(Fake({flag: True}), PLAIN, line.place, Board())
    call.start()
    say = asyncio.run(call.hear("I would prefer otherwise"))
    assert say.done and "Thank you" in say.text
    with pytest.raises(ValueError, match="stop"):
        setup.reserve(NUMBERS[:1])


@pytest.mark.parametrize("reply", ["Don't call again", "Please stop recording", "I don't want to talk to an AI",
                                   "I object to being recorded", "I want to speak to a human"])
def test_audio_and_stop(setup, monkeypatch, reply):
    provider = Provider(reply=reply)
    client, card = asyncio.run(run_call(monkeypatch, provider))
    assert client.spoken[0].startswith("I'm an AI assistant calling for")
    assert "recorded" in client.spoken[0]
    assert len(client.spoken) == 2 and "Thank you" in client.spoken[-1]
    assert client.pcm[0].rstrip(b"\0").decode() == reply
    assert base64.b64decode(provider.played[0]["media"]["payload"]) == b"\x01\x02" * 160
    assert provider.played[-1]["event"] == "stop"
    assert card["kind"] == "person" and not card.get("link")
    with pytest.raises(ValueError, match="stop"):
        setup.reserve(NUMBERS[:1])


def test_two_people_share_only_real_quotes(setup):
    async def talk():
        board = Board()
        practice = Board([rival(4000)])
        calls = []
        for i, amount in enumerate((7000, 9000)):
            line = phone.PhoneLine(None, Place(str(i), "Shop", "en-IN"), NUMBERS[i], setup)
            call = settled(line.make_call(Fake(dict(price=amount, item_1="included", **ALL)), PLAIN, line.place, board))
            call.start()
            await call.hear(KNOWN.replace("9000", str(amount)))
            calls.append(call)
        say = await calls[1].hear("No, 9000")
        assert say.rival.amount == 7000 and say.rival.place_id == "0"
        assert practice.latest("b").amount == 4000
    asyncio.run(talk())


def test_two_streams_in_a_search(setup, monkeypatch):
    replies = {
        NUMBERS[0][1:]: ["Yes, 900 with lining included, trial fitting yes, nothing else"] * 6,
        NUMBERS[1][1:]: ["Yes, 1200 with lining included, trial fitting yes, nothing else"] * 6,
    }
    provider = Provider(reply=replies)
    client, s = asyncio.run(run_call(monkeypatch, provider, count=2))
    assert len(provider.deleted) == 2
    assert s.hunt.board.quotes == []
    assert all(s.hunt.board_for(k) is s.hunt.people for k in s.hunt.lines)
    assert any(l.get("rival") for l in s.rounds[0]["calls"]["phone2"]["lines"]), client.spoken
