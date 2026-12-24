"""Turn one spoken or typed request into what every call needs."""
import json

from .agent import Brief
from .money import numbers

_Q = {"type": "object", "properties": {k: {"type": "string"} for k in ("label", "hi-IN", "te-IN", "en-IN")},
      "required": ["label", "hi-IN", "te-IN", "en-IN"], "additionalProperties": False}
SCHEMA = {
    "type": "object",
    "properties": {
        "area": {"type": "string"},
        "area_hi": {"type": "string"},
        "area_te": {"type": "string"},
        "budget": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
        "need_food": {"type": "boolean"},
        "about": {"type": "string"},
        "must_ask": {"type": "array", "items": _Q, "maxItems": 3},
    },
    "required": ["area", "area_hi", "area_te", "budget", "need_food", "about", "must_ask"],
    "additionalProperties": False,
}
PROMPT = """Someone in India wants a PG (paying guest room). Turn their request into a brief for the assistant who will phone the owners.
- area: the place, in English letters, short. area_hi and area_te: the same name in Hindi and Telugu script.
- budget: the most they will pay per month in rupees, or null if they gave none.
- need_food: true if they want food.
- about: what owners may be told about the renter (student or job, when they move in, how long they stay), one short English sentence starting with "They". Only what the request says. No budget. Empty if nothing.
- must_ask: special questions they want asked, at most 3. Leave out rent, food, deposit, electricity and night timing, which are always asked. label is 1 to 3 English words; the others are the question as one short polite spoken sentence in Hindi, Telugu and English."""


class NeedMore(ValueError):
    pass


async def make_brief(client, request: str) -> Brief:
    raw = await client.chat([dict(role="system", content=PROMPT), dict(role="user", content=request)], schema=SCHEMA, temperature=0, max_tokens=700)
    got = json.loads(raw)
    if not got["area"]:
        raise NeedMore("Which area should I look in?")
    if not got["budget"] or (numbers(request) and got["budget"] not in numbers(request)):
        raise NeedMore("What is the most you can pay per month?")
    return Brief(got["area"], got["budget"], got["need_food"], got["about"], got["must_ask"], {"hi-IN": got["area_hi"], "te-IN": got["area_te"]})
