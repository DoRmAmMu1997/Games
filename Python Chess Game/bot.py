"""Run the bot's thinking on a background thread so the window stays smooth.

The search in ``engine.py`` can take a second or two. If the window waited for
it, the game would freeze. ``BotWorker`` instead thinks on its own copy of the
position in a background thread; the window checks ``done`` once per frame and
plays ``move`` when it is ready.

Levels 6-11 are played by Stockfish through one ``StockfishSession`` that
the whole app shares. If Stockfish is missing or fails, the worker plays our
own engine at full strength instead and reports the failure in ``error``.

Beginner note: a *thread* runs code alongside the main program. Two threads
must not change the same object at once, so the worker never touches the
real game: it gets a copy of the position, and only the window (the main
thread) ever plays the chosen move. The Stockfish session has a lock, so two
workers can never talk to the engine at the same time either.
"""

from __future__ import annotations

import random
import threading
from collections.abc import Sequence
from dataclasses import replace

import engine
import openings
from chess_rules import Position, move_to_uci
from engine import Thought
from settings import (
    DRAW_ACCEPT_BEHIND_CP,
    DRAW_ACCEPT_LEVEL_MOVE,
    DRAW_LEVEL_CP,
    DRAW_OFFER_MOVE,
    DRAW_OFFER_TURNS,
    FINAL_BOSS,
    FINAL_BOSS_LEVEL,
    JUDGE_NODES,
    LEVEL_COUNT,
    LEVELS,
    RESIGN_TURNS,
    Level,
)
from stockfish import UciEngine, UciError


def level_settings(number: int) -> Level:
    """Return the settings for level ``number`` (1 to ``FINAL_BOSS_LEVEL``)."""

    if 1 <= number <= LEVEL_COUNT:
        return LEVELS[number - 1]
    if number == FINAL_BOSS_LEVEL:
        return FINAL_BOSS
    raise ValueError(f"there is no level {number}")


def own_engine_version(level: Level) -> Level:
    """Return ``level`` as played by our own engine (Stockfish levels fall back to full strength)."""

    return level if level.stockfish_elo is None else replace(level, stockfish_elo=None)


def should_resign(scores: Sequence[int | None], limit: int) -> bool:
    """Return True when the bot has been ``limit`` centipawns behind for its last ``RESIGN_TURNS`` scored turns.

    ``scores`` are the bot's own opinions of its position, oldest first. A
    turn without a score (a book or forced move) is skipped. One bad score is
    not enough: a weak search can be wrong once, and a player who resigns
    because of a single misread would be giving games away.
    """

    recent = _latest(scores, RESIGN_TURNS)
    return len(recent) == RESIGN_TURNS and all(score <= -limit for score in recent)


def accepts_draw(score: int | None, fullmove: int) -> bool:
    """Return True when the bot, scoring its position ``score``, takes a draw offered on move ``fullmove``."""

    if score is None:
        return False
    return score <= -DRAW_ACCEPT_BEHIND_CP or (fullmove >= DRAW_ACCEPT_LEVEL_MOVE and score <= DRAW_LEVEL_CP)


def should_offer_draw(scores: Sequence[int | None], fullmove: int) -> bool:
    """Return True when nothing has been happening for a while, late in the game (``scores`` as above)."""

    recent = _latest(scores, DRAW_OFFER_TURNS)
    return (fullmove >= DRAW_OFFER_MOVE and len(recent) == DRAW_OFFER_TURNS
            and all(abs(score) <= DRAW_LEVEL_CP for score in recent))


def _latest(scores: Sequence[int | None], count: int) -> list[int]:
    """Return the last ``count`` real scores (fewer if there have not been that many yet)."""

    return [score for score in scores if score is not None][-count:]


