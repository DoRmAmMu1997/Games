"""Checks for ``bot.BotWorker``: background thinking, stopping, and error safety."""

from __future__ import annotations

import sys
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import bot
from chess_rules import Position
from settings import FINAL_BOSS_FALLBACK, FINAL_BOSS_LEVEL, LEVELS


class LevelLookupTests(unittest.TestCase):
    """``level_settings`` maps a level number to its settings."""

    def test_levels_and_the_final_boss(self) -> None:
        """1-10 come from LEVELS; the Final Boss uses the full-strength fallback here."""

        self.assertEqual(bot.level_settings(1), LEVELS[0])
        self.assertEqual(bot.level_settings(10), LEVELS[9])
        self.assertEqual(bot.level_settings(FINAL_BOSS_LEVEL), FINAL_BOSS_FALLBACK)
        with self.assertRaises(ValueError):
            bot.level_settings(0)


class WorkerTests(unittest.TestCase):
    """The worker thinks on its own copy and reports a legal move."""

    def test_inline_worker_finishes_with_a_legal_move(self) -> None:
        """``threaded=False`` thinks right away (the autotest uses this)."""

        position = Position.start()
        worker = bot.BotWorker(position, LEVELS[0], seed=3, threaded=False)
        worker.start()
        self.assertTrue(worker.done)
        self.assertIn(worker.move, position.legal_moves())

    def test_threaded_worker_finishes_and_leaves_the_position_alone(self) -> None:
        """A background worker ends with a legal move; the caller's position is untouched."""

        position = Position.from_fen("r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3")
        before = position.fen()
        worker = bot.BotWorker(position, replace(LEVELS[3], book_plies=0), seed=1)
        worker.start()
        worker.wait(timeout=30)
        self.assertTrue(worker.done)
        self.assertIn(worker.move, position.legal_moves())
        self.assertEqual(position.fen(), before)

    def test_stop_asks_for_the_best_move_so_far(self) -> None:
        """Stopping a deep search still yields a legal move quickly."""

        position = Position.start()
        deep = replace(LEVELS[-1], nodes=10_000_000, depth=30, book_plies=0)
        worker = bot.BotWorker(position, deep, seed=1)
        worker.start()
        worker.stop()
        worker.wait(timeout=30)
        self.assertTrue(worker.done)
        self.assertIn(worker.move, position.legal_moves())

    def test_same_seed_same_move(self) -> None:
        """The worker's choice is repeatable for a given seed."""

        moves = set()
        for _ in range(2):
            worker = bot.BotWorker(Position.start(), LEVELS[4], seed=11, threaded=False)
            worker.start()
            moves.add(worker.move)
        self.assertEqual(len(moves), 1)

    def test_an_error_while_thinking_is_kept_not_lost(self) -> None:
        """If the bot raises, the worker still finishes and keeps the error for the window to log."""

        with mock.patch("openings.pick_bot_move", side_effect=RuntimeError("boom")):
            worker = bot.BotWorker(Position.start(), LEVELS[0], seed=1, threaded=False)
            worker.start()
        self.assertTrue(worker.done)
        self.assertIsNone(worker.move)
        self.assertIsInstance(worker.error, RuntimeError)


if __name__ == "__main__":
    unittest.main()
