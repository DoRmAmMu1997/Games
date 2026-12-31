"""Seat chart checks: 543 seats, none touching another, filled from left to right."""

from __future__ import annotations

import itertools
import math
import sys
import unittest
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import hemicycle
import settings
from board_data import MAJORITY, TOTAL_SEATS
from parliament import Holder

INNER, OUTER, ROWS = settings.HOUSE_INNER_RADIUS, settings.HOUSE_OUTER_RADIUS, settings.HOUSE_ROWS


class SeatPlanTests(unittest.TestCase):
    """Where the seats are."""

    def setUp(self) -> None:
        """Lay out the House as the board does."""

        self.seats = hemicycle.seat_plan(TOTAL_SEATS, INNER, OUTER, ROWS)

    def test_every_member_has_a_seat_in_the_half_circle(self) -> None:
        """543 different places, above the base line and between the two radii."""

        self.assertEqual(len(set(self.seats)), TOTAL_SEATS)
        for x, y in self.seats:
            self.assertLessEqual(y, 0.001)
            self.assertTrue(INNER - 0.01 <= math.hypot(x, y) <= OUTER + 0.01)

    def test_no_two_seats_touch(self) -> None:
        """Even the closest pair leaves room for two discs with their outlines."""

        gaps = [math.dist(first, second)
                for number, first in enumerate(self.seats) for second in self.seats[number + 1:number + 80]]
        self.assertGreater(min(gaps), 2 * settings.SEAT_RADIUS + 1.2)

    def test_seats_are_listed_from_left_to_right(self) -> None:
        """So a party that takes the first seats sits together on the left, and the middle seat is the majority."""

        angles = [math.atan2(-y, x) for x, y in self.seats]
        for left, right in itertools.pairwise(angles):
            self.assertGreaterEqual(left, right - 1e-9)
        middle_x, _middle_y = self.seats[MAJORITY - 1]
        self.assertAlmostEqual(middle_x, 0, delta=1)


class OrderTests(unittest.TestCase):
    """Who sits where."""

    def test_the_government_sits_on_the_left(self) -> None:
        """The PM first, then partners and blocs by size, then the opposition."""

        house: dict[Holder, int] = {0: 100, 1: 150, 2: 90, 3: 60, "tdp": 80, "jdu": 63, "sad": 0}
        self.assertEqual(hemicycle.sitting_order(house, (0, "tdp", 2)), [0, 2, "tdp", 1, "jdu", 3])

    def test_without_a_government_the_largest_comes_first(self) -> None:
        """As on election night."""

        self.assertEqual(hemicycle.sitting_order({0: 100, 1: 150, "tdp": 293}, ()), ["tdp", 1, 0])

    def test_every_seat_gets_its_holder(self) -> None:
        """One entry for each seat; seats that are not counted yet stay empty."""

        filled = hemicycle.fill_seats({0: 3, "tdp": 2}, [0, "tdp"], 7)
        self.assertEqual(filled, [0, 0, 0, "tdp", "tdp", None, None])


if __name__ == "__main__":
    unittest.main()
