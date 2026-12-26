"""A quote the user already has, and the request spoken aloud. Sarvam is faked: nothing here is paid for or sent anywhere."""
import asyncio
import json
import zlib

import httpx
import pytest
from fastapi import WebSocketDisconnect

import server
from caller import bill, dictate, sarvam
from caller.brief import NeedMore
from caller.sarvam import Dictation, Listener, OverBudget, Part, Sarvam
from tests.test_app import ASKED, Pretend, folders, web  # noqa: F401  (fixtures)
from tests.test_visitors import open_app, prepared, visitor  # noqa: F401

JPG, PNG = b"\xff\xd8\xff\xe0 made up", b"\x89PNG\r\n\x1a\n made up"
READ = dict(amount=1800, what="Geyser repair", covers="Visit included", date="2026-12-20")


def pdf(pages=1, packed=False, extra=b""):
    leaves = b"".join(b"%d 0 obj << /Type /Page /Parent 2 0 R >> endobj\n" % (i + 3) for i in range(pages))
    tree = b"2 0 obj << /Type /Pages /Count %d /Kids [%s] >> endobj\n" % (pages, b" ".join(b"%d 0 R" % (i + 3) for i in range(pages)))
    if packed:                      # the objects squeezed into a stream, as many programs write them
        inside = zlib.compress(tree + leaves)
        tree, leaves = b"9 0 obj << /Type /ObjStm /Filter /FlateDecode /Length %d >> stream\n" % len(inside), inside + b"\nendstream endobj\n"
    return b"%PDF-1.7\n" + tree + leaves + extra + b"%%EOF"


# ---- which files are sent ----

@pytest.mark.parametrize("data, kind", [(JPG, "image/jpeg"), (PNG, "image/png"), (pdf(), "application/pdf"), (pdf(packed=True), "application/pdf")])
def test_the_type_comes_from_what_is_in_the_file(data, kind):
    assert bill.file_kind(data)[1] == kind


@pytest.mark.parametrize("data", [
    b"", b"GIF89a...", b"RIFF0000WEBP", b"<html>", b"PK\x03\x04 a zip", JPG + bytes(bill.MAX_FILE),
    pdf(2), pdf(2, packed=True), pdf(0), b"%PDF-1.7 nothing to count",
    pdf(extra=b"4 0 obj << /Ty#70e /P#61ge >> endobj"),             # a second page with its name written another way
    pdf(extra=b"5 0 obj << /Type /ObjStm /Filter /LZWDecode >> stream\nxx\nendstream endobj"),        # packed in a way we can't open
    pdf(extra=b"trailer << /Encrypt 7 0 R >>"),
])
def test_other_files_and_longer_ones_are_not_sent(data):
    with pytest.raises(NeedMore):
        bill.file_kind(data)


def test_broken_files_do_not_hang():
    for data in (b"%PDF-" + b"stream\n" * 200_000, b"%PDF-" + b" obj " * 200_000 + b"stream\n x endstream"):
        assert bill._pages(data) == 0


# ---- what is kept of what was read ----

class Reader:
    def __init__(self, got):
        self.got, self.sent = got, []

    async def extract(self, name, kind, data, schema):
        self.sent.append((name, kind, schema))
        return self.got

    async def chat(self, messages, schema=None, **_):
        return self.got if isinstance(self.got, str) else json.dumps(self.got)


def read(got, data=JPG):
    return asyncio.run(bill.from_file(Reader(got), data))


def test_only_these_fields_come_out_and_from_is_left_to_the_user():
    got = READ | dict(seller_name="A Shop", gstin="22AAAAA0000A1Z5", phone="9800000000")
    assert read(got) == dict(amount=1800, what="Geyser repair", covers="Visit included", **{"from": ""}, date="2026-12-20")
    assert set(bill.FIELDS) == {"amount", "what", "covers", "date"}


@pytest.mark.parametrize("text", ["call 98000 00000", "+91-98000-00000", "GSTIN 22AAAAA0000A1Z5", "PAN AAAAA0000A", "mail a@b.in", "by Mr Sample Person"])
def test_numbers_and_names_are_taken_out(text):
    out = read(READ | dict(what=f"Geyser repair, {text}", covers=f"{text}; visit included"))
    for part in (out["what"], out["covers"]):
        assert not any(x in part for x in ("9800", "98000", "AAAAA", "@", "Sample"))
    assert out["what"].startswith("Geyser repair") and "visit included" in out["covers"]


