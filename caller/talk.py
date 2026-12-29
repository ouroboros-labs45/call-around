"""A conversation, not a questionnaire (hackathons-hq/out/sarvam-conversation.md).

Her list of things to find out stays silent. After each thing he says, a quick note-taker ticks off anything he told
her, even unasked or out of order, so she never asks it again. Each of her turns starts from what he just said:
react, let him go on, comment, say a bit back, say what the person needs, answer him, or ask. Asking is one kind of
turn, never more than two in a row. Near the end, at most two direct questions for what is still missing, then she goes.

Money turns and fixed lines (opener, AI line, offers, read-backs) are not here: they keep today's words.
"""
import json
import re
import time
from dataclasses import dataclass, field

from .write import Turn, Written, write

# Safe lines when a written line is refused: warm, attentive reactions, no question, nothing that could agree to a deal.
GO_ON = {"hi-IN": [("अच्छा, ये बढ़िया है।", "Oh, that's nice."), ("हम्म, समझ गई।", "Hmm, got it."), ("अच्छा, आगे बताइए।", "Oh, go on."), ("हम्म… और?", "Hmm... and?")],
         "te-IN": [("అవునా, బాగుంది.", "Oh, that's nice."), ("హ్మ్, అర్థమైంది.", "Hmm, got it."), ("ఆ, ఇంకా చెప్పండి.", "Ah, tell me more.")],
         "en-IN": [("Oh, that's helpful.", "Oh, that's helpful."), ("Hmm, got it.", "Hmm, got it.")]}
LEAVE = {"hi-IN": ("बढ़िया, सारी details note कर ली हैं, फिर बताती हूँ।", "Great, noted all the details, will get back to you."),
         "te-IN": ("సరే అండి, details note చేసుకున్నాను, మళ్ళీ చెప్తాను.", "Noted all the details, will get back to you."),
         "en-IN": ("Noted all the details, will get back to you.", "Noted all the details, will get back to you.")}
TRAILING = re.compile(r"(?:\.\.\.|…|,)\s*$")


@dataclass
class Item:
    key: str                     # "food"
    about: str                   # "food: which meals, and whether included"
    ask: tuple[str, str]         # today's direct question (native, English), used only near the end if still open
    value: str = ""              # what he said, joined over turns
    heard_on: list[int] = field(default_factory=list)   # owner turns it came up on
    asked_on: list[int] = field(default_factory=list)   # her turns that asked about it


@dataclass
class Talk:
    items: list[Item]
    need: str                    # the user's real request, in English: the only thing she may say about the person
    lang: str = "hi-IN"
    max_turns: int = 14          # her turns between the opener and the goodbye
    log: list[dict] = field(default_factory=list)     # {"who": "her"|"him", "line", "en", "kind", "source", "asked", "ticked"}

    @property
    def her(self) -> list[dict]:
        return [x for x in self.log if x["who"] == "her"]

    def known(self) -> dict:
        return {i.key: i.value for i in self.items if i.value}

    def open(self) -> list[Item]:
        return [i for i in self.items if not i.value]


async def note(client, talk: Talk, her_line: str, his_line: str) -> tuple[str, dict]:
    """What her last line asked about (an item key or none) and what his reply told her: {key: short note}."""
    items = "\n".join(f"- {i.key}: {i.about}" for i in talk.items)
    raw = await client.chat([dict(role="system", content=(
        "You take notes on a phone call about a PG. Items:\n" + items + "\nReply with JSON only: "
        '{"asked": "<item key her line asks about, or none>", "told": {"<item key>": "<what he said about it, in a few English words>"}}. '
        "In told, put only items he actually gave some information on in his reply, even if she did not ask, even partly or vaguely. "
        "Vague is still information (e.g. 'normal, will see'). Nothing he did not say.")),
        dict(role="user", content=f"Her: {her_line}\nHim: {his_line}")], temperature=0, max_tokens=200)
    try:
        got = json.loads(raw[raw.index("{"): raw.rindex("}") + 1])
        keys = {i.key for i in talk.items}
        told = {k: str(v)[:80] for k, v in (got.get("told") or {}).items() if k in keys and v}
        asked = got.get("asked") if got.get("asked") in keys else "none"
        return asked, told
    except (ValueError, AttributeError):
        return "none", {}


def tick(talk: Talk, asked: str, told: dict) -> None:
    n = len(talk.log) - 1                   # his reply, just added; positions are places in the log
    at = max((k for k, x in enumerate(talk.log) if x["who"] == "her"), default=None)
    if at is not None:
        talk.log[at]["asked"] = asked
        if asked != "none":
            next(i for i in talk.items if i.key == asked).asked_on.append(at)
    for i in talk.items:
        if i.key in told:
            i.value = f"{i.value}; {told[i.key]}" if i.value else told[i.key]
            i.heard_on.append(n)


