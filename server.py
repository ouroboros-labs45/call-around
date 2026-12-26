"""The app, on your own computer.

    python server.py            the app at http://localhost:8000, call links at http://localhost:8001

On a server, with PUBLIC_HOST set (see deploy/), both are at one address, behind https, and every visitor has a private session.

Calls need a Sarvam key and LIVE=1. The two are separate so that a call link never opens the app:
whoever has a link can take that one call and see nothing else.
"""
import asyncio
import json
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from caller import places
from caller import search as searches
from caller.brief import NeedMore, about_medicine, draft, finish
from caller.hunt import RUNS
from caller.lines import LANGUAGES, NEW, VOICES
from caller.person import save_wav
from caller.practice import OWNERS, invent_places
from caller.sarvam import RATE, OverBudget, Sarvam, setting
from caller.search import Search, links
from caller.switch import language_of

HERE = Path(__file__).parent
APP, WEB = HERE / "app", HERE / "web"
LANGS = tuple(LANGUAGES)
MAX_AT_ONCE = 2                         # searches calling at the same time, on top of the spending limit
PUBLIC = setting("PUBLIC_HOST")          # set only on a server that is open to everyone
WORDS = {k: w if isinstance(w, str) else w[bool(PUBLIC)] for k, w in json.loads((Path(__file__).parent / "app" / "words.json").read_text()).items()}      # what is said when something is wrong: [on your own computer, open to everyone]
OURS = {PUBLIC} if PUBLIC else {"localhost", "127.0.0.1", "[::1]"}
open_searches: dict[str, Search] = {}


def live() -> bool:
    return setting("LIVE") == "1" and bool(setting("SARVAM_API_KEY"))


@asynccontextmanager
async def life(app):
    app.state.sarvam = Sarvam() if live() else None
    for folder in searches.stored():
        try:
            found = Search.load(folder)
            open_searches[found.id] = found
        except (ValueError, KeyError, TypeError) as error:
            print("could not open", folder, repr(error)[:200], flush=True)
    yield
    for s in open_searches.values():
        s.stop()
    if app.state.sarvam:
        await app.state.sarvam.http.aclose()


app = FastAPI(lifespan=life, docs_url=None, redoc_url=None, openapi_url=None)


def host_of(value: str) -> str:
    return re.sub(r":\d+$", "", value.split("//")[-1])


NO_FRAMES = [(b"content-security-policy", b"frame-ancestors 'none'"), (b"x-frame-options", b"DENY")]