def test_no_indian_script_reaches_the_page_and_an_odd_date_is_dropped():
    out = read(READ | dict(what="गीज़र मरम्मत", date="20/12/26", amount=1799.6))
    assert (out["what"], out["date"], out["amount"]) == ("", "", 1800)


@pytest.mark.parametrize("got", [None, {}, READ | dict(amount=None), READ | dict(amount=0), READ | dict(amount=True), READ | dict(amount="1800"), READ | dict(amount=1e9)])
def test_without_a_price_there_is_a_plain_reason(got):
    with pytest.raises(NeedMore, match="price"):
        read(got)


def test_a_typed_quote_keeps_only_a_price_that_was_typed():
    said = dict(amount=1800, what="geyser repair", covers="visit included")
    words = lambda got, text: asyncio.run(bill.from_words(Reader(got), text))
    assert words(said, "geyser guy said 1,800, visit included") == said | {"from": "", "date": ""}
    for got, text in [(said, "geyser guy was rude"), (said | dict(amount=0), "no price yet"), ("not json", "1800")]:
        with pytest.raises(NeedMore):
            words(got, text)


# ---- the job, and what it costs ----

def server_side(replies):
    """A real client whose requests are answered here."""
    seen = []

    def answer(request):
        seen.append(request)
        status, body = replies.pop(0)
        return httpx.Response(status, json=body)
    client = Sarvam("key", max_rupees=2)
    client.http = httpx.AsyncClient(base_url="https://x", transport=httpx.MockTransport(answer))
    return client, seen


def test_a_document_is_submitted_waited_for_and_fetched(monkeypatch):
    monkeypatch.setattr(sarvam, "DOC_POLL", 0)
    client, seen = server_side([(201, dict(job_id="j1")), (200, dict(status="running")), (429, {}), (200, dict(status="completed")), (200, dict(result=READ))])
    real = asyncio.sleep
    monkeypatch.setattr(asyncio, "sleep", lambda _: real(0))
    assert asyncio.run(client.extract("quote.jpg", "image/jpeg", JPG, {})) == READ and client.spent == 1
    body = seen[0].content
    assert seen[0].url.path == "/doc-ai/v1/job/extract" and JPG in body and b'name="mode"\r\n\r\nbasic' in body
    assert [r.url.path.rsplit("/", 1)[1] for r in seen[1:]] == ["status", "status", "status", "results"]


def test_a_refused_file_costs_nothing_and_a_failed_job_counts(monkeypatch):
    monkeypatch.setattr(sarvam, "DOC_POLL", 0)
    client, _ = server_side([(400, {})])
    with pytest.raises(RuntimeError):
        asyncio.run(client.extract("quote.jpg", "image/jpeg", JPG, {}))
    assert client.spent == 0
    client, _ = server_side([(201, dict(job_id="j1")), (200, dict(status="failed"))])
    assert asyncio.run(client.extract("quote.jpg", "image/jpeg", JPG, {})) is None and client.spent == 1


def test_nothing_is_sent_past_the_spending_limit():
    client, seen = server_side([])
    client.spent = 1.5
    with pytest.raises(OverBudget):
        asyncio.run(client.extract("quote.jpg", "image/jpeg", JPG, {}))
    assert not seen


# ---- over the server ----

def reader(monkeypatch, cls=Pretend):
    sent = []

    async def extract(self, name, kind, data, schema):
        sent.append(data)
        return READ
    monkeypatch.setattr(cls, "extract", extract, raising=False)
    return sent


def test_a_photo_is_read_and_not_kept(web, monkeypatch, tmp_path):
    sent = reader(monkeypatch)
    out = web.post("/api/quote/photo", content=PNG, headers={"content-type": "application/octet-stream"}).json()
    assert out["amount"] == 1800 and sent == [PNG]
    assert not any(PNG in f.read_bytes() for f in tmp_path.rglob("*") if f.is_file())
    assert web.post("/api/quote/photo", content=b"hello").status_code == 422
    assert web.post("/api/quote/photo", content=JPG + bytes(bill.MAX_FILE)).status_code == 413 and len(sent) == 1


