"""Checks for ``ChessGame``: turns, takebacks, resigning, sound events and saves."""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from chess_rules import BLACK, PAWN, START_FEN, WHITE, encode_move, move_to_uci, parse_square
from game import SAVE_VERSION, ChessGame
from settings import FINAL_BOSS_LEVEL


def move(game: ChessGame, san: str) -> None:
    """Play ``san`` for whichever side is to move."""

    game.play(game.position.parse_san(san))


class TurnTests(unittest.TestCase):
    """Whose turn it is follows the human's colour and the moves played."""

    def test_a_white_human_moves_first_and_a_black_human_waits(self) -> None:
        """White humans start on ``human_move``; black humans wait for the bot."""

        self.assertEqual(ChessGame(human_colour=WHITE, level=1).awaiting, "human_move")
        self.assertEqual(ChessGame(human_colour=BLACK, level=1).awaiting, "bot_move")
        self.assertEqual(ChessGame(human_colour=None, level=1).awaiting, "bot_move")

    def test_moves_alternate_between_human_and_bot(self) -> None:
        """Each move hands the turn to the other side and records its SAN."""

        game = ChessGame(human_colour=WHITE, level=1)
        move(game, "e4")
        self.assertEqual(game.awaiting, "bot_move")
        move(game, "e5")
        self.assertEqual(game.awaiting, "human_move")
        self.assertEqual(game.sans, ["e4", "e5"])
        self.assertEqual(move_to_uci(game.last_move or 0), "e7e5")

    def test_an_illegal_move_is_refused_without_changing_anything(self) -> None:
        """``play`` raises ValueError for a move that is not legal right now."""

        game = ChessGame(human_colour=WHITE, level=1)
        with self.assertRaises(ValueError):
            game.play(encode_move(parse_square("a1"), parse_square("a8")))
        self.assertEqual(game.position.fen(), START_FEN)
        self.assertEqual(game.drain_events(), [])

    def test_moves_from_lists_one_squares_moves(self) -> None:
        """The UI asks for the moves of the piece under the cursor."""

        game = ChessGame(human_colour=WHITE, level=1)
        self.assertEqual(sorted(move_to_uci(m) for m in game.moves_from(parse_square("g1"))), ["g1f3", "g1h3"])

    def test_an_unknown_human_colour_is_refused(self) -> None:
        """The human plays white, black, or nobody (bot against bot)."""

        with self.assertRaises(ValueError):
            ChessGame(human_colour=2, level=1)

    def test_levels_outside_the_range_are_refused(self) -> None:
        """Only levels 1 to the Final Boss level exist."""

        for level in (0, FINAL_BOSS_LEVEL + 1):
            with self.subTest(level=level), self.assertRaises(ValueError):
                ChessGame(human_colour=WHITE, level=level)


class EventTests(unittest.TestCase):
    """The game queues one sound event per move, then check and game-over events."""

    def test_each_move_kind_queues_its_event(self) -> None:
        """Quiet moves, captures, castling and promotion each have their own event."""

        game = ChessGame(human_colour=WHITE, level=1, start_fen="r3k3/1P6/8/8/8/8/8/R3K2R w KQq - 0 1")
        move(game, "O-O")
        self.assertEqual(game.drain_events(), ["castle"])
        move(game, "Kd7")
        self.assertEqual(game.drain_events(), ["move"])
        move(game, "bxa8=Q")
        self.assertEqual(game.drain_events(), ["promote"])
        move(game, "Kc7")
        move(game, "Qa7+")
        self.assertEqual(game.drain_events(), ["move", "move", "check"])

    def test_checkmate_queues_game_over_and_sets_the_outcome(self) -> None:
        """Fool's mate ends the game: the human (white) has lost."""

        game = ChessGame(human_colour=WHITE, level=1)
        for san in ("f3", "e5", "g4"):
            move(game, san)
        game.drain_events()
        move(game, "Qh4#")
        self.assertEqual(game.drain_events(), ["move", "game_over"])
        self.assertEqual(game.awaiting, "game_over")
        assert game.outcome is not None
        self.assertEqual(game.outcome.reason, "checkmate")
        self.assertEqual(game.result_for_human(), "loss")
        with self.assertRaises(ValueError):
            game.play(encode_move(parse_square("a2"), parse_square("a3")))

    def test_captures_are_remembered_for_the_captured_piece_trays(self) -> None:
        """Every captured piece is listed, en passant included."""

        game = ChessGame(human_colour=WHITE, level=1)
        for san in ("e4", "d5", "exd5", "Nf6", "Nc3", "c5", "dxc6", "bxc6"):
            move(game, san)
        self.assertEqual(game.captures, [-PAWN, -PAWN, PAWN])


