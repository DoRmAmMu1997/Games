"""Small data models shared by the engine, the AI and the window.

Each class here is only a labelled box for facts that belong together. The
rules that fill and change the boxes are in game.py. Players are always named
by their *seat*, a number from 0 to 3, and regional blocs by their key, such as
"tdp"; ``Holder`` stands for either of the two.

Beginner note: a ``@dataclass`` writes the boring parts of a class for you
(``__init__``, ``__repr__`` and ``==``) from the annotated fields. A
``frozen=True`` dataclass cannot be changed after it is made, which suits
records of things that have already happened.

Beginner note: a field that starts out as a list or a dict is written
``field(default_factory=list)``. That makes a new, empty list for every object.
A plain ``= []`` would be created once and shared by all of them, so one
party's lobbies would appear at every other party too; Python refuses it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from parliament import Holder, Tally
from settings import STARTING_FUNDS, STARTING_RECOUNTS


@dataclass
class LobbyDeal:
    """A lobby that a party has signed, and how well the two get along.

    Attributes:

    - key: which lobby it is, a key of ``lobbies.LOBBIES``.
    - breaks: how many promises the party has broken. The second time the lobby
      leaves, so this is 0 or 1.
    - upset_until: after a broken promise the lobby sulks, and its perk stops,
      up to and including this year. -1 means that it was never upset.
    - since_term: the first term in which it looks at what was done in the
      whole term: campaigns for the garland makers and deals for the resort
      owners. For a lobby signed in the middle of a term that is the next one,
      because nobody can campaign twice in a term that is nearly over. Every
      other promise counts at once.
    """

    key: str
    breaks: int = 0
    upset_until: int = -1
    since_term: int = 0


@dataclass
class PartyState:
    """One player's seat at the table and everything their party owns.

    Attributes:

    - index: the seat, from 0 to 3. It never changes and doubles as the
      player's name inside the engine.
    - name, is_human: who leads the party, and whether that is a person or the
      computer.
    - party: which party it is, a key of ``board_data.PARTIES``.
    - support: how popular the party is in each region, from 0 to 20. This is
      what elections turn into seats.
    - seats: its members of the House, out of 543.
    - funds: its money, in crores of rupees.
    - months: the score. Whoever has spent the most months in power wins.
    - position: the space its token stands on, from 0 to 27.
    - recounts: how many election results it may still have counted again.
    - lobbies: the lobbies it has signed, at most three.

    The last three fields remember what happened in the present term, and start
    afresh with the next one:

    - blamed: whether it has blamed its predecessor for a scandal, which works
      only once.
    - campaigns: how many campaigns it has run; each makes the next one dearer.
    - deals: how often it has courted a bloc or invited members to the resort,
      which is what the resort owners look at.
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
    lobbies: list[LobbyDeal] = field(default_factory=list)
    blamed: bool = False
    campaigns: int = 0
    deals: int = 0


@dataclass
class Government:
    """Who governs: the PM's party, its partners and the blocs, with their cabinet posts.

    Attributes:

    - pm: the seat of the prime minister's party.
    - partners: the cabinet posts of every other player in the government, as
      {seat: posts}.
    - blocs: the same for regional blocs, as {bloc: posts}.

    Posts that are not given away stay with the PM's party, so they are not
    stored here; ``LongGrassGame.posts_of`` works them out.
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

    It lives from the moment somebody has to form a government until one is
    sworn in, or until the House gives up.

    Attributes:

    - order: the parties that may still try, best placed first. The first one
      is trying now.
    - tries: how many proposals that party has left.
    - fallen: True if a government fell in the middle of a term. Only then can
      failing lead to a snap election.
    - refusals: the most posts each invited rival has turned down so far, as
      {(who asked, who refused): posts}. An offer that is not better than that
      is not worth making.

    While rivals are answering a proposal, four more fields describe it:

    - blocs, offers: the regional blocs in it, and the posts offered to rivals,
      as {seat: posts}.
    - queue: the rivals who have yet to answer.
    - accepted: those who said yes.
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
    """A vote in the House that is still being taken.

    Attributes:

    - kind: "motion" for a motion of no confidence, or "bill".
    - mover: the seat of whoever brought it.
    - votes: the votes cast so far, as {seat: "aye", "no" or "abstain"}. The
      blocs vote only at the end.
    - queue: the seats that have yet to vote, in order.
    - bill: the bill's place in ``cards.BILLS``, or None for a motion.
    """

    kind: str
    mover: int
    votes: dict[Holder, str]
    queue: list[int]
    bill: int | None = None


@dataclass
class Scandal:
    """A scandal that somebody has to answer right now.

    Attributes:

    - owner: the seat of the party in trouble.
    - card: the scandal's place in ``cards.SCANDALS``.
    - severity: how bad it is, from 1 to 4. A failed denial makes it worse.
    - dug_up: True if it was found in the long grass. Such a file cannot be
      kicked back there.
    """

    owner: int
    card: int
    severity: int
    dug_up: bool


@dataclass
class BuriedFile:
    """A scandal that was kicked into the long grass and has not come back yet.

    ``owner``, ``card`` and ``severity`` mean the same as in ``Scandal``. The
    severity grows by one every year, up to 4, so a small embarrassment that is
    buried for long enough becomes a serious one.
    """

    owner: int
    card: int
    severity: int


@dataclass
class Debate:
    """A TV debate under way.

    Attributes:

    - questions: the five questions of the evening. A number is a place in
      ``debate.QUESTIONS``, and a text is the key of a lobby, which stands for
      the awkward question about that lobby.
    - orders: for each question, its three kinds of line in the order in which
      they are shown. They are shuffled, or the evasive one would always be in
      the same place.
    - index: which question is being asked, counted from 0.
    - marks: how the questions so far went (the keys of ``DEBATE_MARKS`` in
      settings.py).
    """

    questions: list[int | str]
    orders: list[list[str]]
    index: int = 0
    marks: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class VoteRecord:
    """A finished vote: what it was about, who voted how, and the seats behind each side.

    The window uses it to colour the House. ``kind`` is the same as in
    ``Vote``, ``title`` says what was voted on, and ``votes`` now includes the
    blocs. ``house`` holds everybody's seats at that moment, because an
    election may follow before the vote has been shown.
    """

    kind: str
    title: str
    votes: dict[Holder, str]
    tally: Tally
    house: dict[Holder, int]


@dataclass(frozen=True)
class Bulletin:
    """The latest news for the middle of the board: a headline and a line below it.

    ``kind`` says what sort of news it is, such as "election" or "scandal". The
    window picks the picture beside the headline by it.
    """

    kind: str
    title: str
    text: str