def test_only_a_confirmed_quote_is_stored_and_no_model_is_asked_again(web, monkeypatch):
    s = web.post("/api/searches", json=dict(request=ASKED)).json()
    url = f"/api/searches/{s['id']}"
    reader(monkeypatch)
    web.post("/api/quote/photo", content=PNG)
    assert "own_quote" not in web.get(url).json()["details"], "reading is not confirming"
    s = web.put(url + "/details", json=s["details"]).json()
    seen = len(server.app.state.sarvam.seen)
    quote = dict(amount=1800, what="Blouses 98000 00000", covers="lining included", date="", gstin="22AAAAA0000A1Z5", **{"from": "a tailor"})
    s = web.put(url + "/details", json=s["details"] | dict(own_quote=quote)).json()
    assert s["details"]["own_quote"] == dict(amount=1800, what="Blouses", covers="lining included", date="", **{"from": "a tailor"})
    assert len(server.app.state.sarvam.seen) == seen and s["plan"], "the calls stay as they were worked out"
    assert server.Search.load(server.open_searches[s["id"]].folder).details["own_quote"]["amount"] == 1800
    s = web.put(url + "/details", json=s["details"] | dict(own_quote=None)).json()
    assert "own_quote" not in s["details"] and len(server.app.state.sarvam.seen) == seen
    for bad in (dict(amount=0), dict(amount=None), dict(amount=10, date="tomorrow"), dict(amount=10, what="x" * 81)):
        assert web.put(url + "/details", json=s["details"] | dict(own_quote=bad)).status_code == 422


def test_a_quote_given_before_the_calls_are_worked_out_is_kept(web):
    s = web.post("/api/searches", json=dict(request=ASKED)).json()
    s = web.put(f"/api/searches/{s['id']}/details", json=s["details"] | dict(own_quote=dict(amount=1100))).json()
    assert s["details"]["own_quote"]["amount"] == 1100 and s["plan"]


def test_in_public_only_that_address_takes_a_file_and_it_is_held_and_counted(open_app, monkeypatch):
    sent = reader(monkeypatch)
    holds = []
    monkeypatch.setattr(server, "Part", lambda whole, most: holds.append(most) or Pretend())
    web = visitor(open_app)
    big = PNG + bytes(2_000_000)
    assert web.post("/api/quote/photo", content=big).status_code == 200 and sent == [big] and holds == [1.0]
    assert web.post("/api/quote/typed", content=b"x" * 100_001, headers={"content-type": "application/json"}).status_code == 413
    assert web.post("/api/quote/photo", content=bytes(bill.MAX_FILE + 1)).status_code == 413
    assert web.post("/api/quote/photo", content=b"hello").status_code == 422 and len(holds) == 1, "a file we won't send holds nothing"
    stranger = visitor(open_app, human=False, ip="2.2.2.2")
    assert stranger.post("/api/quote/photo", content=PNG).json()["code"] == "human" and len(sent) == 1


def test_a_visitor_can_hold_one_page_and_no_more():
    part = Part(Sarvam("key", max_rupees=20), 1.0)
    part._check(sarvam.PAGE_PRICE)
    part.spent = 1.0
    with pytest.raises(OverBudget):
        part._check(sarvam.PAGE_PRICE)


# ---- the request, spoken ----

def event(name, text="", turn=0, **more):
    return dict(event=name, text=text, utterance_idx=turn, **more)


class Ear:
    """A live socket. It sends `script` as audio arrives (one step for each piece) and `last` when told the speaking is over."""
    FINAL, tail = Dictation.FINAL, 1

    def __init__(self, script=(), last=(), fails=False):
        self.script, self.last, self.fails, self.fed, self.ended = list(script), list(last), fails, [], False
        self.queue = asyncio.Queue()

    async def __aenter__(self):
        if self.fails:
            raise ConnectionError("refused")
        return self

    async def __aexit__(self, *_):
        pass

    async def feed(self, pcm):
        self.fed.append(pcm)
        for x in self.script.pop(0) if self.script else []:
            self.queue.put_nowait(x)

    async def end(self):
        self.ended = True
        for x in [*self.last, None]:
            self.queue.put_nowait(x)

    async def events(self):
        while (x := await self.queue.get()) is not None:
            if isinstance(x, Exception):
                raise x
            yield x


class Phone:
    def __init__(self, pieces=2, then="end"):
        self.messages = [dict(type="websocket.receive", bytes=b"\0\0")] * pieces + [dict(type="websocket.receive", text=then) if then == "end" else dict(type=then)]
        self.shown = []

    async def receive(self):
        await asyncio.sleep(0.01)
        return self.messages.pop(0) if self.messages else await asyncio.Event().wait()

    async def send_text(self, text):
        self.shown.append(json.loads(text)["text"])


