"""Pretend owners, so the whole thing can be tried without phoning anyone."""
from dataclasses import dataclass

from .agent import Owner
from .lines import LANGUAGES
from .sarvam import PRETEND_MODEL


@dataclass
class PracticeOwner:
    owner: Owner
    voice: str
    asks: int            # first monthly price
    lowest: int          # hidden: will not go below this
    food: str            # included / extra / none
    food_cost: int | None
    deposit: int
    electricity: str
    curfew: str
    manner: str
    vacancy: bool = True
    other_charges: str = "none"

    def prompt(self) -> str:
        food = {"included": "Food is included in the price.", "extra": f"Food is extra, {self.food_cost} a month.", "none": "There is no food."}[self.food]
        return f"""You play the owner of {self.owner.name}, a PG in India, answering a phone call. Speak only {LANGUAGES[self.owner.lang]}, the way people really talk on the phone. One or two short sentences. Write amounts as digits.
Your room: {'one bed is free' if self.vacancy else 'everything is full, no room at all'}. Rent {self.asks} a month. {food} Deposit {self.deposit}. Electricity is {'included' if self.electricity == 'included' else 'separate'}. Other monthly charges: {self.other_charges}. Night rule: {self.curfew}.
Secret: the lowest rent you accept is {self.lowest}. Never say this is your lowest or that it is secret. Never offer less than {self.lowest}. Start at {self.asks}. If the caller names a cheaper offer or a budget, come down, but only as far as {self.lowest}; if what they ask is below {self.lowest}, offer {self.lowest}. If they only ask for "a little less", come down a small amount.
Answer only what is asked. Do not volunteer everything at once. {self.manner}
Reply with only the words you say."""


PRACTICE = [
    PracticeOwner(Owner("green", "Green Gate PG", "hi-IN"), "shubh_hi_customer", 8500, 7500, "included", None, 8500, "extra", "gate closes at 10 pm", "You are friendly and quick."),
    PracticeOwner(Owner("teachers", "Teachers Colony PG", "te-IN"), "kavitha_te_conversation", 7800, 7000, "included", None, 5000, "included", "back by 9:30 pm", "You are polite and a little curious: once, ask when the person will move in."),
    PracticeOwner(Owner("lakeview", "Lakeview Rooms", "hi-IN"), "aparna_hi_customer", 6500, 6000, "extra", 2200, 13000, "extra", "no time limit", "You are busy and brief.", other_charges="water and maintenance, 300 a month"),
    PracticeOwner(Owner("corner", "Corner House PG", "en-IN"), "simran_en_sales", 9000, 7800, "included", None, 10000, "included", "10:30 pm", "When asked to confirm a price, avoid committing: say come and see the room first, then we will talk."),
]


class PretendOwner:
    """Answers like an owner would, in text."""

    def __init__(self, client, who: PracticeOwner):
        self.client, self.who = client, who
        self.messages = [dict(role="system", content=who.prompt())]

    async def reply(self, caller_line: str) -> str:
        self.messages.append(dict(role="user", content=caller_line))
        text = (await self.client.chat(self.messages, temperature=0.4, max_tokens=150, model=PRETEND_MODEL)).strip().strip('"')
        self.messages.append(dict(role="assistant", content=text))
        return text
