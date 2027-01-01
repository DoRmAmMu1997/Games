"""The eight lobbies: what each offers a party, and what it expects in return.

Every lobby has a *perk*, which works while the lobby is happy, and a
*string*, a promise its party has to keep. Four of them care about votes, one
for each kind of bill; the other four care about how the party behaves.
``game.py`` applies the perks and watches the strings.

The lobbies are invented trade groups, not real companies, and they are dealt
at random, so none belongs to any party.
"""

from __future__ import annotations

from dataclasses import dataclass

from settings import DIGGERS_FUNDS, GARLAND_STEP, GIFTS_GAIN, KURSI_RELIEF, TOLL


@dataclass(frozen=True)
class Lobby:
    """One lobby and its terms.

    Attributes:

    - key: its name inside the program and in saved games.
    - name, short: its full name, and the one that fits on a badge.
    - pitch: its own slogan, read out at the draft.
    - perk: what it does for its party, in words.
    - string: what it expects in return, in words.
    - votes_on: the kind of bill it cares about, or None if it cares about
      something else.
    - wants: the vote it expects there, "aye" or "no".
    """

    key: str
    name: str
    short: str
    pitch: str
    perk: str
    string: str
    votes_on: str | None = None
    wants: str = "aye"


# All eight, as {key: lobby}. The texts read their numbers from settings.py, so
# they stay true when a perk is tuned.
LOBBIES = {
    lobby.key: lobby
    for lobby in (
        Lobby("kursi", "Kursi Makers' Association", "Kursi Makers",
              "Makers of the one chair nobody gets up from.",
              f"Every year as PM costs you {KURSI_RELIEF} support less.",
              "Never admit to a scandal while in office."),
        Lobby("diggers", "Road Diggers' Fellowship", "Road Diggers",
              "Today's pothole is next year's contract.",
              f"Rs {DIGGERS_FUNDS} cr every year.",
              "Vote for every money bill. Their payment is in there somewhere.", "money"),
        Lobby("paperwork", "Rubber Stamp and Paperwork Union", "Paperwork Union",
              "We have lost more files than you have opened.",
              "A file you kick costs nothing and is never seen again.",
              "Never vote for a reform.", "reform", "no"),
        Lobby("gifts", "Free Gift Suppliers' Federation", "Free Gifts",
              "It's free. The invoice is separate.",
              f"+{GIFTS_GAIN} support whenever a populist bill passes.",
              "Vote for every populist bill, even a rival's.", "populist"),
        Lobby("toll", "Toll Plaza Operators' Club", "Toll Plazas",
              "A road is a queue with ambition.",
              f"Rivals pay you Rs {TOLL} cr at every corner of the board.",
              "Vote for every sell-off. They like a road that is for sale.", "sell_off"),
        Lobby("panel", "Panel Show Federation", "Panel Shows",
              "Nine guests, one microphone.",
              "One gaffe in each debate is mistaken for wisdom.",
              "Never refuse a TV debate."),
        Lobby("garland", "Garland Makers' Guild", "Garland Makers",
              "No neck left behind.",
              f"Each further campaign in a term costs only Rs {GARLAND_STEP} cr more.",
              "Campaign at least twice a term. Flowers don't keep."),
        Lobby("resort", "Resort Owners' Alliance", "Resort Owners",
              "All-inclusive. Phones kept at reception.",
              "Every year one bloc enjoys the pool and likes you more.",
              "Court a bloc or poach MPs at least once a term."),
    )
}


def wanted_vote(key: str, kind: str) -> str | None:
    """Return the vote ("aye" or "no") a lobby expects on a bill of this kind, or None if it does not care.

    A lobby that wants a "no" is also content if its party leaves the room;
    only an aye breaks that promise. ``LongGrassGame`` judges that when it
    settles a bill.
    """

    lobby = LOBBIES[key]
    return lobby.wants if lobby.votes_on == kind else None
