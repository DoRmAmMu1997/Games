"""Engine checks for bills: tabling, voting and what each kind does."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from table import (
    finish_year,
    govern,
    load_dice,
    make_game,
    set_house,
    settle_until,
    skip_to,
    table_bill,
    to_action,
    vote,
)

import settings
from cards import BILLS
from game import LongGrassGame


def ready(seat: int = 0, partners: dict[int, int] | None = None, blocs: dict[str, int] | None = None) -> LongGrassGame:
    """Return a game in which seat 0 governs 150-120-90-60 and ``seat`` may act."""

    game = make_game()
    skip_to(game, seat)
    set_house(game, (150, 120, 90, 60), {"tdp": 60, "jdu": 40})
    govern(game, 0, partners, blocs)
    to_action(game)
    return game


class TablingTests(unittest.TestCase):
    """Who may bring a bill, and when."""

    def test_three_bills_are_always_on_the_order_paper(self) -> None:
        """They are different, and a tabled bill is replaced at once."""

        game = ready()
        self.assertEqual(len(set(game.order_paper)), settings.ORDER_PAPER)
        first = game.order_paper[0]
        game.table_bill(0)
        self.assertEqual(len(set(game.order_paper)), settings.ORDER_PAPER)
        self.assertNotIn(first, game.order_paper)

    def test_the_pm_may_table_one_bill_a_year_besides_the_action(self) -> None:
        """The agenda belongs to the government: the bill is extra, and nobody else can bring one like this."""

        game = ready()
        table_bill(game, "reform")
        self.assertTrue(game.table_bill(0))
        vote(game, p1="no", p2="no", p3="no")
        self.assertTrue(game.bill_used)
        # After the vote seat 0 still has its action, but not a second bill.
        self.assertEqual((game.awaiting, game.actor()), ("action", 0))
        self.assertFalse(game.table_bill(0))
        self.assertTrue(game.save_money())
        self.assertEqual(game.current, 1)
        # A new year brings a new chance.
        finish_year(game)
        self.assertFalse(game.bill_used)
        # It is only for the PM. Seat 1 is in the opposition.
        skip_to(game, 1)
        to_action(game)
        self.assertFalse(game.table_bill(0))
        game = ready()
        game.bill_used = True
        self.assertFalse(game.table_bill(0))

    def test_a_fallen_pm_still_has_its_action(self) -> None:
        """Losing a money bill ends the government, but not the turn."""

        game = ready()
        table_bill(game, "money")
        game.table_bill(0)
        vote(game, p1="no", p2="no", p3="no")
        self.assertEqual(game.awaiting, "formation")
        settle_until(game, "action")
        self.assertEqual((game.actor(), game.current), (0, 0))

    def test_anybody_may_table_a_bill_in_a_session(self) -> None:
        """Landing on a session space is a free chance, and it can be declined."""

        for choice, state in ((0, "vote"), (None, "action")):
            with self.subTest(choice=choice):
                game = make_game()
                skip_to(game, 1)
                set_house(game, (150, 120, 90, 60))
                govern(game, 0)
                table_bill(game, "populist")
                # One step before Question Hour, and a double leaves no choice of dice.
                game.players[1].position = 7
                load_dice(game, 1, 1)
                game.roll()
                self.assertEqual((game.awaiting, game.actor()), ("session", 1))
                self.assertTrue(game.table_bill(choice))
                self.assertEqual(game.awaiting, state)
                self.assertFalse(game.bill_used)

    def test_only_the_pm_can_bring_a_money_bill(self) -> None:
        """A session does not change that."""

        game = make_game()
        skip_to(game, 1)
        govern(game, 0)
        table_bill(game, "money")
        game.players[1].position = 7
        load_dice(game, 1, 1)
        game.roll()
        self.assertFalse(game.table_bill(0))
        self.assertFalse(game.table_bill(9))

    def test_the_mover_votes_aye_and_the_others_are_asked(self) -> None:
        """In seat order after the mover."""

        game = ready()
        table_bill(game, "reform")
        game.table_bill(0)
        assert game.vote is not None
        self.assertEqual((game.vote.votes, game.vote.queue, game.vote.bill is not None), ({0: "aye"}, [1, 2, 3], True))

    def test_blocs_in_the_government_follow_the_pm(self) -> None:
        """On the government's bills and against anybody else's."""

        game = ready(blocs={"tdp": 4})
        table_bill(game, "reform")
        game.table_bill(0)
        vote(game, p1="no", p2="no", p3="abstain")
        assert game.last_vote is not None
        self.assertEqual((game.last_vote.votes["tdp"], game.last_vote.votes["jdu"]), ("aye", "abstain"))
        self.assertEqual((game.last_vote.tally.ayes, game.last_vote.tally.noes), (210, 210))
        self.assertFalse(game.last_vote.tally.carried)


class EffectTests(unittest.TestCase):
    """What the four kinds of bill do."""

    def test_a_populist_bill_pleases_its_regions(self) -> None:
        """The mover gains most, other ayes a little, and those who voted no lose support."""

        game = ready()
        bill = BILLS[table_bill(game, "populist", "The Second Sunday Bill")]
        before = [dict(player.support) for player in game.players]
        economy = game.economy
        game.table_bill(0)
        vote(game, p1="aye", p2="no", p3="abstain")
        changes = [settings.POPULIST_MOVER, settings.POPULIST_AYE, settings.POPULIST_NO, 0]
        for player, old, change in zip(game.players, before, changes, strict=True):
            for region in bill.regions:
                with self.subTest(seat=player.index, region=region):
                    self.assertEqual(player.support[region], old[region] + change)
        self.assertEqual(game.economy, economy - 1)

    def test_a_reform_helps_the_economy_and_annoys_a_region(self) -> None:
        """The country gains, and the mover pays for it."""

        game = ready()
        region = BILLS[table_bill(game, "reform")].regions[0]
        before, economy = game.players[0].support[region], game.economy
        game.table_bill(0)
        vote(game, p1="aye", p2="abstain", p3="abstain")
        self.assertEqual(game.economy, economy + settings.REFORM_ECONOMY)
        self.assertEqual(game.players[0].support[region], before - 1)

    def test_the_economy_stays_in_range(self) -> None:
        """It never leaves 0 to 10."""

        game = ready()
        game.economy = settings.MAX_ECONOMY
        table_bill(game, "reform")
        game.table_bill(0)
        vote(game, p1="aye", p2="aye", p3="aye")
        self.assertEqual(game.economy, settings.MAX_ECONOMY)

    def test_a_sell_off_pays_now_and_costs_later(self) -> None:
        """Money for the mover, and one public asset fewer for every ministry to live on."""

        game = ready()
        region = BILLS[table_bill(game, "sell_off")].regions[0]
        funds, before = game.players[0].funds, game.players[0].support[region]
        income = game.yearly_income(game.players[0])
        game.table_bill(0)
        vote(game, p1="aye", p2="no", p3="abstain")
        self.assertEqual(game.players[0].funds, funds + settings.SELL_OFF_FUNDS)
        self.assertEqual((game.assets, game.players[0].support[region]), (settings.PUBLIC_ASSETS - 1, before - 1))
        self.assertLess(game.yearly_income(game.players[0]), income)

    def test_when_everything_is_sold_no_sell_off_comes_up(self) -> None:
        """Neither on the order paper nor from the deck."""

        game = ready()
        game.assets = 1
        table_bill(game, "sell_off")
        game.table_bill(0)
        vote(game, p1="aye", p2="aye", p3="aye")
        self.assertEqual(game.assets, 0)
        for _ in range(40):
            self.assertEqual([BILLS[bill].kind for bill in game.order_paper if BILLS[bill].kind == "sell_off"], [])
            self.assertEqual(len(set(game.order_paper)), settings.ORDER_PAPER)
            game.order_paper.pop(0)
            game._fill_order_paper()

    def test_a_money_bill_pays_the_government(self) -> None:
        """The PM's party most, and each partner something."""

        game = ready(partners={1: 3})
        table_bill(game, "money")
        funds = [player.funds for player in game.players]
        game.table_bill(0)
        vote(game, p1="aye", p2="no", p3="no")
        self.assertEqual([player.funds - old for player, old in zip(game.players, funds, strict=True)],
                         [settings.MONEY_BILL_PM, settings.MONEY_BILL_PARTNER, 0, 0])

    def test_losing_a_money_bill_brings_the_government_down(self) -> None:
        """The largest other party may then try first, and the fallen PM last."""

        game = ready()
        table_bill(game, "money")
        game.table_bill(0)
        vote(game, p1="no", p2="no", p3="abstain")
        self.assertIsNone(game.government)
        assert game.formation is not None
        self.assertEqual(game.formation.order, [1, 2, 3, 0])

    def test_losing_any_other_bill_is_embarrassing(self) -> None:
        """The mover loses a little support and nothing else happens."""

        game = ready()
        table_bill(game, "sell_off")
        before = sum(game.players[0].support.values())
        game.table_bill(0)
        vote(game, p1="no", p2="no", p3="no")
        self.assertEqual(sum(game.players[0].support.values()), before - settings.LOST_BILL_LOSS)
        self.assertEqual(game.assets, settings.PUBLIC_ASSETS)
        self.assertIsNotNone(game.government)


if __name__ == "__main__":
    unittest.main()
