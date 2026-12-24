"""Measure the bot's playing strength (a development tool; the game never imports it).

Run it from this folder, for example::

    python calibrate.py --level 5 --stockfish-elo 1360 --games 40
    python calibrate.py --ladder --games 40

The first plays one of our engine's levels (1-5) against Stockfish limited to
a given Elo (``UCI_LimitStrength``, thinking as long as at levels 6-10).
Stockfish 16's limit goes down to 1320, and Level 6 is Stockfish at 1360, so
those games anchor Level 5 just below Level 6. The second plays each of our
levels against the next one up, which measures the gaps all the way down to
Level 1. (Levels 6-10 are Stockfish itself, so their labels need no
measuring.) Colours alternate, and every game has its own seed, so a run is
repeatable.

Run the Stockfish matches on an otherwise idle computer. Stockfish thinks for
a fixed time per move, so anything else using the processor (another match,
a build, a test run) makes it search less and play weaker, and our level then
looks stronger than it is. The ladder is not affected: both sides there are
limited by positions searched, not by time.

Beginner note: if a player scores a fraction ``s`` of the points against an
opponent, their rating difference is about ``-400 * log10(1 / s - 1)``. A 64%
score is roughly +100 Elo, 76% roughly +200. A few dozen games still leave an
error of +/-60 Elo or so, which is why the in-game labels say "about".
"""

from __future__ import annotations

import argparse
import math
import random
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Protocol

import openings
from chess_rules import START_FEN, WHITE, Position, move_to_uci
from settings import CALIBRATION_MAX_PLIES, LEVELS, STOCKFISH_MOVETIME_MS, Level
from stockfish import UciEngine, find_stockfish


class Player(Protocol):
    """Anything that can choose a move for the side to move.

    Beginner note: a ``Protocol`` describes what an object must be able to do.
    ``BotPlayer`` and ``StockfishPlayer`` never mention this class, yet both fit
    it because both have a matching ``move`` method. ("Duck typing", with the
    type checker watching.)
    """

    def move(self, position: Position, rng: random.Random) -> int:
        """Return a legal move for ``position``."""
        ...


class BotPlayer:
    """Our bot at one level (with its opening book)."""

    def __init__(self, level: Level) -> None:
        """Remember the level to play at."""

        self.level = level

    def move(self, position: Position, rng: random.Random) -> int:
        """Choose a move the way the game does."""

        return openings.pick_bot_move(position, self.level, rng)


class StockfishPlayer:
    """Stockfish limited to roughly ``elo`` strength."""

    def __init__(self, engine: UciEngine, elo: int) -> None:
        """Configure an already-started engine to play at ``elo``."""

        self.engine = engine
        engine.configure({"UCI_LimitStrength": "true", "UCI_Elo": str(elo)})
        engine.new_game()

    def move(self, position: Position, rng: random.Random) -> int:
        """Ask Stockfish for its move (``rng`` is unused: Stockfish has its own)."""

        reply = self.engine.best_move(START_FEN, [move_to_uci(move) for move in position.played_moves],
                                      STOCKFISH_MOVETIME_MS)
        return position.parse_uci(reply)


def play_game(white: Player, black: Player, rng: random.Random, max_plies: int = CALIBRATION_MAX_PLIES) -> float:
    """Play one game from the start and return white's score (1, 0.5 or 0).

    A game still going after ``max_plies`` half-moves is scored as a draw.
    """

    position = Position.start()
    for _ply in range(max_plies):
        outcome = position.outcome()
        if outcome is not None:
            # A win is 1 point, a draw half a point, a loss 0 (white's view).
            return 0.5 if outcome.winner is None else (1.0 if outcome.winner == WHITE else 0.0)
        player = white if position.side == WHITE else black
        position.push(player.move(position, rng))
    # The move limit was reached; the last move may still have ended the game.
    outcome = position.outcome()
    if outcome is not None and outcome.winner is not None:
        return 1.0 if outcome.winner == WHITE else 0.0
    return 0.5


