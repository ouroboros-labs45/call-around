"""The app, on your own computer.

    python server.py            the app at http://localhost:8000, call links at http://localhost:8001

On a server, with PUBLIC_HOST set (see deploy/), both are at one address, behind https, and every visitor has a private session.

Calls need a Sarvam key and LIVE=1. The two are separate so that a call link never opens the app:
whoever has a link can take that one call and see nothing else.
"""
import asyncio
import hashlib
import json
import os
import re
import secrets
import shutil
import time
import unicodedata
from contextlib import asynccontextmanager
from contextvars import ContextVar
from http.cookies import CookieError, SimpleCookie
from pathlib import Path
from typing import Literal

import uvicorn
from fastapi import Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, Field, field_validator
from websockets.exceptions import WebSocketException

from caller import bill, dictate, group, phone, places
from caller.spoken import aloud as spoken_line, hindi_number_runs
from caller import search as searches
from caller import visitors as crowd
from caller import live as live_talk
from caller.aloud import aloud, must_haves
from caller.brief import NeedMore, about_medicine, draft, finish
from caller.hunt import RUNS
from caller.lines import LANGUAGES, NEW, VOICES
from caller.person import save_wav
from caller.invites import NOTICES
from caller.practice import OWNERS, invent_places
from caller.switch import HINDI, MARATHI, ROMAN_HINDI, language_of
from caller.sarvam import RATE, ROMAN_PER_CHAR, OverBudget, Part, Sarvam, setting
from caller.game import Game
from caller.search import Search, links

HERE = Path(__file__).parent
APP, WEB = HERE / "app", HERE / "web"
LANGS = tuple(LANGUAGES)
MAX_AT_ONCE = 2                         # searches calling at the same time, on top of the spending limit
PUBLIC = setting("PUBLIC_HOST")          # set only on a server that is open to everyone
WORDS = {k: w if isinstance(w, str) else w[bool(PUBLIC)] for k, w in json.loads((Path(__file__).parent / "app" / "words.json").read_text()).items()}      # what is said when something is wrong: [on your own computer, open to everyone]
OURS = {PUBLIC} if PUBLIC else {"localhost", "127.0.0.1", "[::1]"}
open_searches: dict[str, Search] = {}
visitors = crowd.opened() if PUBLIC else None


def live() -> bool:
    return setting("LIVE") == "1" and bool(setting("SARVAM_API_KEY"))


def phone_settings():
    if PUBLIC or os.environ.get("PUBLIC") or not live():
        return None
    return phone.settings(searches.FOLDER.parent)


@asynccontextmanager
async def life(app):
    app.state.sarvam = (Sarvam(max_rupees=float("inf")) if PUBLIC else Sarvam()) if live() else None         # in public the visitors' limits decide
    for folder in searches.stored():
        try:
            found = Search.load(folder)
            open_searches[found.id] = found
        except (OSError, ValueError, KeyError, TypeError) as error:
            print("could not open search", type(error).__name__, flush=True)
    if visitors:
        visitors.recover()
        tidying = asyncio.create_task(tidy())
    yield
    if visitors:
        tidying.cancel()
    for s in open_searches.values():
        s.stop(reason="the app was closed during this call")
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


# ---- on a server: a private session for every visitor, and limits ----

COOKIE = "__Host-visit"
CALLS_HOLD, LINK_HOLD = 4.0, 5.0         # rupees held for one search's written calls, and for a voice link on top
PHOTO = "/api/quote/photo"              # the one address that takes a file
HOLDS = [(re.compile(f"^{PHOTO}$"), 1, 1.0), (re.compile(r"/speech/"), 0, 0.5), (re.compile(r"/aloud$"), 0, 0.9), (re.compile(r"^/api/roman"), 0, 0.9), (re.compile(r"^/ws/dictate/"), 1, 0.6), (re.compile(""), 1, 0.7)]          # what one request may cost: (path, counts as a preparation, rupees)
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

    def __init__(self, visitor: str, network: str, path: str, cookie: str = ""):
        self.visitor, self.network, self.path = visitor, network, path
        self.cookie = cookie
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


def hold_talk(rupees: float) -> tuple[str | None, Part]:
    """Live talk (/live, only with LIVE_TALK=1): in public it counts as the visitor's call link, inside the same caps."""
    if not app.state.sarvam:
        raise Limited("off")                       # before anything is held: nothing to give back
    if visitors:
        now = visit.get()
        now.run = hold(rupees, links=1)            # Private settles it when the socket closes
        return now.run
    return None, Part(app.state.sarvam, rupees)


