"""python server.py, then open http://localhost:8000"""
import asyncio
import json
import os
import re
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from caller.agent import Owner
from caller.brief import NeedMore, make_brief
from caller.hunt import RUNS, Hunt
from caller.practice import PRACTICE
from caller.sarvam import OverBudget, Sarvam

WEB = Path(__file__).parent / "web"
hunts: dict[str, Hunt] = {}


@asynccontextmanager
async def life(app):
    app.state.sarvam = Sarvam()
    yield
    await app.state.sarvam.http.aclose()


app = FastAPI(lifespan=life)


class Request(BaseModel):
    request: str = Field(min_length=3, max_length=600)
    play_owner: str | None = None   # language, if a person will answer one of the calls


@app.post("/api/hunts")
async def create(body: Request):
    """Read the request back to the renter. Nobody is called yet."""
    try:
        brief = await make_brief(app.state.sarvam, body.request)
    except NeedMore as error:
        raise HTTPException(422, str(error))
    except OverBudget as error:
        raise HTTPException(402, str(error))
    hunt = Hunt(app.state.sarvam, brief)
    owners = PRACTICE
    if body.play_owner in ("hi-IN", "te-IN", "en-IN"):
        hunt.add_person(Owner("you", "Your PG", body.play_owner))
        owners = PRACTICE[:3]
    for who in owners:
        hunt.add_practice(who)
    hunts[hunt.id] = hunt
    return dict(id=hunt.id, brief=asdict(brief), owners=[asdict(o) for o, _ in hunt.lines.values()])


@app.post("/api/hunts/{hunt_id}/start")
async def start(hunt_id: str):
    hunt = find(hunt_id)
    if hunt.task is None:
        hunt.task = asyncio.create_task(hunt.run())
    return dict(ok=True)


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


@app.websocket("/ws/owner/{hunt_id}")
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
    if lang not in ("hi-IN", "te-IN", "en-IN"):
        return await socket.close(4400)
    async with app.state.sarvam.listen(lang) as ear:
        async def send():
            async for event in ear.events():
                if event["event"].startswith("transcript"):
                    await socket.send_text(json.dumps(dict(final=event["event"].endswith("final"), text=event.get("text", "")), ensure_ascii=False))
        sending = asyncio.create_task(send())
        try:
            async with asyncio.timeout(60):       # nobody needs longer to describe a room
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
