"""Checks for the UCI engine adapter in ``stockfish``.

Most tests run ``tests/fake_uci.py``, a tiny scripted engine, so they need no
real Stockfish and can make the engine misbehave on purpose. One test plays a
real Stockfish when one is installed (CI installs it) and is skipped otherwise.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import stockfish
from chess_rules import START_FEN, Position
from engine import MATE

FAKE = Path(__file__).with_name("fake_uci.py")


class FakeEngineTests(unittest.TestCase):
    """The adapter speaks UCI correctly and survives a misbehaving engine."""

    def setUp(self) -> None:
        """Give each test its own log file for the commands the fake engine receives."""

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.log = Path(folder.name) / "commands.log"
        self.log.touch()

    def engine(self, mode: str, timeout: float = 5.0) -> stockfish.UciEngine:
        """Start the fake engine in ``mode`` and close it when the test ends."""

        uci = stockfish.UciEngine([sys.executable, str(FAKE), mode, str(self.log)], timeout=timeout)
        self.addCleanup(uci.close)
        return uci

    def sent(self) -> list[str]:
        """Return the commands the fake engine received so far."""

        return self.log.read_text(encoding="utf-8").splitlines()

    def test_handshake_options_and_best_move(self) -> None:
        """The adapter shakes hands, sets options, sends the position and reads the reply."""

        uci = self.engine("good")
        self.assertEqual(uci.name, "FakeFish")
        uci.configure({"UCI_LimitStrength": "true", "UCI_Elo": "2850"})
        uci.new_game()
        self.assertEqual(uci.best_move(START_FEN, ["e2e4", "e7e5"], movetime_ms=50), "e2e4")
        commands = self.sent()
        self.assertEqual(commands[0], "uci")
        self.assertIn("setoption name UCI_LimitStrength value true", commands)
        self.assertIn("setoption name UCI_Elo value 2850", commands)
        self.assertIn("ucinewgame", commands)
        self.assertIn(f"position fen {START_FEN} moves e2e4 e7e5", commands)
        self.assertIn("go movetime 50", commands)

    def test_think_also_reports_the_score(self) -> None:
        """The last finished score is returned for the side to move: centipawns, or a mate as a huge score."""

        uci = self.engine("good")
        for told, expected in (("cp.-950", -950), ("cp.31", 31), ("mate.-3", -MATE + 6), ("mate.2", MATE - 4),
                               ("none", None)):
            uci.configure({"FakeScore": told})
            with self.subTest(told=told):
                self.assertEqual(uci.think(START_FEN, [], movetime_ms=10), ("e2e4", expected))

    def test_position_without_moves(self) -> None:
        """No move list means no "moves" keyword."""

        uci = self.engine("good")
        uci.best_move(START_FEN, [], movetime_ms=10)
        self.assertIn(f"position fen {START_FEN}", self.sent())

    def test_close_sends_quit_and_is_safe_twice(self) -> None:
        """Closing politely asks the engine to quit; a second close does nothing."""

        uci = self.engine("good")
        uci.close()
        uci.close()
        self.assertEqual(self.sent()[-1], "quit")
        with self.assertRaises(stockfish.UciError):
            uci.best_move(START_FEN, [], movetime_ms=10)

    def test_an_engine_that_ignores_quit_is_stopped(self) -> None:
        """If "quit" is ignored, close stops the engine instead of waiting forever."""

        uci = self.engine("stubborn")
        with mock.patch.object(stockfish, "UCI_QUIT_WAIT_S", 0.2):
            uci.close()
        self.assertIsNotNone(uci._process.returncode)

    def test_context_manager_closes(self) -> None:
        """``with UciEngine(...)`` closes the engine on the way out."""

        with stockfish.UciEngine([sys.executable, str(FAKE), "good", str(self.log)]) as uci:
            uci.best_move(START_FEN, [], movetime_ms=10)
        self.assertEqual(self.sent()[-1], "quit")

    def test_a_silent_engine_times_out(self) -> None:
        """An engine that never answers "go" raises UciError instead of hanging the game."""

        uci = self.engine("silent", timeout=0.5)
        with self.assertRaises(stockfish.UciError):
            uci.best_move(START_FEN, [], movetime_ms=10)

    def test_a_crashing_engine_raises(self) -> None:
        """An engine that exits mid-game raises UciError."""

        uci = self.engine("crash", timeout=2.0)
        with self.assertRaises(stockfish.UciError):
            uci.best_move(START_FEN, [], movetime_ms=10)

    def test_a_garbage_best_move_raises(self) -> None:
        """A reply that is not UCI move text is refused."""

        uci = self.engine("garbage")
        with self.assertRaises(stockfish.UciError):
            uci.best_move(START_FEN, [], movetime_ms=10)

    def test_a_missing_handshake_raises(self) -> None:
        """An engine that never says "uciok" cannot be used."""

        with self.assertRaises(stockfish.UciError):
            self.engine("no_uciok", timeout=0.5)

    def test_a_missing_program_raises(self) -> None:
        """A path that is not a program raises UciError, not OSError."""

        with self.assertRaises(stockfish.UciError):
            stockfish.UciEngine([str(Path(self.log).with_suffix(".nope"))])

    def test_bad_option_text_is_refused(self) -> None:
        """Option names and values may not smuggle in extra commands."""

        uci = self.engine("good")
        for options in ({"Hash\nquit": "1"}, {"Hash": "1\nquit"}, {"Hash value": "1"}):
            with self.subTest(options=options), self.assertRaises(ValueError):
                uci.configure(options)

    def test_bad_fen_or_move_text_is_refused(self) -> None:
        """Only real FEN text and UCI moves are sent to the engine."""

        uci = self.engine("good")
        with self.assertRaises(ValueError):
            uci.best_move("not a fen\nquit", [], movetime_ms=10)
        with self.assertRaises(ValueError):
            uci.best_move(START_FEN, ["e2e4\nquit"], movetime_ms=10)


class FindTests(unittest.TestCase):
    """``find_stockfish`` prefers the bundled engine, then one on the PATH."""

    def test_the_bundled_engine_wins(self) -> None:
        """A Stockfish shipped inside the game folder is used first."""

        with tempfile.TemporaryDirectory() as folder, tempfile.TemporaryDirectory() as tools:
            bundled = Path(folder) / "engines" / stockfish.binary_name()
            bundled.parent.mkdir()
            bundled.write_text("", encoding="utf-8")
            _make_program(Path(tools))
            with mock.patch.dict("os.environ", {"PATH": tools}):
                self.assertEqual(stockfish.find_stockfish(Path(folder)), str(bundled))

    def test_the_path_is_searched_next(self) -> None:
        """Without a bundled engine, the first PATH folder holding the engine is used (or None)."""

        with tempfile.TemporaryDirectory() as game, tempfile.TemporaryDirectory() as tools:
            engine = _make_program(Path(tools))
            with mock.patch.object(stockfish, "UCI_EXTRA_SEARCH_DIRS", ()):
                with mock.patch.dict("os.environ", {"PATH": tools}):
                    self.assertEqual(stockfish.find_stockfish(Path(game)), str(engine))
                with mock.patch.dict("os.environ", {"PATH": game}):
                    self.assertIsNone(stockfish.find_stockfish(Path(game)))

    def test_the_extra_folders_are_searched_after_the_path(self) -> None:
        """A Stockfish in one of ``UCI_EXTRA_SEARCH_DIRS`` (such as /usr/games) is found too."""

        with tempfile.TemporaryDirectory() as game, tempfile.TemporaryDirectory() as games_dir:
            engine = _make_program(Path(games_dir))
            with mock.patch.object(stockfish, "UCI_EXTRA_SEARCH_DIRS", (games_dir,)), \
                    mock.patch.dict("os.environ", {"PATH": ""}):
                self.assertEqual(stockfish.find_stockfish(Path(game)), str(engine))

    def test_the_current_folder_is_never_searched(self) -> None:
        """A planted engine in the working folder is ignored, even through a relative PATH entry.

        On Windows ``shutil.which`` would look in the current folder first and
        accept ``stockfish.bat``; a file someone left in Downloads must never run.
        """

        with tempfile.TemporaryDirectory() as game, tempfile.TemporaryDirectory() as downloads:
            _make_program(Path(downloads))
            Path(downloads, "stockfish.bat").write_text("", encoding="utf-8")
            here = Path.cwd()
            try:
                os.chdir(downloads)
                with mock.patch.object(stockfish, "UCI_EXTRA_SEARCH_DIRS", ()), \
                        mock.patch.dict("os.environ", {"PATH": os.pathsep.join((".", "", "sub"))}):
                    self.assertIsNone(stockfish.find_stockfish(Path(game)))
                    with mock.patch.object(sys, "platform", "win32"):
                        self.assertIsNone(stockfish.find_stockfish(Path(game)))
            finally:
                os.chdir(here)

    def test_a_folder_named_like_the_engine_is_skipped(self) -> None:
        """Only a real file counts, not a folder that happens to be called stockfish."""

        with tempfile.TemporaryDirectory() as game, tempfile.TemporaryDirectory() as tools:
            Path(tools, stockfish.binary_name()).mkdir()
            with mock.patch.object(stockfish, "UCI_EXTRA_SEARCH_DIRS", ()), \
                    mock.patch.dict("os.environ", {"PATH": tools}):
                self.assertIsNone(stockfish.find_stockfish(Path(game)))

    def test_binary_name_follows_the_platform(self) -> None:
        """Windows engines end in .exe."""

        with mock.patch.object(sys, "platform", "win32"):
            self.assertEqual(stockfish.binary_name(), "stockfish.exe")
        with mock.patch.object(sys, "platform", "linux"):
            self.assertEqual(stockfish.binary_name(), "stockfish")


def _make_program(folder: Path) -> Path:
    """Create an empty executable file named like Stockfish in ``folder`` and return its path."""

    program = folder / stockfish.binary_name()
    program.write_text("", encoding="utf-8")
    program.chmod(0o755)
    return program


REAL = stockfish.find_stockfish(GAME_DIR)


@unittest.skipUnless(REAL, "no Stockfish installed (CI installs one)")
class RealStockfishTests(unittest.TestCase):
    """A real Stockfish answers with a legal move at limited strength."""

    def test_real_engine_plays_a_legal_move(self) -> None:
        """The reply to 1. e4 is a legal black move."""

        assert REAL is not None
        with stockfish.UciEngine([REAL]) as uci:
            uci.configure({"UCI_LimitStrength": "true", "UCI_Elo": "1500"})
            uci.new_game()
            reply = uci.best_move(START_FEN, ["e2e4"], movetime_ms=50)
        position = Position.start()
        position.push(position.parse_uci("e2e4"))
        position.parse_uci(reply)  # raises if illegal


if __name__ == "__main__":
    unittest.main()
