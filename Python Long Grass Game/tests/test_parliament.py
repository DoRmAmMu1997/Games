"""Checks for ``parliament``: turning support into seats, and seats into votes."""

from __future__ import annotations

import random
import sys
import unittest
from pathlib import Path
from typing import ClassVar

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import parliament
from board_data import BLOCS, MAJORITY, PARTIES, REGION_KEYS, REGIONS, TOTAL_SEATS
from settings import MAX_ECONOMY, MAX_SUPPORT, STARTING_ECONOMY


def even_support(level: int = 8) -> list[dict[str, int]]:
    """Return four parties that all have the same support everywhere."""

    return [dict.fromkeys(REGION_KEYS, level) for _ in range(4)]


class AllocationTests(unittest.TestCase):
    """Seats are shared out in proportion, and none is ever lost or invented."""

    def test_seats_follow_the_weights(self) -> None:
        """Weights of 2 and 1 split 30 seats into 20 and 10."""

        self.assertEqual(parliament.allocate(30, {"a": 2.0, "b": 1.0}), {"a": 20, "b": 10})

    def test_the_largest_remainder_gets_the_spare_seat(self) -> None:
        """Of 10 seats, 5.5 / 2.8 / 1.7 round to 5, 3 and 2: the biggest fractions win."""

        self.assertEqual(parliament.allocate(10, {"a": 55, "b": 28, "c": 17}), {"a": 5, "b": 3, "c": 2})

    def test_every_seat_is_filled_exactly_once(self) -> None:
        """Whatever the weights, the parts add up to the whole and none is negative."""

        rng = random.Random(1)
        for _ in range(300):
            seats = rng.randint(1, 139)
            weights: dict[parliament.Holder, float] = {holder: rng.choice((0.0, rng.random() * 20))
                                                       for holder in range(rng.randint(1, 9))}
            weights["always"] = 0.5
            shares = parliament.allocate(seats, weights)
            self.assertEqual(sum(shares.values()), seats)
            self.assertGreaterEqual(min(shares.values()), 0)

    def test_nobody_wins_a_seat_without_support(self) -> None:
        """A weight of zero never picks up a leftover seat."""

        self.assertEqual(parliament.allocate(7, {"a": 3.0, "b": 0.0, "c": 1.0})["b"], 0)


class ElectionTests(unittest.TestCase):
    """A whole election: seven counts that make up one House."""

    def test_an_election_always_fills_the_house(self) -> None:
        """Random support, luck, economy and government: 543 seats every time."""

        rng = random.Random(4)
        for _ in range(200):
            support = [{key: rng.randint(0, MAX_SUPPORT) for key in REGION_KEYS} for _ in range(4)]
            office = {seat for seat in range(4) if rng.random() < 0.4}
            results = parliament.hold_election(support, office, rng.randint(0, MAX_ECONOMY), rng)
            for region in REGIONS:
                self.assertEqual(sum(results[region.key].values()), region.seats)
            self.assertEqual(sum(parliament.house_totals(results).values()), TOTAL_SEATS)

    def test_the_house_lists_every_player_and_every_bloc(self) -> None:
        """Even a party that won nothing appears, with 0 seats."""

        support = even_support()
        support[2] = dict.fromkeys(REGION_KEYS, 0)
        totals = parliament.house_totals(parliament.hold_election(support, set(), STARTING_ECONOMY, random.Random(2)))
        self.assertEqual(set(totals), {0, 1, 2, 3, *BLOCS})
        self.assertEqual(totals[2], 0)

    def test_the_same_seed_gives_the_same_result(self) -> None:
        """Luck comes only from the game's own random generator."""

        first = parliament.hold_election(even_support(), set(), 5, random.Random(9))
        again = parliament.hold_election(even_support(), set(), 5, random.Random(9))
        other = parliament.hold_election(even_support(), set(), 5, random.Random(10))
        self.assertEqual(first, again)
        self.assertNotEqual(first, other)

    def test_more_support_means_more_seats(self) -> None:
        """Averaged over many counts, the better-liked party wins more of a region."""

        support = even_support(6)
        support[0]["south"] = 12
        rng = random.Random(3)
        wins = [parliament.count_region("south", support, set(), STARTING_ECONOMY, rng) for _ in range(60)]
        self.assertGreater(sum(result[0] for result in wins), 1.5 * sum(result[1] for result in wins))


