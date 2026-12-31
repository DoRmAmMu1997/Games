"""Helpers for setting up a table in tests: a game, a House, a government, loaded dice.

This is not a test module. Every engine test starts from ``make_game`` and
then puts the few facts it is about in place, so each test shows exactly what
its rule depends on.
"""

from __future__ import annotations

import random
import sys
from collections.abc import Iterable, Mapping
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from board_data import BLOCS, TOTAL_SEATS
from game import LongGrassGame
from models import Government

PARTY_KEYS = ("bjp", "inc", "aap", "tmc")

# What `settle` answers in each state it may have to pass through.
QUIET_ANSWERS = {
    "recount": ("accept_result", ()),
    "formation": ("pass_formation", ()),
    "invitation": ("answer_invitation", (False,)),
}


class LoadedDice(random.Random):
    """A random generator whose next dice are chosen by the test.

    Only ``randint(1, 6)`` is loaded; once the script runs out, and for every
    other kind of luck, it behaves like an ordinary seeded generator.
    """

    def __init__(self, seed: int, rolls: Iterable[int] = ()) -> None:
        """Remember the dice to hand out first."""

        super().__init__(seed)
        self.rolls = list(rolls)

    def randint(self, a: int, b: int) -> int:
        """Return the next loaded die, or an ordinary random number."""

        if self.rolls and (a, b) == (1, 6):
            return self.rolls.pop(0)
        return super().randint(a, b)


def load_dice(game: LongGrassGame, *rolls: int) -> None:
    """Make the game's next six-sided dice show ``rolls``."""

    game.rng = LoadedDice(1, rolls)


def new_game(humans: Iterable[int] = (0,), seed: int = 5, parties: tuple[str, ...] = PARTY_KEYS) -> LongGrassGame:
    """Return a game that has only just been dealt."""

    chosen = set(humans)
    return LongGrassGame([(f"P{seat + 1}", seat in chosen, party) for seat, party in enumerate(parties)], seed=seed)


def settle(game: LongGrassGame) -> None:
    """Answer everything quietly until somebody may roll the dice.

    Nobody forms a coalition, so the largest party ends up governing alone.
    """

    while game.awaiting != "pre_roll":
        name, arguments = QUIET_ANSWERS[game.awaiting]
        getattr(game, name)(*arguments)


def make_game(humans: Iterable[int] = (0,), seed: int = 5, parties: tuple[str, ...] = PARTY_KEYS) -> LongGrassGame:
    """Return a game in its first year, waiting for seat 0 to roll."""

    game = new_game(humans, seed, parties)
    settle(game)
    return game


def set_house(game: LongGrassGame, seats: Iterable[int], blocs: Mapping[str, int] | None = None) -> None:
    """Give the four players and the named blocs their seats; the Independents hold the rest."""

    for player, count in zip(game.players, seats, strict=True):
        player.seats = count
    game.bloc_seats = dict.fromkeys(BLOCS, 0) | dict(blocs or {})
    game.bloc_seats["ind"] += TOTAL_SEATS - sum(game.house().values())


def govern(game: LongGrassGame, pm: int, partners: Mapping[int, int] | None = None,
           blocs: Mapping[str, int] | None = None) -> None:
    """Put a government in place without any negotiating."""

    game.government = Government(pm, dict(partners or {}), dict(blocs or {}))
    game.past_pms.append(pm)


def skip_to(game: LongGrassGame, seat: int) -> None:
    """Make it ``seat``'s turn, waiting to roll, without playing the turns before it."""

    while (game.awaiting, game.current) != ("pre_roll", seat):
        game._advance()


def to_action(game: LongGrassGame, position: int = 0) -> None:
    """Skip the current player's dice and landing: they stand on ``position`` and may now act."""

    game.players[game.current].position = position
    game.agenda.insert(0, ("action",))
    game._advance()


def finish_year(game: LongGrassGame) -> None:
    """Let everybody left in this year's order save money until the next year has begun."""

    year = game.year
    while game.year == year and game.phase == "playing":
        if game.awaiting == "pre_roll":
            to_action(game, game.players[game.current].position)
        elif game.awaiting == "action":
            game.save_money()
        else:
            settle(game)
    if game.phase == "playing":
        settle(game)
