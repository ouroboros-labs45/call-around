"""The request, spoken. Sarvam Dictate writes it; if that fails, the live transcription the calls use takes over."""
import asyncio
import json
import re

from fastapi import WebSocket, WebSocketDisconnect

from .sarvam import LostLine, OverBudget, Sarvam

LONGEST = 60                                    # seconds. Nobody needs longer to describe a task
INDIAN = re.compile("[\u0600-\u06ff\u0900-\u0dff\u1c50-\u1c7f]")      # Only Latin letters are shown on screen


async def take(socket: WebSocket, client: Sarvam, lang: str) -> None:
    """Audio comes in from the page, the whole text so far goes back. "end" from the page asks for the last words."""
    said: list[str] = []
    until = asyncio.get_running_loop().time() + LONGEST
    try:
        async with client.dictation(lang) as ear:
            return await _relay(socket, ear, said, until)
    except (WebSocketDisconnect, OverBudget):
        raise
    except Exception as error:
        print("dictate, taking the other path:", type(error).__name__, flush=True)
    async with client.listen(lang, mode="translit") as ear:
        await _relay(socket, ear, said, until)


async def _relay(socket: WebSocket, ear, said: list[str], until: float) -> None:
    async def hear():
        coming: dict[int, str] = {}             # turns that are not finished, as a preview
        async for event in ear.events():
            name, turn, text = event.get("event"), event.get("utterance_idx", 0), (event.get("text") or "").strip()
            if name == ear.FINAL:
                coming.pop(turn, None)
                if INDIAN.search(text):
                    if event.get("degraded"):   # it could not finish the text, and this is the raw one
                        raise LostLine("not in Latin letters")
                    text = ""
                said.extend([text] if text else [])
            elif name == "transcript.partial" and text and not INDIAN.search(text):      # previews are in the speaker's own letters
                coming[turn] = text
            else:
                continue
            await socket.send_text(json.dumps(dict(text=" ".join([*said, *(coming[k] for k in sorted(coming))])), ensure_ascii=False))

    async def speak():
        try:
            async with asyncio.timeout_at(until):
                while True:
                    message = await socket.receive()
                    if message["type"] == "websocket.disconnect":
                        raise WebSocketDisconnect(message.get("code", 1000))
                    if message.get("bytes"):
                        await ear.feed(message["bytes"])
                    elif message.get("text") == "end":
                        return
        except TimeoutError:
            pass

    hearing, speaking = asyncio.create_task(hear()), asyncio.create_task(speak())
    try:
        await asyncio.wait({hearing, speaking}, return_when=asyncio.FIRST_COMPLETED)
        if hearing.done():
            hearing.result()
            raise LostLine("it stopped listening")
        speaking.result()
        await ear.end()
        done, _ = await asyncio.wait({hearing}, timeout=ear.tail)
        if done and hearing.exception():
            print("dictate, last words:", type(hearing.exception()).__name__, flush=True)
    finally:
        hearing.cancel()
        speaking.cancel()
        await asyncio.gather(hearing, speaking, return_exceptions=True)
