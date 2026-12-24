"""Checks for the calibration tool's game loop and Elo arithmetic (fast, scripted players)."""

from __future__ import annotations

import random
import sys
import unittest
from pathlib import Path
from unittest import mock

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import calibrate
from chess_rules import Position
from settings import LEVELS


class Scripted:
    """A player that plays a fixed list of SAN moves, then the first legal move."""

    def __init__(self, *sans: str) -> None:
        """Remember the moves to play, in order."""

        self.sans = list(sans)

    def move(self, position: Position, rng: random.Random) -> int:
        """Play the next scripted move, or any legal move when the script runs out."""

        return position.parse_san(self.sans.pop(0)) if self.sans else position.legal_moves()[0]


class FoolsMate:
    """A player that plays 1. f3 e5 2. g4 Qh4# by move number, whichever colour it has."""

    def move(self, position: Position, rng: random.Random) -> int:
        """Play this ply's move of Fool's Mate."""

        return position.parse_san(("f3", "e5", "g4", "Qh4#")[position.move_count])


class GameLoopTests(unittest.TestCase):
    """``play_game`` scores wins, losses and long games correctly."""

    def test_fools_mate_scores_zero_for_white(self) -> None:
        """Black mating on move two gives white 0 points."""

        score = calibrate.play_game(Scripted("f3", "g4"), Scripted("e5", "Qh4#"), random.Random(0))
        self.assertEqual(score, 0.0)

    def test_scholars_mate_scores_one_for_white(self) -> None:
        """White mating gives white the point."""

        white = Scripted("e4", "Bc4", "Qh5", "Qxf7#")
        black = Scripted("e5", "Nc6", "Nf6")
        self.assertEqual(calibrate.play_game(white, black, random.Random(0)), 1.0)

    def test_a_long_game_is_adjudicated_a_draw(self) -> None:
        """Hitting the half-move limit scores 0.5, but a mate exactly at the limit still counts."""

        self.assertEqual(calibrate.play_game(Scripted(), Scripted(), random.Random(0), max_plies=6), 0.5)
        self.assertEqual(calibrate.play_game(Scripted("f3", "g4"), Scripted("e5", "Qh4#"), random.Random(0),
                                             max_plies=4), 0.0)

    def test_run_match_alternates_colours(self) -> None:
        """A player that only knows how to lose as white scores 50% when colours alternate."""

        score = calibrate.run_match(FoolsMate, FoolsMate, games=4, seed=1)
        self.assertEqual(score, 0.5)

    def test_bot_player_uses_the_book_move_picker(self) -> None:
        """The bot player asks ``pick_bot_move`` like the game does."""

        with mock.patch("openings.pick_bot_move", return_value=7) as pick:
            self.assertEqual(calibrate.BotPlayer(LEVELS[0]).move(Position.start(), random.Random(0)), 7)
        pick.assert_called_once()


class EloTests(unittest.TestCase):
    """Score fractions convert to the usual Elo differences."""

    def test_even_and_lopsided_scores(self) -> None:
        """50% is 0 Elo, about 76% is about +200, and extremes are clamped."""

        self.assertEqual(calibrate.elo_difference(0.5), 0.0)
        self.assertAlmostEqual(calibrate.elo_difference(0.76), 200, delta=5)
        self.assertAlmostEqual(calibrate.elo_difference(0.24), -200, delta=5)
        self.assertLess(calibrate.elo_difference(1.0), 1000)
        self.assertGreater(calibrate.elo_difference(0.0), -1000)


if __name__ == "__main__":
    unittest.main()