class Two:
    def __init__(self, first, second=None):
        self.first, self.second, self.used = first, second, []

    def dictation(self, lang):
        self.used.append(("dictate", lang))
        return self.first

    def listen(self, lang, silence_ms=600, mode="codemix"):
        self.used.append(("listen", mode))
        return self.second


def speak(client, phone, lang="hi-IN"):
    asyncio.run(dictate.take(phone, client, lang))
    return phone.shown


def test_the_finished_text_takes_the_place_of_the_preview():
    ear = Ear([[event("transcript.partial", "um I need a")], [event("transcript.final", "um I need a cake"), event("transcript.partial", "for", 1)]],
              [event("dictation.final", "I need a cake.", 0), event("dictation.final", "For Sunday.", 1)])
    client, phone = Two(ear), Phone()
    assert speak(client, phone)[-3:] == ["um I need a for", "I need a cake. for", "I need a cake. For Sunday."]
    assert ear.ended and len(ear.fed) == 2 and client.used == [("dictate", "hi-IN")]


def test_previews_in_indian_letters_are_not_shown():
    ear = Ear([[event("transcript.partial", "मुझे केक"), event("transcript.partial", "ఒక", 1)]], [event("dictation.final", "Mujhe cake chahiye."), event("dictation.final", "", 1)])
    assert speak(Two(ear), Phone()) == ["Mujhe cake chahiye.", "Mujhe cake chahiye."]


@pytest.mark.parametrize("first", [
    Ear(fails=True),
    Ear([[ConnectionError("dropped")]]),
    Ear([[event("dictation.final", "मुझे केक", degraded="llm_error")]]),
    Ear([[None]]),
])
def test_when_dictate_fails_the_live_transcription_takes_over_in_latin_letters(first):
    second = Ear([[event("transcript.final", "ek cake")]] * 2)
    second.FINAL = Listener.FINAL
    client, phone = Two(first, second), Phone(pieces=4)
    assert speak(client, phone)[-1].startswith("ek cake") and client.used[-1] == ("listen", "translit") and second.fed


def test_leaving_or_the_spending_limit_does_not_start_the_other_path():
    class Spent(Ear):
        async def feed(self, pcm):
            raise OverBudget("no more")
    for ear, phone, error in [(Ear(), Phone(then="websocket.disconnect"), WebSocketDisconnect), (Spent(), Phone(), OverBudget)]:
        client = Two(ear)
        with pytest.raises(error):
            speak(client, phone)
        assert len(client.used) == 1


def test_speaking_stops_after_a_minute_and_the_last_words_still_come(monkeypatch):
    monkeypatch.setattr(dictate, "LONGEST", 0.05)
    ear = Ear(last=[event("dictation.final", "All of it.")])
    assert speak(Two(ear), Phone(pieces=100)) == ["All of it."] and ear.ended


@pytest.mark.parametrize("socket, rate", [(Dictation, sarvam.DICTATE_PER_SECOND), (Listener, sarvam.STT_PER_SECOND)])
def test_audio_is_counted_before_it_is_sent(socket, rate):
    client, sent = Sarvam("key", max_rupees=rate * 1.5), []
    ear = socket(client, "od-IN")
    assert "language_code=or-IN" in ear.url

    class Line:
        async def send(self, message):
            sent.append(client.spent)
    ear.ws = Line()
    asyncio.run(ear.feed(bytes(32000)))
    with pytest.raises(OverBudget):
        asyncio.run(ear.feed(bytes(32000)))
    assert sent == [pytest.approx(rate)]


def test_dictate_is_asked_for_latin_letters():
    url = Dictation(Sarvam("key"), "te-IN").url
    assert url.startswith("wss://api.sarvam.ai/v2/dictate/ws?") and "mode=translit" in url and "key" not in url
    assert "mode=translit" in Listener(Sarvam("key"), "te-IN", mode="translit").url and "mode=codemix" in Listener(Sarvam("key"), "te-IN").url


def test_the_page_gets_the_text_over_the_socket(web, monkeypatch):
    monkeypatch.setattr(Pretend, "dictation", lambda self, lang: Ear(last=[event("dictation.final", "Two blouses.")]), raising=False)
    with web.websocket_connect("ws://localhost:8000/ws/dictate/en-IN") as socket:
        socket.send_bytes(bytes(3200))
        socket.send_text("end")
        assert socket.receive_json() == dict(text="Two blouses.")
