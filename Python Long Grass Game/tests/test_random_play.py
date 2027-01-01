"""Random legal play: whatever the players do, the game goes on and its books balance.

The players choose blindly from ``options()``. Over many seeds that reaches
states no hand-written test thinks of, such as a snap election that digs up a
file during a round of invitations.
"""

from __future__ import annotations

import random
import sys
import unittest
from collections import Counter
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from table import new_game

import settings
from board_data import PARTIES, REGION_KEYS, SPACES, TOTAL_SEATS
from game import LongGrassGame
from lobbies import LOBBIES

GAMES = 60
# Random play takes about 310 decisions a game; one that needs ten times as many is stuck.
PATIENCE = 4000


class RandomPlayTests(unittest.TestCase):
    """Many whole games, checked after every single decision."""

    seen: Counter[str]
    events: Counter[str]

    @classmethod
    def setUpClass(cls) -> None:
        """Count the states and events that turn up over all games."""

        cls.seen, cls.events = Counter(), Counter()

    def check(self, game: LongGrassGame) -> None:
        """Assert everything that must be true at any moment."""

        # Before the first election the House is empty; after it nobody can gain or lose a chair.
        self.assertEqual(sum(game.house().values()), TOTAL_SEATS if game.election_count else 0)
        self.assertGreaterEqual(min(game.house().values()), 0)
        self.assertTrue(0 <= game.economy <= settings.MAX_ECONOMY and 0 <= game.assets <= settings.PUBLIC_ASSETS)
        # Every lobby is in exactly one place: signed, on offer, or in a hand
        # that has yet to be picked from.
        held = [deal.key for player in game.players for deal in player.lobbies]
        undealt = [key for seat, deal in enumerate(game.deals) for key in deal
                   if game.awaiting == "draft" and seat >= game.actor()]
        self.assertEqual(sorted([*held, *game.market, *undealt]), sorted(LOBBIES))
        # No debts, no token off the board, no fourth lobby, no support beyond the scale.
        for player in game.players:
            self.assertGreaterEqual(player.funds, 0)
            self.assertTrue(0 <= player.position < len(SPACES))
            self.assertLessEqual(len(player.lobbies), settings.MAX_LOBBIES)
            self.assertTrue(all(0 <= player.support[key] <= settings.MAX_SUPPORT for key in REGION_KEYS))
        for file in game.long_grass:
            self.assertTrue(1 <= file.severity <= settings.MAX_SEVERITY)
        # The PM's party always keeps a post.
        if game.government is not None:
            self.assertGreaterEqual(game.posts_of(game.government.pm), 1)

    def test_every_game_ends_and_the_books_always_balance(self) -> None:
        """Sixty games of blind choices, each with its own parties and seed."""

        for seed in range(GAMES):
            rng = random.Random(seed)
            game = new_game(seed=seed, parties=tuple(rng.sample(list(PARTIES), 4)))
            decisions = 0
            while game.phase == "playing":
                self.seen[game.awaiting] += 1
                # Whatever the engine offers it must also accept.
                choices = game.options()
                self.assertTrue(choices, f"seed {seed} is stuck in {game.awaiting}")
                name, arguments = rng.choice(choices)
                self.assertTrue(getattr(game, name)(*arguments), f"seed {seed}: {name}{arguments} was refused")
                self.check(game)
                self.events.update(game.drain_events())
                decisions += 1
                self.assertLess(decisions, PATIENCE, f"seed {seed} does not end")
            # Somebody was PM in every single year.
            self.assertEqual(game.year, settings.TOTAL_YEARS)
            self.assertGreaterEqual(sum(player.months for player in game.players),
                                    settings.TOTAL_YEARS * settings.MONTHS_PM)
        # All sixty games together have been in every state. A state that is
        # missing here could never happen, or could not be tested like this.
        states = {"draft", "recount", "formation", "invitation", "pre_roll", "choose_die", "rally", "scandal",
                  "debate_invite", "debate", "lobby", "session", "inquiry", "resort", "action", "vote"}
        self.assertEqual(set(self.seen), states, "every state is reached by ordinary play")


if __name__ == "__main__":
    unittest.main()
