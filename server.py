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
import secrets
import time
from contextlib import asynccontextmanager
from contextvars import ContextVar
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field

from caller import places
from caller import search as searches
from caller import visitors as crowd
from caller.brief import NeedMore, about_medicine, draft, finish
from caller.hunt import RUNS
from caller.practice import OWNERS, invent_places
from caller.sarvam import OverBudget, Part, Sarvam, setting
from caller.search import Search, links

HERE = Path(__file__).parent
APP, WEB = HERE / "app", HERE / "web"
LANGS = ("hi-IN", "te-IN", "en-IN")
MAX_AT_ONCE = 2                         # searches calling at the same time, on top of the spending limit
PUBLIC = setting("PUBLIC_HOST")          # set only on a server that is open to everyone
OURS = {PUBLIC} if PUBLIC else {"localhost", "127.0.0.1", "[::1]"}
open_searches: dict[str, Search] = {}
visitors = crowd.opened() if PUBLIC else None


def live() -> bool:
    return setting("LIVE") == "1" and bool(setting("SARVAM_API_KEY"))


@asynccontextmanager
async def life(app):
    app.state.sarvam = (Sarvam(max_rupees=float("inf")) if PUBLIC else Sarvam()) if live() else None         # in public the visitors' limits decide
    for folder in searches.stored():
        try:
            found = Search.load(folder)
            open_searches[found.id] = found
        except (ValueError, KeyError, TypeError) as error:
            print("could not open", folder, repr(error)[:200], flush=True)
    if visitors:
        visitors.recover()
        tidying = asyncio.create_task(tidy())
    yield
    if visitors:
        tidying.cancel()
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
                    return await JSONResponse(dict(detail="This app only answers its own page." if PUBLIC else "This app only answers on the computer it runs on."), 403)(scope, receive, send)
                await receive()
                return await send(dict(type="websocket.close", code=4403))

        async def framed(message):
            if message["type"] == "http.response.start":
                message["headers"] = [*message.get("headers", []), *NO_FRAMES]
            await send(message)
        await self.app(scope, receive, framed)


# ---- on a server: a private session for every visitor, and limits ----

COOKIE = "__Host-visit"
CALLS_HOLD, LINK_HOLD = 4.0, 5.0         # rupees held for one search's written calls, and for a voice link on top
HOLDS = [(re.compile(r"/speech/"), 0, 0.5), (re.compile(r"^/ws/dictate/"), 1, 0.6), (re.compile(""), 1, 0.7)]          # what one request may cost: (path, counts as a preparation, rupees)
SORRY = {
    "off": "Calls are switched off for now. You can still watch the recorded example.",
    "human": "One moment, checking your browser.",
    "daily_searches": "That was your last search for today. You can start again after midnight, or watch the recorded example.",
    "daily_links": "One call link a day is the limit here. You can make another after midnight.",
    "daily_prepares": "That's all the changes you can make today. You can start again after midnight.",
    "network": "Your network has used its share for today. You can start again after midnight, or watch the recorded example.",
    "busy": "Other calls are running right now. Try again in a minute.",
    "share": "You have used your share for today. You can start again after midnight, or watch the recorded example.",
    "budget": "Today's calls are used up for everyone. You can start again after midnight, or watch the recorded example.",
}


class Visit:
    """One request or connection: who it is, and what it spends."""

    def __init__(self, visitor: str, network: str, path: str):
        self.visitor, self.network, self.path = visitor, network, path
        self.run: tuple[str, Part] | None = None


visit: ContextVar[Visit | None] = ContextVar("visit", default=None)


class Limited(Exception):
    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


@app.exception_handler(Limited)
async def limited(request, error: Limited):
    return JSONResponse(dict(detail=SORRY[error.why], code=error.why, example="/example/"), 429)


def hold(rupees: float, **counts) -> tuple[str, Part]:
    """Money set aside for this visitor, and a client that can spend no more than that."""
    now, run = visit.get(), secrets.token_urlsafe(9)
    if why := visitors.start(now.visitor, run, now.network, rupees=rupees, **counts):
        raise Limited(why)
    return run, Part(app.state.sarvam, rupees)


SECURE = [(b"strict-transport-security", b"max-age=31536000"), (b"x-content-type-options", b"nosniff")]
MAX_BODY = 100_000