class ResignAndTakebackTests(unittest.TestCase):
    """Resigning ends the game; takebacks return to the human's turn."""

    def test_resigning_gives_the_win_to_the_bot(self) -> None:
        """A resignation is recorded as a loss for the human and stops play."""

        game = ChessGame(human_colour=BLACK, level=3)
        move(game, "e4")
        game.resign()
        assert game.outcome is not None
        self.assertEqual((game.outcome.result, game.outcome.reason, game.outcome.winner), ("1-0", "resignation", WHITE))
        self.assertEqual(game.awaiting, "game_over")
        self.assertEqual(game.result_for_human(), "loss")
        self.assertEqual(game.drain_events()[-1], "game_over")

    def test_resigning_does_nothing_in_a_bot_game_or_a_finished_one(self) -> None:
        """Only a human in an unfinished game can resign, and only once."""

        bots = ChessGame(human_colour=None, level=1)
        bots.resign()
        self.assertIsNone(bots.outcome)
        game = ChessGame(human_colour=WHITE, level=1)
        game.resign()
        game.resign()
        self.assertEqual(game.drain_events(), ["game_over"])

    def test_the_bot_can_resign_too(self) -> None:
        """When the bot gives up, the human wins, and without takebacks it is a clean win."""

        game = ChessGame(human_colour=BLACK, level=3)
        game.resign(WHITE)
        assert game.outcome is not None
        self.assertEqual((game.outcome.result, game.outcome.reason, game.outcome.winner), ("0-1", "resignation", BLACK))
        self.assertEqual(game.result_for_human(), "win")
        self.assertTrue(game.is_clean_win())
        self.assertFalse(game.takeback())

    def test_the_bots_scores_follow_the_moves(self) -> None:
        """Only the bot's moves carry a score, and a takeback forgets the undone ones."""

        game = ChessGame(human_colour=WHITE, level=1)
        for san, score in (("e4", None), ("e5", -10), ("Nf3", None), ("Nc6", None), ("Bb5", None), ("a6", -30)):
            game.play(game.position.parse_san(san), score)
        self.assertEqual(game.bot_scores, [-10, None, -30])
        game.takeback()
        self.assertEqual(game.bot_scores, [-10, None])
        self.assertNotIn("bot_scores", game.to_dict())

    def test_takeback_undoes_the_bot_reply_and_the_human_move(self) -> None:
        """After human then bot, one takeback returns to the human's earlier turn."""

        game = ChessGame(human_colour=WHITE, level=1)
        move(game, "e4")
        move(game, "d5")
        move(game, "exd5")
        move(game, "Qxd5")
        self.assertTrue(game.takeback())
        self.assertEqual(game.position.fen(), "rnbqkbnr/ppp1pppp/8/3p4/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2")
        self.assertEqual(game.sans, ["e4", "d5"])
        self.assertEqual(game.awaiting, "human_move")
        self.assertEqual(game.captures, [])
        self.assertEqual(game.takebacks, 1)

    def test_takeback_while_the_bot_thinks_undoes_only_the_human_move(self) -> None:
        """If the bot has not replied yet, only the human's own move is undone."""

        game = ChessGame(human_colour=WHITE, level=1)
        move(game, "e4")
        self.assertTrue(game.takeback())
        self.assertEqual(game.position.fen(), START_FEN)
        self.assertEqual(game.awaiting, "human_move")

    def test_nothing_to_take_back(self) -> None:
        """At the start, or with only the bot's opening move, takeback does nothing."""

        self.assertFalse(ChessGame(human_colour=WHITE, level=1).can_take_back())
        self.assertFalse(ChessGame(human_colour=WHITE, level=1).takeback())
        black = ChessGame(human_colour=BLACK, level=1)
        move(black, "e4")
        self.assertFalse(black.takeback())
        self.assertEqual(black.sans, ["e4"])
        watching = ChessGame(human_colour=None, level=1)
        move(watching, "e4")
        self.assertFalse(watching.takeback())

    def test_no_takeback_after_the_game_ends(self) -> None:
        """A finished game stays finished."""

        game = ChessGame(human_colour=WHITE, level=1)
        game.resign()
        self.assertFalse(game.takeback())

    def test_clean_win_needs_no_takebacks(self) -> None:
        """Only a win without takebacks counts as clean (it unlocks the Final Boss)."""

        game = ChessGame(human_colour=WHITE, level=10, start_fen="7k/5Q2/6K1/8/8/8/8/8 w - - 0 1")
        move(game, "Qg7#")
        self.assertEqual(game.result_for_human(), "win")
        self.assertTrue(game.is_clean_win())
        game2 = ChessGame(human_colour=WHITE, level=10, start_fen="7k/8/6K1/8/8/8/8/5Q2 w - - 0 1")
        move(game2, "Qe2")
        self.assertTrue(game2.takeback())
        move(game2, "Qf8#")
        self.assertEqual(game2.result_for_human(), "win")
        self.assertFalse(game2.is_clean_win())
        self.assertFalse(ChessGame(human_colour=WHITE, level=10).is_clean_win())

    def test_result_for_human_is_none_while_playing_and_for_bot_games(self) -> None:
        """Results only make sense for a finished game with a human in it."""

        self.assertIsNone(ChessGame(human_colour=WHITE, level=1).result_for_human())
        drawn = ChessGame(human_colour=None, level=1, start_fen="8/8/8/4k3/8/8/8/4K3 w - - 0 1")
        self.assertEqual(drawn.awaiting, "game_over")
        self.assertIsNone(drawn.result_for_human())
        human_draw = ChessGame(human_colour=BLACK, level=1, start_fen="7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")
        self.assertEqual(human_draw.result_for_human(), "draw")


