"""Helpers for setting up a table in tests: a game, a House, a government, loaded dice.

This is not a test module. Every engine test starts from ``make_game`` and then
puts the few facts it is about in place, so each test shows exactly what its
rule depends on. A typical test reads like this::

    game = make_game()                          # seat 0 may roll, all is quiet
    set_house(game, (150, 120, 90, 60))         # who has how many seats
    govern(game, 0)                             # seat 0 is prime minister
    to_action(game)                             # skip the dice
    game.campaign("south")                      # do the thing
    self.assertEqual(...)                       # and look at what happened

Beginner note: the lines about ``sys.path`` below let the tests find the game's
own files, which are one folder up. Every test file begins with them.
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
from cards import BILLS
from game import LongGrassGame
from models import Government, LobbyDeal

# The four parties of most tests. Which ones they are hardly ever matters.
PARTY_KEYS = ("bjp", "inc", "aap", "tmc")

# What `settle` answers in each state it may have to pass through. A lobby is
# picked separately, because the answer depends on the deal.
QUIET_ANSWERS = {
    "scandal": ("respond_scandal", ("admit",)),
    "recount": ("accept_result", ()),
    "formation": ("pass_formation", ()),
    "invitation": ("answer_invitation", (False,)),
}


class QuietGame(LongGrassGame):
    """A game in a country without newspapers: no scandal leaks at the start of a year.

    Otherwise a random scandal would interrupt tests that are about something
    else.
    """

    def _step_leak(self) -> bool:
        """Report nothing."""

        return False


class LoadedDice(random.Random):
    """A random generator whose next dice are chosen by the test.

    Only ``randint(1, 6)`` is loaded; once the script runs out, and for every
    other kind of luck, it behaves like an ordinary seeded generator.

    Beginner note: it is a *subclass* of ``random.Random``. It inherits
    everything and replaces a single method, so the engine cannot tell the
    difference.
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
    """Make the game's next six-sided dice show ``rolls``.

    Two equal dice are handy in tests: the token moves at once, and nobody has
    to choose between them.
    """

    game.rng = LoadedDice(1, rolls)


def new_game(humans: Iterable[int] = (0,), seed: int = 5, parties: tuple[str, ...] = PARTY_KEYS,
             press: bool = True) -> LongGrassGame:
    """Return a game that has only just been dealt. Without the ``press`` nothing leaks by itself."""

    chosen = set(humans)
    table = [(f"P{seat + 1}", seat in chosen, party) for seat, party in enumerate(parties)]
    return LongGrassGame(table, seed) if press else QuietGame(table, seed)


def new_house(seed: int = 5) -> LongGrassGame:
    """Return a game whose opening election has just been counted: every player has signed a lobby."""

    game = new_game(seed=seed)
    while game.awaiting == "draft":
        game.pick_lobby(game.deals[game.actor()][0])
    return game


def settle(game: LongGrassGame) -> None:
    """Answer everything quietly until somebody may roll the dice."""

    settle_until(game, "pre_roll")


def settle_until(game: LongGrassGame, state: str) -> None:
    """Answer everything quietly until the game waits for ``state``.

    Nobody forms a coalition, so the largest party ends up governing alone.
    """

    while game.awaiting != state:
        if game.awaiting == "draft":
            game.pick_lobby(game.deals[game.actor()][0])
            continue
        name, arguments = QUIET_ANSWERS[game.awaiting]
        getattr(game, name)(*arguments)


def make_game(humans: Iterable[int] = (0,), seed: int = 5, parties: tuple[str, ...] = PARTY_KEYS) -> LongGrassGame:
    """Return a quiet game in its first year, waiting for seat 0 to roll, in which nobody has a lobby.

    The largest party of the opening election governs alone. Tests that care
    use ``set_house`` and ``govern`` afterwards.
    """

    game = new_game(humans, seed, parties, press=False)
    settle(game)
    # Give every lobby back, so that no perk or promise can interfere.
    for player in game.players:
        game.market += [deal.key for deal in player.lobbies]
        player.lobbies = []
    return game


def set_house(game: LongGrassGame, seats: Iterable[int], blocs: Mapping[str, int] | None = None) -> None:
    """Give the four players and the named blocs their seats; the Independents hold the rest."""

    for player, count in zip(game.players, seats, strict=True):
        player.seats = count
    game.bloc_seats = dict.fromkeys(BLOCS, 0) | dict(blocs or {})
    # The House must always have 543 members, so somebody has to take what is left.
    game.bloc_seats["ind"] += TOTAL_SEATS - sum(game.house().values())


def govern(game: LongGrassGame, pm: int, partners: Mapping[int, int] | None = None,
           blocs: Mapping[str, int] | None = None) -> None:
    """Put a government in place without any negotiating."""

    game.government = Government(pm, dict(partners or {}), dict(blocs or {}))
    game.past_pms.append(pm)


def skip_to(game: LongGrassGame, seat: int) -> None:
    """Make it ``seat``'s turn, waiting to roll, without playing the turns before it.

    ``_advance`` drops the step that the game is waiting in and goes on with
    the next one.
    """

    while (game.awaiting, game.current) != ("pre_roll", seat):
        game._advance()


def sign(game: LongGrassGame, seat: int, *keys: str) -> None:
    """Sign lobbies for a player, taking them from wherever they are now."""

    for key in keys:
        for player in game.players:
            player.lobbies = [deal for deal in player.lobbies if deal.key != key]
        game.market = [other for other in game.market if other != key]
        game.players[seat].lobbies.append(LobbyDeal(key))


def break_scandal(game: LongGrassGame, seat: int, severity: int = 1, dug_up: bool = False) -> None:
    """Confront a player with a scandal of exactly this severity."""

    game.agenda.insert(0, ("scandal", seat, 0, severity, dug_up))
    game._advance()


def table_bill(game: LongGrassGame, kind: str, title: str | None = None) -> int:
    """Put a bill of this kind (or this very one) first on the order paper; return its number in ``BILLS``."""

    number = next(index for index, bill in enumerate(BILLS) if bill.kind == kind and title in (None, bill.title))
    game.order_paper = [number, *(other for other in game.order_paper if other != number)][:len(game.order_paper)]
    return number


def vote(game: LongGrassGame, **votes: str) -> None:
    """Cast the named seats' votes ("p2" is seat 2) in whatever order they are asked."""

    while game.awaiting == "vote":
        game.cast_vote(votes[f"p{game.actor()}"])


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
