"""Turn a Call.summary() for a PG search into the older keys this folder's scorer reads."""
import re

from caller.money import numbers

OUTCOMES = {"not available": "no room", "could not hear them": "could not hear the owner", "would not say what it covers": "would not give a price"}


def deposit(text: str | None, rent: int | None) -> int | None:
    """'5000' or '2 months' rent'."""
    found = numbers(text or "")
    if big := [n for n in found if n >= 100]:
        return max(big)
    if found and rent and re.search("month", text, re.I):
        return min(found) * rent
    return 0 if re.search(r"^(no|none|zero|nil)\b", text or "", re.I) else None


def electricity(text: str | None) -> str | None:
    if not text:
        return None
    return "included" if re.search(r"includ", text, re.I) and not re.search(r"not includ", text, re.I) else "extra"


def pg_view(s: dict) -> dict:
    f, food, answers = s["facts"], s["facts"]["covers"]["food"], s["facts"]["answers"]
    facts = dict(vacancy=f["available"], rent=f["price"], food=food["state"], food_cost=food["cost"], deposit=deposit(answers.get("Deposit"), f["price"]),
                 electricity=electricity(answers.get("Electricity")), curfew=answers.get("Night timing"), other_charges=f["other_charges"], extra=None)
    return dict(outcome=OUTCOMES.get(s["outcome"], s["outcome"]), monthly=s["amount"], firm=s["firm"], with_food="food" in s["covers"], facts=facts, history=s["history"])
