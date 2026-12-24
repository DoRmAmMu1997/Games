"""Checks for ``bot.BotWorker``: background thinking, stopping, and error safety."""

from __future__ import annotations

import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest import mock

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import bot
from chess_rules import START_FEN, Position, move_to_uci
from engine import MATE, Thought
from settings import (
    DRAW_ACCEPT_BEHIND_CP,
    DRAW_ACCEPT_LEVEL_MOVE,
    DRAW_LEVEL_CP,
    DRAW_OFFER_MOVE,
    DRAW_OFFER_TURNS,
    FINAL_BOSS,
    FINAL_BOSS_LEVEL,
    LEVELS,
    RESIGN_TURNS,
    STOCKFISH_MOVETIME_MS,
    STOCKFISH_RESIGN_CP,
)
from stockfish import UciError

FAKE = Path(__file__).with_name("fake_uci.py")


class LevelLookupTests(unittest.TestCase):
    """``level_settings`` maps a level number to its settings."""

    def test_levels_and_the_final_boss(self) -> None:
        """1-10 come from LEVELS; the Final Boss is its own entry; there is no level 0."""

        self.assertEqual(bot.level_settings(1), LEVELS[0])
        self.assertEqual(bot.level_settings(10), LEVELS[9])
        self.assertEqual(bot.level_settings(FINAL_BOSS_LEVEL), FINAL_BOSS)
        with self.assertRaises(ValueError):
            bot.level_settings(0)

    def test_the_own_engine_version_drops_stockfish(self) -> None:
        """A Stockfish level's fallback is the same level played by our engine."""

        own = bot.own_engine_version(LEVELS[5])
        self.assertIsNone(own.stockfish_elo)
        self.assertEqual((own.number, own.nodes), (LEVELS[5].number, LEVELS[5].nodes))
        self.assertIs(bot.own_engine_version(LEVELS[0]), LEVELS[0])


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

        with mock.patch("openings.bot_thought", side_effect=RuntimeError("boom")):
            worker = bot.BotWorker(Position.start(), LEVELS[0], seed=1, threaded=False)
            worker.start()
        self.assertTrue(worker.done)
        self.assertIsNone(worker.move)
        self.assertIsInstance(worker.error, RuntimeError)


class ResignRuleTests(unittest.TestCase):
    """``should_resign`` gives up only when the bot has seen itself clearly lost for several turns."""

    def test_three_hopeless_scores_in_a_row(self) -> None:
        """One bad moment is not enough; neither is a position that is merely worse."""

        # The limit used here is 900, so -900 counts as lost and -899 is only
        # worse.
        lost, worse = -900, -899
        for scores, expected in (
            ([lost] * RESIGN_TURNS, True),
            ([20, 0, *[lost] * RESIGN_TURNS], True),
            ([lost] * (RESIGN_TURNS - 1), False),
            ([lost, worse, *[lost] * (RESIGN_TURNS - 1)], False),
            ([*[lost] * RESIGN_TURNS, worse], False),
            ([-MATE + 6] * RESIGN_TURNS, True),
            ([MATE - 6] * RESIGN_TURNS, False),
            ([], False),
        ):
            with self.subTest(scores=scores):
                self.assertEqual(bot.should_resign(scores, 900), expected)

    def test_moves_without_a_score_are_skipped(self) -> None:
        """A forced reply or a book move says nothing, so it neither counts nor starts the count again."""

        lost = -1000
        self.assertTrue(bot.should_resign([lost, None, lost, None, None, lost], 900))
        self.assertFalse(bot.should_resign([None] * 10, 900))
        self.assertFalse(bot.should_resign([lost, None, lost], 900))

    def test_the_owners_level_6_win_would_have_ended_by_move_67(self) -> None:
        """What Stockfish, held to 1360, thought at moves 65 to 67 of a real game that went on to mate on move 75."""

        scores = [-3774, -4232, -MATE + 16]
        self.assertFalse(bot.should_resign(scores[:2], STOCKFISH_RESIGN_CP))
        self.assertTrue(bot.should_resign(scores, STOCKFISH_RESIGN_CP))