def elo_difference(score: float) -> float:
    """Return the rating difference implied by scoring ``score`` (0 to 1) of the points.

    Positive means stronger than the opponent. The formula is in the module
    docstring. A perfect score would give infinity, so the score is held between
    1% and 99% (about 800 points either way).
    """

    score = min(max(score, 0.01), 0.99)
    return -400.0 * math.log10(1.0 / score - 1.0)


def run_match(make_a: Callable[[], Player], make_b: Callable[[], Player], games: int, seed: int) -> float:
    """Play ``games`` games between A and B, alternating colours, and return A's score fraction."""

    total = 0.0
    for game in range(games):
        # A seed of its own for every game. The large multiplier keeps two runs
        # with neighbouring seeds from playing the same games.
        rng = random.Random(seed * 10_007 + game)
        a, b = make_a(), make_b()
        if game % 2 == 0:
            total += play_game(a, b, rng)
        else:
            # A has black here, and ``play_game`` reports white's score.
            total += 1.0 - play_game(b, a, rng)
    return total / games


# ---------------------------------------------------------------- parallel jobs
# Beginner note: a process pool hands each job to a separate Python process, so
# several games run at once on different processor cores. A job has to be sent
# to that process, which is why it is a plain tuple and why the two worker
# functions live at the top level of the module.
def _level_vs_level(job: tuple[int, int, int]) -> float:
    """Worker: play one game between two levels; returns the first level's score."""

    first, second, seed = job
    a, b = BotPlayer(LEVELS[first - 1]), BotPlayer(LEVELS[second - 1])
    # Even seeds give the first level white and odd ones black, so consecutive
    # seeds alternate the colours.
    rng = random.Random(seed)
    return play_game(a, b, rng) if seed % 2 == 0 else 1.0 - play_game(b, a, rng)


def _level_vs_stockfish(job: tuple[int, int, int, str]) -> float:
    """Worker: play one game between a level and Stockfish at an Elo; returns the level's score."""

    level, elo, seed, path = job
    with UciEngine([path]) as engine:
        bot, fish = BotPlayer(LEVELS[level - 1]), StockfishPlayer(engine, elo)
        rng = random.Random(seed)
        return play_game(bot, fish, rng) if seed % 2 == 0 else 1.0 - play_game(fish, bot, rng)


def _report(label: str, scores: list[float]) -> None:
    """Print a match result with its implied Elo difference."""

    score = sum(scores) / len(scores)
    print(f"{label}: {sum(scores):.1f}/{len(scores)} = {score:.0%}, Elo difference {elo_difference(score):+.0f}",
          flush=True)


def main(argv: list[str] | None = None) -> None:
    """Parse the command line and run the requested matches.

    ``argv`` is the list of arguments (the real command line when None), so the
    tests can call this directly. ``--ladder`` and the Stockfish match can be
    asked for together.
    """

    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--level", type=int, help="level to test against Stockfish")
    parser.add_argument("--stockfish-elo", type=int, help="Stockfish UCI_Elo (1320 or more)")
    parser.add_argument("--ladder", action="store_true", help="play each level against the next one")
    parser.add_argument("--games", type=int, default=24)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args(argv)
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        if args.ladder:
            # Levels without a Stockfish rating are the ones our engine plays.
            own = [level.number for level in LEVELS if level.stockfish_elo is None]
            for level in own[:-1]:
                # One job per game. ``--seed 2`` starts at 2000, so runs with
                # different seeds never repeat a game (up to 1000 games per
                # match).
                jobs = [(level, level + 1, args.seed * 1_000 + game) for game in range(args.games)]
                _report(f"Level {level} vs Level {level + 1}", list(pool.map(_level_vs_level, jobs)))
        if args.level and args.stockfish_elo:
            path = find_stockfish(Path(__file__).resolve().parent)
            if path is None:
                raise SystemExit("no Stockfish found")
            jobs4 = [(args.level, args.stockfish_elo, args.seed * 1_000 + game, path) for game in range(args.games)]
            _report(f"Level {args.level} vs Stockfish {args.stockfish_elo}", list(pool.map(_level_vs_stockfish, jobs4)))


if __name__ == "__main__":
    main()