class OnlyHere:
    """The app holds your searches and people's numbers: it answers only to this computer, and only to its own page."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            head = {k.decode().lower(): v.decode("latin-1") for k, v in scope["headers"]}
            origin, site = head.get("origin"), head.get("sec-fetch-site", "none")
            opened = head.get("sec-fetch-mode") == "navigate" and head.get("sec-fetch-dest") == "document"       # a link to the app is fine, a frame is not
            if scope["type"] == "http" and scope["path"] == "/healthz":
                return await JSONResponse(dict(ok=True))(scope, receive, send)
            if host_of(head.get("host", "")) not in OURS or origin and origin.split("//")[-1] != head.get("host") or site not in ("none", "same-origin") and not opened:
                if scope["type"] == "http":
                    return await JSONResponse(dict(detail=WORDS["own_page_only"]), 403)(scope, receive, send)
                await receive()
                return await send(dict(type="websocket.close", code=4403))

        async def framed(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), *NO_FRAMES]
            await send(message)
        await self.app(scope, receive, framed)


app.add_middleware(OnlyHere)


def sarvam() -> Sarvam:
    if not live():
        raise HTTPException(403, WORDS["calls_off"])
    return app.state.sarvam


def find(search_id: str) -> Search:
    if search_id not in open_searches:
        raise HTTPException(404, WORDS["search_gone"])
    return open_searches[search_id]


async def asking(work):
    """Run something that uses a model, and turn what can go wrong into a sentence."""
    try:
        return await work
    except NeedMore as error:
        raise HTTPException(422, str(error))
    except OverBudget:
        raise HTTPException(402, WORDS["limit"])
    except (RuntimeError, ValueError, KeyError, OSError) as error:
        print("model trouble", repr(error)[:300], flush=True)
        raise HTTPException(502, WORDS["sarvam_wrong"])
    except Exception as error:
        if type(error).__module__.startswith("httpx"):
            raise HTTPException(502, WORDS["sarvam_unreachable"])
        raise


class Ask(BaseModel):
    request: str = Field(min_length=3, max_length=800)


class Basic(BaseModel):
    label: str = Field(max_length=40)
    ask: str = Field(max_length=200)
    answer: str = Field(default="", max_length=160)


Short = Field(default="", max_length=120)


class Details(BaseModel):
    want: str = Field(max_length=120)
    place_type: str = Short
    area: str = Field(default="", max_length=80)
    when: str = Short
    who: str = Field(default="", max_length=20)
    budget: int | None = Field(default=None, gt=0, lt=10_000_000)
    limit: int | None = Field(default=None, gt=0, lt=10_000_000)
    per: Literal["job", "month", "day", "visit", "piece"] = "job"
    ask_price: bool = True
    bargain: bool = True
    about: str = Field(default="", max_length=200)
    must: list[str] = Field(default=[], max_length=3)
    questions: list[str] = Field(default=[], max_length=6)
    basics: list[Basic] = Field(default=[], max_length=3)


class Person(BaseModel):
    name: str = Field(min_length=1, max_length=40)
    lang: Literal[LANGS]


class Start(BaseModel):
    practice: list[str] = Field(default=[], max_length=len(OWNERS))
    people: list[Person] = Field(default=[], max_length=4)


class Again(BaseModel):
    target: int = Field(gt=0)
    places: list[str] = Field(min_length=1, max_length=10)


class Which(BaseModel):
    place: str | None = None


class Real(BaseModel):
    name: str = Field(max_length=160)
    phone: str = Field(pattern=r"^\+91[1-9]\d{9}$")
    address: str = Field(default="", max_length=300)
    note: str | None = Field(default=None, max_length=60)
    source: str = Field(default="", max_length=40)


class Saved(BaseModel):
    places: list[Real] = Field(max_length=30)


class Text(BaseModel):
    text: str = Field(max_length=5000)


@app.get("/api/status")
async def status():
    client = app.state.sarvam
    return dict(live=live(), key=bool(setting("SARVAM_API_KEY")), places=places.DATA.exists(), spent=round(client.spent, 2) if client else 0, most=client.max_rupees if client else 0,
                share=bool(PUBLIC or setting("SHARE_URL")), languages={k: LANGUAGES[k].removeprefix("Indian ") for k in LANGS}, new=NEW,
                owners=[dict(id=o[0], name=o[1], language=LANGUAGES[o[2]].removeprefix("Indian "), note=o[5]) for o in OWNERS])


@app.get("/api/searches")
async def history():
    return sorted((s.card() for s in open_searches.values()), key=lambda c: -c["created"])


@app.post("/api/searches")
async def create(body: Ask):
    s = Search(body.request, await asking(draft(sarvam(), body.request)))
    open_searches[s.id] = s
    s.save()
    return shown(s)


@app.get("/api/searches/{search_id}")
async def one(search_id: str):
    return shown(find(search_id))


@app.delete("/api/searches/{search_id}")
async def delete(search_id: str):
    s = find(search_id)
    del open_searches[search_id]
    await s.delete()
    return dict(ok=True)


@app.put("/api/searches/{search_id}/details")
async def details(search_id: str, body: Details):
    """What the user agreed to. Practice owners are made up to match."""
    s = find(search_id)
    if s.rounds:
        raise HTTPException(409, WORDS["calls_started"])
    new = body.model_dump() | dict(kind=s.details["kind"])
    new["must"], new["questions"] = ([t.strip() for t in new[k] if t.strip()] for k in ("must", "questions"))
    if s.brief and new == s.details:
        return shown(s)

    async def work():
        brief, left_out = await finish(sarvam(), new)
        return brief, left_out, await invent_places(sarvam(), brief, owners=OWNERS)
    brief, left_out, practice = await asking(work())
    if find(search_id).rounds:                   # deleted, or started from another tab, while the model was working
        raise HTTPException(409, WORDS["calls_started"])
    s.brief, s.left_out, s.practice = brief, left_out, practice
    s.details = new
    s.save()
    return shown(s)


@app.get("/api/places")
async def look_up(want: str, area: str = ""):
    """Real places. They are shown on their own, to ring yourself."""
    if not places.DATA.exists():
        raise HTTPException(422, WORDS["no_places"])
    try:
        got = await asyncio.to_thread(places.search, want[:200], area[:80])
    except NeedMore as error:
        raise HTTPException(422, str(error))
    return dict(places=got, credit=places.credit(got))


@app.post("/api/pasted")
async def pasted(body: Text):
    got, unread = places.pasted(body.text)
    return dict(places=got, unread=unread)


@app.put("/api/searches/{search_id}/saved")
async def save_places(search_id: str, body: Saved):
    s = find(search_id)
    s.saved = [p.model_dump() for p in body.places]
    s.save()
    return shown(s)


def begin(s: Search, set_up) -> dict:
    if s.busy:
        raise HTTPException(409, WORDS["already_running"])
    if sum(x.busy for x in open_searches.values()) >= MAX_AT_ONCE:
        raise HTTPException(429, WORDS["too_many"])
    try:
        set_up()
    except NeedMore as error:
        raise HTTPException(422, str(error))
    s.hunt.task = asyncio.create_task(s.run())
    s.save()
    return shown(s)


@app.post("/api/searches/{search_id}/calls")
async def start(search_id: str, body: Start):
    s, client = find(search_id), sarvam()
    if not s.brief or s.rounds:
        raise HTTPException(409, WORDS["details_first"] if not s.brief else WORDS["already_made"])
    if not body.practice and not body.people:
        raise HTTPException(422, WORDS["choose_one"])
    if any(about_medicine(p.name) for p in body.people):
        raise HTTPException(422, WORDS["no_medicines"])
    return begin(s, lambda: s.start(client, body.practice, [p.model_dump() for p in body.people]))


@app.post("/api/searches/{search_id}/again")
async def again(search_id: str, body: Again):
    s, client = find(search_id), sarvam()
    if not s.rounds:
        raise HTTPException(409, WORDS["first_calls_first"])
    if len(s.rounds) >= 5:
        raise HTTPException(409, WORDS["enough_rounds"])
    return begin(s, lambda: s.again(client, body.target, body.places))


@app.post("/api/searches/{search_id}/stop")
async def stop(search_id: str, body: Which):
    find(search_id).stop(body.place)
    return dict(ok=True)


class Nudge(BaseModel):
    text: str = Field(min_length=2, max_length=160)
    place: str | None = None                # None: every call that is still going


@app.post("/api/searches/{search_id}/nudge")
async def nudge(search_id: str, body: Nudge):
    """Tell the caller something during a call. It is checked first, and refused with a reason when it can't be said."""
    s = find(search_id)
    if not s.busy:
        raise HTTPException(409, WORDS["call_over"])
    try:
        await asking(s.nudge(body.place, body.text.strip()))
    except NeedMore as error:
        raise HTTPException(422, str(error))
    return dict(ok=True)


