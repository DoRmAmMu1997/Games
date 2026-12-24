"""Checks for the opening book: every line is legal, names are found, the bot uses it."""

from __future__ import annotations

import random
import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import openings
from chess_rules import Position, move_to_uci
from engine import Thought
from settings import LEVELS


def after(*sans: str, fen: str | None = None) -> Position:
    """Return the position after playing ``sans`` from the start (or from ``fen``)."""

    position = Position.from_fen(fen) if fen else Position.start()
    for san in sans:
        position.push(position.parse_san(san))
    return position


class BookContentTests(unittest.TestCase):
    """The book data itself is sound."""

    def test_every_line_is_legal_and_named(self) -> None:
        """Each line replays from the start position and has a name."""

        self.assertGreaterEqual(len(openings.OPENING_LINES), 100)
        for name, line in openings.OPENING_LINES:
            with self.subTest(name=name):
                self.assertTrue(name.strip())
                after(*line.split())

    def test_names_and_lines_are_unique(self) -> None:
        """No line is listed twice, and no name is used for two different lines."""

        lines = [line for _name, line in openings.OPENING_LINES]
        names = [name for name, _line in openings.OPENING_LINES]
        self.assertEqual(len(lines), len(set(lines)))
        self.assertEqual(len(names), len(set(names)))


class NameLookupTests(unittest.TestCase):
    """The window can show the opening's name as the game goes on."""

    def test_named_positions(self) -> None:
        """Main lines get their names; deeper moves keep the last name."""

        self.assertEqual(openings.opening_name(after("e4", "e5", "Nf3", "Nc6", "Bb5")), "Ruy Lopez")
        self.assertEqual(openings.opening_name(after("e4", "c5")), "Sicilian Defense")
        self.assertEqual(openings.opening_name(after("d4", "Nf6", "c4", "e6", "Nc3", "Bb4")), "Nimzo-Indian Defense")
        self.assertEqual(openings.opening_name(after("e4", "c5", "a3", "a6")), "Sicilian Defense")

    def test_transpositions_are_recognised(self) -> None:
        """Reaching a book position by another move order still names it."""

        self.assertEqual(openings.opening_name(after("Nf3", "Nc6", "e4", "e5")),
                         openings.opening_name(after("e4", "e5", "Nf3", "Nc6")))

    def test_no_name_at_the_start_or_from_a_custom_position(self) -> None:
        """The start position has no name, and lesson positions never get one."""

        self.assertIsNone(openings.opening_name(Position.start()))
        custom = after("e4", fen="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w Kkq - 0 1")
        self.assertIsNone(openings.opening_name(custom))


class BotBookTests(unittest.TestCase):
    """The bot plays book moves early on, then thinks for itself."""

    def test_book_moves_are_legal_and_weighted(self) -> None:
        """From the start the book offers several first moves, e4 and d4 the most played."""

        moves = openings.book_moves(Position.start())
        self.assertGreater(len(moves), 4)
        by_uci = {move_to_uci(move): weight for move, weight in moves.items()}
        self.assertGreater(by_uci["e2e4"], by_uci["b2b4"])
        self.assertTrue(set(moves) <= set(Position.start().legal_moves()))

    def test_the_bot_plays_from_the_book_within_its_plies(self) -> None:
        """Within ``book_plies`` the bot answers from the book without searching."""

        position = after("e4", "e5", "Nf3")
        level = replace(LEVELS[-1], book_plies=8)
        with mock.patch("engine.think") as think:
            thought = openings.bot_thought(position, level, random.Random(4))
        think.assert_not_called()
        self.assertIn(thought.move, openings.book_moves(position))
        self.assertIsNone(thought.score)  # a book move is known, not calculated

    def test_the_bot_leaves_the_book_after_its_plies_or_off_book(self) -> None:
        """Past ``book_plies``, off-book, or from a custom start, the bot searches."""

        # In turn: too many half-moves played, moves no book line contains, and
        # a start position without all its castling rights.
        cases = [
            (after("e4", "e5", "Nf3"), replace(LEVELS[-1], book_plies=2)),
            (after("a3", "h6", "h3", "a6"), LEVELS[-1]),
            (after("e4", fen="rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w Kkq - 0 1"), LEVELS[-1]),
        ]
        for position, level in cases:
            with self.subTest(fen=position.fen()), mock.patch("engine.think", return_value=Thought(123, 45)) as think:
                self.assertEqual(openings.bot_thought(position, level, random.Random(4)), Thought(123, 45))
                think.assert_called_once()

    def test_book_choices_vary_with_the_seed(self) -> None:
        """Different seeds open differently, so games are not all the same."""

        first_moves = {openings.pick_bot_move(Position.start(), LEVELS[-1], random.Random(seed)) for seed in range(20)}
        self.assertGreater(len(first_moves), 2)


if __name__ == "__main__":
    unittest.main()
