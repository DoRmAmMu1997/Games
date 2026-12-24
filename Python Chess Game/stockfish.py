"""Talk to a UCI chess engine (Stockfish) running as a separate program.

Levels 6-11, the review of a finished game and the calibration script use this
to ask Stockfish for moves and scores. Stockfish is never imported or linked: it is a separate program that
the game starts and talks to through its standard input and output, the way
every chess GUI does. That keeps Stockfish's GPL licence separate from this
game's MIT licence (see ``THIRD_PARTY_NOTICES.md``).

Beginner note: UCI (Universal Chess Interface) is a plain-text protocol. The
game writes lines such as ``position fen <fen> moves e2e4`` and ``go movetime
500``; the engine thinks and answers ``bestmove e7e5``. A background thread
reads the engine's answers into a queue, so a silent or crashed engine raises
``UciError`` after a timeout instead of freezing the game window.

Only text we built and checked is ever sent: a FEN that ``Position.from_fen``
accepts, UCI move text, and option names and values made of safe characters.
The engine is started from a fixed path with an argument list (never through
a shell).
"""

from __future__ import annotations

import contextlib
import os
import queue
import re
import subprocess  # nosec B404
import sys
import threading
import time
from pathlib import Path
from types import TracebackType

from chess_rules import Position
from engine import MATE
from settings import UCI_EXTRA_SEARCH_DIRS, UCI_QUIT_WAIT_S, UCI_TIMEOUT_S

UCI_MOVE = re.compile(r"^[a-h][1-8][a-h][1-8][qrbn]?$")
# "info depth 9 ... score cp -31 ..." or "... score mate -4 ...". A score marked
# lowerbound or upperbound is unfinished ("at least", "at most"), so it is not
# matched. The \b stops the pattern from settling for part of the number.
INFO_SCORE = re.compile(r" score (cp|mate) (-?\d+)\b(?! (?:lower|upper)bound)")
OPTION_NAME = re.compile(r"^[A-Za-z0-9_]+( [A-Za-z0-9_]+)*$")
OPTION_VALUE = re.compile(r"^[A-Za-z0-9_.+-]*$")
# On Windows a console program started from a windowed game would flash a
# black console window; this flag (0 elsewhere) keeps it hidden.
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class UciError(Exception):
    """The engine could not be started, stopped answering, or answered nonsense."""


def binary_name() -> str:
    """Return the Stockfish file name on this platform."""

    return "stockfish.exe" if sys.platform == "win32" else "stockfish"


def find_stockfish(bundle_dir: Path) -> str | None:
    """Return the path of a Stockfish to use, or None when there is none.

    The copy bundled with the game (``<bundle_dir>/engines/``) comes first,
    then one in a folder on the PATH or in the usual Linux install folders.

    Only absolute folders are searched, and only for the exact file name
    (``stockfish.exe`` on Windows). Beginner note: ``shutil.which`` would
    also look in the folder the game was started from, and on Windows it
    accepts ``stockfish.bat`` too, so a file someone left in Downloads could
    run instead of a real engine. Searching by hand rules that out.
    """

    name = binary_name()
    # 1. The copy shipped inside the game. A one-file .exe unpacks it into a
    # temporary folder when it starts, and ``bundle_dir`` is that folder.
    bundled = bundle_dir / "engines" / name
    if bundled.is_file():
        return str(bundled)
    # 2. Each folder on the PATH, then the usual install folders, in order.
    # PATH entries are separated by ";" on Windows and ":" elsewhere (os.pathsep).
    folders = (*os.environ.get("PATH", "").split(os.pathsep), *UCI_EXTRA_SEARCH_DIRS)
    for folder in folders:
        # An empty or relative entry (such as ".") would mean "wherever the
        # game was started from", which is exactly the folder we must not trust.
        if not folder or not os.path.isabs(folder):
            continue
        candidate = Path(folder) / name
        # os.X_OK asks "may this file be run?" (on Windows any existing file passes).
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