app.include_router(live_talk.router(hold_talk))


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
        now = Visit(visitor, visitors.network(came), scope["path"], cookie.coded_value if not new else "")
        visit.set(now)

        async def kept(message):
            if message["type"] == "http.response.start":
                more = [*SECURE]
                more += [(b"cache-control", b"no-store")] if scope["path"].startswith(("/api/", "/clips/")) else []
                if new and scope["path"] in ("/", "/live", "/watch"):            # only with the page itself, so that requests side by side share one session
                    more.append((b"set-cookie", f"{COOKIE}={new}; Path=/; Max-Age={int(visitors.keep)}; Secure; HttpOnly; SameSite=Lax".encode()))
                message["headers"] = [*message.get("headers", []), *more]
            await send(message)
        size, most = 0, bill.MAX_FILE if scope["path"] == PHOTO else MAX_BODY

        async def small():
            """Nothing anyone types here is longer than MAX_BODY, and no file is larger than MAX_FILE."""
            nonlocal size
            message = await receive()
            if message["type"] == "http.request" and (size := size + len(message.get("body", b""))) > most:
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
            print("tidying:", type(error).__name__, flush=True)
        n += 1
        await asyncio.sleep(2)


app.add_middleware(Private)
app.add_middleware(OnlyHere)


def sarvam(rupees=None) -> Sarvam:
    if not live():
        raise HTTPException(403, WORDS["calls_off"])
    if not visitors:
        return app.state.sarvam
    now = visit.get()
    if not now.run:
        _, prepares, maximum = next(h for h in HOLDS if h[0].search(now.path))
        rupees = maximum if rupees is None else min(rupees, maximum)
        now.run = hold(rupees, prepares=prepares)
    return now.run[1]


def mine(search_id: str) -> bool:
    """On a server, a search is only there for the visitor who made it."""
    return search_id in open_searches and (not visitors or visitors.owns(visit.get().visitor, search_id))


def find(search_id: str) -> Search:
    if not mine(search_id):
        raise HTTPException(404, WORDS["search_gone"])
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
    """Everything of this visitor, now: searches, recordings, games. Today's limits stay, with their cookie, until midnight."""
    if not visitors:
        raise HTTPException(404)
    visitor = visit.get().visitor
    for key in [k for k, g in games.items() if g.visitor == visitor]:
        game = games.pop(key)
        game.hang_up()
        if game.task:
            await asyncio.wait({game.task}, timeout=5)
        shutil.rmtree(game.hunt.folder, ignore_errors=True)
    await remove(visitors.forget(visitor))
    # Keep the same limits on reload, with the cookie expiring at midnight in India.
    age = visitors.cookie_seconds(visitor)
    cookie = visit.get().cookie if age else ""
    return JSONResponse(dict(ok=True), headers={"Set-Cookie": f"{COOKIE}={cookie}; Path=/; Max-Age={age}; Secure; HttpOnly; SameSite=Lax"})


async def asking(work):
    """Run something that uses a model, and turn what can go wrong into a sentence."""
    try:
        return await work
    except NeedMore as error:
        raise HTTPException(422, str(error))
    except OverBudget:
        raise HTTPException(402, WORDS["limit"])
    except (RuntimeError, ValueError, KeyError, OSError) as error:
        print("model trouble", type(error).__name__, flush=True)
        raise HTTPException(502, WORDS["sarvam_wrong"])
    except Exception as error:
        if type(error).__module__.startswith("httpx"):
            raise HTTPException(502, WORDS["sarvam_unreachable"])
        raise