class ExpectedSeatsTests(unittest.TestCase):
    """The luck-free forecast of the whole House, with which the computer players look ahead."""

    def test_the_forecast_fills_the_house(self) -> None:
        """Expected seats are fractions, but they still add up to 543."""

        forecast = parliament.expected_seats(even_support(), set(), STARTING_ECONOMY)
        self.assertAlmostEqual(sum(forecast.values()), TOTAL_SEATS)

    def test_a_good_economy_helps_the_government_and_a_bad_one_hurts_it(self) -> None:
        """At the starting economy, being in office neither helps nor hurts."""

        def seats(economy: int) -> float:
            """Return seat 0's forecast while it is in office."""

            return parliament.expected_seats(even_support(), {0}, economy)[0]

        neutral = parliament.expected_seats(even_support(), set(), STARTING_ECONOMY)[0]
        self.assertAlmostEqual(seats(STARTING_ECONOMY), neutral)
        self.assertGreater(seats(MAX_ECONOMY), neutral)
        self.assertLess(seats(0), neutral)

    def test_the_forecast_matches_the_average_result(self) -> None:
        """Over 400 elections the real average is within a few seats of the forecast."""

        support = even_support()
        support[1] = dict.fromkeys(REGION_KEYS, 12)
        forecast = parliament.expected_seats(support, {1}, 7)
        rng = random.Random(8)
        rounds = 400
        total = [0.0] * 4
        for _ in range(rounds):
            totals = parliament.house_totals(parliament.hold_election(support, {1}, 7, rng))
            total = [total[seat] + totals[seat] for seat in range(4)]
        for seat in range(4):
            self.assertAlmostEqual(total[seat] / rounds, forecast[seat], delta=6)


class VoteTests(unittest.TestCase):
    """Votes in the House count by seats."""

    HOUSE: ClassVar[dict[parliament.Holder, int]] = {0: 150, 1: 120, 2: 90, "jdu": 40, "ind": 10}

    def test_votes_are_weighed_by_seats(self) -> None:
        """Three small ayes can lose to one big no."""

        tally = parliament.tally({0: "no", 1: "abstain", 2: "aye", "jdu": "aye", "ind": "aye"}, self.HOUSE)
        self.assertEqual((tally.ayes, tally.noes, tally.abstained), (140, 150, 120))
        self.assertFalse(tally.carried)

    def test_a_tie_is_lost(self) -> None:
        """A bill needs more ayes than noes, not just as many."""

        tie = parliament.tally({0: "aye", 1: "no"}, {0: 100, 1: 100})
        self.assertFalse(tie.carried)

    def test_abstaining_can_let_a_bill_through(self) -> None:
        """Only ayes and noes are compared, so staying away helps the larger side."""

        self.assertTrue(parliament.tally({0: "aye", 1: "abstain", 2: "no"}, self.HOUSE).carried)

    def test_a_majority_is_more_than_half_of_the_house(self) -> None:
        """272 of 543 governs; 271 does not."""

        self.assertGreater(MAJORITY * 2, TOTAL_SEATS)
        self.assertLessEqual((MAJORITY - 1) * 2, TOTAL_SEATS)


class GainTests(unittest.TestCase):
    """What a campaign is worth in seats."""

    def test_more_support_wins_seats_and_less_loses_them(self) -> None:
        """The forecast agrees with the expected result before and after."""

        support = [dict(PARTIES[key].support) for key in ("bjp", "inc", "aap", "tmc")]
        before = parliament.expected_seats(support, (), 5)[1]
        after = parliament.expected_seats([support[0], {**support[1], "west": support[1]["west"] + 3}, *support[2:]],
                                          (), 5)[1]
        self.assertAlmostEqual(parliament.seats_gained("west", support, (), 5, 1, 3), after - before)
        self.assertLess(parliament.seats_gained("west", support, (), 5, 1, -3), 0)

    def test_support_beyond_the_maximum_wins_nothing(self) -> None:
        """At 20 there is nobody left to convince."""

        support = [dict(PARTIES[key].support) for key in ("bjp", "inc", "aap", "tmc")]
        support[2]["north"] = MAX_SUPPORT
        self.assertEqual(parliament.seats_gained("north", support, (), 5, 2, 4), 0)


if __name__ == "__main__":
    unittest.main()