class Private:
    """Knows the visitor by a cookie, and settles what each request spent. Someone who only looks gets the cookie but is not stored."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if not visitors or scope["type"] not in ("http", "websocket") or scope["path"].startswith(("/app/", "/example/")):
            return await self.app(scope, receive, send)
        head = {k.decode().lower(): v.decode("latin-1") for k, v in scope["headers"]}
        try:
            cookie = SimpleCookie(head.get("cookie", "")).get(COOKIE)
        except CookieError:
            cookie = None
        visitor, new = visitors.session(cookie and cookie.value)
        trusted = setting("IP_HEADER").lower()          # set only if everything that reaches us comes through a proxy that writes it
        came = trusted and head.get(trusted, "").split(",")[-1] or (scope.get("client") or ("",))[0]       # the last one is from that proxy
        now = Visit(visitor, visitors.network(came), scope["path"])
        visit.set(now)

        async def kept(message):
            if message["type"] == "http.response.start":
                more = [*SECURE]
                more += [(b"cache-control", b"no-store")] if scope["path"].startswith(("/api/", "/clips/")) else []
                if new and scope["path"] == "/":            # only with the page itself, so that requests side by side share one session
                    more.append((b"set-cookie", f"{COOKIE}={new}; Path=/; Max-Age={int(visitors.keep)}; Secure; HttpOnly; SameSite=Lax".encode()))
                message["headers"] = [*message.get("headers", []), *more]
            await send(message)
        size = 0

        async def small():
            """Nothing anyone types here is longer than this."""
            nonlocal size
            message = await receive()
            if message["type"] == "http.request" and (size := size + len(message.get("body", b""))) > MAX_BODY:
                raise HTTPException(413, "That is too long.")
            return message
        try:
            await self.app(scope, small, kept)
        finally:
            if now.run:
                visitors.finished(now.run[0], now.run[1].spent)


async def remove(ids: list[str]) -> None:
    gone = [open_searches.pop(i) for i in ids if i in open_searches]
    await asyncio.gather(*(s.delete() for s in gone))


async def tidy() -> None:
    """Every few seconds: is it switched off? Every ten minutes: what is a day old goes, files too."""
    n = 0
    while True:
        try:
            if not visitors.enabled():
                for s in open_searches.values():
                    s.stop()
            if n % 300 == 0:
                old = time.time() - visitors.keep
                await remove([*visitors.sweep(), *(s.id for s in open_searches.values() if s.created <= old)])
        except Exception as error:                  # must never end
            print("tidying:", repr(error)[:200], flush=True)
        n += 1
        await asyncio.sleep(2)


app.add_middleware(Private)
app.add_middleware(OnlyHere)


def sarvam() -> Sarvam:
    if not live():
        raise HTTPException(403, "Calls are switched off." if PUBLIC else "Calls are switched off. Add your Sarvam key and start the app with LIVE=1.")
    if not visitors:
        return app.state.sarvam
    now = visit.get()
    if not now.run:
        _, prepares, rupees = next(h for h in HOLDS if h[0].search(now.path))
        now.run = hold(rupees, prepares=prepares)
    return now.run[1]


def mine(search_id: str) -> bool:
    """On a server, a search is only there for the visitor who made it."""
    return search_id in open_searches and (not visitors or visitors.owns(visit.get().visitor, search_id))


def find(search_id: str) -> Search:
    if not mine(search_id):
        raise HTTPException(404, "That search is gone. Searches are deleted after 24 hours." if PUBLIC else "That search is not on this computer any more.")
    return open_searches[search_id]


@app.get("/api/human")
async def human():
    """Work for the browser: find an `answer` for which sha256(challenge + ":" + answer) begins with `bits` zero bits."""
    return visitors.question(visit.get().visitor) if visitors else dict(challenge=None, bits=0)


class Proof(BaseModel):
    challenge: str = Field(max_length=80)
    answer: str = Field(max_length=40)


@app.post("/api/human")
async def prove(body: Proof):
    if visitors and not visitors.passed(visit.get().visitor, body.challenge, body.answer):
        raise HTTPException(422, "That check did not work. Please try again.")
    return dict(ok=True)


@app.delete("/api/me")
async def forget():
    """Everything of this visitor, now: searches, recordings, the session."""
    if not visitors:
        raise HTTPException(404)
    await remove(visitors.forget(visit.get().visitor))
    return JSONResponse(dict(ok=True), headers={"Set-Cookie": f"{COOKIE}=; Path=/; Max-Age=0; Secure; HttpOnly; SameSite=Lax"})


async def asking(work):
    """Run something that uses a model, and turn what can go wrong into a sentence."""
    try:
        return await work
    except NeedMore as error:
        raise HTTPException(422, str(error))
    except OverBudget:
        raise HTTPException(402, "That took more than one step may cost. Try a shorter request." if PUBLIC else "The spending limit is used up. Restart the app with a higher MAX_RUPEES to go on.")
    except (RuntimeError, ValueError, KeyError, OSError) as error:
        print("model trouble", repr(error)[:300], flush=True)
        raise HTTPException(502, "Sarvam did not answer properly. Please try again.")
    except Exception as error:
        if type(error).__module__.startswith("httpx"):
            raise HTTPException(502, "Could not reach Sarvam. Check your internet connection and try again.")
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
    lang: Literal["hi-IN", "te-IN", "en-IN"]


class Start(BaseModel):
    practice: list[str] = Field(default=[], max_length=len(OWNERS))
    people: list[Person] = Field(default=[], max_length=4)
    spoken: bool = False                 # practice owners with voices: about nine rupees for four calls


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
    client = None if PUBLIC else app.state.sarvam            # what is spent on the server is nobody else's business
    return dict(live=live(), key=bool(setting("SARVAM_API_KEY")), places=places.DATA.exists(), spent=round(client.spent, 2) if client else 0, most=client.max_rupees if client else 0,
                public=visitors.usage(visit.get().visitor) if visitors else None,
                share=bool(PUBLIC or setting("SHARE_URL")))


@app.get("/api/searches")
async def history():
    return sorted((s.card() for s in open_searches.values() if mine(s.id)), key=lambda c: -c["created"])


@app.post("/api/searches")
async def create(body: Ask):
    s = Search(body.request, await asking(draft(sarvam(), body.request)))
    if visitors:
        now = visit.get()
        if not visitors.still(now.visitor, now.run[0]):
            raise HTTPException(409, "You deleted everything while this was being read, so it was not kept.")
        visitors.add(now.visitor, s.id)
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
    if visitors:
        visitors.drop(search_id)
    await s.delete()
    return dict(ok=True)


@app.put("/api/searches/{search_id}/details")
async def details(search_id: str, body: Details):
    """What the user agreed to. Practice owners are made up to match."""
    s = find(search_id)
    if s.rounds:
        raise HTTPException(409, "The calls have started, so the details can't change. Start a new search instead.")
    new = body.model_dump() | dict(kind=s.details["kind"])
    new["must"], new["questions"] = ([t.strip() for t in new[k] if t.strip()] for k in ("must", "questions"))
    if s.brief and new == s.details:
        return shown(s)

    async def work():
        brief, left_out = await finish(sarvam(), new)
        return brief, left_out, await invent_places(sarvam(), brief, owners=OWNERS)
    brief, left_out, practice = await asking(work())
    if find(search_id).rounds:                   # deleted, or started from another tab, while the model was working
        raise HTTPException(409, "The calls have started, so the details can't change. Start a new search instead.")
    s.brief, s.left_out, s.practice = brief, left_out, practice
    s.details = new
    s.save()
    return shown(s)


@app.get("/api/places")
async def look_up(want: str, area: str = ""):
    """Real places. They are shown on their own, to ring yourself."""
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


def calling(search_id: str) -> Search:
    s = find(search_id)
    if not live():
        sarvam()                    # says why
    return s


def begin(s: Search, set_up, links: int = 0) -> dict:
    """`set_up` gets the client the calls spend from."""
    if s.busy:
        raise HTTPException(409, "These calls are already running.")
    run, client = None, app.state.sarvam
    if visitors:                    # ringing back counts as the same search, and as the same link
        run, client = hold(CALLS_HOLD + LINK_HOLD * bool(links), searches=int(not s.rounds), links=0 if s.rounds else links)
    elif sum(x.busy for x in open_searches.values()) >= MAX_AT_ONCE:
        raise HTTPException(429, "Two searches are already calling. Wait for one to finish, or stop it.")
    try:
        set_up(client)
    except BaseException as error:
        if run:
            visitors.finished(run, client.spent, refund=True)
        if isinstance(error, NeedMore):
            raise HTTPException(422, str(error))
        raise
    s.hunt.task = asyncio.create_task(s.run())
    if run:
        s.hunt.task.add_done_callback(lambda _: visitors.finished(run, client.spent, refund=client.spent < 0.01))
    s.save()
    return shown(s)


@app.post("/api/searches/{search_id}/calls")
async def start(search_id: str, body: Start):
    s = calling(search_id)
    if not s.brief or s.rounds:
        raise HTTPException(409, "Finish the details first." if not s.brief else "These calls were already made.")
    if not body.practice and not body.people:
        raise HTTPException(422, "Choose at least one call.")
    if any(about_medicine(p.name) for p in body.people):
        raise HTTPException(422, "It doesn't phone about medicines.")
    if PUBLIC and body.spoken:
        raise HTTPException(422, "Spoken practice owners are only in the version you run yourself.")
    return begin(s, lambda client: s.start(client, body.practice, [p.model_dump() for p in body.people], body.spoken), len(body.people))


@app.post("/api/searches/{search_id}/again")
async def again(search_id: str, body: Again):
    s = calling(search_id)
    if not s.rounds:
        raise HTTPException(409, "Make the first calls first.")
    if len(s.rounds) >= 5:
        raise HTTPException(409, "Five rounds is enough. Start a new search instead.")
    people = [k for k in body.places if any(r["calls"].get(k, {}).get("kind") == "person" for r in s.rounds)]
    return begin(s, lambda client: s.again(client, body.target, body.places), len(people))


@app.post("/api/searches/{search_id}/stop")
async def stop(search_id: str, body: Which):
    find(search_id).stop(body.place)
    return dict(ok=True)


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
    if not mine(search_id):
        return await socket.close(4404)
    s = open_searches[search_id]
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
        async with sarvam().listen(lang) as ear:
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
    except (OverBudget, Limited):
        await socket.close(4402)
    except (TimeoutError, WebSocketDisconnect, ConnectionError, RuntimeError, KeyError, OSError):
        pass


@app.get("/clips/{hunt_id}/{name}")
async def clip(hunt_id: str, name: str):
    """A recording belongs to a search. When that is gone, or is not yours, so is the recording."""
    path = RUNS / hunt_id / name
    if not any(r["id"] == hunt_id for key, s in open_searches.items() if mine(key) for r in s.rounds) or not re.fullmatch(r"[\w-]+", hunt_id) or not re.fullmatch(r"[\w-]+\.wav", name) or not path.exists():
        raise HTTPException(404)
    return FileResponse(path, media_type="audio/wav")


@app.get("/")
async def home():
    return FileResponse(APP / "index.html", headers={"Cache-Control": "no-cache"})


PARTS = {".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2", ".svg": "image/svg+xml"}


async def part(name: str):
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
        raise HTTPException(404, "This call is over, or the link has expired.")
    b = line.hunt.brief
    return JSONResponse(dict(who=b.who, want=b.want, when=b.when, area=b.area, place=line.place.name, lang=line.place.lang, again=line.place.id in line.hunt.known, taken=line.taken), headers=SAFE)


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
    if name not in ("call.js", "ui.js", "mic.js", "style.css", "icon.svg") and not name.startswith("fonts/"):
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
        print(f"Call Around is running for https://{PUBLIC}" + ("" if live() else "  (calls are off: LIVE=1 and SARVAM_API_KEY are needed)"), flush=True)
        if not setting("IP_HEADER"):
            print("IP_HEADER is not set: behind a proxy, all visitors count as one network, which can use half of the daily limit.", flush=True)
        return await uvicorn.Server(uvicorn.Config(front, host=host, port=port, log_level="warning", ws_ping_interval=10, ws_ping_timeout=10, ws_max_size=MAX_BODY, proxy_headers=False)).serve()
    servers = [uvicorn.Server(uvicorn.Config(a, host=host, port=p, log_level="warning", ws_ping_interval=10, ws_ping_timeout=10)) for a, p in ((app, port), (door, call_port))]
    print(f"Call Around is running at http://localhost:{port}" + ("" if live() else "  (calls are off: add SARVAM_API_KEY and set LIVE=1)"), flush=True)
    await asyncio.gather(*(s.serve() for s in servers))


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
