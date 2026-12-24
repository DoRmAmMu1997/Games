"""Checks for ``review``: remembering finished games and stepping through them."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from chess_rules import BLACK, START_FEN, WHITE
from game import ChessGame
from review import GameRecord, Review, load_records, remember
from settings import HISTORY_GAMES

FOOLS_MATE = "f3 e5 g4 Qh4#"


def played(sans: str, human: int = WHITE, level: int = 6) -> ChessGame:
    """Return a game with the given moves played."""

    game = ChessGame(human_colour=human, level=level)
    for san in sans.split():
        game.play(game.position.parse_san(san))
    return game


def record(sans: str = FOOLS_MATE, finished: str = "2026-12-24") -> GameRecord:
    """Return the record of a finished game."""

    return GameRecord(played(sans), finished)


class RecordTests(unittest.TestCase):
    """A finished game survives saving and loading, however it ended."""

    def test_every_kind_of_ending_round_trips(self) -> None:
        """Mate can be read from the board; a resignation or an agreed draw only from the stored result."""

        mated = played(FOOLS_MATE)
        lost = played("e4 e5")
        lost.resign()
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
