"""Engine checks for scandals, the long grass and the Inquiry Committee."""

from __future__ import annotations

import sys
import unittest
from collections import Counter
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from table import (
    break_scandal,
    finish_year,
    govern,
    load_dice,
    make_game,
    new_game,
    set_house,
    settle,
    settle_until,
    sign,
    skip_to,
    to_action,
)

import settings
from cards import SCANDALS
from game import LongGrassGame
from models import BuriedFile


def support(game: LongGrassGame, seat: int = 0) -> int:
    """Return a player's support added up over all regions."""

    return sum(game.players[seat].support.values())


class ResponseTests(unittest.TestCase):
    """The four answers to a scandal."""

    def ready(self, severity: int = 1, dug_up: bool = False) -> LongGrassGame:
        """Return a game in which seat 0, in opposition, faces a scandal."""

        game = make_game()
        govern(game, 1)
        break_scandal(game, 0, severity, dug_up)
        return game

    def test_a_scandal_space_draws_a_card(self) -> None:
        """The card's own severity, for the player who landed there."""

        game = make_game()
        game.players[0].position = 4
        load_dice(game, 1, 1)
        game.roll()
        assert game.scandal is not None
        self.assertEqual((game.awaiting, game.actor(), game.scandal.owner), ("scandal", 0, 0))
        self.assertEqual(game.scandal.severity, SCANDALS[game.scandal.card].severity)
        self.assertFalse(game.scandal.dug_up)

    def test_admitting_costs_support_and_closes_the_matter(self) -> None:
        """Two points for each step of severity."""

        for severity in (1, 3):
            with self.subTest(severity=severity):
                game = self.ready(severity)
                before = support(game)
                self.assertTrue(game.respond_scandal("admit"))
                self.assertEqual(support(game), before - severity * settings.SCANDAL_LOSS)
                self.assertIsNone(game.scandal)
                self.assertNotEqual(game.awaiting, "scandal")

    def test_a_denial_that_works_costs_nothing(self) -> None:
        """The die must show at least the severity plus three, so even a small denial is an even bet."""

        game = self.ready(2)
        self.assertEqual(game.deny_needs(), 5)
        before = support(game)
        load_dice(game, 5)
        game.respond_scandal("deny")
        self.assertIsNone(game.scandal)
        self.assertEqual(support(game), before)

    def test_a_denial_that_fails_makes_it_worse(self) -> None:
        """One step more severe, and the player has to answer again."""

        game = self.ready(2)
        load_dice(game, 3)
        game.respond_scandal("deny")
        assert game.scandal is not None
        self.assertEqual((game.scandal.severity, game.awaiting, game.actor()), (3, "scandal", 0))

    def test_the_worst_scandals_cannot_be_denied(self) -> None:
        """At severity 4 nobody would believe it."""

        game = self.ready(3)
        load_dice(game, 1)
        game.respond_scandal("deny")
        assert game.scandal is not None
        self.assertEqual(game.scandal.severity, settings.MAX_SEVERITY)
        self.assertNotIn("deny", game.scandal_choices())
        self.assertFalse(game.respond_scandal("deny"))

    def test_blaming_a_predecessor_shares_the_damage(self) -> None:
        """Both lose half. It needs somebody else who governed earlier and is now out of office."""

        game = make_game()
        game.past_pms = [2]
        govern(game, 0)
        break_scandal(game, 0, 3)
        self.assertEqual(game.predecessor(0), 2)
        mine, theirs = support(game), support(game, 2)
        self.assertTrue(game.respond_scandal("blame"))
        self.assertEqual((mine - support(game), theirs - support(game, 2)), (3, 3))
        self.assertIsNone(game.scandal)

    def test_blame_needs_office_a_predecessor_and_works_once_a_term(self) -> None:
        """The opposition has nobody to blame, nor does the first government; and not twice in a term."""

        # In opposition.
        self.assertNotIn("blame", self.ready().scandal_choices())
        # The first government there has ever been.
        first = make_game()
        first.past_pms = []
        govern(first, 0)
        break_scandal(first, 0)
        self.assertNotIn("blame", first.scandal_choices())
        # The predecessor sits in the same government now.
        partner = make_game()
        partner.past_pms = [2]
        govern(partner, 0, {2: 3})
        break_scandal(partner, 0)
        self.assertNotIn("blame", partner.scandal_choices())
        # It works once, and not a second time.
        again = make_game()
        again.past_pms = [2]
        govern(again, 0)
        break_scandal(again, 0)
        again.respond_scandal("blame")
        break_scandal(again, 0)
        self.assertNotIn("blame", again.scandal_choices())

    def test_a_partner_may_blame_the_last_government_too(self) -> None:
        """Everybody in office can. They mean whoever governed before, not the prime minister they serve."""

        game = make_game()
        game.past_pms = [2]
        govern(game, 1, {0: 3})
        break_scandal(game, 0, 3)
        before = support(game, 1), support(game, 2)
        self.assertTrue(game.respond_scandal("blame"))
        self.assertEqual((support(game, 1), support(game, 2)), (before[0], before[1] - 3))

    def test_a_blame_before_an_election_still_counts_for_the_old_term(self) -> None:
        """The file that is found then is the last business of the term. The new one brings a new chance."""

        game = make_game()
        game.past_pms = [2]
        govern(game, 0)
        # The last turn of a term. Seat 0 has blamed somebody already, and has a file in the grass.
        game.year = settings.YEARS_PER_TERM - 1
        game.players[0].blamed = True
        game.long_grass = [BuriedFile(0, 0, 2)]
        skip_to(game, 3)
        to_action(game)
        game.save_money()
        self.assertEqual((game.awaiting, game.actor(), game.year), ("scandal", 0, settings.YEARS_PER_TERM))
        # The file is found before the election: no second time in this term.
        self.assertNotIn("blame", game.scandal_choices())
        settle(game)
        self.assertFalse(game.players[0].blamed)

    def test_a_snap_election_brings_no_second_chance_to_blame(self) -> None:
        """It is still the same term."""

        game = make_game()
        for snap, blamed in ((True, True), (False, False)):
            game.players[0].blamed = True
            game.agenda.insert(0, ("election", snap))
            game._advance()
            self.assertEqual(game.players[0].blamed, blamed)

    def test_the_predecessor_is_the_last_other_party_that_governed(self) -> None:
        """Several governments back, neither your own nor the present one counts."""

        game = make_game()
        game.past_pms = [3, 1, 0]
        govern(game, 0)
        self.assertEqual(game.predecessor(0), 1)
        self.assertEqual(game.predecessor(1), 3)

    def test_kicking_a_file_into_the_long_grass_costs_money(self) -> None:
        """It is gone for now, and costs more the worse it is."""

        game = self.ready(2)
        before = support(game)
        self.assertTrue(game.respond_scandal("kick"))
        self.assertEqual(game.players[0].funds, settings.STARTING_FUNDS - 2 * settings.KICK_COST)
        self.assertEqual(game.long_grass, [BuriedFile(0, 0, 2)])
        self.assertEqual(support(game), before)

    def test_a_file_cannot_be_kicked_twice_or_on_credit(self) -> None:
        """Once dug up it stays out, and an empty purse kicks nothing."""

        self.assertNotIn("kick", self.ready(dug_up=True).scandal_choices())
        game = make_game()
        game.players[0].funds = 2 * settings.KICK_COST - 1
        break_scandal(game, 0, 2)
        self.assertNotIn("kick", game.scandal_choices())
        self.assertFalse(game.respond_scandal("kick"))
        self.assertFalse(game.respond_scandal("shrug"))