speaking: dict[str, asyncio.Lock] = {}


@app.post("/api/searches/{search_id}/speech/{number}/{place}/{n}")
async def speech(search_id: str, number: int, place: str, n: int):
    """One line of a written practice call, spoken. Made only when someone listens, and kept, so it is paid for once."""
    s, client = find(search_id), sarvam()
    if not 0 <= number < len(s.rounds) or not (call := s.rounds[number]["calls"].get(place)) or not (line := next((x for x in call["lines"] if x["n"] == n), None)):
        raise HTTPException(404, WORDS["no_line"])
    def heard(clip: str) -> dict:
        """The call waits until it has been played."""
        path = RUNS / clip.removeprefix("/clips/")
        s.listened(number, place, n, max(0, path.stat().st_size - 44) / 2 / RATE if path.exists() else 0)
        return dict(clip=clip)
    if line.get("clip"):
        return heard(line["clip"])
    owner = next((p for p in s.practice if p.place.id == place), None)
    if not owner:                                # a real person's words are only ever played from the recording
        raise HTTPException(404, WORDS["no_recording"])
    folder = RUNS / s.rounds[number]["id"]
    name = f"{place}-{n:03d}-said.wav"
    async with speaking.setdefault(f"{folder}/{name}", asyncio.Lock()):
        if not (folder / name).exists():
            lang = line.get("lang") or language_of(line["text"], None, call["lang"]) or call["lang"]         # the call may have changed language since
            pcm = await asking(client.speak_all(line["text"], lang, VOICES[lang] if line["who"] == "us" else owner.voice))
            if s.deleted:
                raise HTTPException(404, WORDS["search_gone"])
            folder.mkdir(parents=True, exist_ok=True)
            save_wav(folder / name, pcm)
    speaking.pop(f"{folder}/{name}", None)
    return heard(f"/clips/{folder.name}/{name}")


