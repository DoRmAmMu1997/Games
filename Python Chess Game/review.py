"""Finished games kept for study: their records, their analysis, and stepping through one.

The window saves the last few games the player finished. This module turns a
finished ``ChessGame`` into saved data and back (``GameRecord``), looks at
every position with an engine in the background (``AnalysisWorker``), and
replays a game move by move with a verdict on each move (``Review``). It
never imports pygame.

Beginner note: an engine scores *positions*, not moves. To judge a move,
compare the position before it (assuming the best move) with the one after
it: the difference is what the move gave away.
"""

from __future__ import annotations

import math
import threading
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import engine
import openings
from bot import StockfishSession
from chess_rules import BLACK, WHITE, Position, move_to_uci
from engine import MATE
from game import ChessGame
from settings import (
    HISTORY_GAMES,
    REVIEW_BLUNDER,
    REVIEW_INACCURACY,
    REVIEW_MISTAKE,
    REVIEW_MOVETIME_MS,
    REVIEW_NODES,
    WIN_CHANCE_SLOPE,
)
from stockfish import UCI_MOVE, UciError

_WINNER_TEXT = {WHITE: "w", BLACK: "b", None: None}


# What a move can be called, from the smallest slip to the largest.
VERDICTS = ("inaccuracy", "mistake", "blunder")


@dataclass(frozen=True)
class Look:
    """What the analysis thinks of one position.

    ``score`` is in centipawns from white's point of view, whoever is to
    move, so the scores of a game can be compared with each other. ``best``
    is the best move as UCI text, or None when the game was over there.
    """

    score: int
    best: str | None


def win_chance(score: int) -> float:
    """Return white's chance of winning (0 to 1) for a score in centipawns from white's point of view.

    Beginner note: the curve is S-shaped. Around a level score every pawn moves
    the chances a lot; far from it, one more pawn hardly matters. 0 gives 50%, a
    pawn ahead about 59%, a rook ahead about 86%.
    """

    # Past a few thousand centipawns the answer is 0 or 1 anyway, and capping
    # the score keeps math.exp away from numbers it cannot hold.
    capped = max(-5000, min(5000, score))
    return 1 / (1 + math.exp(-WIN_CHANCE_SLOPE * capped))


def verdict(before: int, after: int, mover: int) -> str | None:
    """Judge a move by the scores (white's view) before and after it: one of ``VERDICTS``, or None if it was fine."""

    # Chances are white's, so multiply by the mover (+1 white, -1 black): a
    # positive result always means the mover made things worse.
    given_away = (win_chance(before) - win_chance(after)) * mover
    if given_away >= REVIEW_BLUNDER:
        return "blunder"
    if given_away >= REVIEW_MISTAKE:
        return "mistake"
    return "inaccuracy" if given_away >= REVIEW_INACCURACY else None


@dataclass
class GameRecord:
    """One finished game, the day it ended (``"2026-12-24"``) and its analysis so far.

    ``looks`` holds one ``Look`` per position, the starting position first,
    so a fully analysed game has one more look than moves.
    """

    game: ChessGame
    finished: str
    looks: list[Look] = field(default_factory=list)

    @property
    def analysed(self) -> bool:
        """True once every position has been looked at."""

        return len(self.looks) > len(self.game.sans)

    def to_dict(self) -> dict:
        """Return the record as JSON-ready data.

        The result is stored next to the moves because the moves alone cannot
        show a resignation or an agreed draw.
        """

        outcome = self.game.outcome
        assert outcome is not None
        return {
            "finished": self.finished,
            "reason": outcome.reason,
            "winner": _WINNER_TEXT[outcome.winner],
            "game": self.game.to_dict(),
            "looks": [[look.score, look.best] for look in self.looks],
        }

    @classmethod
    def from_dict(cls, data: Any) -> GameRecord:
        """Rebuild a record, raising ValueError for anything a finished game could not have saved.

        ``ChessGame.from_dict`` replays and checks every move. If the board
        then shows no result, the stored one must be an ending the players
        chose themselves.
        """

        if not isinstance(data, dict):
            raise ValueError("a game record must be a JSON object")
        finished = data.get("finished")
        if not isinstance(finished, str):
            raise ValueError("a game record needs the day it finished")
        date.fromisoformat(finished)  # raises ValueError for anything that is not a day
        game = ChessGame.from_dict(data.get("game", {}))
        if game.human_colour is None:
            raise ValueError("a game record needs a human player")
        if game.outcome is None:
            reason, winner = data.get("reason"), data.get("winner")
            if reason == "resignation" and winner in ("w", "b"):
                # The one who resigned is the one who did not win.
                game.resign(BLACK if winner == "w" else WHITE)
            elif reason == "agreement":
                game.draw_offer = game.human_colour
                game.accept_draw()
            else:
                raise ValueError(f"an unfinished game cannot have ended by {reason!r}")
        game.drain_events()
        return cls(game, finished, _read_looks(data.get("looks"), len(game.sans) + 1))


