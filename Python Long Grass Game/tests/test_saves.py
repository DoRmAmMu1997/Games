"""Save-file checks: a game comes back as it was, and a damaged save is refused.

``LongGrassGame.from_dict`` is the only door a save file comes through. It
raises ValueError for a value that no real game could have, and KeyError,
TypeError or AttributeError where something is missing or misshapen.
"""

from __future__ import annotations

import json
import random
import sys
import unittest
from collections.abc import Callable
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from table import finish_year, govern, make_game, new_game, set_house, sign, skip_to, to_action

from cards import BILLS
from game import LongGrassGame
from models import BuriedFile


def busy_game() -> LongGrassGame:
    """Return a game in its seventh year with something in every corner of its state."""

    # The seventh year, seat 3 to move, and seat 1 governs with a rival and a bloc.
    game = make_game()
    game.year = 6
    skip_to(game, 3)
    set_house(game, (150, 120, 90, 60), {"tdp": 40, "jdu": 30})
    govern(game, 1, {2: 3}, {"tdp": 2})
    # Three lobbies are signed, and one of them is upset.
    sign(game, 0, "kursi", "toll")
    sign(game, 2, "paperwork")
    game.players[0].lobbies[1].breaks = 1
    game.players[0].lobbies[1].upset_until = 7
    # What the players remember of this term.
    game.players[2].blamed = True
    game.players[3].campaigns = 2
    game.players[3].deals = 1
    # Two buried files, a friend, a poor country, and everything used up for this year.
    game.long_grass = [BuriedFile(0, 4, 2), BuriedFile(3, 9, 4)]
    game.goodwill["tdp"] = [0, 2, 1, 0]
    game.economy, game.assets = 3, 2
    game.motion_used = game.bill_used = game.snap_used = True
    for player, months in zip(game.players, (12, 48, 15, 7), strict=True):
        player.months = months
    return game


class RoundTripTests(unittest.TestCase):
    """Saving and loading changes nothing."""

    def test_a_game_survives_a_trip_through_json(self) -> None:
        """Everything saved is loaded again, and saving that gives the same file."""

        game = busy_game()
        text = json.dumps(game.to_dict())
        again = LongGrassGame.from_dict(json.loads(text))
        self.assertEqual(json.dumps(again.to_dict()), text)
        self.assertEqual(again.players, game.players)
        self.assertEqual(again.government, game.government)
        self.assertEqual(again.long_grass, game.long_grass)
        self.assertEqual((again.year, again.current, again.actor(), again.awaiting), (6, 3, 3, "pre_roll"))

    def test_the_rest_of_the_year_is_still_to_come(self) -> None:
        """Only the turns that were left are played before the year ends."""

        game = busy_game()
        skipped = game.turn_order().index(3)
        again = LongGrassGame.from_dict(game.to_dict())
        turns = 0
        while again.year == 6:
            to_action(again)
            again.save_money()
            turns += 1
        self.assertEqual(turns, 4 - skipped)

    def test_only_the_start_of_a_turn_can_be_saved(self) -> None:
        """In the middle of anything else the engine refuses."""

        with self.assertRaises(ValueError):
            new_game().to_dict()
        game = make_game()
        to_action(game)
        with self.assertRaises(ValueError):
            game.to_dict()

    def test_games_of_every_age_can_be_saved(self) -> None:
        """Every year of a quietly played game loads again."""

        game = make_game()
        for _ in range(14):
            again = LongGrassGame.from_dict(json.loads(json.dumps(game.to_dict())))
            self.assertEqual(again.to_dict(), game.to_dict())
            finish_year(game)

    def test_a_loaded_game_can_be_played_to_the_end(self) -> None:
        """Random legal moves lead to a finished game."""

        game = LongGrassGame.from_dict(busy_game().to_dict())
        game.rng.seed(3)
        rng = random.Random(3)
        while game.phase == "playing":
            name, arguments = rng.choice(game.options())
            self.assertTrue(getattr(game, name)(*arguments))
        self.assertEqual(game.year, 15)