def shown(s: Search) -> dict:
    """With full addresses for the call links."""
    view = s.view()
    base = setting("SHARE_URL") or (f"https://{PUBLIC}" if PUBLIC else "") or f"http://localhost:{setting('CALL_PORT', '8001')}"
    for r in view["rounds"]:
        r["calls"] = [c | dict(link=f"{base.rstrip('/')}/c/{c['link']}" if c.get("link") else None) for c in r["calls"]]
    return view


@app.websocket("/ws/searches/{search_id}")
async def watch(socket: WebSocket, search_id: str):
    """Sends the whole search first, then every call as it changes."""
    await socket.accept()
    if not (s := open_searches.get(search_id)):
        return await socket.close(4404)
    queue: asyncio.Queue = asyncio.Queue()
    s.watchers.add(queue)
    leaving = asyncio.create_task(socket.receive())
    try:
        await socket.send_text(json.dumps(dict(type="search", search=shown(s)), ensure_ascii=False))
        while not leaving.done():
            coming = asyncio.create_task(queue.get())
            await asyncio.wait({coming, leaving}, return_when=asyncio.FIRST_COMPLETED)
            if not coming.done():
                coming.cancel()
                break
            message = coming.result()
            if message["type"] == "call" and message["call"]["state"] != "ended":
                call = {k: v for k, v in message["call"].items() if k != "link"}
                await socket.send_text(json.dumps(dict(type="call", call=call), ensure_ascii=False))
            else:                                   # a call or a round ended: the results moved too
                await socket.send_text(json.dumps(dict(type="search", search=shown(s)), ensure_ascii=False))
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        leaving.cancel()
        s.watchers.discard(queue)


@app.websocket("/ws/dictate/{lang}")
async def dictate(socket: WebSocket, lang: str):
    """Speak the request instead of typing it."""
    await socket.accept()
    if lang not in LANGS or not live():
        return await socket.close(4400)
    try:
        async with app.state.sarvam.listen(lang) as ear:
            async def send():
                async for event in ear.events():
                    if event["event"].startswith("transcript"):
                        await socket.send_text(json.dumps(dict(final=event["event"].endswith("final"), text=event.get("text", "")), ensure_ascii=False))
            sending = asyncio.create_task(send())
            try:
                async with asyncio.timeout(60):       # nobody needs longer to describe a task
                    while not sending.done():
                        await ear.feed(await socket.receive_bytes())
            finally:
                sending.cancel()
    except OverBudget:
        await socket.close(4402)
    except (TimeoutError, WebSocketDisconnect, ConnectionError, RuntimeError, KeyError, OSError):
        pass


@app.get("/clips/{hunt_id}/{name}")
async def clip(hunt_id: str, name: str):
    """A recording belongs to a search. When that is gone, or is not yours, so is the recording."""
    path = RUNS / hunt_id / name
    if not any(r["id"] == hunt_id for s in open_searches.values() for r in s.rounds) or not re.fullmatch(r"[\w-]+", hunt_id) or not re.fullmatch(r"[\w-]+\.wav", name) or not path.exists():
        raise HTTPException(404)
    return FileResponse(path, media_type="audio/wav")


@app.get("/")
async def home():
    return FileResponse(APP / "index.html", headers={"Cache-Control": "no-cache"})


PARTS = {".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2", ".svg": "image/svg+xml"}


async def part(name: str):
    if name == "words.json":
        return JSONResponse(WORDS, headers={"Cache-Control": "no-cache"})
    path = APP / name
    if not re.fullmatch(r"(?:fonts/)?[\w-]+\.(?:js|css|woff2|svg)", name) or not path.exists():
        raise HTTPException(404)
    return FileResponse(path, media_type=PARTS[path.suffix], headers={"Cache-Control": "no-cache"})