class LeakTests(unittest.TestCase):
    """One secret a year gets out by itself."""

    def test_every_year_but_the_first_begins_with_a_leak(self) -> None:
        """Before anybody rolls, one party has a fresh scandal to answer."""

        game = new_game(seed=2)
        settle(game)
        self.assertEqual((game.year, game.scandal), (0, None))
        for year in (1, 2, 3):
            # Play until the year changes, as quietly as possible.
            while game.year < year:
                if game.awaiting == "pre_roll":
                    to_action(game)
                    game.save_money()
                else:
                    settle_until(game, "pre_roll")
            self.assertEqual((game.awaiting, game.drain_events().count("scandal")), ("scandal", 1))
            assert game.scandal is not None
            self.assertFalse(game.scandal.dug_up)
            settle(game)

    def test_the_press_looks_harder_at_the_pm(self) -> None:
        """Twice as hard: two leaks out of five are about the government's own party."""

        game = make_game()
        govern(game, 2)
        owners: Counter[int] = Counter()
        for _ in range(600):
            game.agenda.clear()
            self.assertFalse(LongGrassGame._step_leak(game))
            owners[game.agenda[0][1]] += 1
        self.assertAlmostEqual(owners[2] / 600, 0.4, delta=0.06)
        self.assertGreater(min(owners[seat] for seat in (0, 1, 3)), 80)


