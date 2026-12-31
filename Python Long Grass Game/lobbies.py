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


@dataclass(frozen=True)
class Lobby:
    """One lobby and its terms.

    ``votes_on`` is the kind of bill it cares about (None if it cares about
    something else) and ``wants`` the vote it expects there.
    """

    key: str
    name: str
    pitch: str
    perk: str
    string: str
    votes_on: str | None = None
    wants: str = "aye"


LOBBIES = {
    lobby.key: lobby
    for lobby in (
        Lobby("kursi", "Kursi Makers' Association",
              "Makers of the one chair nobody gets up from.",
              "Years in office cost you less support.",
              "Never admit to a scandal while in office."),
        Lobby("diggers", "Road Diggers' Fellowship",
              "Today's pothole is next year's contract.",
              "Steady cash every year.",
              "Vote for every money bill. Their payment is in there somewhere.", "money"),
        Lobby("paperwork", "Rubber Stamp and Paperwork Union",
              "We have lost more files than you have opened.",
              "Kicking files costs half, and in the long grass they grow half as fast.",
              "Never vote for a reform.", "reform", "no"),
        Lobby("gifts", "Free Gift Suppliers' Federation",
              "It's free. The invoice is separate.",
              "You gain support whenever a populist bill passes.",
              "Vote for every populist bill, even a rival's.", "populist"),
        Lobby("toll", "Toll Plaza Operators' Club",
              "A road is a queue with ambition.",
              "Rivals pay you a toll at every corner of the board.",
              "Vote for every sell-off. They like a road that is for sale.", "sell_off"),
        Lobby("panel", "Panel Show Federation",
              "Nine guests, one microphone.",
              "One gaffe a debate is forgiven, and once a term you can go on air as your action.",
              "Never refuse a TV debate."),
        Lobby("garland", "Garland Makers' Guild",
              "No neck left behind.",
              "Campaigns and big rallies cost half.",
              "Campaign or rally at least twice a term. Flowers don't keep."),
        Lobby("resort", "Resort Owners' Alliance",
              "All-inclusive. Phones kept at reception.",
              "You can poach MPs as your action. It is safer, and never a scandal.",
              "Court a bloc or poach MPs at least once a term."),
    )
}


def wanted_vote(key: str, kind: str) -> str | None:
    """Return the vote ("aye" or "no") a lobby expects on a bill of this kind, or None if it does not care."""

    lobby = LOBBIES[key]
    return lobby.wants if lobby.votes_on == kind else None