class DrawRuleTests(unittest.TestCase):
    """When the bot takes a draw, and when it proposes one."""

    def test_accepting(self) -> None:
        """A worse bot takes the half point any time; a level one only once the game is well under way."""

        # The score is the bot's own view: negative means it is worse.
        for score, fullmove, expected in (
            (-DRAW_ACCEPT_BEHIND_CP, 5, True),
            (-MATE + 8, 60, True),
            (0, DRAW_ACCEPT_LEVEL_MOVE - 1, False),
            (0, DRAW_ACCEPT_LEVEL_MOVE, True),
            (DRAW_LEVEL_CP, DRAW_ACCEPT_LEVEL_MOVE, True),
            (DRAW_LEVEL_CP + 1, 80, False),
            (MATE - 8, 80, False),
            (None, 80, False),
        ):
            with self.subTest(score=score, fullmove=fullmove):
                self.assertEqual(bot.accepts_draw(score, fullmove), expected)

    def test_offering(self) -> None:
        """Only after a long run of level scores, late in the game."""

        # The scores furthest from zero that still count as level, twice as
        # many as an offer needs.
        level = [DRAW_LEVEL_CP, -DRAW_LEVEL_CP] * DRAW_OFFER_TURNS
        self.assertTrue(bot.should_offer_draw(level, DRAW_OFFER_MOVE))
        self.assertTrue(bot.should_offer_draw([500, *level[:DRAW_OFFER_TURNS]], DRAW_OFFER_MOVE))
        self.assertTrue(bot.should_offer_draw([*level, None], DRAW_OFFER_MOVE))
        self.assertFalse(bot.should_offer_draw(level, DRAW_OFFER_MOVE - 1))
        self.assertFalse(bot.should_offer_draw(level[:DRAW_OFFER_TURNS - 1], DRAW_OFFER_MOVE))
        self.assertFalse(bot.should_offer_draw([*level, DRAW_LEVEL_CP + 1], DRAW_OFFER_MOVE))
        self.assertFalse(bot.should_offer_draw([], DRAW_OFFER_MOVE))


class FakeEngineCase(unittest.TestCase):
    """Shared helpers: a session driving ``tests/fake_uci.py`` and its command log."""

    def setUp(self) -> None:
        """Give each test a log file for the commands the fake engine receives."""

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log = Path(folder.name) / "commands.log"
        self.log.touch()

    def session(self, mode: str = "good") -> bot.StockfishSession:
        """Return a session driving the fake engine in ``mode``, closed after the test."""

        session = bot.StockfishSession([sys.executable, str(FAKE), mode, str(self.log)])
        self.addCleanup(session.close)
        return session

    def sent(self) -> list[str]:
        """Return the commands the fake engine received."""

        return self.log.read_text(encoding="utf-8").splitlines()


class StockfishSessionTests(FakeEngineCase):
    """The shared Stockfish process: configured per level, and retired when it fails."""

    def test_best_move_is_parsed_and_the_elo_set_once(self) -> None:
        """The reply becomes a legal move; UCI_Elo is sent only when the level changes."""

        session = self.session()
        position = Position.start()
        self.assertEqual(session.think(position, LEVELS[5]), Thought(position.parse_uci("e2e4"), 20))
        session.think(position, LEVELS[5])
        session.think(position, LEVELS[6])
        commands = self.sent()
        self.assertEqual(commands.count("setoption name UCI_LimitStrength value true"), 2)
        self.assertEqual(commands.count(f"setoption name UCI_Elo value {LEVELS[5].stockfish_elo}"), 1)
        self.assertIn(f"go movetime {STOCKFISH_MOVETIME_MS}", commands)

    def test_the_game_is_sent_as_start_position_plus_moves(self) -> None:
        """Stockfish sees the whole game, so it knows about repetitions too."""

        session = self.session()
        position = Position.start()
        for uci in ("e2e4", "e7e5"):
            position.push(position.parse_uci(uci))
        with self.assertRaises(UciError):  # the fake answers e2e4, illegal here
            session.think(position, LEVELS[5])
        self.assertIn(f"position fen {START_FEN} moves e2e4 e7e5", self.sent())
        self.assertTrue(session.broken)

    def test_analysing_lifts_the_strength_limit_and_playing_restores_it(self) -> None:
        """A review wants the truth, not a 1360 player's opinion; the next game wants the 1360 player back."""

        session = self.session()
        position = Position.start()
        session.think(position, LEVELS[5])
        self.assertEqual(session.analyse(position, 70), Thought(position.parse_uci("e2e4"), 20))
        session.analyse(position, 70)
        session.think(position, LEVELS[5])
        # Keep only the strength switches and the "go" commands. A switch is
        # sent only when the setting changes, so the second analysis goes
        # straight to "go".
        limits = [line for line in self.sent() if "UCI_LimitStrength" in line or line.startswith("go")]
        play, look = f"go movetime {STOCKFISH_MOVETIME_MS}", "go movetime 70"
        on, off = (f"setoption name UCI_LimitStrength value {value}" for value in ("true", "false"))
        self.assertEqual(limits, [on, play, off, look, look, on, play])

    def test_a_crash_retires_the_session(self) -> None:
        """After a failure the session refuses further work instead of retrying forever."""

        session = self.session("crash")
        with self.assertRaises(UciError):
            session.think(Position.start(), LEVELS[5])
        self.assertTrue(session.broken)
        with self.assertRaises(UciError):
            session.think(Position.start(), LEVELS[5])

    def test_close_is_safe_before_and_after_use(self) -> None:
        """Closing an unused session does nothing; closing a used one sends quit."""

        self.session().close()
        used = self.session()
        used.think(Position.start(), LEVELS[5])
        used.close()
        used.close()
        self.assertEqual(self.sent()[-1], "quit")


