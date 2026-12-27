"""Who may do what when the app is open to everyone: private sessions, daily limits, the human check, deletion, the off switch.

    python -m caller.visitors on|off|status

Kept in one small database next to the searches. A visitor is a random cookie, stored only as a hash, and so is the network they come from.
Money is held before anything starts and settled with what was really spent, so several visitors together cannot pass the daily limit."""
import hashlib
import hmac
import ipaddress
import secrets
import sqlite3
import sys
import threading
import time
from pathlib import Path

INDIA = 5.5 * 3600                       # a day begins at midnight in India
BITS = 17                                # zero bits the human check asks for: a second or two in a browser
CHECK_LASTS = 600                        # seconds to solve it
TABLES = """
create table if not exists settings (key text primary key, value text);
create table if not exists humans (visitor text primary key, at real);
create table if not exists owned (search text primary key, visitor text, at real);
create table if not exists runs (id text primary key, visitor text, network text, day integer, searches integer, links integer, prepares integer, held real, spent real, forgotten integer default 0);
create index if not exists runs_day on runs (day);
"""


class Visitors:
    def __init__(self, path, daily_rupees: float = 30, visitor_rupees: float = 12, searches_per_day: int = 3, links_per_day: int = 1, prepares_per_day: int = 20,
                 network_searches_per_day: int = 30, network_rupees: float | None = None, running_max: int = 4, keep_hours: float = 24, now=time.time):
        self.daily_rupees, self.visitor_rupees, self.searches_per_day, self.links_per_day, self.prepares_per_day = daily_rupees, visitor_rupees, searches_per_day, links_per_day, prepares_per_day
        self.network_rupees = daily_rupees / 2 if network_rupees is None else network_rupees          # a new cookie must not be a way to use up everyone's day
        self.network_searches_per_day, self.running_max, self.keep, self.now = network_searches_per_day, running_max, keep_hours * 3600, now
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=10, isolation_level=None)
        self.db.execute("pragma journal_mode=wal")
        self.db.executescript(TABLES)
        with self.lock:
            self.db.execute("begin immediate")
            if "forgotten" not in {col[1] for col in self.db.execute("pragma table_info(runs)")}:
                self.db.execute("alter table runs add column forgotten integer default 0")
            self.db.execute("commit")
        self.db.execute("insert or ignore into settings values ('secret', ?)", (secrets.token_hex(32),))
        self.secret = self._one("select value from settings where key='secret'").encode()

    def _one(self, ask: str, *values):
        with self.lock:
            row = self.db.execute(ask, values).fetchone()
        return row and row[0]

    def _do(self, ask: str, *values) -> None:
        with self.lock:
            self.db.execute(ask, values)

    def _hash(self, text: str) -> str:
        return hmac.new(self.secret, text.encode(), hashlib.sha256).hexdigest()[:32]

    @property
    def day(self) -> int:
        return int((self.now() + INDIA) // 86400)

    # ---- who ----

    def session(self, cookie: str | None) -> tuple[str, str | None]:
        """The visitor, and a new cookie if they came without one. Nothing is stored for someone who only looks."""
        new = None if cookie and 40 <= len(cookie) <= 64 else secrets.token_urlsafe(32)
        return self._hash("visitor " + (new or cookie)), new

    def network(self, address: str) -> str:
        """One home or office. An IPv6 home has a whole /64."""
        try:
            ip = ipaddress.ip_address(address.strip())
            ip = getattr(ip, "ipv4_mapped", None) or ip
            address = str(ip if ip.version == 4 else ipaddress.ip_network((ip, 64), strict=False))
        except ValueError:
            address = "unknown"
        return self._hash("network " + address)

    # ---- the human check: work for the browser. It slows down floods, it does not prove that somebody is a person ----

    def question(self, visitor: str) -> dict:
        at = str(int(self.now()))
        return dict(challenge=f"{at}.{self._hash(f'check {visitor} {at}')}", bits=BITS)

    def passed(self, visitor: str, challenge: str, answer: str) -> bool:
        at, _, sign = challenge.partition(".")
        good = (at.isdigit() and len(at) < 12 and 0 <= self.now() - int(at) <= CHECK_LASTS and hmac.compare_digest(sign.encode(), self._hash(f"check {visitor} {at}").encode())
                and int.from_bytes(hashlib.sha256(f"{challenge}:{answer}".encode()).digest(), "big") >> (256 - BITS) == 0)
        if good:
            self._do("insert or replace into humans values (?, ?)", visitor, self.now())
        return good

    def is_human(self, visitor: str) -> bool:
        return self._one("select 1 from humans where visitor=? and at>?", visitor, self.now() - self.keep) is not None

    # ---- what is theirs ----

    def add(self, visitor: str, search: str) -> None:
        self._do("insert into owned values (?, ?, ?)", search, visitor, self.now())

    def owns(self, visitor: str, search: str) -> bool:
        return self._one("select 1 from owned where search=? and visitor=?", search, visitor) is not None

    def owned(self, visitor: str) -> list[str]:
        with self.lock:
            return [r[0] for r in self.db.execute("select search from owned where visitor=?", (visitor,))]

    def still(self, visitor: str, run: str) -> bool:
        """They have not asked us to forget them since this run began."""
        return self._one("select 1 from runs where id=? and visitor=? and not forgotten", run, visitor) is not None

    def drop(self, search: str) -> None:
        self._do("delete from owned where search=?", search)

    def forget(self, visitor: str) -> list[str]:
        """Remove their searches and check. Keep today's limits, even if they pass the check again."""
        with self.lock:
            theirs = self.owned(visitor)
            for ask in ("delete from owned where visitor=?", "delete from humans where visitor=?"):
                self.db.execute(ask, (visitor,))
            self.db.execute("update runs set forgotten=1, visitor=case when day=? then visitor else '' end where visitor=?", (self.day, visitor))
        return theirs

    def sweep(self) -> list[str]:
        """What is older than a day goes. Returns the searches whose files have to go too."""
        with self.lock:
            old = [r[0] for r in self.db.execute("select search from owned where at<=?", (self.now() - self.keep,))]
            self.db.execute("delete from owned where at<=?", (self.now() - self.keep,))
            self.db.execute("delete from humans where at<=?", (self.now() - self.keep,))
            self.db.execute("update runs set visitor='' where day<? and forgotten and visitor!=''", (self.day,))
            self.db.execute("delete from runs where day<? and spent is not null", (self.day - 1,))
        return old

    # ---- limits ----

    def start(self, visitor: str, run: str, network: str, searches: int = 0, links: int = 0, prepares: int = 0, rupees: float = 0) -> str | None:
        """Hold what this may cost. Returns why not, or None when it may go on."""
        with self.lock:
            self.db.execute("begin immediate")              # the check and the hold are one step, also for a second process
            try:
                why = self._why_not(visitor, network, searches, links, prepares, rupees)
                if not why:
                    self.db.execute("insert into runs (id, visitor, network, day, searches, links, prepares, held) values (?, ?, ?, ?, ?, ?, ?, ?)", (run, visitor, network, self.day, searches, links, prepares, rupees))
            finally:
                self.db.execute("commit")
        return why

    def _why_not(self, visitor, network, searches, links, prepares, rupees) -> str | None:
        if not self.enabled():
            return "off"
        if not self.is_human(visitor):
            return "human"
        used = self._used(visitor)
        for name, more, most in (("searches", searches, self.searches_per_day), ("links", links, self.links_per_day), ("prepares", prepares, self.prepares_per_day)):
            if more and used[name] + more > most:
                return f"daily_{name}"
        if searches and (self._one("select sum(searches) from runs where day=? and network=?", self.day, network) or 0) + searches > self.network_searches_per_day:
            return "network"
        if not prepares and rupees >= 1:                    # calls, not one line of speech
            if self._one("select 1 from runs where spent is null and held>=1 and prepares=0 and visitor=?", visitor) or self._one("select count(*) from runs where spent is null and held>=1 and prepares=0") >= self.running_max:
                return "busy"
        if used["rupees"] + rupees > self.visitor_rupees:
            return "share"
        if self.spent_today() + rupees > self.daily_rupees:
            return "budget"
        if (self._one("select sum(coalesce(spent, held)) from runs where day=? and network=?", self.day, network) or 0) + rupees > self.network_rupees:
            return "network"
        return None

    def _used(self, visitor: str) -> dict:
        with self.lock:
            row = self.db.execute("select sum(searches), sum(links), sum(prepares), sum(coalesce(spent, held)) from runs where day=? and visitor=?", (self.day, visitor)).fetchone()
        return dict(zip(("searches", "links", "prepares", "rupees"), (x or 0 for x in row)))

    def spent_today(self) -> float:
        """With what is still held."""
        return self._one("select sum(coalesce(spent, held)) from runs where day=?", self.day) or 0

    def cookie_seconds(self, visitor: str) -> int:
        """After deletion, keep the cookie only for the rest of a day with usage."""
        if not any(self._used(visitor).values()):
            return 0
        return max(0, int((self.day + 1) * 86400 - INDIA - self.now()))

    def finished(self, run: str, rupees: float, refund: bool = False) -> None:
        """`refund`: it never really happened, so it does not count as one of their searches or links. Money spent always counts."""
        self._do("update runs set spent=?" + (", searches=0, links=0" if refund else "") + " where id=? and spent is null", rupees, run)

    def recover(self) -> None:
        """After a restart nobody knows what a run cost: count all that was held."""
        self._do("update runs set spent=held where spent is null")

    def usage(self, visitor: str) -> dict:
        used, midnight = self._used(visitor), (self.day + 1) * 86400 - INDIA
        return dict(enabled=self.enabled(), human=self.is_human(visitor), searches_left=max(0, self.searches_per_day - used["searches"]), links_left=max(0, self.links_per_day - used["links"]),
                    budget_left=self.spent_today() < self.daily_rupees - 1, resets_at=int(midnight), keep_hours=round(self.keep / 3600))

    # ---- the off switch ----

    def enabled(self) -> bool:
        return self._one("select value from settings where key='enabled'") != "no"

    def set_enabled(self, on: bool) -> None:
        self._do("insert or replace into settings values ('enabled', ?)", "yes" if on else "no")


def opened() -> Visitors:
    from .sarvam import STATE, setting
    return Visitors((STATE or Path("data")) / "visitors.db", daily_rupees=float(setting("DAILY_RUPEES", "30")))


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) == 2 else ""
    if what not in ("on", "off", "status", "today"):
        raise SystemExit("python -m caller.visitors on|off|status")
    here = opened()
    if what in ("on", "off"):
        here.set_enabled(what == "on")
    print(f"Calls are {'on' if here.enabled() else 'off'}. Today: ₹{here.spent_today():.2f} of ₹{here.daily_rupees:.0f}.")
