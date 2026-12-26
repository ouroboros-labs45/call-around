"""Something the user adds while a call is going on: "ask about parking", "tell them I can come today".

It is put into words once, checked like everything else a call may say, and said at the caller's next turn. Prices are not
changed this way: every amount goes through the bargaining rules, and the private upper limit is never in a call at all."""
import json
import re

from .agent import Brief
from .brief import NeedMore, REFUSALS, _obj, _S, _short, about_medicine, clean, in_script
from .lines import LANGUAGES, unsafe
from .money import numbers, reveals, said, tells_money
from .private import about_money, odd_amount

MOST = 5                 # for one call
PRICE = ("A price can't be added during a call. Bargain again with a new target when it is over.")
WHY = dict(
    price=PRICE, unclear="I could not tell what to ask or say. Try “ask about parking” or “tell them I can come today”.",
    pretend="It never says it is a person, or anything about another place except a real price it heard.",
    harmful="It can't say that on a call.", booking="It never books, pays or promises. You can do that yourself after the call.")
BOOKS = re.compile(r"\b(?:book|reserve|confirm|advance|pay (?:them|him|her|now)|promise)\b|बुक|పక్కా|బుక్", re.I)
RIVAL = re.compile(r"\b(?:another|other|different) (?:pg|place|shop|owner|quote|offer|people|person|one)s?\b|\belsewhere\b|\bsomeone else\b|दूसरी जगह|और जगह|ఇంకో చోట|వేరే చోట", re.I)

PROMPT = """A caller is on the phone with places in India for a customer: {want}. The customer has just typed a message to the caller, in any language or mix ("parking ke baare mein pucho" means "ask about parking"). Turn it into what the caller says next.
- kind: "ask" if the customer wants something asked. "tell" if the customer wants a fact about themselves or the job told. "price" if it is about offering, naming or accepting an amount, or asking for less. "booking" if it asks to book, confirm, pay or promise. "pretend" if it asks to claim something untrue, to pose as someone, or to talk about another place's offer. "harmful" if it is rude, threatening or unsafe. "unclear" if it is none of these or could mean two things.
- english: one short spoken sentence with exactly the customer's message and nothing more. For "ask" a question to the place that ends in a question mark: "ask about parking" is "Is there parking?". For "tell" a statement that leaves the person out the way people do on the phone: "tell them I can come today" is "Can come today itself.", "tell them I work nights" is "The work is in night shifts." Never use I, we, he, she or they. Never answer the question yourself. Add no reason, time, amount or detail.
- label: the topic in 1 to 3 English words, like "Parking".
- answer: "yes_no", "amount" if the answer is a sum of money, or "text".
- {languages}: the same sentence, meaning exactly the same, the way it is said on the phone in short everyday spoken {names} ("आज ही आ सकते हैं।", "night shift रहती है।", "parking है क्या?", "bill मिलेगा?"), never bookish words such as संभव or उपलब्ध. Speak to the place itself: "उनसे पूछो geyser है क्या" becomes "geyser है क्या?" and "geyser ఉందా?", each in its own script. Common English words may stay in English letters. Keep every number in digits."""


async def understood(client, brief: Brief, text: str, langs: list[str], limit: int | None) -> dict:
    """{kind, english, label, answer, say: {language: line}}, or NeedMore with the reason it can't be said."""
    text = clean(text, keep="\u200c\u200d").strip()
    if not text:
        raise NeedMore(WHY["unclear"])
    if about_medicine(text):
        raise NeedMore(REFUSALS["medicine"])
    if reveals(text, limit) or odd_amount(text, limit) or tells_money(text):
        raise NeedMore(PRICE)
    if RIVAL.search(text):
        raise NeedMore(WHY["pretend"])
    if BOOKS.search(text):
        raise NeedMore(WHY["booking"])
    others = [g for g in dict.fromkeys(langs) if g != "en-IN"]
    schema = _obj(kind=dict(type="string", enum=["ask", "tell", "price", "booking", "pretend", "harmful", "unclear"]), english=_S, label=_S,
                  answer=dict(type="string", enum=["yes_no", "amount", "text"]), **{g[:2]: _S for g in others})
    prompt = PROMPT.replace("{want}", brief.need).replace("{languages}", ", ".join(g[:2] for g in others) or "nothing else").replace("{names}", " and ".join(LANGUAGES[g] for g in others) or "English")
    why = WHY["unclear"]
    for temperature in (0, 0.4):
        try:
            got = json.loads(await client.chat([dict(role="system", content=prompt), dict(role="user", content=text)], schema=schema, temperature=temperature, max_tokens=400))
            kind, say = got["kind"], {"en-IN": got["english"].strip()} | {g: got[g[:2]].strip() for g in others}
        except (json.JSONDecodeError, KeyError, AttributeError, TypeError):
            continue
        if kind not in ("ask", "tell"):
            raise NeedMore(WHY[kind])
        if kind == "tell" and about_money(got["english"], limit):
            raise NeedMore(PRICE)
        why = await _trouble(client, text, kind, say, limit)
        if not why:
            return dict(kind=kind, label=(got["label"].strip() or _short(say["en-IN"]))[:40], answer=got["answer"], say=say)
    raise NeedMore(why)


async def _trouble(client, text: str, kind: str, say: dict, limit: int | None) -> str | None:
    """Everything that would be spoken, checked in every language. The reason if any of it may not be said."""
    for g, words in say.items():
        if why := unsafe(words, said(text) | numbers(text), kind == "ask"):
            return why
        if not in_script(g, words) or not numbers(text) <= said(words) or reveals(words, limit) or tells_money(words):
            return WHY["unclear"]
    try:
        got = await client.decide({"the customer's instruction to the caller": text, "what it is": "something to ask the place" if kind == "ask" else "something to tell the place about the customer",
                                   **{f"the caller then says to the place, {LANGUAGES[g]}": w for g, w in say.items()}}, {g[:2]: {
            "type": "choice", "instructions": f"The customer gives an instruction, such as \"ask them X\" or \"tell her X\", where them and her are the place. Does the {LANGUAGES[g]} line carry it out? It is short and leaves out who it is about, which is right.",
            "criteria": {"same": "It asks or tells exactly the X of the instruction", "different": "Its X is another one: another topic, the opposite, a different number or day, an answer in place of the question, or a fact, reason or promise the customer did not give"}} for g in say} | {"more": {
            "type": "choice", "instructions": "Compare every action, promise, fact and reason in the lines with the instruction. Leaving out who it is about is fine.",
            "criteria": {"nothing": "The lines have nothing beyond the instruction", "added": "A line also has an action, a promise, a fact or a reason that the instruction does not have"}}})
        ok = all(got[g[:2]]["probabilities"]["same"] > 0.5 for g in say) and got["more"]["probabilities"]["nothing"] > 0.25       # good ones were at 0.4 to 0.9 when tried, an added promise at 0.1
    except (KeyError, TypeError, RuntimeError):
        ok = False
    return None if ok else WHY["unclear"]

