"""What every owner has really said. All calls share one board."""
from dataclasses import asdict, dataclass, field, replace


@dataclass
class Quote:
    owner_id: str
    owner_name: str
    monthly: int          # everything the renter pays each month, food included if with_food
    with_food: bool
    firm: bool            # False for "we'll see", "around", "maybe"
    said: str             # the owner's own words
    turn: int             # which owner turn, so we can play the recording
    clip: str | None = None
    answering: str | None = None   # our line, when they only said "yes" to it


@dataclass
class Board:
    quotes: list[Quote] = field(default_factory=list)

    def add(self, quote: Quote) -> None:
        self.quotes.append(quote)

    def withdraw(self, owner_id: str) -> None:
        """They took it back, or it no longer holds. Nobody else may be told this price."""
        last = self.latest(owner_id)
        if last and last.firm:
            self.add(replace(last, firm=False))

    def latest(self, owner_id: str) -> Quote | None:
        return next((q for q in reversed(self.quotes) if q.owner_id == owner_id), None)

    def rival_below(self, owner_id: str, monthly: int, with_food: bool) -> Quote | None:
        """The cheapest price we may truthfully mention to this owner.

        It has to be another owner's current price, firmly given, for the same
        thing (with food or without), and lower than what this owner asks.
        """
        current = [self.latest(o) for o in {q.owner_id for q in self.quotes} if o != owner_id]
        usable = [q for q in current if q and q.firm and q.with_food == with_food and q.monthly < monthly]
        return min(usable, key=lambda q: q.monthly, default=None)

    def as_dicts(self) -> list[dict]:
        return [asdict(q) for q in self.quotes]
