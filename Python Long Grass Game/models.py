"""Small data models shared by the engine, the AI and the window.

Beginner note: a ``@dataclass`` writes the boring parts of a class for you
(``__init__``, ``__repr__`` and ``==``) from the annotated fields. A
``frozen=True`` dataclass cannot be changed after it is made, which suits
records of things that have already happened.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from parliament import Holder, Tally
from settings import STARTING_FUNDS, STARTING_RECOUNTS


@dataclass
class PartyState:
    """One player's seat at the table and everything their party owns.

    ``index`` is the seat (0 to 3), ``party`` a key of ``board_data.PARTIES``,
    ``support`` a value from 0 to 20 for each region, ``seats`` the party's
    members of the House, and ``months`` the score: months spent in power.
    """

    index: int
    name: str
    is_human: bool
    party: str
    support: dict[str, int]
    seats: int = 0
    funds: int = STARTING_FUNDS
    months: int = 0
    position: int = 0
    recounts: int = STARTING_RECOUNTS


@dataclass
class Government:
    """Who governs: the PM's party, its partners and the blocs, with their cabinet posts.

    Posts that are not given away stay with the PM's party.
    """

    pm: int
    partners: dict[int, int] = field(default_factory=dict)
    blocs: dict[str, int] = field(default_factory=dict)

    def includes(self, holder: Holder) -> bool:
        """True if a player or a bloc is in the government."""

        return holder == self.pm or holder in self.partners or holder in self.blocs


@dataclass
class Formation:
    """An attempt to form a government after an election or a fall.

    ``order`` lists the parties that may still try; the first is trying now
    and has ``tries`` proposals left. ``refusals`` remembers the most posts
    each invited rival has turned down from each party. While rivals are
    answering, ``blocs`` and ``offers`` hold the proposal, ``queue`` those who
    have yet to answer and ``accepted`` those who said yes.
    """

    order: list[int]
    tries: int
    fallen: bool
    refusals: dict[tuple[int, int], int] = field(default_factory=dict)
    blocs: tuple[str, ...] = ()
    offers: dict[int, int] = field(default_factory=dict)
    queue: list[int] = field(default_factory=list)
    accepted: list[int] = field(default_factory=list)


@dataclass
class Vote:
    """A vote that is still being taken. ``queue`` holds the seats yet to vote."""

    kind: str
    mover: int
    votes: dict[Holder, str]
    queue: list[int]


@dataclass(frozen=True)
class VoteRecord:
    """A finished vote: who voted how, and the seats behind each side."""

    kind: str
    title: str
    votes: dict[Holder, str]
    tally: Tally


@dataclass(frozen=True)
class Bulletin:
    """The latest news for the middle of the board: what kind, a headline and a line below it."""

    kind: str
    title: str
    text: str
