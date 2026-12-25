"""python server.py, then open http://localhost:8000

By default it only plays recorded runs: no key, no calls to Sarvam. LIVE=1 switches real runs on,
and MAX_RUPEES stops them for good once that much is spent.
"""
import asyncio
import json
import os
import re
from contextlib import asynccontextmanager
from dataclasses import replace
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from caller.agent import Place
from caller.brief import NeedMore, make_brief, plan
from caller.examples import EXAMPLES
from caller.hunt import RUNS, Hunt
from caller.practice import invent_places
from caller.sarvam import OverBudget, Sarvam

WEB = Path(__file__).parent / "web"
REPLAYS = Path(__file__).parent / "replays"
LANGS = ("hi-IN", "te-IN", "en-IN")
MAX_AT_ONCE = 2                         # searches running together, on top of the spending limit
hunts: dict[str, Hunt] = {}


def live() -> bool:
    return os.environ.get("LIVE", "") == "1"


@asynccontextmanager
async def life(app):
    app.state.sarvam = Sarvam() if live() else None
    yield
    if app.state.sarvam:
        await app.state.sarvam.http.aclose()


app = FastAPI(lifespan=life)


def sarvam() -> Sarvam:
    if not live():
        raise HTTPException(403, "Live calls are switched off here. Run it yourself with your own Sarvam key to make them.")
    return app.state.sarvam


class Request(BaseModel):
    request: str = Field(min_length=3, max_length=600)
    answer_in: str | None = None      # language, if a person will answer one of the calls


class Approval(BaseModel):
    leave_out: list[str] = Field(default=[], max_length=10)
    share: bool = True


@app.get("/api/config")
async def config():
    return dict(live=live(), examples=[dict(id=e.id, label=e.label, text=e.text, replay=(REPLAYS / e.id / "replay.json").exists()) for e in EXAMPLES])


@app.get("/api/replay/{name}")
async def replay(name: str):
    path = REPLAYS / name / "replay.json"
    if name not in {e.id for e in EXAMPLES} or not path.exists():
        raise HTTPException(404, "There is no recording of that one.")
    return FileResponse(path, media_type="application/json")


@app.get("/replays/{name}/{clip}")
async def replay_clip(name: str, clip: str):
    path = REPLAYS / name / clip
    if name not in {e.id for e in EXAMPLES} or not re.fullmatch(r"[\w-]+\.mp3", clip) or not path.exists():
        raise HTTPException(404)
    return FileResponse(path, media_type="audio/mpeg")


@app.post("/api/hunts")
async def create(body: Request):
    """Show exactly what would be asked and shared. Nobody is called yet."""
    client, ready = sarvam(), next((e for e in EXAMPLES if e.text == body.request.strip()), None)
    try:
        if ready:
            brief, left_out, places = ready.brief, [], ready.places
        else:
            brief, left_out = await make_brief(client, body.request)
            places = await invent_places(client, brief)
    except NeedMore as error:
        raise HTTPException(422, str(error))
    except OverBudget as error:
        raise HTTPException(402, str(error))
    except (RuntimeError, ValueError, KeyError) as error:
        print("could not plan", repr(error)[:300], flush=True)
        raise HTTPException(502, "Sarvam did not answer properly. Please try again.")
    hunt = Hunt(client, brief)
    if body.answer_in in LANGS:
        hunt.add_person(Place("you", f"Your {brief.place_type}", body.answer_in))
        places = places[:3]
    for who in places:
        hunt.add_practice(who)
    hunts[hunt.id] = hunt
    for old in [k for k, h in hunts.items() if h.task is None or h.task.done()][:-20]:
        del hunts[old]
    return dict(id=hunt.id, plan=plan(brief, left_out), places=[dict(id=p.id, name=p.name, lang=p.lang) for p, _ in hunt.lines.values()])


@app.post("/api/hunts/{hunt_id}/start")
async def start(hunt_id: str, body: Approval = Approval()):
    sarvam()
    hunt = find(hunt_id)
    if hunt.task is None:
        if sum(h.task is not None and not h.task.done() for h in hunts.values()) >= MAX_AT_ONCE:
            raise HTTPException(429, "Other calls are running. Try again in a minute.")
        # only take things away: the user approved the rest as it was shown
        hunt.brief = replace(hunt.brief, about=hunt.brief.about if body.share else "", questions=[q for q in hunt.brief.questions if q.label not in body.leave_out])
        hunt.task = asyncio.create_task(hunt.run())
    return dict(ok=True)


@app.get("/api/answer/{hunt_id}")
async def answer_info(hunt_id: str):
    """What the person playing a place should have ready."""
    b = find(hunt_id).brief
    ready = ["your price", *(i.label for i in b.must_include), *(q.label.lower() for q in b.questions)]
    return dict(place_type=b.place_type, want=b.want, area=b.area,
                tips=[f"Decide first: {', '.join(ready)}.", "Decide the lowest price you would take, and keep it to yourself.", "You can interrupt it, change your mind, or ask it to stop."])


def find(hunt_id: str) -> Hunt:
    if hunt_id not in hunts:
        raise HTTPException(404, "That search is gone. Start a new one.")
    return hunts[hunt_id]


@app.websocket("/ws/hunt/{hunt_id}")
async def watch(socket: WebSocket, hunt_id: str):
    await socket.accept()
    if not (hunt := hunts.get(hunt_id)):
        return await socket.close(4404)
    queue: asyncio.Queue = asyncio.Queue()
    past = list(hunt.log)
    hunt.watchers.add(queue)
    try:
        for event in past:
            await socket.send_text(json.dumps(event, ensure_ascii=False))
        while True:
            await socket.send_text(json.dumps(await queue.get(), ensure_ascii=False))
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        hunt.watchers.discard(queue)


@app.websocket("/ws/answer/{hunt_id}")
async def answer(socket: WebSocket, hunt_id: str):
    await socket.accept()
    hunt = hunts.get(hunt_id)
    line = hunt.lines.get("you", (None, None))[1] if hunt else None
    if line is None or line.taken:
        return await socket.close(4404)
    line.taken = True          # before any await, so two people cannot both pick up
    try:
        await line.serve(socket)
    except OverBudget as error:
        print(error, flush=True)
    except (WebSocketDisconnect, ConnectionError, RuntimeError):
        pass


@app.websocket("/ws/dictate/{lang}")
async def dictate(socket: WebSocket, lang: str):
    """Speak the request instead of typing it."""
    await socket.accept()
    if lang not in LANGS or not live():
        return await socket.close(4400)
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
        except OverBudget as error:
            print(error, flush=True)
        except (TimeoutError, WebSocketDisconnect, ConnectionError, RuntimeError, KeyError):
            pass
        finally:
            sending.cancel()


@app.get("/clips/{hunt_id}/{name}")
async def clip(hunt_id: str, name: str):
    path = RUNS / hunt_id / name
    if not re.fullmatch(r"[\w-]+", hunt_id) or not re.fullmatch(r"[\w-]+\.wav", name) or not path.exists():
        raise HTTPException(404)
    return FileResponse(path, media_type="audio/wav")


@app.get("/")
async def home():
    return FileResponse(WEB / "index.html")


@app.get("/answer/{hunt_id}")
async def answer_page(hunt_id: str):
    return FileResponse(WEB / "answer.html")


@app.get("/mic.js")
async def mic():
    return FileResponse(WEB / "mic.js", media_type="text/javascript")


if __name__ == "__main__":
    uvicorn.run(app, host=os.environ.get("HOST", "127.0.0.1"), port=int(os.environ.get("PORT", 8000)))