class StockfishSession:
    """One Stockfish process shared by every game, started the first time it is needed.

    ``command`` is the program to run (the Stockfish path, or a fake engine in
    tests). After any failure the session is ``broken`` for good: the game
    then plays on with our own engine rather than retrying a sick engine on
    every move.
    """

    def __init__(self, command: list[str]) -> None:
        """Remember how to start the engine; nothing starts yet."""

        self._command = list(command)
        self._engine: UciEngine | None = None
        self._strength: int | None = 0  # the Elo limit last sent; None: no limit; 0: nothing sent yet
        self._lock = threading.Lock()
        self.broken = False

    def think(self, position: Position, level: Level) -> Thought:
        """Return Stockfish's move and score for ``position`` at ``level``'s Elo, raising UciError on any failure."""

        assert level.stockfish_elo is not None
        return self._ask(position, level.stockfish_elo, level.movetime_ms)

    def analyse(self, position: Position, movetime_ms: int) -> Thought:
        """Return the best move and the score at full strength (for reviews), raising UciError on any failure."""

        return self._ask(position, None, movetime_ms)

    def _ask(self, position: Position, elo: int | None, movetime_ms: int) -> Thought:
        """Ask for a move with Stockfish held to ``elo``, or unlimited when it is None."""

        # Only one thread may talk to the engine at a time: a second question
        # sent before the first answer arrives would mix up the replies.
        with self._lock:
            if self.broken:
                raise UciError("Stockfish is not available")
            try:
                # Start the engine on first use, so players who never pick
                # levels 6-11 never pay its start-up time.
                if self._engine is None:
                    self._engine = UciEngine(self._command)
                # Changing the strength is only needed when it differs from last time.
                if self._strength != elo:
                    self._engine.configure({"UCI_LimitStrength": "false"} if elo is None
                                           else {"UCI_LimitStrength": "true", "UCI_Elo": str(elo)})
                    self._strength = elo
                # Send the game's starting position plus every move played,
                # not just the current FEN: that way Stockfish knows the
                # history and can see repetitions coming.
                start = position.copy()
                while start.move_count:
                    start.pop()
                moves = [move_to_uci(move) for move in position.played_moves]
                # ``parse_uci`` turns its answer back into one of our moves,
                # raising ValueError if the engine suggested an illegal one.
                move, score = self._engine.think(start.fen(), moves, movetime_ms)
                return Thought(position.parse_uci(move), score)
            except (UciError, ValueError) as error:
                # Any failure retires the engine for good; the worker then
                # plays our own engine's move instead.
                self.broken = True
                self._shut_down()
                raise UciError(f"Stockfish failed: {error}") from error

    def close(self) -> None:
        """Stop the engine process, if it was started."""

        with self._lock:
            self._shut_down()

    def _shut_down(self) -> None:
        """Close the engine (the caller holds the lock)."""

        if self._engine is not None:
            self._engine.close()
            self._engine = None


class BotWorker:
    """Chooses one move for ``position`` at ``level``, on a thread unless ``threaded`` is False.

    ``seed`` makes the choice repeatable. ``stockfish`` is the shared session
    for levels that Stockfish plays (None when there is no Stockfish). After
    ``done`` turns True, ``move`` holds the move and ``score`` what the bot
    thinks of its position (see ``engine.Thought``). ``error`` holds an exception
    if something failed: thinking itself (then ``move`` is None and the
    window recovers), or Stockfish (then our engine still chose ``move``).

    With ``judging`` the worker is only asked for its opinion of ``position``
    (to answer a draw offer): it always calculates a ``score``, where a
    playing bot might use its book or skip thinking about a forced move.
    """

    def __init__(self, position: Position, level: Level, seed: int, *, threaded: bool = True,
                 stockfish: StockfishSession | None = None, judging: bool = False) -> None:
        """Prepare to think about a private copy of ``position``."""

        self._position = position.copy()
        self._level = level
        self._stockfish = stockfish
        self._rng = random.Random(seed)
        self._threaded = threaded
        self._judging = judging
        self._stop = threading.Event()
        self._finished = threading.Event()
        self.move: int | None = None
        self.score: int | None = None
        self.error: Exception | None = None

    def start(self) -> None:
        """Begin thinking (in the background, or right now when not threaded)."""

        if self._threaded:
            threading.Thread(target=self._think, daemon=True).start()
        else:
            self._think()

    def _think(self) -> None:
        """Choose the move; any error is kept for the window rather than lost with the thread."""

        try:
            level, session = self._level, self._stockfish
            # Levels 6-11 ask Stockfish first, when there is one that still works.
            if level.stockfish_elo is not None and session is not None and not session.broken:
                try:
                    self._keep(session.think(self._position, level))
                    return  # ``finally`` below still marks the worker as done
                except UciError as error:
                    self.error = error  # reported to the window; our engine steps in below
            # An opinion must be honest, so ``judge`` skips the level's noise
            # and blunders. The level still limits how deep it looks: a weak
            # bot misjudges a draw the way it misjudges a move.
            if self._judging:
                self._keep(engine.judge(self._position, level.depth, min(level.nodes, JUDGE_NODES), self._stop))
                return
            # Everything else (and any Stockfish failure) uses our own engine:
            # a book move early on, otherwise a search.
            self._keep(openings.bot_thought(self._position, own_engine_version(level), self._rng, self._stop))
        # Any failure is caught: an exception escaping a thread would be lost,
        # and the window would wait for a move forever.
        except Exception as error:
            self.error = error
        finally:
            self._finished.set()

    def _keep(self, thought: Thought) -> None:
        """Store the result where the window reads it."""

        self.move, self.score = thought.move, thought.score

    @property
    def done(self) -> bool:
        """True once thinking has finished (with a move or an error)."""

        return self._finished.is_set()

    def stop(self) -> None:
        """Ask the search to finish now with its best move so far."""

        self._stop.set()

    def wait(self, timeout: float) -> None:
        """Block until thinking finishes or ``timeout`` seconds pass (tests only; the window polls)."""

        self._finished.wait(timeout)
