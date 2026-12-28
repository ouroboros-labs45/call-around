"""What every place has really said about its price. All calls share one board."""
from dataclasses import asdict, dataclass, field, replace

from .charges import _key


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
    separate: tuple = ()      # what is not in the amount and has to be said with it: name, amount and what that is for
    open: bool = False        # there is a charge we can't put an amount on: nobody is told this price
    offered: bool = False     # a clear counteroffer even when they refused our bid
    agreed: bool = False      # the read-back passed the second check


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
        if last and (last.firm or last.offered):
            self.add(replace(last, firm=False, offered=False, agreed=False))

    def latest(self, place_id: str) -> Quote | None:
        return next((q for q in reversed(self.quotes) if q.place_id == place_id), None)

    def rival_below(self, place_id: str, amount: int, covers: tuple[str, ...], besides: tuple[str, ...] = (), *, skip: set[int] = frozenset()) -> Quote | None:
        """The cheapest price we may truthfully mention to this place.

        It has to be another place's current price, firmly given, covering
        exactly the same things, and lower than what this place asks. What it leaves out is said with it.
        """
        current = [self.latest(p) for p in {q.place_id for q in self.quotes} - self.unsettled - {place_id, *besides}]
        usable = [q for q in current if q and (q.firm or q.offered) and tuple(q.covers) == tuple(covers)
                  and q.amount < amount and q.amount not in skip and not q.open]
        return min(usable, key=lambda q: q.amount, default=None)

    def as_good(self, place_id: str, amount: int, covers: tuple[str, ...], separate: tuple = ()) -> Quote | None:
        """Another place that firmly gives exactly the same for this much or less, with nothing separate that is in the price here, and that we have not left."""
        if place_id in self.relied_on:
            return None
        current = [self.latest(p) for p in {q.place_id for q in self.quotes} - self.leaving - self.unsettled - {place_id}]
        return min((q for q in current if q and q.firm and tuple(q.covers) == tuple(covers) and q.amount <= amount and not q.open and {_key(x[0]) for x in q.separate} <= {_key(c.name) for c in separate}), key=lambda q: q.amount, default=None)

    def as_dicts(self) -> list[dict]:
        return [asdict(q) for q in self.quotes]
