"""Engine checks for a turn: dice, movement, the simple spaces, actions, years and the end."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from table import PARTY_KEYS, finish_year, govern, load_dice, make_game, new_game, set_house, skip_to, to_action

import settings
from board_data import PARTIES, REGION_CAMPAIGNS, SPACES
from game import LongGrassGame
from models import PartyState


class SetupTests(unittest.TestCase):
    """What a table needs before play starts."""

    def test_a_table_needs_four_different_parties(self) -> None:
        """Too few seats, a party chosen twice or an unknown one are refused."""

        def table(*parties: str) -> list[tuple[str, bool, str]]:
            """Return one AI seat for each party."""

            return [(party, False, party) for party in parties]

        for parties in (("bjp", "inc", "aap"), ("bjp", "bjp", "aap", "tmc"), ("bjp", "inc", "aap", "monster raving")):
            with self.subTest(parties=parties), self.assertRaises(ValueError):
                LongGrassGame(table(*parties))

    def test_everyone_starts_equal(self) -> None:
        """The same money and no months; support comes from the party table and is a copy of it."""

        game = new_game()
        for player, key in zip(game.players, PARTY_KEYS, strict=True):
            self.assertEqual((player.funds, player.months, player.position), (settings.STARTING_FUNDS, 0, 0))
            self.assertEqual(player.support, PARTIES[key].support)
            self.assertIsNot(player.support, PARTIES[key].support)


class DiceTests(unittest.TestCase):
    """Two dice are rolled and one of them is used."""

    def test_the_player_picks_which_die_to_move_by(self) -> None:
        """Rolling 2 and 5 offers both spaces; picking the second moves five."""

        for choice, steps in ((0, 2), (1, 5)):
            with self.subTest(choice=choice):
                game = make_game()
                load_dice(game, 2, 5)
                self.assertTrue(game.roll())
                self.assertEqual((game.awaiting, game.dice), ("choose_die", (2, 5)))
                self.assertTrue(game.choose_die(choice))
                self.assertEqual(game.players[0].position, steps)

    def test_a_double_leaves_no_choice(self) -> None:
        """Two fours simply move four."""

        game = make_game()
        load_dice(game, 4, 4)
        game.roll()
        self.assertEqual(game.players[0].position, 4)
        self.assertNotEqual(game.awaiting, "choose_die")

    def test_actions_out_of_turn_do_nothing(self) -> None:
        """A stray click in the wrong state returns False and changes nothing."""

        game = make_game()
        before = game.to_dict()
        # The game waits for a roll of the dice, and for nothing else.
        for call in (lambda: game.choose_die(0), lambda: game.hold_rally(True), lambda: game.campaign("north"),
                     lambda: game.court("tdp"), lambda: game.save_money(), lambda: game.accept_result(),
                     lambda: game.demand_recount("north"), lambda: game.pass_formation(), lambda: game.poach("tdp"),
                     lambda: game.answer_invitation(True), lambda: game.cast_vote("aye"),
                     lambda: game.move_no_confidence()):
            self.assertFalse(call())
        self.assertEqual(game.to_dict(), before)
        # Then it waits for one of two dice: no second roll, and there is no third die.
        load_dice(game, 1, 2)
        game.roll()
        self.assertFalse(game.roll())
        self.assertFalse(game.choose_die(2))

    def test_passing_parliament_pays_the_allowance_once(self) -> None:
        """Landing on it pays too, and only the player who passes is paid."""

        for start, die in ((26, 5), (26, 2)):
            with self.subTest(start=start, die=die):
                game = make_game()
                game.players[0].position = start
                funds = game.players[0].funds
                load_dice(game, die, die)
                game.roll()
                self.assertEqual(game.players[0].position, (start + die) % len(SPACES))
                self.assertEqual(game.players[0].funds, funds + settings.PARLIAMENT_ALLOWANCE)


class SpaceTests(unittest.TestCase):
    """The spaces that need no cards."""

    def land(self, position: int, funds: int = 40) -> LongGrassGame:
        """Return a game in which seat 0 has just landed on ``position``."""

        game = make_game()
        player = game.players[0]
        player.position, player.funds = position - 1, funds
        load_dice(game, 1, 1)
        game.roll()
        return game

    def test_a_small_rally_is_free(self) -> None:
        """It wins half as much support as a campaign in the rally's region: two points in the North."""

        game = self.land(1)
        before = game.players[0].support["north"]
        self.assertEqual(game.awaiting, "rally")
        game.hold_rally(False)
        self.assertEqual(game.players[0].support["north"], before + REGION_CAMPAIGNS["north"] // 2)
        self.assertEqual((game.players[0].funds, game.awaiting), (40, "action"))

    def test_a_big_rally_costs_money(self) -> None:
        """Paying wins one point more than a campaign: five in the North."""

        game = self.land(1)
        before = game.players[0].support["north"]
        game.hold_rally(True)
        self.assertEqual(game.players[0].support["north"],
                         before + REGION_CAMPAIGNS["north"] + settings.BIG_RALLY_BONUS)
        self.assertEqual(game.players[0].funds, 40 - settings.RALLY_COST)

    def test_a_poor_party_holds_the_small_rally_without_being_asked(self) -> None:
        """With no money for a big one there is nothing to choose."""

        game = self.land(1, funds=settings.RALLY_COST - 1)
        self.assertEqual(game.awaiting, "action")
        self.assertEqual(game.players[0].funds, settings.RALLY_COST - 1)

    def test_support_never_passes_the_maximum(self) -> None:
        """A big rally in a full region adds nothing beyond 20."""

        game = make_game()
        player = game.players[0]
        player.support["north"] = settings.MAX_SUPPORT - 1
        player.position = 0
        load_dice(game, 1, 1)
        game.roll()
        game.hold_rally(True)
        self.assertEqual(player.support["north"], settings.MAX_SUPPORT)

    def test_the_election_commission_gives_another_recount(self) -> None:
        """One more, up to the maximum anybody may hold."""

        game = self.land(21)
        self.assertEqual(game.players[0].recounts, settings.STARTING_RECOUNTS + 1)
        game.players[0].recounts = settings.MAX_RECOUNTS
        game.players[0].position = 20
        game.current, game.awaiting = 0, "pre_roll"
        load_dice(game, 1, 1)
        game.roll()
        self.assertEqual(game.players[0].recounts, settings.MAX_RECOUNTS)

    def test_the_resort_moves_members_between_parties(self) -> None:
        """A good roll takes a few plus another die of MPs from the target; the House stays the same size."""

        game = self.land(19)
        set_house(game, (150, 120, 90, 60), {"tdp": 30})
        self.assertEqual(game.awaiting, "resort")
        load_dice(game, 5, 2)
        self.assertTrue(game.poach("tdp"))
        moved = settings.POACH_BASE + 2
        self.assertEqual((game.players[0].seats, game.bloc_seats["tdp"]), (150 + moved, 30 - moved))
        self.assertEqual(sum(game.house().values()), 543)
        self.assertEqual(game.players[0].funds, 40 - settings.POACH_COST)

    def test_a_failed_visit_to_the_resort_only_costs_money(self) -> None:
        """A 2 or 3 moves nobody."""

        game = self.land(19)
        set_house(game, (150, 120, 90, 60))
        load_dice(game, 3)
        game.poach(1)
        self.assertEqual((game.players[0].seats, game.players[1].seats), (150, 120))
        self.assertEqual(game.players[0].funds, 40 - settings.POACH_COST)

    def test_only_members_who_exist_can_be_poached(self) -> None:
        """A tiny bloc loses what it has, and an empty one or your own party is no target."""

        game = self.land(19)
        set_house(game, (150, 120, 90, 60), {"npp": 2})
        self.assertFalse(game.poach("sad"))
        self.assertFalse(game.poach(0))
        load_dice(game, 6, 6)
        game.poach("npp")
        self.assertEqual((game.players[0].seats, game.bloc_seats["npp"]), (152, 0))
        assert game.bulletin is not None
        self.assertEqual(game.bulletin.title, "2 members leave NPP for BJP")

    def test_a_single_member_leaves_alone(self) -> None:
        """The news counts correctly."""

        game = self.land(19)
        set_house(game, (150, 120, 90, 60), {"npp": 1})
        load_dice(game, 6, 6)
        game.poach("npp")
        assert game.bulletin is not None
        self.assertEqual(game.bulletin.title, "1 member leaves NPP for BJP")

    def test_the_resort_can_be_declined_or_unaffordable(self) -> None:
        """Declining is free, and a poor party walks straight past."""

        game = self.land(19)
        self.assertTrue(game.poach(None))
        self.assertEqual((game.players[0].funds, game.awaiting), (40, "action"))
        self.assertEqual(self.land(19, funds=settings.POACH_COST - 1).awaiting, "action")


class ActionTests(unittest.TestCase):
    """The one action that ends a turn."""

    def ready(self) -> LongGrassGame:
        """Return a game in which seat 0 may act and seat 1 governs."""

        game = make_game()
        govern(game, 1)
        to_action(game)
        return game

    def test_the_log_tells_what_was_really_won(self) -> None:
        """Nobody can be more popular than the scale allows, however large the campaign."""

        game = self.ready()
        game.players[0].support["northeast"] = settings.MAX_SUPPORT - 2
        game.campaign("northeast")
        self.assertEqual(game.log[-1], "BJP campaigns in the North-East (+2)")

    def test_campaigning_buys_support_and_ends_the_turn(self) -> None:
        """More of it in a small region than in a large one; then it is the next seat's turn."""

        self.assertGreater(REGION_CAMPAIGNS["northeast"], REGION_CAMPAIGNS["south"])
        for region in ("south", "northeast"):
            with self.subTest(region):
                game = self.ready()
                before = game.players[0].support[region]
                self.assertTrue(game.campaign(region))
                self.assertEqual(game.players[0].support[region], before + REGION_CAMPAIGNS[region])
                self.assertEqual(game.players[0].funds, settings.STARTING_FUNDS - settings.CAMPAIGN_COST)
                self.assertEqual((game.current, game.awaiting), (1, "pre_roll"))

    def test_every_further_campaign_in_a_term_costs_more(self) -> None:
        """The voters have seen it all before. A new term starts at the lowest price, and rallies do not count."""

        game = self.ready()
        player = game.players[0]
        prices = []
        # Start each time with 100 crores, and see what is missing afterwards.
        for _ in range(3):
            player.funds = 100
            to_action(game)
            game.campaign("west")
            prices.append(100 - player.funds)
            skip_to(game, 0)
        self.assertEqual(prices, [settings.CAMPAIGN_COST + settings.CAMPAIGN_STEP * count for count in range(3)])
        # The last year of the term goes by.
        game.year = settings.YEARS_PER_TERM - 1
        finish_year(game)
        self.assertEqual(game.campaign_price(player), settings.CAMPAIGN_COST)
        self.assertEqual(self.after_rally().campaigns, 0)

    def after_rally(self) -> PartyState:
        """Return seat 0 after a small rally."""

        game = make_game()
        load_dice(game, 1, 1)
        game.roll()
        game.hold_rally(False)
        return game.players[0]

    def test_a_campaign_needs_money_and_room_to_grow(self) -> None:
        """Broke, already at the maximum, or an unknown region: nothing happens."""

        game = self.ready()
        game.players[0].support["south"] = settings.MAX_SUPPORT
        self.assertFalse(game.campaign("south"))
        self.assertFalse(game.campaign("atlantis"))
        game.players[0].funds = settings.CAMPAIGN_COST - 1
        self.assertFalse(game.campaign("north"))
        self.assertEqual(game.awaiting, "action")

    def test_courting_a_bloc_wins_goodwill(self) -> None:
        """Up to the maximum, and only from a bloc that has seats."""

        game = self.ready()
        set_house(game, (150, 120, 90, 60), {"tdp": 30})
        self.assertFalse(game.court("sad"))
        self.assertTrue(game.court("tdp"))
        self.assertEqual(game.goodwill["tdp"], [1, 0, 0, 0])
        self.assertEqual(game.players[0].funds, settings.STARTING_FUNDS - settings.COURT_COST)
        game.goodwill["tdp"][1] = settings.MAX_GOODWILL
        to_action(game)
        self.assertFalse(game.court("tdp"))

    def test_saving_brings_in_a_little_money(self) -> None:
        """The action that is always possible."""

        game = self.ready()
        self.assertTrue(game.save_money())
        self.assertEqual(game.players[0].funds, settings.STARTING_FUNDS + settings.SAVE_GAIN)


class YearTests(unittest.TestCase):
    """The end of a year: months, money and weariness."""

    def test_months_go_to_the_government_only(self) -> None:
        """12 for the PM, 5 for a partner, nothing in opposition."""

        game = make_game()
        govern(game, 2, {0: 3})
        finish_year(game)
        self.assertEqual([player.months for player in game.players],
                         [settings.MONTHS_PARTNER, 0, settings.MONTHS_PM, 0])
        self.assertEqual((game.year, game.current, game.awaiting), (1, 0, "pre_roll"))

    def test_income_depends_on_seats_and_ministries(self) -> None:
        """Every seat's share plus money for each cabinet post, which public assets multiply."""

        game = make_game()
        set_house(game, (150, 120, 90, 60))
        govern(game, 0, {1: 4}, {"ind": 2})
        kept = settings.CABINET_POSTS - 6
        for seat, seats, posts in ((0, 150, kept), (1, 120, 4), (2, 90, 0)):
            with self.subTest(seat=seat):
                expected = (settings.YEARLY_FUNDS + seats // settings.SEATS_PER_CRORE
                            + posts * settings.PUBLIC_ASSETS // settings.ASSETS_PER_CRORE)
                self.assertEqual(game.yearly_income(game.players[seat]), expected)
        game.assets = 0
        self.assertEqual(game.yearly_income(game.players[1]), settings.YEARLY_FUNDS + 120 // settings.SEATS_PER_CRORE)

    def test_income_is_paid_at_the_end_of_the_year(self) -> None:
        """On top of whatever the players saved."""

        game = make_game()
        govern(game, 0)
        income = [game.yearly_income(player) for player in game.players]
        finish_year(game)
        self.assertEqual([player.funds for player in game.players],
                         [settings.STARTING_FUNDS + settings.SAVE_GAIN + amount for amount in income])

    def test_being_in_office_tires_the_voters(self) -> None:
        """The PM loses more support than a partner, and the opposition none."""

        game = make_game()
        govern(game, 0, {1: 2})
        before = [sum(player.support.values()) for player in game.players]
        finish_year(game)
        after = [sum(player.support.values()) for player in game.players]
        self.assertEqual([then - now for then, now in zip(before, after, strict=True)],
                         [settings.WEARINESS_PM, settings.WEARINESS_PARTNER, 0, 0])

    def test_the_order_of_play_moves_on_each_term(self) -> None:
        """Seat 0 opens the first term, seat 1 the second, seat 2 the third."""

        game = make_game()
        openers = []
        while game.phase == "playing":
            if game.year % settings.YEARS_PER_TERM == 0:
                openers.append(game.current)
            finish_year(game)
        self.assertEqual(openers, [0, 1, 2])


class EndTests(unittest.TestCase):
    """The game ends after fifteen years, and months decide it."""

    def test_the_game_lasts_fifteen_years_and_three_elections(self) -> None:
        """Then it is over and nothing more can be done."""

        game = make_game()
        elections = [game.election_count]
        years = 0
        while game.phase == "playing":
            finish_year(game)
            years += 1
            elections.append(game.election_count)
        self.assertEqual(years, settings.TOTAL_YEARS)
        self.assertEqual(elections[-1], settings.TERMS)
        self.assertEqual(game.awaiting, "game_over")
        self.assertFalse(game.roll())
        self.assertEqual(game.options(), [])

    def test_most_months_wins_then_seats_then_money(self) -> None:
        """Ties are broken by the House and then by the bank balance."""

        game = make_game()
        for player, months, seats, funds in zip(game.players, (60, 60, 60, 12), (100, 120, 120, 200), (9, 5, 7, 99),
                                                strict=True):
            player.months, player.seats, player.funds = months, seats, funds
        self.assertEqual([player.index for player in game.standings()], [2, 1, 0, 3])


if __name__ == "__main__":
    unittest.main()