class StockfishWorkerTests(FakeEngineCase):
    """Workers ask Stockfish for its levels and fall back to our engine when needed."""

    def test_a_stockfish_level_asks_stockfish(self) -> None:
        """Level 6 with a working session plays Stockfish's move."""

        worker = bot.BotWorker(Position.start(), LEVELS[5], seed=1, threaded=False, stockfish=self.session())
        worker.start()
        self.assertEqual(move_to_uci(worker.move or 0), "e2e4")
        self.assertIsNone(worker.error)

    def test_the_worker_reports_the_score_with_the_move(self) -> None:
        """The window needs the bot's opinion of its position to let it resign."""

        # Our engine, a queen down: its own view must be bad.
        ours = bot.BotWorker(Position.from_fen("6k1/8/8/8/8/8/8/KQ6 b - - 0 1"), LEVELS[4], seed=1, threaded=False)
        ours.start()
        assert ours.score is not None
        self.assertLess(ours.score, -700)
        # The fake Stockfish always reports 20.
        theirs = bot.BotWorker(Position.start(), LEVELS[5], seed=1, threaded=False, stockfish=self.session())
        theirs.start()
        self.assertEqual(theirs.score, 20)

    def test_a_judging_worker_scores_the_position_without_playing(self) -> None:
        """To answer a draw offer the bot needs an opinion even where it would play from the book."""

        # At the start a playing bot would take a book move, which has no
        # score.
        ours = bot.BotWorker(Position.start(), LEVELS[4], seed=1, threaded=False, judging=True)
        ours.start()
        assert ours.score is not None
        self.assertLess(abs(ours.score), 100)
        # With a single legal move it would play at once without thinking.
        forced = bot.BotWorker(Position.from_fen("7k/8/8/8/8/8/1q6/K7 w - - 0 1"), LEVELS[4], seed=1,
                               threaded=False, judging=True)
        forced.start()
        self.assertIsNotNone(forced.score)
        theirs = bot.BotWorker(Position.start(), LEVELS[5], seed=1, threaded=False, stockfish=self.session(),
                               judging=True)
        theirs.start()
        self.assertEqual(theirs.score, 20)

    def test_no_stockfish_means_our_engine_plays(self) -> None:
        """Without a session a Stockfish level is played by our engine, silently."""

        quick = replace(LEVELS[5], nodes=2_000, book_plies=0)
        worker = bot.BotWorker(Position.start(), quick, seed=1, threaded=False, stockfish=None)
        worker.start()
        self.assertIn(worker.move, Position.start().legal_moves())
        self.assertIsNone(worker.error)

    def test_a_failing_stockfish_falls_back_and_reports(self) -> None:
        """A crash is reported in ``error``, our engine still moves, and later workers skip Stockfish."""

        session = self.session("crash")
        quick = replace(LEVELS[5], nodes=2_000, book_plies=0)
        worker = bot.BotWorker(Position.start(), quick, seed=1, threaded=False, stockfish=session)
        worker.start()
        self.assertIsInstance(worker.error, UciError)
        self.assertIn(worker.move, Position.start().legal_moves())
        # The session is retired, so the next move does not fail (or report)
        # again.
        later = bot.BotWorker(Position.start(), quick, seed=1, threaded=False, stockfish=session)
        later.start()
        self.assertIsNone(later.error)
        self.assertIn(later.move, Position.start().legal_moves())

    def test_our_levels_never_ask_stockfish(self) -> None:
        """Levels 1-5 ignore the session entirely."""

        # A session that works. A plain Mock would look broken (its ``broken`` is a
        # Mock, which counts as true) and be skipped for that reason instead.
        session = mock.Mock(broken=False)
        worker = bot.BotWorker(Position.start(), LEVELS[0], seed=1, threaded=False, stockfish=session)
        worker.start()
        self.assertEqual(session.method_calls, [])


if __name__ == "__main__":
    unittest.main()