def _read_looks(data: Any, most: int) -> list[Look]:
    """Read a saved analysis. A damaged one becomes an empty list: it costs nothing but doing it again."""

    if not isinstance(data, list) or len(data) > most:
        return []
    looks = []
    for entry in data:
        if not isinstance(entry, list) or len(entry) != 2:
            return []
        # Outside data again: check the types and the range before trusting it.
        score, best = entry
        if type(score) is not int or abs(score) > MATE:  # type(): True counts as an int otherwise
            return []
        if best is not None and not (isinstance(best, str) and UCI_MOVE.fullmatch(best)):
            return []
        looks.append(Look(score, best))
    return looks


def load_records(data: Any) -> tuple[list[GameRecord], list[Exception]]:
    """Read saved history data: the usable records, newest first, and what was wrong with the others."""

    entries = data.get("games") if isinstance(data, dict) else None
    records: list[GameRecord] = []
    problems: list[Exception] = []
    for entry in entries[:HISTORY_GAMES] if isinstance(entries, list) else ():
        try:
            records.append(GameRecord.from_dict(entry))
        except (TypeError, ValueError) as error:
            problems.append(error)
    return records, problems


def remember(records: Sequence[GameRecord], record: GameRecord) -> list[GameRecord]:
    """Return the history with ``record`` first; the oldest game drops out when it is full."""

    return [record, *records][:HISTORY_GAMES]


class AnalysisWorker:
    """Looks at every position of a game that has no ``Look`` yet, on a thread unless ``threaded`` is False.

    New looks appear one by one in ``looks``; the window copies them into the
    record, which this worker only reads. Stockfish is asked at full strength
    while it works; without it, or after it fails (see ``error``), our own
    engine judges the rest.
    """

    def __init__(self, record: GameRecord, stockfish: StockfishSession | None = None, *,
                 threaded: bool = True) -> None:
        """Prepare to continue the analysis of ``record`` where it stopped."""

        self._moves = record.game.moves
        self._start = record.game.start_fen
        self._first = len(record.looks)
        self._stockfish = stockfish
        self._threaded = threaded
        self._stop = threading.Event()
        self._finished = threading.Event()
        self.looks: list[Look] = []
        self.error: Exception | None = None

    def start(self) -> None:
        """Begin (in the background, or right now when not threaded)."""

        if self._threaded:
            threading.Thread(target=self._work, daemon=True).start()
        else:
            self._work()

    def _work(self) -> None:
        """Play through the game, adding a look for each position not analysed yet."""

        try:
            position = Position.from_fen(self._start)
            for ply in range(len(self._moves) + 1):
                # Position number ``ply`` is reached by playing move number
                # ``ply``; number 0 is the start, before any move.
                if ply:
                    position.push(self._moves[ply - 1])
                if ply < self._first:
                    continue
                look = None if self._stop.is_set() else self._look(position)
                # Stopped while thinking: that last answer was cut short, so drop it.
                if look is None or self._stop.is_set():
                    return
                self.looks.append(look)
        # As in BotWorker: an exception must not vanish with the thread.
        except Exception as error:
            self.error = error
        finally:
            self._finished.set()

    def _look(self, position: Position) -> Look:
        """Judge one position, from white's point of view.

        A finished position needs no engine: a mate is as good as a score can be for
        the winner, and a draw is 0. Engines score for the side to move, so their
        answer is multiplied by that side to turn it into white's view.
        """

        outcome = position.outcome()
        if outcome is not None:
            return Look(MATE * (outcome.winner or 0), None)
        # Stockfish first. If it is missing, fails, or gives no score, our own
        # engine judges this position.
        thought = None
        if self._stockfish is not None and not self._stockfish.broken:
            try:
                thought = self._stockfish.analyse(position, REVIEW_MOVETIME_MS)
            except UciError as error:
                self.error = error
        if thought is None or thought.score is None:
            thought = engine.judge(position, engine.MAX_PLY, REVIEW_NODES, self._stop)
        assert thought.score is not None
        return Look(thought.score * position.side, move_to_uci(thought.move))

    @property
    def done(self) -> bool:
        """True once the worker has finished, was stopped, or failed."""

        return self._finished.is_set()

    def stop(self) -> None:
        """Ask the worker to finish after the position it is looking at."""

        self._stop.set()

    def wait(self, timeout: float) -> None:
        """Block until the worker is done or ``timeout`` seconds pass (tests only; the window polls)."""

        self._finished.wait(timeout)


