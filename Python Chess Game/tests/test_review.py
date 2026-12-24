"""Checks for ``review``: remembering finished games and stepping through them."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from chess_rules import BLACK, START_FEN, WHITE
from engine import MATE, Thought
from game import ChessGame
from review import AnalysisWorker, GameRecord, Look, Review, load_records, remember, verdict, win_chance
from settings import HISTORY_GAMES
from stockfish import UciError

FOOLS_MATE = "f3 e5 g4 Qh4#"


def played(sans: str, human: int = WHITE, level: int = 6) -> ChessGame:
    """Return a game with the given moves played."""

    game = ChessGame(human_colour=human, level=level)
    for san in sans.split():
        game.play(game.position.parse_san(san))
    return game


def record(sans: str = FOOLS_MATE, finished: str = "2026-12-24") -> GameRecord:
    """Return the record of a finished game (given up after ``sans`` if they do not finish it)."""

    game = played(sans)
    if game.outcome is None:
        game.resign()
    return GameRecord(game, finished)


class RecordTests(unittest.TestCase):
    """A finished game survives saving and loading, however it ended."""

    def test_every_kind_of_ending_round_trips(self) -> None:
        """Mate can be read from the board; a resignation or an agreed draw only from the stored result."""

        mated = played(FOOLS_MATE)
        lost = played("e4 e5")
        lost.resign()
        # The human plays black here and wins because white, the bot, resigns.
        won = played("e4 e5", human=BLACK)
        won.play(won.legal_moves()[0])
        won.resign(WHITE)
        drawn = played("e4 e5")
        drawn.offer_draw(WHITE)
        drawn.accept_draw()
        for name, game in (("mate", mated), ("lost", lost), ("won", won), ("drawn", drawn)):
            loaded = GameRecord.from_dict(GameRecord(game, "2026-12-24").to_dict())
            with self.subTest(name):
                self.assertEqual(loaded.game.outcome, game.outcome)
                self.assertEqual(loaded.game.sans, game.sans)
                self.assertEqual((loaded.game.level, loaded.game.human_colour), (game.level, game.human_colour))
                self.assertEqual(loaded.game.awaiting, "game_over")
                self.assertEqual(loaded.finished, "2026-12-24")
                self.assertEqual(loaded.game.drain_events(), [])

    def test_damaged_records_are_refused(self) -> None:
        """Anything a real finished game could not have saved raises ValueError."""

        good = GameRecord(played("e4 e5"), "2026-12-24")
        good.game.resign()
        data = good.to_dict()
        # Each case takes a good record and spoils one field of it.
        for name, change in (
            ("unfinished", {"reason": "checkmate"}),
            ("no reason", {"reason": None}),
            ("nobody won a resignation", {"winner": None}),
            ("strange winner", {"winner": "x"}),
            ("list winner", {"winner": ["w"]}),
            ("bad date", {"finished": "yesterday"}),
            ("date is a number", {"finished": 20261224}),
            ("illegal move", {"game": {**data["game"], "moves": ["e2e5"]}}),
            ("game is text", {"game": "e4"}),
            ("bot-only game", {"game": {**data["game"], "human_colour": None}}),
        ):
            with self.subTest(name), self.assertRaises(ValueError):
                GameRecord.from_dict({**data, **change})
        junk: tuple[object, ...] = (None, [], "x", {})
        for bad in junk:
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                GameRecord.from_dict(bad)


class HistoryTests(unittest.TestCase):
    """The newest few games are kept, and one damaged entry never costs the others."""

    def test_the_newest_games_come_first_and_the_oldest_drop_out(self) -> None:
        """Remembering one more than fits forgets the oldest."""

        records: list[GameRecord] = []
        for day in range(1, HISTORY_GAMES + 3):
            records = remember(records, record(finished=f"2026-12-{day:02d}"))
        self.assertEqual(len(records), HISTORY_GAMES)
        self.assertEqual(records[0].finished, f"2026-12-{HISTORY_GAMES + 2:02d}")
        self.assertEqual(records[-1].finished, "2026-12-03")

    def test_loading_skips_only_what_is_damaged(self) -> None:
        """Good entries load in order; each bad one is reported."""

        good = record().to_dict()
        records, problems = load_records({"games": [good, {"game": 5}, good]})
        self.assertEqual((len(records), len(problems)), (2, 1))
        self.assertIsInstance(problems[0], ValueError)
        junk: tuple[object, ...] = (None, [], {"games": "none"}, {})
        for data in junk:
            with self.subTest(data=data):
                self.assertEqual(load_records(data)[0], [])
        self.assertEqual(len(load_records({"games": [good] * 50})[0]), HISTORY_GAMES)


class VerdictTests(unittest.TestCase):
    """A move is judged by the winning chances it gives away, not by raw centipawns."""

    def test_winning_chances(self) -> None:
        """Level is even, a pawn up a little better, and a forced mate certain."""

        self.assertAlmostEqual(win_chance(0), 0.5)
        self.assertTrue(0.55 < win_chance(100) < 0.65)
        self.assertAlmostEqual(win_chance(300) + win_chance(-300), 1)
        self.assertGreater(win_chance(MATE - 5), 0.999)
        self.assertLess(win_chance(-MATE + 5), 0.001)

    def test_verdicts_for_both_sides(self) -> None:
        """The same slip costs a lot in a level game and nothing in a won one."""

        # Scores are white's view in centipawns, before and after the move. So
        # a rising score is good for white and bad for black.
        for before, after, mover, expected in (
            (20, 10, WHITE, None),
            (20, -60, WHITE, "inaccuracy"),
            (20, -110, WHITE, "mistake"),
            (20, -400, WHITE, "blunder"),
            (-20, 400, BLACK, "blunder"),
            (20, 400, WHITE, None),
            (1500, 1000, WHITE, None),
            (MATE - 9, 2000, WHITE, None),
            (300, -MATE + 4, WHITE, "blunder"),
        ):
            with self.subTest(before=before, after=after, mover=mover):
                self.assertEqual(verdict(before, after, mover), expected)


class AnalysisTests(unittest.TestCase):
    """The background look at every position of a game."""

    def setUp(self) -> None:
        """Keep our engine's searches short: these games have no deep secrets."""

        patcher = mock.patch("review.REVIEW_NODES", 1500)
        patcher.start()
        self.addCleanup(patcher.stop)

    def analysed(self, sans: str, human: int = WHITE) -> Review:
        """Return a review whose game our own engine has analysed."""

        reviewed = Review(GameRecord(played(sans, human=human), "2026-12-24"))
        worker = AnalysisWorker(reviewed.record, threaded=False)
        worker.start()
        self.assertTrue(worker.done)
        self.assertIsNone(worker.error)
        reviewed.record.looks.extend(worker.looks)
        return reviewed

    def test_a_blunder_is_found_and_the_better_move_named(self) -> None:
        """In Scholar's Mate, 3...Nf6 allows mate: a blunder. The moves before it are fine."""

        reviewed = self.analysed("e4 e5 Bc4 Nc6 Qh5 Nf6 Qxf7#", human=BLACK)
        self.assertEqual(len(reviewed.record.looks), 8)  # one per position, the start included
        # Seven half-moves; the list counts from 0, so verdicts[5] is the
        # sixth, 3...Nf6.
        verdicts = [reviewed.verdict(ply) for ply in range(1, 8)]
        self.assertEqual(verdicts[5], "blunder")
        self.assertEqual([verdicts[0], verdicts[1], verdicts[3], verdicts[6]], [None] * 4)
        better = reviewed.better(6)
        assert better is not None
        # The better move must be legal in the position before the blunder.
        reviewed.go(5)
        self.assertEqual(reviewed.position.parse_san(better[1]), better[0])
        reviewed.go(0)
        self.assertIsNone(reviewed.better(7))  # mating is as good as it gets
        self.assertEqual(reviewed.counts(BLACK), {"inaccuracy": 0, "mistake": 0, "blunder": 1})
        self.assertEqual(reviewed.next_slip(BLACK), 6)
        reviewed.go(6)
        self.assertIsNone(reviewed.next_slip(BLACK))
        self.assertIsNone(reviewed.next_slip(WHITE))

    def test_scores_are_whites_and_finished_positions_need_no_engine(self) -> None:
        """Mate is scored as won for the winner, and a drawn final position as level."""

        mated = self.analysed(FOOLS_MATE).record.looks[-1]
        self.assertEqual((mated.score, mated.best), (-MATE, None))
        game = ChessGame(human_colour=WHITE, level=1, start_fen="7k/8/6K1/8/8/8/8/5Q2 w - - 0 1")
        game.play(game.position.parse_san("Qf7"))  # stalemate
        stale = Review(GameRecord(game, "2026-12-24"))
        worker = AnalysisWorker(stale.record, threaded=False)
        worker.start()
        self.assertGreater(worker.looks[0].score, 500)
        self.assertEqual((worker.looks[1].score, worker.looks[1].best), (0, None))

    def test_a_stopped_analysis_can_be_continued(self) -> None:
        """Leaving part-way keeps what was done; the next worker starts from there."""

        # Four positions, two of them already looked at: two are left.
        record_ = record("e4 e5 Nf3")
        record_.looks.extend([Look(20, "e2e4"), Look(25, "e7e5")])
        worker = AnalysisWorker(record_, threaded=False)
        worker.start()
        self.assertEqual(len(worker.looks), 2)
        # Stopped before it starts: it finishes at once, with nothing done.
        stopped = AnalysisWorker(record("e4 e5 Nf3"), threaded=False)
        stopped.stop()
        stopped.start()
        self.assertTrue(stopped.done)
        self.assertEqual(stopped.looks, [])

    def test_a_threaded_analysis_finishes(self) -> None:
        """On its thread it fills in the same looks."""

        worker = AnalysisWorker(record("e4 e5"))
        worker.start()
        worker.wait(30)
        self.assertTrue(worker.done)
        self.assertEqual(len(worker.looks), 3)

    def test_stockfish_is_asked_first_and_our_engine_takes_over(self) -> None:
        """A failing Stockfish is reported once, and the analysis still completes."""

        good = mock.Mock(broken=False)
        good.analyse.side_effect = lambda position, _ms: Thought(position.legal_moves()[0], 33)
        worker = AnalysisWorker(record("e4 e5"), good, threaded=False)
        worker.start()
        self.assertEqual([look.score for look in worker.looks], [33, -33, 33])  # turned to white's view
        bad = mock.Mock(broken=False)

        def fail(_position: object, _ms: int) -> None:
            """Break like a crashed engine does."""

            bad.broken = True
            raise UciError("gone")

        bad.analyse.side_effect = fail
        worker = AnalysisWorker(record("e4 e5"), bad, threaded=False)
        worker.start()
        self.assertEqual(len(worker.looks), 3)
        self.assertEqual(bad.analyse.call_count, 1)
        self.assertIsInstance(worker.error, UciError)

    def test_looks_are_saved_and_damaged_ones_dropped(self) -> None:
        """A finished analysis is stored with the game; a damaged one is simply done again."""

        full = record("e4 e5")
        full.looks.extend([Look(20, "e2e4"), Look(25, "e7e5"), Look(18, None)])
        data = full.to_dict()
        self.assertEqual(GameRecord.from_dict(data).looks, full.looks)
        # Wrong shapes, wrong types, text with a hidden line break, True posing
        # as a number, more looks than positions, and an impossible score.
        for bad in (None, "x", [[20]], [["20", "e2e4"]], [[20, "e2e4\n"]], [[20, 5]], [[True, None]],
                    [[1, None]] * 9, [[10**9, None]]):
            with self.subTest(bad=bad):
                self.assertEqual(GameRecord.from_dict({**data, "looks": bad}).looks, [])

    def test_book_moves_are_never_called_mistakes(self) -> None:
        """Our engine's opinion wobbles in the opening; known theory is trusted over it."""

        reviewed = Review(record("d4 d5 c4 h5 h4"))
        # Made-up scores that swing by nine pawns or more on every move. The
        # first three moves are book, so only the last two may be blamed.
        reviewed.record.looks.extend([Look(0, None), Look(-900, None), Look(0, None), Look(-900, None),
                                      Look(900, None), Look(0, None)])
        self.assertEqual([reviewed.verdict(ply) for ply in range(1, 6)], [None, None, None, "blunder", "blunder"])

    def test_a_stored_best_move_that_is_not_legal_is_ignored(self) -> None:
        """Hand-edited data must not crash the review or draw nonsense."""

        reviewed = Review(record("h4 e5"))
        # a1a8 is a rook jumping through its own pawn.
        reviewed.record.looks.extend([Look(500, "a1a8"), Look(0, "e7e5"), Look(0, None)])
        self.assertEqual(reviewed.verdict(1), "blunder")
        self.assertIsNone(reviewed.better(1))


class ReviewTests(unittest.TestCase):
    """Stepping through a finished game."""

    def test_stepping_forwards_and_back(self) -> None:
        """The position follows the step, and the ends hold."""

        review = Review(record())
        self.assertEqual((review.ply, review.position.fen()), (0, START_FEN))
        self.assertIsNone(review.last_move)
        review.go(1)
        self.assertEqual(review.position.fen().split()[0], "rnbqkbnr/pppppppp/8/8/8/5P2/PPPPP1PP/RNBQKBNR")
        self.assertEqual(review.last_move, review.record.game.moves[0])
        # Steps beyond either end stop at that end.
        review.go(99)
        self.assertEqual(review.ply, 4)
        self.assertEqual(review.position.fen(), review.record.game.position.fen())
        review.go(2)
        self.assertEqual(review.ply, 2)
        review.go(-5)
        self.assertEqual((review.ply, review.position.fen()), (0, START_FEN))

    def test_reviewing_leaves_the_record_alone(self) -> None:
        """The stored game still stands at its final position."""

        finished = record()
        before = finished.to_dict()
        Review(finished).go(2)
        self.assertEqual(finished.to_dict(), before)


if __name__ == "__main__":
    unittest.main()
