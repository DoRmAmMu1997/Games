"""Pure Parliament maths: support becomes seats, and seats become votes.

An election works like this. In every region each party has a *weight*, which
grows with its support there. Luck changes each weight a little, and then the
region's seats are shared out in proportion to the weights. The House is the
sum of all seven regions.

Everyone who can hold seats is a ``Holder``: a player's place at the table (0
to 3) or the key of a regional bloc such as "tdp".

Beginner note: every function here is *pure*. It only looks at what it is given
and returns an answer; it never changes the game. That makes it easy to test
and safe to call for a "what if". The engine passes in its own random generator
for real elections, while the AI and the window call the functions without luck
to forecast what a campaign is worth.
"""

from __future__ import annotations

import random
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from board_data import BLOCS, REGION_SEATS, REGIONS
from settings import ECONOMY_EFFECT, MAX_SUPPORT, STARTING_ECONOMY, SUPPORT_POWER, SWING

# Names for two types that appear everywhere below: somebody who can have
# seats, and a party's support by region.
Holder = int | str
Support = Mapping[str, int]


def allocate(seats: int, weights: Mapping[Holder, float]) -> dict[Holder, int]:
    """Share out ``seats`` in proportion to ``weights`` (at least one must be positive).

    Beginner note: exact shares are rarely whole numbers. Everyone first gets
    their share rounded down; the seats left over go, one each, to those who
    lost the largest fraction. This "largest remainder" method always hands out
    exactly the right number.

    For example, 10 seats for weights of 5, 3 and 1 are exact shares of 5.56,
    3.33 and 1.11. Rounded down that is 5 + 3 + 1 = 9, so one seat is left. It
    goes to the first party, which lost the most by rounding: 6, 3 and 1.
    """

    total = sum(weights.values())
    exact = {holder: seats * weight / total for holder, weight in weights.items()}
    shares = {holder: int(value) for holder, value in exact.items()}
    # The seats that rounding down has left over.
    spare = seats - sum(shares.values())
    # Whoever lost the largest fraction of a seat comes first.
    by_fraction = sorted(exact, key=lambda holder: exact[holder] - shares[holder], reverse=True)
    for holder in by_fraction[:spare]:
        shares[holder] += 1
    return shares


def region_weights(region: str, support: Sequence[Support], office: Collection[int],
                   economy: int) -> dict[Holder, float]:
    """Return everyone's pull in one region, before any luck, as {holder: weight}.

    ``support`` holds one table per player, in seat order. ``office`` lists the
    players in the government: a good economy makes them more popular and a bad
    one less. The pull of a bloc is fixed by its strength in the region and
    never changes, whoever governs.
    """

    # The government's record: 1.0 while the economy is where it started, above
    # that when it is better.
    record = 1 + ECONOMY_EFFECT * (economy - STARTING_ECONOMY)
    # Support is raised to a power, so that being ahead pays more than its
    # share (see SUPPORT_POWER in settings.py).
    weights: dict[Holder, float] = {
        seat: table[region] ** SUPPORT_POWER * (record if seat in office else 1.0)
        for seat, table in enumerate(support)
    }
    for key, bloc in BLOCS.items():
        weights[key] = bloc.strength.get(region, 0) ** SUPPORT_POWER
    return weights


def count_region(region: str, support: Sequence[Support], office: Collection[int], economy: int,
                 rng: random.Random) -> dict[Holder, int]:
    """Count one region's votes: its seats, shared by weight and a random swing.

    This is the only place where luck enters an election. ``rng`` is the game's
    own random generator, so a game with the same seed has the same results.
    """

    seats = next(entry.seats for entry in REGIONS if entry.key == region)
    weights = region_weights(region, support, office, economy)
    # Every party has a good or a bad day of its own: each weight is multiplied
    # by a different random number near 1.
    return allocate(seats, {holder: weight * rng.uniform(1 - SWING, 1 + SWING) for holder, weight in weights.items()})


def seats_gained(region: str, support: Sequence[Support], office: Collection[int], economy: int,
                 seat: int, points: int) -> float:
    """Forecast how many seats a player wins (or loses, below 0) with points of support in one region.

    It compares two elections without luck, one as things stand and one with
    ``points`` more support for ``seat``. The answer may hold a fraction of a
    seat. The support tables that are passed in stay as they are.
    """

    # A copy of the list, so that swapping one player's table for a changed one
    # does not touch the game.
    tables = list(support)
    level = max(0, min(MAX_SUPPORT, tables[seat][region] + points))
    before = region_weights(region, tables, office, economy)
    # The same table with one region changed. ``{**old, key: value}`` makes a
    # new dict and leaves the old one alone.
    tables[seat] = {**tables[seat], region: level}
    after = region_weights(region, tables, office, economy)
    # The share of the region after the change, minus the share before it, in seats.
    return REGION_SEATS[region] * (after[seat] / sum(after.values()) - before[seat] / sum(before.values()))


def hold_election(support: Sequence[Support], office: Collection[int], economy: int,
                  rng: random.Random) -> dict[str, dict[Holder, int]]:
    """Count every region and return its result, as {region: {holder: seats}}."""

    return {region.key: count_region(region.key, support, office, economy, rng) for region in REGIONS}


def house_totals(results: Mapping[str, Mapping[Holder, int]]) -> dict[Holder, int]:
    """Add the regional results up to the whole House, as {holder: seats}."""

    totals: dict[Holder, int] = {}
    for result in results.values():
        for holder, seats in result.items():
            totals[holder] = totals.get(holder, 0) + seats
    return totals


def expected_seats(support: Sequence[Support], office: Collection[int], economy: int) -> dict[Holder, float]:
    """Forecast the House without any luck, as {holder: seats}. The answer may hold fractions of a seat.

    The computer players use it to see where an election would leave everybody.
    """

    forecast: dict[Holder, float] = {}
    for region in REGIONS:
        weights = region_weights(region.key, support, office, economy)
        total = sum(weights.values())
        for holder, weight in weights.items():
            forecast[holder] = forecast.get(holder, 0.0) + region.seats * weight / total
    return forecast


@dataclass(frozen=True)
class Tally:
    """The seats behind each side of one vote. A party votes with all its seats at once."""

    ayes: int
    noes: int
    abstained: int

    @property
    def carried(self) -> bool:
        """True if there are more ayes than noes; a tie is lost.

        Seats that abstain count for neither side, so leaving the room can
        decide a vote just as well as taking part.
        """

        return self.ayes > self.noes


def tally(votes: Mapping[Holder, str], house: Mapping[Holder, int]) -> Tally:
    """Weigh votes ("aye", "no" or "abstain") by the seats in ``house``."""

    sides = {"aye": 0, "no": 0, "abstain": 0}
    for holder, vote in votes.items():
        sides[vote] += house[holder]
    return Tally(sides["aye"], sides["no"], sides["abstain"])