class Review:
    """A finished game being stepped through.

    ``ply`` counts the moves shown so far (0 is the starting position), and
    ``position`` is the board after them. The record itself is never changed.
    """

    def __init__(self, record: GameRecord) -> None:
        """Open ``record`` at its starting position."""

        self.record = record
        self.moves = record.game.moves
        self.position = Position.from_fen(record.game.start_fen)
        self.ply = 0
        # Which moves came straight from the opening book: known theory is never called a mistake.
        self.book: set[int] = set()
        for ply, move in enumerate(self.moves, start=1):
            if move in openings.book_moves(self.position):
                self.book.add(ply)
            self.position.push(move)
        self.go(0)

    @property
    def last_move(self) -> int | None:
        """The move that led to the position shown, or None at the start."""

        return self.position.last_move

    def go(self, ply: int) -> None:
        """Show the position after ``ply`` moves (numbers past either end stop there)."""

        self.ply = max(0, min(len(self.moves), ply))
        # Walk there move by move. Only one of these loops ever runs.
        while self.position.move_count < self.ply:
            self.position.push(self.moves[self.position.move_count])
        while self.position.move_count > self.ply:
            self.position.pop()

    # ------------------------------------------------------------- verdicts
    def mover(self, ply: int) -> int:
        """Return the colour that played move number ``ply`` (counting from 1)."""

        first = BLACK if self.record.game.start_fen.split()[1] == "b" else WHITE
        return first if ply % 2 else -first

    def look(self, ply: int) -> Look | None:
        """Return the analysis of the position after ``ply`` moves, or None if it has not been reached yet."""

        looks = self.record.looks
        return looks[ply] if ply < len(looks) else None

    def is_best(self, ply: int) -> bool:
        """Return True when move ``ply`` is the very move the analysis would have played."""

        before = self.look(ply - 1)
        return before is not None and before.best == move_to_uci(self.moves[ply - 1])

    def verdict(self, ply: int) -> str | None:
        """Return what to call move ``ply``, or None if it was fine, from the book, or is not analysed yet."""

        before, after = self.look(ply - 1), self.look(ply)
        if before is None or after is None or ply in self.book or self.is_best(ply):
            return None
        return verdict(before.score, after.score, self.mover(ply))

    def better(self, ply: int) -> tuple[int, str] | None:
        """Return (move, notation) of what should have been played instead of a slip at ``ply``, else None."""

        before = self.look(ply - 1)
        if before is None or before.best is None or self.verdict(ply) is None:
            return None
        # Replay up to just before the slip; the better move belongs to that
        # position.
        position = Position.from_fen(self.record.game.start_fen)
        for move in self.moves[:ply - 1]:
            position.push(move)
        try:
            move = position.parse_uci(before.best)
        except ValueError:  # a hand-edited file: not a legal move here
            return None
        return move, position.san(move)

    def counts(self, colour: int) -> dict[str, int]:
        """Return how many slips of each kind ``colour`` made, as far as the analysis has got."""

        found = [self.verdict(ply) for ply in range(1, len(self.moves) + 1) if self.mover(ply) == colour]
        return {kind: found.count(kind) for kind in VERDICTS}

    def next_slip(self, colour: int) -> int | None:
        """Return the next move after the one shown that was a mistake or blunder by ``colour``."""

        return next((ply for ply in range(self.ply + 1, len(self.moves) + 1)
                     if self.mover(ply) == colour and self.verdict(ply) in ("mistake", "blunder")), None)