class DamagedSaveTests(unittest.TestCase):
    """Anything a real game could not have written is refused."""

    def test_damaged_saves_are_refused(self) -> None:
        """Each entry spoils a good save in one way."""

        def player(change: dict) -> Callable[[dict], object]:
            """Spoil seat 0."""

            return lambda save: save["players"][0].update(change)

        # What is wrong with the save, and a small function that does it.
        # Beginner note: a ``lambda`` is a function without a name, written in
        # one line.
        damage: dict[str, Callable[[dict], object]] = {
            "unknown version": lambda save: save.update(version=99),
            "a missing player": lambda save: save["players"].pop(),
            "an unknown party": player({"party": "monster raving"}),
            "a party twice": player({"party": "inc"}),
            "a name that no screen can show": player({"name": "A\0B"}),
            "a name without an end": player({"name": "x" * 10_000}),
            "a name that is not text": player({"name": 7}),
            "too much support": lambda save: save["players"][0]["support"].update(north=21),
            "a missing region": lambda save: save["players"][0]["support"].pop("north"),
            "negative funds": player({"funds": -1}),
            "negative months": player({"months": -12}),
            "a token off the board": player({"position": 28}),
            "too many recounts": player({"recounts": 3}),
            "seats that do not fill the House": player({"seats": 151}),
            "negative seats": lambda save: (save["players"][0].update(seats=-1),
                                            save["players"][1].update(seats=271)),
            "an unknown bloc": lambda save: save["bloc_seats"].update(xyz=0),
            "a lobby signed twice": lambda save: save["market"].append("kursi"),
            "a missing lobby": lambda save: save["market"].pop(),
            "four lobbies for one party": lambda save: save["players"][0]["lobbies"].extend(
                {"key": save["market"].pop(), "breaks": 0, "upset_until": -1, "since_term": 0} for _ in range(2)),
            "a year after the end": lambda save: save.update(year=15),
            "a negative year": lambda save: save.update(year=-1),
            "a fifth seat to move": lambda save: save.update(current=4),
            "an economy off the scale": lambda save: save.update(economy=11),
            "more assets than there are": lambda save: save.update(assets=5),
            "goodwill off the scale": lambda save: save["goodwill"].update(tdp=[0, 4, 0, 0]),
            "goodwill for three": lambda save: save["goodwill"].update(tdp=[0, 0, 0]),
            "a PM who is nobody": lambda save: save["government"].update(pm=4),
            "the PM as a partner": lambda save: save["government"].update(partners={"1": 3}),
            "more posts than a cabinet has": lambda save: save["government"].update(partners={"2": 30}),
            "a partner without a post": lambda save: save["government"].update(partners={"2": 0}),
            "an unknown bloc in office": lambda save: save["government"].update(blocs={"xyz": 1}),
            "a past PM who is nobody": lambda save: save.update(past_pms=[7]),
            "an unknown bill": lambda save: save.update(order_paper=[0, 1, 99]),
            "two bills on the order paper": lambda save: save.update(order_paper=[0, 1]),
            "the same bill twice": lambda save: save.update(order_paper=[0, 1, 1]),
            "a sale with nothing left to sell": lambda save: save.update(
                assets=0, order_paper=[number for number, bill in enumerate(BILLS) if bill.kind == "sell_off"][:3]),
            "a card that does not exist": lambda save: save["decks"].update(scandal=[500]),
            "a buried file without an owner": lambda save: save["long_grass"][0].update(owner=9),
            "a buried file without a card": lambda save: save["long_grass"][0].update(card=-1),
            "a file too bad to be true": lambda save: save["long_grass"][0].update(severity=5),
            "no government": lambda save: save.update(government=None),
            "text where a number belongs": lambda save: save.update(year="soon"),
        }
        for name, spoil in damage.items():
            with self.subTest(name):
                # A fresh and perfectly good save for each of them, as it would come from a file.
                save = json.loads(json.dumps(busy_game().to_dict()))
                spoil(save)
                with self.assertRaises((ValueError, KeyError, TypeError)):
                    LongGrassGame.from_dict(save)

    def test_the_reason_can_always_be_written_to_the_log(self) -> None:
        """Half a character, which JSON can spell but no file can hold, must not end up in the message as it is."""

        save = busy_game().to_dict()
        save["version"] = json.loads('"\\ud800"')
        with self.assertRaises(ValueError) as caught:
            LongGrassGame.from_dict(save)
        self.assertTrue(str(caught.exception).encode("utf-8"))


if __name__ == "__main__":
    unittest.main()
