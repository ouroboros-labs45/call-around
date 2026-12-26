"""What every place has really said about its price. All calls share one board."""
from dataclasses import asdict, dataclass, field, replace


@dataclass
class Quote:
    place_id: str
    place_name: str
    amount: int               # their current total: everything the user would pay, with every charge that still stands
    covers: tuple[str, ...]   # ids of the must-have items this amount includes, sorted
    firm: bool                # False for "we'll see", "around", "maybe"
    said: str                 # their own words
    turn: int                 # which of their turns, so we can play the recording
    clip: str | None = None
    answering: str | None = None   # our line, when they only said "yes" to it
    apart: str = ""           # what is not in the amount: "meter" for electricity by the meter, "open" for a charge without an amount for it


@dataclass
class Board:
    quotes: list[Quote] = field(default_factory=list)
    leaving: set[str] = field(default_factory=set)       # places we walked away from
    relied_on: set[str] = field(default_factory=set)     # places whose price was the reason for that: we do not leave them too

    unsettled: set[str] = field(default_factory=set)     # they are speaking about their price right now: nobody is told it until we know

    def add(self, quote: Quote) -> None:
        self.quotes.append(quote)

    def withdraw(self, place_id: str) -> None:
        """They took it back, or it no longer holds. Nobody else may be told this price."""
        last = self.latest(place_id)
        if last and last.firm:
            self.add(replace(last, firm=False))

    def latest(self, place_id: str) -> Quote | None:
        return next((q for q in reversed(self.quotes) if q.place_id == place_id), None)

    def rival_below(self, place_id: str, amount: int, covers: tuple[str, ...], besides: tuple[str, ...] = (), metered: bool = False) -> Quote | None:
        """The cheapest price we may truthfully mention to this place.

        It has to be another place's current price, firmly given, covering
        exactly the same things, and lower than what this place asks. One that
        leaves out electricity is only for a place that does so too (`metered`).
        """
        current = [self.latest(p) for p in {q.place_id for q in self.quotes} - self.unsettled - {place_id, *besides}]
        usable = [q for q in current if q and q.firm and tuple(q.covers) == tuple(covers) and q.amount < amount and q.apart in ("", "meter" * metered)]
        return min(usable, key=lambda q: q.amount, default=None)

    def as_good(self, place_id: str, amount: int, covers: tuple[str, ...], metered: bool = False) -> Quote | None:
        """Another place that firmly gives exactly the same for this much or less, and that we have not left."""
        if place_id in self.relied_on:
            return None
        current = [self.latest(p) for p in {q.place_id for q in self.quotes} - self.leaving - self.unsettled - {place_id}]
        return min((q for q in current if q and q.firm and tuple(q.covers) == tuple(covers) and q.amount <= amount and q.apart in ("", "meter" * metered)), key=lambda q: q.amount, default=None)

    def as_dicts(self) -> list[dict]:
        return [asdict(q) for q in self.quotes]
