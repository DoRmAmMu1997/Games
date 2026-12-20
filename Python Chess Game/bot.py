"""Run the bot's thinking on a background thread so the window stays smooth.

The search in ``engine.py`` can take a second or two. If the window waited for
it, the game would freeze. ``BotWorker`` instead thinks on its own copy of the
position in a background thread; the window checks ``done`` once per frame and
plays ``move`` when it is ready.

Beginner note: a *thread* runs code alongside the main program. Two threads
must not change the same object at once, so the worker never touches the
real game: it gets a copy of the position, and only the window (the main
thread) ever plays the chosen move.
"""

from __future__ import annotations

import random
import threading

import openings
from chess_rules import Position
from settings import FINAL_BOSS_FALLBACK, FINAL_BOSS_LEVEL, LEVEL_COUNT, LEVELS, Level


def level_settings(number: int) -> Level:
    """Return the settings for level ``number`` (1 to ``FINAL_BOSS_LEVEL``)."""

    if 1 <= number <= LEVEL_COUNT:
        return LEVELS[number - 1]
    if number == FINAL_BOSS_LEVEL:
        return FINAL_BOSS_FALLBACK
    raise ValueError(f"there is no level {number}")


class BotWorker:
    """Chooses one move for ``position`` at ``level``, on a thread unless ``threaded`` is False.

    ``seed`` makes the choice repeatable. After ``done`` turns True, ``move``
    holds the move, or ``error`` holds the exception if thinking failed (the
    window logs it and recovers instead of waiting forever).
    """

    def __init__(self, position: Position, level: Level, seed: int, *, threaded: bool = True) -> None:
        """Prepare to think about a private copy of ``position``."""

        self._position = position.copy()
        self._level = level
        self._rng = random.Random(seed)
        self._threaded = threaded
        self._stop = threading.Event()
        self._finished = threading.Event()
        self.move: int | None = None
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
            self.move = openings.pick_bot_move(self._position, self._level, self._rng, self._stop)
        # Any failure is caught: an exception escaping a thread would be lost,
        # and the window would wait for a move forever.
        except Exception as error:
            self.error = error
        finally:
            self._finished.set()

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