class Ask(BaseModel):
    request: str = Field(min_length=3, max_length=800)

    @field_validator("request")
    @classmethod
    def non_blank(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 3:
            raise ValueError("Write a short request first.")
        return value


class Basic(BaseModel):
    label: str = Field(max_length=40)
    ask: str = Field(max_length=200)
    answer: str = Field(default="", max_length=160)


Short = Field(default="", max_length=120)


class OwnQuote(BaseModel):
    """A quote the user already has, as they confirmed it."""
    amount: int = Field(gt=0, lt=10_000_000)
    what: str = Field(default="", max_length=80)
    covers: str = Field(default="", max_length=160)
    by: str = Field(default="", max_length=60, alias="from")
    date: str = Field(default="", pattern=r"^(\d{4}-\d\d-\d\d)?$")


class Details(BaseModel):
    want: str = Field(max_length=120)
    place_type: str = Short
    area: str = Field(default="", max_length=80)
    when: str = Short
    who: str = Field(default="", max_length=20)
    budget: int | None = Field(default=None, gt=0, lt=10_000_000)
    limit: int | None = Field(default=None, gt=0, lt=10_000_000)
    per: Literal["job", "month", "day", "visit", "piece"] = "job"
    count: int | None = Field(default=None, ge=2, le=50)       # for so many people or jobs
    for_one: str = Field(default="", max_length=120)           # said on the page when the request named several and the calls ask for one
    budget_for_all: bool | None = None  # with a count: budget and limit are for all of them together. False: for each. None: still to be asked
    ask_price: bool = True
    bargain: bool = True
    about: str = Field(default="", max_length=200)
    must: list[str] = Field(default=[], max_length=3)
    questions: list[str] = Field(default=[], max_length=6)
    basics: list[Basic] = Field(default=[], max_length=3)
    own_quote: OwnQuote | None = None


class Person(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    lang: Literal[LANGS]
    phone: str | None = Field(default=None, pattern=r"^\+91[1-9]\d{9}$")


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


INDIC = re.compile(r"[\u0900-\u0DFF]")


def roman_parts(text: str) -> list[str]:
    """Keep spoken Hindi amounts in their known spelling inside the single request."""
    text = unicodedata.normalize("NFC", text)
    parts, at = [], 0
    for start, end, roman in hindi_number_runs(text):
        parts += [text[at:start], roman]
        at = end
    return parts + [text[at:]]


def same_numbers(native: str, roman: str) -> bool:
    """A price must read the same in both: if any number changed, show only the English line."""
    digits = lambda t: sorted(re.findall(r"\d+", re.sub(r"(?<=\d),(?=\d)", "", t.translate(DIGITS))))
    return digits(native) == digits(roman)


def roman_ok(native: str, roman: str) -> bool:
    """Drop broken transliterations (wrong numbers, leftover script, or Hindi words for a non-Devanagari line) so the English line shows instead."""
    if not isinstance(roman, str) or not roman.strip() or len(roman) > 1000 or not same_numbers(native, roman):
        return False
    if "|" in roman and "|" not in native:
        return False
    if any(c.isalpha() and not unicodedata.name(c, "").startswith("LATIN ") for c in roman) or INDIC.search(roman):
        return False
    if not any(c.isalpha() for c in roman) and any(c.isalpha() for c in native):
        return False

    def sentences(text):
        return sum(bool(part.strip()) for part in re.split(r"(?<!\d)\.|\.(?!\d)|[!?।॥]", text))

    if sentences(native) != sentences(roman):
        return False
    lang = language_of(native, None, "hi-IN")
    if lang not in (None, "hi-IN", "mr-IN") and (ROMAN_HINDI.search(roman) or re.search(r"\btumne\b", roman, re.I)):
        return False
    return lang != "te-IN" or not re.search(r"\birikkum\b", roman, re.I)


DIGITS = str.maketrans({chr(zero + i): str(i) for zero in (0x966, 0x9E6, 0xA66, 0xAE6, 0xB66, 0xBE6, 0xC66, 0xCE6, 0xD66) for i in range(10)})      # every Indian script's digits


class Native(BaseModel):
    texts: list[str] = Field(max_length=20)
    search: str = Field("", max_length=40)


def _flat(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


ROMAN_CHARS = int(0.9 / ROMAN_PER_CHAR)


def roman_language(word, hint):
    lang = language_of(word, hint, "auto") or "auto"
    if lang == "hi-IN" and hint not in ("hi-IN", "mr-IN"):
        tokens = re.split(r"[\s.,!?।;:…|=-]+", word)
        if any(MARATHI.fullmatch(token) for token in tokens):
            return "mr-IN"
        if not any(HINDI.fullmatch(token) for token in tokens):
            return "auto"
    return lang


async def _romanise(client, texts, said, cache, *, link=False, pending=None, hints=None, save=None):
    """One request per line. Share a tap in flight and save each success before moving on."""
    pending = pending if pending is not None else {}
    result, stopped = {}, None
    room = ROMAN_CHARS
    for t in dict.fromkeys(texts):
        if not INDIC.search(t):
            result[t] = t
            continue
        key = _flat(t)
        if len(t) > 400 or key not in said:
            continue
        if key in cache:
            result[t] = cache[key]
            continue
        if key in pending:
            value, reason = await asyncio.shield(pending[key])
            result[t] = value
            stopped = stopped or reason
            continue
        parts = roman_parts(key)
        word = "".join(parts)
        if not INDIC.search(word):
            result[t] = word[:1].upper() + word[1:]
            continue
        if stopped or (link and client is None):
            continue
        if len(word) > room:
            stopped = "limited"
            continue
        pending[key] = asyncio.get_running_loop().create_future()
        try:
            if client is None:
                # For a single tap reserve only the characters we will send.
                client = sarvam(len(word) * ROMAN_PER_CHAR) if visitors and len(texts) == 1 else sarvam()
            lang = roman_language(key, (hints or {}).get(key) or ("hi-IN" if len(parts) > 1 else None))
            room -= len(word)
            got = await client.roman(word, lang)
        except OverBudget:
            stopped = "limited"
        except Limited as error:
            if error.why in ("share", "network", "budget"):
                stopped = "limited"
        except Exception as error:
            if str(error).startswith("Sarvam /transliterate 429:"):
                stopped = "retry"
        else:
            if roman_ok(key, got) and all(amount in got.lower() for amount in parts[1::2]):
                got = got.strip()
                if not parts[0]:
                    got = got[:1].upper() + got[1:]
                result[t] = cache[key] = got
                if save:
                    save()
        finally:
            pending.pop(key).set_result((result.get(t), stopped))
    response = dict(roman=[result.get(t) for t in texts])
    if stopped:
        response[stopped] = True
    return response


local_romans, local_pending = {}, {}


@app.post("/api/roman")
async def romanise(body: Native):
    """Indian script shown in English letters. The words spoken and stored stay in their own script."""
    if not body.search:
        if visitors:
            raise HTTPException(404)
        return await _romanise(None, body.texts, _flat(" ".join(body.texts)), local_romans, pending=local_pending)      # on your own computer
    s = find(body.search)
    view = s.view()
    view.pop("romans", None)
    said = _flat(json.dumps(dict(view=view, request=s.request, details=s.details), ensure_ascii=False))
    hints = {_flat(line["text"]): line.get("lang", call.get("lang"))
             for r in view.get("rounds", []) for call in r.get("calls", []) for line in call["lines"]}
    return await _romanise(None, body.texts, said, s.romans, pending=s.roman_pending, hints=hints, save=s.save)


@app.get("/api/status")
async def status():
    client = None if PUBLIC else app.state.sarvam            # what is spent on the server is nobody else's business
    now = visitors.usage(visit.get().visitor) if visitors else None
    if now:                             # what the page says before anyone tries
        why = "off" if not (live() and now["enabled"]) else "budget" if not now["budget_left"] else "daily_searches" if not now["searches_left"] else None
        now["closed"] = dict(code=why, detail=SORRY[why], example="/example/") if why else None
    config = phone_settings()
    return dict(live=live() and (not now or now["enabled"]), key=None if PUBLIC else bool(setting("SARVAM_API_KEY")), places=places.DATA.exists(), spent=round(client.spent, 2) if client else 0, most=client.max_rupees if client else 0,
                phone=dict(slots=config.slots, cost=config.per_call) if config else None,
                public=now,
                share=bool(PUBLIC or setting("SHARE_URL")), languages={k: LANGUAGES[k].removeprefix("Indian ") for k in LANGS}, new=NEW, groups=group.ENABLED,
                owners=[dict(id=o[0], name=o[1], language=LANGUAGES[o[2]].removeprefix("Indian "), note=o[5]) for o in OWNERS])


@app.get("/api/searches")
async def history():
    return sorted((s.card() for s in open_searches.values() if mine(s.id)), key=lambda c: -c["created"])


@app.post("/api/searches")
async def create(body: Ask):
    s = Search(body.request, await asking(draft(sarvam(), body.request)))
    return keep_search(s)


@app.post("/api/searches/school")
async def school():
    sarvam()                    # same availability and visitor checks as other searches
    return keep_search(Search.school())


def keep_search(s: Search):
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
    if s.find_out:
        raise HTTPException(409, "The school example uses a fixed list of questions.")
    if s.rounds:
        raise HTTPException(409, WORDS["calls_started"])
    s.edit += 1
    edit = s.edit
    new = body.model_dump(by_alias=True, exclude={"own_quote"}) | dict(kind=s.details["kind"])
    new["must"], new["questions"] = ([t.strip() for t in new[k] if t.strip()] for k in ("must", "questions"))
    if quote := body.own_quote and body.own_quote.model_dump(by_alias=True):
        new["own_quote"] = quote | {k: bill.tidy(quote[k], len(quote[k])) for k in ("what", "covers", "from")}
    if s.brief and new == s.details:
        return shown(s)
    if s.brief and {**new, "own_quote": None} == {**s.details, "own_quote": None}:      # only the quote changed: no model is needed
        s.details = new
        s.save()
        return shown(s)

    async def work():
        brief, left_out = await finish(sarvam(), new)
        return brief, left_out, await invent_places(sarvam(), brief, owners=OWNERS)
    brief, left_out, practice = await asking(work())
    if find(search_id).rounds:                   # deleted, or started from another tab, while the model was working
        raise HTTPException(409, WORDS["calls_started"])
    if s.edit != edit:
        raise HTTPException(409, "These details changed while they were being read.")
    s.brief, s.left_out, s.practice = brief, left_out, practice
    s.details = new
    s.save()
    return shown(s)


@app.post("/api/quote/typed")
async def quote_typed(body: Ask):
    """What was read, for the user to check. Nothing is stored until they confirm it with the details."""
    return await asking(bill.from_words(sarvam(), body.request))


@app.post(PHOTO)
async def quote_photo(request: Request):
    """A photo or PDF of a bill, as the body itself. It is sent to Sarvam and dropped: never written here."""
    data = bytearray()
    async for piece in request.stream():
        data += piece
        if len(data) > bill.MAX_FILE:
            raise HTTPException(413, "That file is over 5 MB. Send a smaller one.")
    try:
        bill.file_kind(bytes(data))             # a file we won't send costs nothing
    except NeedMore as error:
        raise HTTPException(422, str(error))
    return await asking(bill.from_file(sarvam(), bytes(data)))


LOOKS = 60                              # place searches an hour from one network, in public
looks: dict[str, list[float]] = {}


@app.get("/api/places")
async def look_up(want: str, area: str = "", search_id: str = ""):
    """Shops with a phone number, from the list beside the app. In public each network gets a fair number of looks an hour, so the list can't be copied out."""
    if not places.DATA.exists():
        raise HTTPException(422, WORDS["no_places"])
    if visitors:
        now, who = time.time(), visit.get().network
        for key in [k for k, at in looks.items() if at[-1] < now - 3600]:
            del looks[key]
        recent = [t for t in looks.get(who, []) if t > now - 3600]
        if len(recent) >= LOOKS:
            raise HTTPException(429, "That's a lot of searches. Try again in an hour, or add the shop yourself.")
        looks[who] = [*recent, now]
    request = find(search_id).request if search_id else ""
    try:
        got = await asyncio.to_thread(places.search, want[:200], area[:80], data=places.DATA, request=request)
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
    if s.find_out:
        raise HTTPException(409, "Only practice schools are available in this example.")
    s.saved = [p.model_dump() for p in body.places]
    s.save()
    return shown(s)


def calling(search_id: str) -> Search:
    s = find(search_id)
    if not live():
        sarvam()                    # says why
    return s


def begin(s: Search, set_up, links: int = 0, *, practice=True) -> dict:
    """Count links when made. A voice-only search spends only when someone joins."""
    if s.busy:
        raise HTTPException(409, WORDS["already_running"])
    if s.rounds and any(c.get("link") for c in s.rounds[-1]["calls"].values()):
        raise HTTPException(409, "Cancel waiting links before calling again.")
    run, client = None, app.state.sarvam
    owner = visit.get()
    if visitors:
        amount = CALLS_HOLD if practice else 0
        run, client = hold(amount, searches=int(not s.rounds), links=0 if s.rounds else links)
    elif practice and sum(x.busy for x in open_searches.values()) >= MAX_AT_ONCE:
        raise HTTPException(429, WORDS["too_many"])

    def reserve():
        if visitors:
            token = visit.set(owner)
            try:
                paid, voice = hold(LINK_HOLD)
            finally:
                visit.reset(token)
            return voice, lambda: visitors.finished(paid, voice.spent)
        if sum(x.busy for x in open_searches.values()) >= MAX_AT_ONCE:
            raise HTTPException(429, WORDS["too_many"])
        return app.state.sarvam, None

    try:
        set_up(client)
    except BaseException as error:
        if run:
            visitors.finished(run, client.spent, refund=True)
        if isinstance(error, NeedMore):
            raise HTTPException(422, str(error))
        raise
    s.defer_links(reserve)
    if any(line.kind == "practice" for _, line in s.hunt.lines.values()):
        s.hunt.task = asyncio.create_task(s.run())
        s.active.add(s.hunt.task)
        s.hunt.task.add_done_callback(s._finished)
        if run:
            s.settle = lambda: visitors.finished(run, client.spent, refund=not links and client.spent < 0.01)
    else:
        s.rounds[-1]["done"] = True
        if run:
            visitors.finished(run, 0)
    s.save()
    return shown(s)


class Dial(BaseModel):
    places: list[Person] = Field(min_length=1, max_length=4)
    confirmed: Literal[True]
    maximum: int


async def phone_access(search_id: str):
    # Check ownership before FastAPI validates the body, even on a public server.
    find(search_id)
    if not phone_settings():
        raise HTTPException(403, "Phone calls are off.")


@app.post("/api/searches/{search_id}/phone", dependencies=[Depends(phone_access)])
async def dial(search_id: str, body: Dial):
    config = phone_settings()
    if not config:
        raise HTTPException(403, "Phone calls are off.")
    s = calling(search_id)
    if not s.brief or s.rounds or s.find_out or s.busy:
        raise HTTPException(409, "Start a new search first.")
    if any(about_medicine(p.name) for p in body.places):
        raise HTTPException(422, WORDS["no_medicines"])
    if not all(p.phone and p.name.strip() for p in body.places):
        raise HTTPException(422, "Enter a name and number for each place.")
    if body.maximum != config.per_call * len(body.places):
        raise HTTPException(409, "Check the cost again.")
    try:
        phone.start(s, sarvam(), body.places, config)
    except ValueError as error:
        raise HTTPException(422, str(error))
    return shown(s)


@app.post("/api/searches/{search_id}/calls")
async def start(search_id: str, body: Start):
    s = calling(search_id)
    if not s.brief or s.rounds:
        raise HTTPException(409, WORDS["details_first"] if not s.brief else WORDS["already_made"])
    if not body.practice and not body.people:
        raise HTTPException(422, WORDS["choose_one"])
    if any(about_medicine(p.name) for p in body.people):
        raise HTTPException(422, WORDS["no_medicines"])
    if PUBLIC and body.spoken:
        raise HTTPException(422, "Spoken practice owners are only in the version you run yourself.")
    return begin(s, lambda client: s.start(client, body.practice, [p.model_dump() for p in body.people], body.spoken), len(body.people), practice=bool(body.practice))


@app.post("/api/searches/{search_id}/again")
async def again(search_id: str, body: Again):
    s = calling(search_id)
    if not s.rounds:
        raise HTTPException(409, WORDS["first_calls_first"])
    if len(s.rounds) >= 5:
        raise HTTPException(409, WORDS["enough_rounds"])
    people = [k for k in body.places if any(r["calls"].get(k, {}).get("kind") == "person" for r in s.rounds)]
    return begin(s, lambda client: s.again(client, body.target, body.places), len(people), practice=bool(set(body.places) - set(people)))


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
            lang = line.get("lang", call["lang"])         # the call may have changed language since
            text = spoken_line(line["text"], lang, s.brief.per) if line["who"] == "us" and lang == "en-IN" else line["text"]
            pcm = await asking(client.speak_all(text, lang, VOICES[lang] if line["who"] == "us" else owner.voice))
            if s.deleted:
                raise HTTPException(404, WORDS["search_gone"])
            folder.mkdir(parents=True, exist_ok=True)
            save_wav(folder / name, pcm)
    speaking.pop(f"{folder}/{name}", None)
    return heard(f"/clips/{folder.name}/{name}")


class Aloud(BaseModel):
    lang: Literal[LANGS]


@app.post("/api/searches/{search_id}/aloud")
async def answer_aloud(search_id: str, body: Aloud):
    """The answer, spoken. Made only when someone asks for it, and kept with the recordings of the last calls, so it goes when the search goes."""
    s = find(search_id)
    if s.busy or not (best := s.best()):
        raise HTTPException(409, WORDS["no_answer_yet"])
    row = next((r for r in s.results() if r["place"]["id"] == best["place"]), None)
    text = aloud(s.brief, best, row, row and s.rounds[row["round"]]["facts"].get(best["place"]), body.lang)
    folder = RUNS / s.rounds[-1]["id"]
    name = f"answer-{hashlib.sha256(f'{body.lang} {text}'.encode()).hexdigest()[:16]}.wav"
    async with speaking.setdefault(f"{folder}/{name}", asyncio.Lock()):
        if not (folder / name).exists():
            pcm = await asking(sarvam().speak_all(text, body.lang, VOICES[body.lang]))
            if s.deleted:
                raise HTTPException(404, WORDS["search_gone"])
            folder.mkdir(parents=True, exist_ok=True)
            save_wav(folder / name, pcm)
    speaking.pop(f"{folder}/{name}", None)
    return dict(clip=f"/clips/{folder.name}/{name}", text=text)


def shown(s: Search) -> dict:
    """With full addresses for the call links, and what each place said about every must-have."""
    view = s.view()
    for r in view["results"] if not s.find_out else ():
        r["must"] = must_haves(s.brief, s.rounds[r["round"]]["facts"].get(r["place"]["id"]))
    base = setting("SHARE_URL") or (f"https://{PUBLIC}" if PUBLIC else "") or f"http://localhost:{setting('CALL_PORT', '8001')}"
    for r in view["rounds"]:
        r["calls"] = [dict(card) for card in r["calls"]]
        for card in r["calls"]:
            if card.get("link"):
                card["link"] = f"{base.rstrip('/')}/c/{card['link']}"
                card["notice"] = NOTICES[card["lang"]]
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
async def speak_request(socket: WebSocket, lang: str):
    """Speak the request instead of typing it."""
    await socket.accept()
    if lang not in LANGS or not live():
        return await socket.close(4400)
    try:
        await dictate.take(socket, sarvam(), lang)
        await socket.close()
    except (OverBudget, Limited):
        await socket.close(4402)
    except (WebSocketDisconnect, WebSocketException, ConnectionError, RuntimeError, KeyError, OSError):          # TimeoutError is an OSError
        try:
            await socket.close()
        except (WebSocketDisconnect, RuntimeError):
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
    """With FRONT_DOOR=1 (and LIVE_TALK=1) the first thing is the live talk: you are the owner. The search is at /watch."""
    door = setting("FRONT_DOOR") == "1" and setting("LIVE_TALK") == "1"
    return FileResponse(APP / ("live.html" if door else "index.html"), media_type="text/html", headers={"Cache-Control": "no-cache"})


@app.get("/watch")
async def watch_page():
    return FileResponse(APP / "index.html", headers={"Cache-Control": "no-cache"})


PARTS = {".js": "text/javascript", ".css": "text/css", ".woff2": "font/woff2", ".svg": "image/svg+xml", ".webmanifest": "application/manifest+json", ".png": "image/png"}


async def part(name: str):
    if name == "words.json":
        return JSONResponse(WORDS, headers={"Cache-Control": "no-cache"})
    path = APP / name
    install = name in ("manifest.webmanifest", "icon-192.png", "icon-512.png", "icon-maskable.png")
    if not (install or re.fullmatch(r"(?:fonts/)?[\w-]+\.(?:js|css|woff2|svg)", name)) or not path.exists():
        raise HTTPException(404)
    return FileResponse(path, media_type=PARTS[path.suffix], headers={"Cache-Control": "no-cache"})


app.get("/app/{name:path}")(part)


# ---- the shopkeeper game: you are the owner, she bargains with you. Typed, so it costs little ----

GAME_HOLD = 1.0                  # rupees held for one game
games: dict[str, Game] = {}


class Reply(BaseModel):
    words: str = Field("", max_length=300)
    hang_up: bool = False


def a_game(game_id: str) -> Game:
    for key in [k for k, g in games.items() if g.old()]:
        games.pop(key).hang_up()
    if game_id not in games or visitors and games[game_id].visitor != visit.get().visitor:
        raise HTTPException(404, "That game is over. Start a new one.")
    return games[game_id]


@app.post("/api/games")
async def new_game():
    if not live():
        sarvam()                     # says why
    run, client = hold(GAME_HOLD, searches=1) if visitors else (None, app.state.sarvam)
    if not visitors and sum(g.end is None for g in games.values()) >= MAX_AT_ONCE:
        raise HTTPException(429, WORDS["too_many"])
    g = Game(client)
    g.visitor = visit.get().visitor if visitors else None
    games[g.id] = g
    g.begin()
    if run:
        g.task.add_done_callback(lambda _: visitors.finished(run, client.spent, refund=client.spent < 0.01))
    return dict(id=g.id, **g.since(0))


@app.post("/api/games/{game_id}")
async def game_reply(game_id: str, body: Reply):
    g = a_game(game_id)
    g.hang_up() if body.hang_up else g.say(body.words)
    return dict(ok=True)


@app.get("/api/games/{game_id}")
async def game_read(game_id: str, after: int = 0):
    return a_game(game_id).since(max(0, after))


# ---- the recorded example, exactly as it is published ----

@app.get("/example/")
async def example():
    return FileResponse(WEB / "index.html")


@app.get("/example/{name:path}")
async def example_part(name: str):
    path = WEB / name
    if not re.fullmatch(r"replays/latest/(?:replay\.json|[\w-]+\.mp3)", name) or not path.exists():
        raise HTTPException(404)
    return FileResponse(path)


# ---- what someone with a call link can reach: that one call and nothing else ----

door = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
phone.install(door, phone_settings)
SAFE = {**{k.decode(): v.decode() for k, v in NO_FRAMES}, "Referrer-Policy": "no-referrer", "Cache-Control": "no-store", "X-Robots-Tag": "noindex"}


@door.get("/c/{token}")
async def call_page(token: str):
    return FileResponse(APP / "call.html", headers=SAFE)


@door.get("/c/{token}/info")
async def call_info(token: str, seat: str = ""):
    """What the person sees before they decide."""
    line = links.get(token)
    if not line or line.over or line.gone.is_set():
        raise HTTPException(404, WORDS["link_over"])
    b = line.hunt.brief
    return JSONResponse(dict(want=b.want, when=b.when, count=b.count, area=b.area, place=line.place.name, lang=line.place.lang, language=LANGUAGES[line.place.lang].removeprefix("Indian "), again=line.place.id in line.hunt.known, taken=line.taken and seat != line.seat), headers=SAFE)


@door.post("/c/{token}/roman")
async def call_roman(token: str, body: Native):
    """The call page's own lines, paid for by the search that made the link: nothing for anyone without the link."""
    line = links.get(token)
    if not line or not live() or line.expiry:
        return dict(roman=[None] * len(body.texts))
    said = _flat(json.dumps([e["text"] for e in line.hunt.tape if e.get("place") == line.place.id and e.get("type") == "line" and e.get("who") == "us"], ensure_ascii=False))
    owner = getattr(line, "search", None)
    if not owner or owner.deleted:
        return dict(roman=[None] * len(body.texts))
    return await _romanise(line.hunt.client, body.texts, said, owner.romans, link=True,
                           pending=owner.roman_pending, save=owner.save,
                           hints={_flat(t): line.place.lang for t in body.texts})


@door.post("/c/{token}/decline")
async def call_decline(token: str, seat: str = ""):
    if (line := links.get(token)) and (not line.taken or seat == line.seat):
        if line.expiry:
            line.search.end_wait(line, "They declined the call")
        else:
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
    if line.expiry:
        try:
            line.search.pickup(line)
        except (Limited, HTTPException):
            return await socket.close(4429)
    line.knows_ai = line.knows_ai or told == "ai-recorded"
    line.taken, line.seat = True, seat          # before any await, so two people cannot both pick up
    try:
        await line.serve(socket)
    except (WebSocketDisconnect, ConnectionError, RuntimeError, OSError) as error:
        print("call link:", type(error).__name__, flush=True)


@door.get("/app/{name:path}")
async def call_part(name: str):
    """Only what the call page itself loads."""
    if name not in ("call.js", "ui.js", "mic.js", "faces.js", "roman.js", "words.js", "words.json", "style.css", "icon.svg") and not name.startswith("fonts/"):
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