class UciEngine:
    """A running UCI engine. Use it as a context manager, or call ``close`` when done."""

    def __init__(self, command: list[str], timeout: float = UCI_TIMEOUT_S) -> None:
        """Start ``command`` (a program and its arguments) and complete the UCI handshake.

        Raises UciError if the program cannot start or does not answer within
        ``timeout`` seconds.
        """

        self.timeout = timeout
        self.name = ""
        self._score: int | None = None  # the latest finished score seen by _wait
        self._closed = False
        try:
            # A fixed argument list and no shell, so nothing in it is ever interpreted.
            self._process = subprocess.Popen(  # nosec B603
                command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                text=True, bufsize=1, creationflags=NO_WINDOW)
        except OSError as error:
            raise UciError(f"could not start the engine: {error}") from error
        self._lines: queue.Queue[str | None] = queue.Queue()
        threading.Thread(target=self._read, daemon=True).start()
        try:
            self._send("uci")
            self._wait("uciok")
            self.ready()
        except UciError:
            self.close()
            raise

    def __enter__(self) -> UciEngine:
        """Return the engine for a ``with`` block."""

        return self

    def __exit__(self, kind: type[BaseException] | None, error: BaseException | None,
                 trace: TracebackType | None) -> None:
        """Close the engine when the ``with`` block ends."""

        self.close()

    # ------------------------------------------------------------ plumbing
    def _read(self) -> None:
        """Copy the engine's output lines into the queue (runs on a background thread)."""

        assert self._process.stdout is not None
        for line in self._process.stdout:
            self._lines.put(line.rstrip())
        self._lines.put(None)  # the engine closed its output: it has stopped

    def _send(self, text: str) -> None:
        """Write one command line to the engine."""

        if self._closed:
            raise UciError("the engine has been closed")
        assert self._process.stdin is not None
        try:
            self._process.stdin.write(text + "\n")
            self._process.stdin.flush()
        except OSError as error:
            raise UciError(f"the engine stopped listening: {error}") from error

    def _wait(self, keyword: str, timeout: float | None = None) -> str:
        """Return the first output line starting with ``keyword``, raising UciError on timeout or exit."""

        # One deadline for the whole wait (time.monotonic never jumps when the
        # clock is changed), so a chatty engine cannot keep us waiting forever.
        deadline = time.monotonic() + (self.timeout if timeout is None else timeout)
        while True:
            remaining = deadline - time.monotonic()
            try:
                line = self._lines.get(timeout=max(remaining, 0.0))
            except queue.Empty:
                raise UciError(f"the engine did not answer {keyword!r} in time") from None
            if line is None:
                raise UciError("the engine stopped")  # the reader thread saw the output close
            if line.startswith("id name "):
                self.name = line[len("id name "):]
            if line.startswith("info "):
                self._note_score(line)
            # Engines print lots of other lines ("info depth 12 ..."); skip
            # them until the one we are waiting for.
            if line == keyword or line.startswith(keyword + " "):
                return line

    def _note_score(self, line: str) -> None:
        """Remember the score in an ``info`` line, if it holds a finished one.

        Engines count mates in moves ("mate -3": mated in three). That becomes
        a huge score like our own engine's, so the two can be compared.
        """

        match = INFO_SCORE.search(line)
        if match is None:
            return
        kind, value = match[1], int(match[2])
        # One move is two plies, one by each side, and our engine counts mates
        # in plies: hence twice the value. A negative value means the side to
        # move is the one being mated.
        if kind == "cp":
            self._score = value
        else:
            self._score = MATE - 2 * value if value > 0 else -MATE - 2 * value

    # ------------------------------------------------------------ commands
    def ready(self) -> None:
        """Wait until the engine has finished processing everything sent so far."""

        self._send("isready")
        self._wait("readyok")

    def configure(self, options: dict[str, str]) -> None:
        """Set engine options (for example ``UCI_Elo``), refusing unsafe names or values."""

        for name, value in options.items():
            if not OPTION_NAME.match(name) or " value " in f" {name} " or not OPTION_VALUE.match(value):
                raise ValueError(f"unsafe engine option {name!r} = {value!r}")
        for name, value in options.items():
            self._send(f"setoption name {name} value {value}")
        self.ready()

    def new_game(self) -> None:
        """Tell the engine a new game starts (it clears what it remembered)."""

        self._send("ucinewgame")
        self.ready()

    def best_move(self, fen: str, moves: list[str], movetime_ms: int) -> str:
        """Return just the move of ``think``."""

        return self.think(fen, moves, movetime_ms)[0]

    def think(self, fen: str, moves: list[str], movetime_ms: int) -> tuple[str, int | None]:
        """Return the engine's move and score for ``fen`` followed by ``moves``, thinking ``movetime_ms``.

        The move is UCI text. The score is in centipawns for the side to move,
        or None if the engine did not give one. An engine whose strength is
        limited still reports its true score.
        """

        if "\n" in fen or "\r" in fen:
            raise ValueError("a FEN is one line")
        Position.from_fen(fen)  # raises ValueError for anything that is not a real position
        if not all(UCI_MOVE.match(move) for move in moves):
            raise ValueError("moves must be UCI text such as e2e4")
        self._send(f"position fen {fen}" + (" moves " + " ".join(moves) if moves else ""))
        self._score = None
        self._send(f"go movetime {int(movetime_ms)}")
        line = self._wait("bestmove", timeout=movetime_ms / 1000 + self.timeout)
        parts = line.split()
        if len(parts) < 2 or not UCI_MOVE.match(parts[1]):
            raise UciError(f"the engine sent a strange move: {line!r}")
        return parts[1], self._score

    def close(self) -> None:
        """Ask the engine to quit, and stop it if it does not. Safe to call twice."""

        if self._closed:
            return
        with contextlib.suppress(UciError):
            self._send("quit")
        self._closed = True
        try:
            self._process.wait(timeout=UCI_QUIT_WAIT_S)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()
        for stream in (self._process.stdin, self._process.stdout):
            # A crashed engine leaves "quit" unsent in the pipe buffer, and closing
            # would try to flush it into the broken pipe.
            if stream is not None:
                with contextlib.suppress(OSError):
                    stream.close()