class SaveTests(unittest.TestCase):
    """Games save as a start FEN plus moves, and damaged saves are refused."""

    def saved(self) -> dict:
        """Return the save of a short game that is part way through."""

        game = ChessGame(human_colour=BLACK, level=4)
        for san in ("e4", "c5", "Nf3", "Nc6"):
            move(game, san)
        game.takeback()
        return game.to_dict()

    def test_round_trip_restores_the_same_game(self) -> None:
        """Loading a save gives the same position, moves, level, colour and takeback count."""

        data = self.saved()
        self.assertEqual(data["save_version"], SAVE_VERSION)
        game = ChessGame.from_dict(copy.deepcopy(data))
        self.assertEqual(game.to_dict(), data)
        self.assertEqual(game.sans, ["e4", "c5", "Nf3"])
        self.assertEqual(game.awaiting, "human_move")
        self.assertEqual(game.drain_events(), [])

    def test_a_save_with_the_bot_to_move_waits_for_the_bot(self) -> None:
        """Resuming where the bot was thinking hands the turn back to the bot."""

        game = ChessGame(human_colour=WHITE, level=2)
        move(game, "d4")
        self.assertEqual(ChessGame.from_dict(game.to_dict()).awaiting, "bot_move")

    def test_damaged_saves_raise_value_error(self) -> None:
        """Any impossible field is refused with ValueError."""

        def changed(**fields: object) -> dict:
            """Return the good save with some fields replaced."""

            data = self.saved()
            data.update(fields)
            return data

        broken = {
            "unknown version": changed(save_version=99),
            "illegal move": changed(moves=["e2e4", "e2e4"]),
            "move not text": changed(moves=[12]),
            "moves not a list": changed(moves="e2e4"),
            "level too high": changed(level=FINAL_BOSS_LEVEL + 1),
            "level not a number": changed(level="4"),
            "level is a bool": changed(level=True),
            "bad colour": changed(human_colour="red"),
            "bad fen": changed(start_fen="nonsense"),
            "negative takebacks": changed(takebacks=-1),
            "not a dict": [],
        }
        for label, data in broken.items():
            with self.subTest(label), self.assertRaises(ValueError):
                ChessGame.from_dict(data)  # type: ignore[arg-type]
        missing = self.saved()
        del missing["moves"]
        with self.assertRaises(ValueError):
            ChessGame.from_dict(missing)

    def test_human_colour_none_round_trips(self) -> None:
        """A bot-only game (used by the autotest) saves its colour as null."""

        game = ChessGame(human_colour=None, level=1)
        move(game, "Nf3")
        self.assertIsNone(ChessGame.from_dict(game.to_dict()).human_colour)


if __name__ == "__main__":
    unittest.main()
