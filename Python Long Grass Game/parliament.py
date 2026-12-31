"""Pure Parliament maths: support becomes seats, and seats become votes.

No function here keeps any state, so each can be tested on its own. The game
engine calls them with its own random generator, and the AI uses the
luck-free ``expected_seats`` to judge what a campaign is worth.

Everyone who can hold seats is a ``Holder``: a player's place at the table (0
to 3) or the key of a regional bloc such as "tdp".
"""

from __future__ import annotations

import random
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

from board_data import BLOCS, REGION_SEATS, REGIONS
from settings import ECONOMY_EFFECT, MAX_SUPPORT, STARTING_ECONOMY, SUPPORT_POWER, SWING

Holder = int | str
Support = Mapping[str, int]


def allocate(seats: int, weights: Mapping[Holder, float]) -> dict[Holder, int]:
    """Share out ``seats`` in proportion to ``weights`` (at least one must be positive).

    Beginner note: exact shares are rarely whole numbers. Everyone first gets
    their share rounded down; the seats left over go, one each, to those who
    lost the largest fraction. This "largest remainder" method always hands
    out exactly the right number.
    """

    total = sum(weights.values())
    exact = {holder: seats * weight / total for holder, weight in weights.items()}
    shares = {holder: int(value) for holder, value in exact.items()}
    spare = seats - sum(shares.values())
    by_fraction = sorted(exact, key=lambda holder: exact[holder] - shares[holder], reverse=True)
    for holder in by_fraction[:spare]:
        shares[holder] += 1
    return shares


def region_weights(region: str, support: Sequence[Support], office: Collection[int],
                   economy: int) -> dict[Holder, float]:
    """Return everyone's pull in one region, before any luck.

    ``support`` holds one table per player. Players in ``office`` are helped
    or hurt by the economy; the blocs' pull never changes.
    """

    record = 1 + ECONOMY_EFFECT * (economy - STARTING_ECONOMY)
    weights: dict[Holder, float] = {
        seat: table[region] ** SUPPORT_POWER * (record if seat in office else 1.0)
        for seat, table in enumerate(support)
    }
    for key, bloc in BLOCS.items():
        weights[key] = bloc.strength.get(region, 0) ** SUPPORT_POWER
    return weights


def count_region(region: str, support: Sequence[Support], office: Collection[int], economy: int,
                 rng: random.Random) -> dict[Holder, int]:
    """Count one region's votes: its seats, shared by weight and a random swing."""

    seats = next(entry.seats for entry in REGIONS if entry.key == region)
    weights = region_weights(region, support, office, economy)
    return allocate(seats, {holder: weight * rng.uniform(1 - SWING, 1 + SWING) for holder, weight in weights.items()})


def seats_gained(region: str, support: Sequence[Support], office: Collection[int], economy: int,
                 seat: int, points: int) -> float:
    """Forecast how many seats a player wins (or loses, below 0) with points of support in one region."""

    tables = list(support)
    level = max(0, min(MAX_SUPPORT, tables[seat][region] + points))
    before = region_weights(region, tables, office, economy)
    tables[seat] = {**tables[seat], region: level}
    after = region_weights(region, tables, office, economy)
    return REGION_SEATS[region] * (after[seat] / sum(after.values()) - before[seat] / sum(before.values()))


def hold_election(support: Sequence[Support], office: Collection[int], economy: int,
                  rng: random.Random) -> dict[str, dict[Holder, int]]:
    """Count every region and return its result, keyed by region."""

    return {region.key: count_region(region.key, support, office, economy, rng) for region in REGIONS}


def house_totals(results: Mapping[str, Mapping[Holder, int]]) -> dict[Holder, int]:
    """Add the regional results up to the whole House."""

    totals: dict[Holder, int] = {}
    for result in results.values():
        for holder, seats in result.items():
            totals[holder] = totals.get(holder, 0) + seats
    return totals


def expected_seats(support: Sequence[Support], office: Collection[int], economy: int) -> dict[Holder, float]:
    """Forecast the House without any luck. The answer may hold fractions of a seat."""

    forecast: dict[Holder, float] = {}
    for region in REGIONS:
        weights = region_weights(region.key, support, office, economy)
        total = sum(weights.values())
        for holder, weight in weights.items():
            forecast[holder] = forecast.get(holder, 0.0) + region.seats * weight / total
    return forecast


@dataclass(frozen=True)
class Tally:
    """The seats behind each side of one vote."""

    ayes: int
    noes: int
    abstained: int

    @property
    def carried(self) -> bool:
        """True if there are more ayes than noes; a tie is lost."""

        return self.ayes > self.noes


def tally(votes: Mapping[Holder, str], house: Mapping[Holder, int]) -> Tally:
    """Weigh votes ("aye", "no" or "abstain") by the seats in ``house``."""

    sides = {"aye": 0, "no": 0, "abstain": 0}
    for holder, vote in votes.items():
        sides[vote] += house[holder]
    return Tally(sides["aye"], sides["no"], sides["abstain"])