def _numbers(text: str) -> set[int]:
    """Numbers he said or the request has (counts, dates, times): she may say them back, never as rupees."""
    from .money import numbers
    return {n for n in numbers(text) | {int(n) for n in re.findall(r"\d+", text)} if n < 100}     # counts, dates, times; never an amount


def may_ask(talk: Talk, heard: str) -> bool:
    asked = [x.get("asked", "none") != "none" for x in talk.her]
    if len(asked) >= 2 and asked[-1] and asked[-2]:
        return False
    return not TRAILING.search(heard)          # he is mid-way: give him room


def closing(talk: Talk) -> bool:
    return not talk.open() or len(talk.her) >= talk.max_turns


async def next_line(client, talk: Talk, heard: str, deadline: float | None = None, live: bool = False, cut: str = "") -> Written:
    """Her next line. The caller adds it and his reply with add(), then calls note()/tick()."""
    said = [x["line"] for x in talk.her]
    recent = [("her" if x["who"] == "her" else "them", x["line"]) for x in talk.log[-6:]]
    left = talk.open()
    if closing(talk):
        turn = Turn("leave", "leave:talk", LEAVE.get(talk.lang, LEAVE["hi-IN"]), lang=talk.lang, heard=heard, recent=recent, said_before=said, live=live, cut=cut)
        return await write(client, turn, deadline)
    visit = next((i for i in left if i.key == "visit"), None)
    others = [i for i in left if i.key != "visit"]
    late = len(talk.her) >= talk.max_turns - 2         # near the end: what is still missing may be asked directly
    last_turn = len(talk.her) >= talk.max_turns - 1    # final turn before closing: push for a visit time if still open
    if live:
        if visit and (not others or (late and not visit.asked_on)):
            target = visit
            ask_hint = "Ask when someone can come see the room (a visit time, without promising to come)."
        else:
            target = next((i for i in others if i.ask[0] not in said[-1:]), (others or left)[0])
            ask_hint = f"Ask one clear question about: {target.about}."
        if "?" in heard:
            hint = f"He asked you something: answer briefly using only facts from the request (or say you'll check), and still end with one clear question: {ask_hint}"
        else:
            hint = f"Optional brief reaction (1 to 4 words, fresh word not used before), then move the call forward: {ask_hint}"
        asking = True
        fallback = target.ask
        open_items = [target.about] + [i.about for i in others if i is not target]
    else:
        asking = may_ask(talk, heard)
        push_visit = bool(visit and not TRAILING.search(heard) and (
            (not others and asking)
            or (late and not visit.asked_on and (asking or last_turn))
        ))
        if push_visit:
            asking = True
            hint = "Before wrapping up, ask when someone can come see the room (a visit time, without promising to come)."
            fallback = visit.ask
            open_items = [visit.about]
        else:
            hint = (f"Near the end now: if it fits, ask directly about {others[0].about}." if late and others and asking else "")
            go_on = GO_ON.get(talk.lang, GO_ON["hi-IN"])
            fallback = others[0].ask if late and others and asking else next((g for g in go_on if g[0] not in said[-2:]), go_on[0])
            open_items = [i.about for i in (others or left)]
    turn = Turn("talk", "talk", fallback, lang=talk.lang, ask=hint, heard=heard, recent=recent, said_before=said,
                known=talk.known(), open=open_items, need=talk.need, may_ask=asking, live=live, cut=cut,
                numbers=sorted(_numbers(" ".join(x["line"] for x in talk.log if x["who"] == "him") + " " + talk.need)))
    return await write(client, turn, deadline)


def add(talk: Talk, who: str, line: str, en: str = "", source: str = "", kind: str = "") -> None:
    talk.log.append(dict(who=who, line=line, en=en, source=source, kind=kind))


def score(talk: Talk) -> dict:
    """The numbers in the spec, from the log."""
    her = [x for x in talk.her if x.get("kind") not in ("leave", "fixed")]
    q = [x.get("asked", "none") != "none" for x in her]
    run = most = 0
    for a in q:
        run = run + 1 if a else 0
        most = max(most, run)
    reasked = sum(1 for i in talk.items for t in i.asked_on if i.heard_on and min(i.heard_on) < t)
    drip = sum(1 for i in talk.items if len(i.heard_on) >= 2 or (i.heard_on and not i.asked_on) or (i.heard_on and i.asked_on and min(i.heard_on) < min(i.asked_on)))
    return dict(her_turns=len(her), question_share=round(sum(q) / max(1, len(q)), 2), most_questions_in_a_row=most,
                no_question_turns=len(q) - sum(q), facts_over_turns_or_unasked=drip, reasked=reasked,
                found=sum(1 for i in talk.items if i.value), of=len(talk.items),
                fallbacks=sum(1 for x in talk.her if x.get("source") == "fallback"))