app.get("/app/{name:path}")(part)


# ---- the recorded example, exactly as it is published ----

@app.get("/example/")
async def example():
    return FileResponse(WEB / "index.html")


@app.get("/example/{name:path}")
async def example_part(name: str):
    path = WEB / name
    if not re.fullmatch(r"config\.json|replays/[a-z]+/[\w-]+\.(?:mp3|json)", name) or not path.exists():
        raise HTTPException(404)
    return FileResponse(path)


# ---- what someone with a call link can reach: that one call and nothing else ----

door = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
SAFE = {**{k.decode(): v.decode() for k, v in NO_FRAMES}, "Referrer-Policy": "no-referrer", "Cache-Control": "no-store", "X-Robots-Tag": "noindex"}


@door.get("/c/{token}")
async def call_page(token: str):
    return FileResponse(APP / "call.html", headers=SAFE)


@door.get("/c/{token}/info")
async def call_info(token: str):
    """What the person sees before they decide."""
    line = links.get(token)
    if not line or line.over or line.gone.is_set():
        raise HTTPException(404, WORDS["link_over"])
    b = line.hunt.brief
    return JSONResponse(dict(who=b.who, want=b.want, when=b.when, area=b.area, place=line.place.name, lang=line.place.lang, language=LANGUAGES[line.place.lang].removeprefix("Indian "), again=line.place.id in line.hunt.known, taken=line.taken), headers=SAFE)


@door.post("/c/{token}/decline")
async def call_decline(token: str):
    if line := links.get(token):
        line.decline()
    return dict(ok=True)


@door.post("/c/{token}/hangup")
async def call_hangup(token: str, seat: str = ""):
    if line := links.get(token):
        line.hang_up(seat)
    return dict(ok=True)


@door.websocket("/c/{token}/ws")
async def call_socket(socket: WebSocket, token: str, seat: str = "", told: str = ""):
    """`seat` is made by the page that picked up: only that page may come back after a dropped connection.
    `told`: that page had the notice about the AI and the recording above its button."""
    await socket.accept()
    line = links.get(token)
    if not line or not live() or line.over or line.gone.is_set() or not 8 <= len(seat) <= 64 or (line.taken and line.seat != seat):
        return await socket.close(4404)
    line.knows_ai = line.knows_ai or told == "ai-recorded"
    line.taken, line.seat = True, seat          # before any await, so two people cannot both pick up
    try:
        await line.serve(socket)
    except (WebSocketDisconnect, ConnectionError, RuntimeError, OSError) as error:
        print("call link:", repr(error)[:200], flush=True)


@door.get("/app/{name:path}")
async def call_part(name: str):
    """Only what the call page itself loads."""
    if name not in ("call.js", "ui.js", "mic.js", "faces.js", "words.js", "words.json", "style.css", "icon.svg") and not name.startswith("fonts/"):
        raise HTTPException(404)
    return await part(name)


async def front(scope, receive, send):
    """On a server, one address for both: a call link still reaches only that one call."""
    inside = door if scope["type"] != "lifespan" and scope["path"].startswith("/c/") else app
    await inside(scope, receive, send)


async def main() -> None:
    host = os.environ.get("HOST", "127.0.0.1")
    port, call_port = int(setting("PORT", "8000")), int(setting("CALL_PORT", "8001"))
    if PUBLIC:
        raise SystemExit("PUBLIC_HOST needs the visitor limits, which are not in this version yet.")
        print(f"Call Around is running for https://{PUBLIC}", flush=True)
        return await uvicorn.Server(uvicorn.Config(front, host=host, port=port, log_level="warning", ws_ping_interval=10, ws_ping_timeout=10, ws_max_size=100_000)).serve()
    servers = [uvicorn.Server(uvicorn.Config(a, host=host, port=p, log_level="warning", ws_ping_interval=10, ws_ping_timeout=10)) for a, p in ((app, port), (door, call_port))]
    print(f"Call Around is running at http://localhost:{port}" + ("" if live() else "  (calls are off: add SARVAM_API_KEY and set LIVE=1)"), flush=True)
    await asyncio.gather(*(s.serve() for s in servers))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
