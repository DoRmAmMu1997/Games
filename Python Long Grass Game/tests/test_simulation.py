"""Simulation checks: a batch of games can be repeated, and its summary adds up.

The balance itself is not tested here, because a reliable answer takes
hundreds of games. ``simulation.py`` explains how to measure it.
"""

from __future__ import annotations

import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from table import govern, make_game, set_house, sign, table_bill, to_action

import simulation
from board_data import PARTIES
from lobbies import LOBBIES


class SimulationTests(unittest.TestCase):
    """Games without a window, counted."""

    def test_a_watched_game_is_the_same_as_an_unwatched_one(self) -> None:
        """Whoever counts the turned votes leaves the game's luck alone, or the balance of another game is measured."""

        for seed in (1, 2):
            with self.subTest(seed=seed):
                watched = simulation.run_game(seed, "minister")
                with mock.patch.object(simulation, "turned_by_a_lobby", return_value=False):
                    unwatched = simulation.run_game(seed, "minister")
                del watched["turned_votes"], unwatched["turned_votes"]
                self.assertEqual(watched, unwatched)

    def test_one_game_is_described(self) -> None:
        """The result names four parties, their first lobbies and one winner among them."""

        result = simulation.run_game(4, "minister")
        self.assertTrue(result["finished"])
        self.assertEqual(len(set(result["parties"])), 4)
        self.assertLessEqual(set(result["parties"]), set(PARTIES))
        self.assertLessEqual(set(result["lobbies"]), set(LOBBIES))
        self.assertIn(result["winner"], range(4))
        self.assertIn(result["first_pm"], range(4))
        self.assertGreater(result["decisions"], 100)

    def test_a_seed_gives_the_same_result(self) -> None:
        """That is what makes a before-and-after comparison fair."""

        self.assertEqual(simulation.run_game(7, "kingmaker"), simulation.run_game(7, "kingmaker"))

    def test_a_game_that_does_not_end_is_reported(self) -> None:
        """The guard stops it and the result says so."""

        with mock.patch.object(simulation, "PATIENCE", 50):
            self.assertFalse(simulation.run_game(1, "minister")["finished"])

    def test_the_summary_adds_up(self) -> None:
        """Shares are taken over the games in which a party or lobby took part."""

        summary = simulation.run_batch(6, "minister", start_seed=1)
        self.assertEqual((summary["games"], summary["finished"]), (6, 6))
        self.assertAlmostEqual(sum(summary["wins_by_seat"]), 1.0, places=1)
        self.assertTrue(all(0 <= share <= 1 for share in summary["wins_by_party"].values()))
        self.assertTrue(all(0 <= share <= 1 for share in summary["wins_by_lobby"].values()))
        self.assertGreater(sum(summary["actions"].values()), 0)

    def test_votes_that_a_lobby_turned_are_noticed(self) -> None:
        """The road diggers want a money bill; without them an opposition party would vote no."""

        for lobbies, turned in (((), False), (("diggers",), True)):
            with self.subTest(lobbies=lobbies):
                game = make_game()
                set_house(game, (200, 130, 90, 83), {"tdp": 40})
                govern(game, 0, {3: 4})
                sign(game, 1, *lobbies)
                table_bill(game, "money")
                to_action(game)
                game.table_bill(0)
                self.assertEqual(game.actor(), 1)
                self.assertEqual(simulation.turned_by_a_lobby(game), turned)

    def test_the_command_line_prints_json(self) -> None:
        """So a batch can be saved and compared."""

        output = io.StringIO()
        with mock.patch.object(sys, "argv", ["simulation.py", "--games", "2", "--level", "kingmaker"]), \
                redirect_stdout(output):
            simulation.main()
        self.assertEqual(json.loads(output.getvalue())["level"], "kingmaker")


if __name__ == "__main__":
    unittest.main()