class LongGrassTests(unittest.TestCase):
    """What happens to buried files."""

    def land(self, position: int, files: list[BuriedFile]) -> LongGrassGame:
        """Return a game in which seat 0 has just landed on ``position`` with these files buried."""

        game = make_game()
        game.long_grass = files
        game.players[0].position = position - 1
        load_dice(game, 1, 1)
        game.roll()
        return game

    def test_files_grow_every_year(self) -> None:
        """One step a year, up to the worst severity."""

        game = make_game()
        game.long_grass = [BuriedFile(0, 0, 1), BuriedFile(2, 1, settings.MAX_SEVERITY)]
        finish_year(game)
        self.assertEqual([file.severity for file in game.long_grass], [2, settings.MAX_SEVERITY])

    def test_landing_there_digs_up_anybodys_file(self) -> None:
        """Its owner has to answer, whoever landed, and then the turn goes on."""

        game = self.land(14, [BuriedFile(2, 5, 3)])
        assert game.scandal is not None
        self.assertEqual((game.actor(), game.scandal.card, game.scandal.severity, game.scandal.dug_up), (2, 5, 3, True))
        self.assertEqual(game.long_grass, [])
        game.respond_scandal("admit")
        self.assertEqual((game.awaiting, game.actor()), ("action", 0))

    def test_empty_grass_is_only_grass(self) -> None:
        """Nothing to dig up: the turn simply goes on."""

        self.assertEqual(self.land(14, []).awaiting, "action")

    def test_an_election_digs_up_the_worst_file(self) -> None:
        """Before the votes are counted, so it costs support when it hurts most."""

        game = make_game()
        game.year = settings.YEARS_PER_TERM - 1
        game.long_grass = [BuriedFile(1, 0, 1), BuriedFile(3, 0, 2)]
        elections = game.election_count
        while game.awaiting != "scandal":
            to_action(game)
            game.save_money()
        self.assertEqual((game.actor(), game.election_count), (3, elections))
        self.assertEqual([file.owner for file in game.long_grass], [1])
        game.respond_scandal("admit")
        self.assertEqual(game.election_count, elections + 1)

    def test_watering_the_grass_hides_a_file_better(self) -> None:
        """The action shrinks one of your own files by a step; at zero it is forgotten."""

        game = make_game()
        game.long_grass = [BuriedFile(2, 0, 3), BuriedFile(0, 0, 2)]
        to_action(game)
        self.assertFalse(game.water_grass(0))
        self.assertFalse(game.water_grass(7))
        self.assertTrue(game.water_grass(1))
        self.assertEqual(game.long_grass[1].severity, 1)
        self.assertEqual(game.players[0].funds, settings.STARTING_FUNDS - settings.WATER_COST)
        game.long_grass = [BuriedFile(1, 0, 1)]
        to_action(game)
        self.assertTrue(game.water_grass(0))
        self.assertEqual(game.long_grass, [])

    def test_watering_needs_money(self) -> None:
        """No funds, no hose."""

        game = make_game()
        game.long_grass = [BuriedFile(0, 0, 2)]
        game.players[0].funds = settings.WATER_COST - 1
        to_action(game)
        self.assertFalse(game.water_grass(0))


class InquiryTests(unittest.TestCase):
    """The Inquiry Committee: whoever lands there picks a rival."""

    def land(self, files: list[BuriedFile]) -> LongGrassGame:
        """Return a game in which seat 0 chairs the inquiry."""

        game = make_game()
        set_house(game, (150, 120, 90, 60))
        game.long_grass = files
        game.players[0].position = 6
        load_dice(game, 1, 1)
        game.roll()
        return game

    def test_an_inquiry_finds_the_rivals_worst_file(self) -> None:
        """Only the chosen rival's files are searched."""

        game = self.land([BuriedFile(1, 0, 1), BuriedFile(2, 1, 4), BuriedFile(1, 2, 3)])
        self.assertEqual((game.awaiting, game.actor()), ("inquiry", 0))
        self.assertFalse(game.open_inquiry(0))
        self.assertTrue(game.open_inquiry(1))
        assert game.scandal is not None
        self.assertEqual((game.actor(), game.scandal.card, game.scandal.dug_up), (1, 2, True))
        self.assertEqual(len(game.long_grass), 2)

    def test_an_inquiry_that_finds_nothing_still_stings(self) -> None:
        """Being investigated looks bad."""

        game = self.land([])
        before = support(game, 3)
        self.assertTrue(game.open_inquiry(3))
        self.assertEqual(support(game, 3), before - settings.INQUIRY_LOSS)
        self.assertEqual((game.awaiting, game.actor()), ("action", 0))


class ResortScandalTests(unittest.TestCase):
    """The risk of the resort."""

    def test_rolling_a_one_at_the_resort_is_a_scandal(self) -> None:
        """Somebody took a photograph."""

        game = make_game()
        set_house(game, (150, 120, 90, 60))
        game.players[0].position = 18
        load_dice(game, 1, 1)
        game.roll()
        load_dice(game, 1)
        game.poach(1)
        assert game.scandal is not None
        self.assertEqual((game.awaiting, game.scandal.owner), ("scandal", 0))
        self.assertEqual(game.players[1].seats, 120)

    def test_more_lobbies_make_scandals_worse(self) -> None:
        """Every lobby after the first adds a step, up to three when the scandal breaks."""

        for lobbies, extra in (((), 0), (("toll",), 0), (("toll", "panel"), 1), (("toll", "panel", "resort"), 2)):
            game = make_game()
            sign(game, 0, *lobbies)
            game.scandal_deck.order = [0]
            game.players[0].position = 4
            load_dice(game, 1, 1)
            game.roll()
            assert game.scandal is not None
            with self.subTest(lobbies=lobbies):
                self.assertEqual(game.scandal.severity, min(3, SCANDALS[0].severity + extra))


if __name__ == "__main__":
    unittest.main()
