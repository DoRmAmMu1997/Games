"""Regression tests for the engine rule fixes found by the invariant audit.

Each test class pins one fixed rule: bankrupt players stop paying and
moving, forced hotel sales respect the Bank's house supply, auction turn
order, trade interest affordability, the last-creditor win, the Chance
deck, unmortgage costs, and where a bankrupt player's jail cards go.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from test_engine_regressions import rig_rolls
from test_foundation_improvements import give_group, make_game

import ai
import cards
from game import MonopolyGame, TradeOffer
from settings import BANK_HOTELS, JAIL_FINE, JAIL_POSITION, MAX_JAIL_TURNS


class BankruptPlayerTests(unittest.TestCase):
    """A bankrupt player has left the game: they neither pay nor move."""

    def test_player_bankrupted_by_forced_jail_fine_does_not_move(self) -> None:
        """A third failed jail roll that bankrupts the player leaves them in place.

        Only a solvent player steps forward and resolves the landing after
        the forced fine; a bankrupt one must not collect GO money or rent.
        """
        game = make_game()
        player = game.current_player
        player.position = JAIL_POSITION
        player.in_jail = True
        player.jail_turns = MAX_JAIL_TURNS - 1
        player.cash = JAIL_FINE - 10
        # Not a double, so this is the third failed roll and the fine is due.
        rig_rolls(game, 1, 2)

        game.roll_dice()

        self.assertTrue(player.bankrupt)
        self.assertEqual(player.position, JAIL_POSITION)
        self.assertFalse(player.in_jail)
        self.assertEqual(player.jail_turns, 0)
        self.assertEqual(player.cash, 0)
        self.assertEqual(game.awaiting, "post_roll")

    def test_player_bankrupted_by_paying_jail_fine_cannot_roll(self) -> None:
        """Paying the jail fine without the cash in hand is refused outright.

        The fine is optional, so it may never bankrupt anyone: the player
        stays solvent, still in Jail and still in pre_roll, free to roll.
        """
        game = make_game()
        player = game.current_player
        player.position = JAIL_POSITION
        player.in_jail = True
        player.cash = JAIL_FINE - 1

        game.pay_jail_fine()

        self.assertFalse(player.bankrupt)
        self.assertTrue(player.in_jail)
        self.assertEqual(player.cash, JAIL_FINE - 1)
        self.assertEqual(game.awaiting, "pre_roll")

    def test_debt_from_bankrupt_player_does_not_restart_bank_auctions(self) -> None:
        """A second charge to a bankrupt player is ignored, not re-bankrupted."""
        game = make_game()
        player = game.current_player
        give_group(game, player.index, (1, 3))
        player.cash = 0

        game.charge(player, 100)
        game.charge(player, 100)

        assert game.auction is not None
        self.assertEqual(game.auction["position"], 1)
        self.assertEqual(game.bankruptcy_auction_queue, [3])
        self.assertEqual(sum("has gone bankrupt" in line for line in game.log), 1)


class ForcedHotelSaleTests(unittest.TestCase):
    """Breaking a hotel to raise cash never overdraws the Bank's houses."""

    def test_forced_hotel_sale_in_house_shortage_keeps_bank_supply_valid(self) -> None:
        """A shortage hotel sale levels the whole group to what the Bank can supply.

        Breaking one hotel alone would leave the group at [2, 5] or [0, 5],
        which breaks the even-building rule for good. So every hotel in the
        group goes back to the Bank and the houses it has are spread evenly:
        two houses make [1, 1] (eight buildings sold), none make bare land
        (ten buildings sold), each at half the $200 build cost.
        """
        # The cash is what the sales bring in ($100 a building) minus the $50
        # charge.
        for bank_houses, levels, cash in ((2, [1, 1], 8 * 100 - 50), (0, [0, 0], 10 * 100 - 50)):
            with self.subTest(bank_houses=bank_houses):
                game = make_game()
                debtor = game.players[1]
                give_group(game, debtor.index, (37, 39))
                game.houses = {37: 5, 39: 5}
                game.bank_houses = bank_houses
                game.bank_hotels = BANK_HOTELS - 2
                debtor.cash = 0

                game.charge(debtor, 50)

                self.assertFalse(debtor.bankrupt)
                self.assertEqual([game.houses[37], game.houses[39]], levels)
                self.assertEqual(debtor.cash, cash)
                self.assertEqual(game.bank_houses, 0)
                self.assertEqual(game.bank_hotels, BANK_HOTELS)

    def test_human_shortage_hotel_sale_keeps_the_group_even(self) -> None:
        """A human raising funds who breaks a hotel never leaves [5, 0] behind.

        A three-street group with one street at four houses shows the
        spread: the Bank's one spare house plus the four already on the
        group make five, shared out as [2, 2, 1] in board order.
        """
        game = make_game()
        human = game.players[0]
        give_group(game, human.index, (16, 18, 19))
        game.houses = {16: 5, 18: 5, 19: 4}
        game.bank_houses = 1
        game.bank_hotels = BANK_HOTELS - 2
        human.cash = 0
        game.charge(human, 50)
        self.assertEqual(game.awaiting, "raise_funds")

        self.assertTrue(game.sell_house(16))

        levels = [game.houses[pos] for pos in (16, 18, 19)]
        self.assertEqual(levels, [2, 2, 1])
        # Even building means that no street is ever more than one level ahead
        # of another in its group.
        self.assertLessEqual(max(levels) - min(levels), 1)
        self.assertEqual(game.bank_houses, 0)
        self.assertEqual(game.bank_hotels, BANK_HOTELS)


class AuctionOrderTests(unittest.TestCase):
    """Auction turns move clockwise even when a bidder passes."""

    def test_auction_pass_hands_the_bid_to_the_passers_clockwise_successor(self) -> None:
        """After seat 2 passes, seat 3 bids next -- not seat 0 again."""
        game = make_game()
        game._start_auction(1)

        game.auction_bid(10)
        game.auction_bid(20)
        game.auction_pass()

        assert game.auction is not None
        self.assertEqual(game.auction["active"], [0, 1, 3])
        self.assertEqual(game.auction["current"], 3)


class TradeInterestTests(unittest.TestCase):
    """A trade must leave each receiver able to pay mortgage interest."""

    def test_trade_rejected_when_receiver_cannot_pay_mortgage_interest(self) -> None:
        """Iris holds $5 but would owe $20 interest on mortgaged Boardwalk.

        The engine refuses the offer with an interest reason; once the giver
        adds $15 cash the receiver can cover the interest and it is legal.
        """
        game = make_game()
        game.owners[39] = 0
        game.mortgaged.add(39)
        game.players[1].cash = 5
        offer: TradeOffer = {
            "from": 0,
            "to": 1,
            "give": {"props": [39], "cash": 0, "jail": 0},
            "get": {"props": [], "cash": 0, "jail": 0},
        }

        error = game.trade_error(offer)
        self.assertIsNotNone(error)
        assert error is not None
        self.assertIn("interest", error)
        self.assertFalse(game.propose_trade(offer))

        # $5 + $15 is exactly the $20 of interest.
        offer["give"]["cash"] = 15
        self.assertTrue(game.trade_is_legal(offer))


class LastBankruptcyTests(unittest.TestCase):
    """The final bankruptcy ends the game cleanly, whoever is owed."""

    def test_creditor_wins_before_owing_interest_on_last_bankruptcy(self) -> None:
        """In a 2-player game the creditor wins before any transfer interest.

        The debtor's mortgaged titles pass to a cash-less creditor. Charging
        interest first would bankrupt the creditor too and open an auction
        with no bidders; instead the creditor has already won.
        """
        game = MonopolyGame([("Debtor", True), ("Creditor", False)], seed=4)
        debtor, creditor = game.players
        give_group(game, debtor.index, (37, 39))
        # Taking over mortgaged titles normally costs 10% of each mortgage,
        # which this creditor could not pay.
        game.mortgaged.update((37, 39))
        debtor.cash = 0
        creditor.cash = 0

        game.transfer(debtor, creditor, 50)

        self.assertTrue(debtor.bankrupt)
        self.assertFalse(creditor.bankrupt)
        self.assertEqual(game.phase, "game_over")
        self.assertEqual(game.winner, creditor.index)
        self.assertEqual(game.owners, {37: creditor.index, 39: creditor.index})
        self.assertEqual(creditor.cash, 0)

    def test_bankruptcy_queue_without_bidders_is_dropped(self) -> None:
        """With no solvent bidder left, queued Bank titles are simply dropped."""
        game = make_game()
        for player in game.players:
            player.bankrupt = True
        game.bankruptcy_auction_queue = [1, 3]

        started = game._start_next_bankruptcy_auction()

        self.assertFalse(started)
        self.assertEqual(game.bankruptcy_auction_queue, [])
        self.assertIsNone(game.auction)


class ChanceDeckTests(unittest.TestCase):
    """The Chance deck matches the standard 16-card composition."""

    def test_chance_deck_has_two_nearest_railroad_cards_and_one_advance_to_go(self) -> None:
        """Standard Chance has two "nearest Railroad" cards and one "Advance to GO"."""
        deck = cards.CHANCE_CARDS

        self.assertEqual(len(deck), 16)
        self.assertEqual(sum(card["kind"] == "nearest_rail" for card in deck), 2)
        self.assertEqual(
            sum(card["kind"] == "advance" and card["pos"] == 0 for card in deck), 1)


class UnmortgageCostTests(unittest.TestCase):
    """One integer helper prices lifting a mortgage everywhere."""

    def test_unmortgage_cost_rounds_ten_percent_interest_up_consistently(self) -> None:
        """Lifting costs the mortgage plus 10% rounded up, for players and AI.

        A $75 utility mortgage costs $83 (not the $82 that float rounding
        gave), a $175 one costs $193, and the blocker, the action and the
        AI all use that same figure.
        """
        game = make_game()
        self.assertEqual(game.unmortgage_cost(12), 83)
        self.assertEqual(game.unmortgage_cost(37), 193)

        # One dollar short is refused, and the exact amount is enough.
        player = game.current_player
        game.owners[12] = player.index
        game.mortgaged.add(12)
        player.cash = 82
        self.assertEqual(game.asset_actions_for(player, 12)["unmortgage"]["reason"],
                         "Need $83 to lift this mortgage.")
        self.assertFalse(game.unmortgage(12))
        player.cash = 83
        self.assertTrue(game.unmortgage(12))
        self.assertEqual(player.cash, 0)

        # The AI asks the same helper: when the price it reports goes up, the
        # AI changes its mind.
        rich_ai = game.players[1]
        game.owners[28] = rich_ai.index
        game.mortgaged.add(28)
        rich_ai.cash = 1000
        self.assertEqual(ai._best_unmortgage(game, rich_ai), 28)
        with mock.patch.object(game, "unmortgage_cost", return_value=900):
            self.assertIsNone(ai._best_unmortgage(game, rich_ai))


def hand_jail_card(game: MonopolyGame, player_index: int, deck_name: str) -> int:
    """Take a deck's Get Out of Jail Free card out of the pile and give it to a player.

    Returns the card's index in the deck's master list so a test can check
    whether the card later went back into the pile.
    """
    deck = game._deck(deck_name)
    index = next(i for i, card in enumerate(deck.master) if card["kind"] == "jail_card")
    deck.order.remove(index)
    game.grant_jail_card(game.players[player_index], deck_name)
    return index


class BankruptJailCardTests(unittest.TestCase):
    """A bankrupt player's Get Out of Jail Free cards go to their creditor."""

    def test_bankrupt_players_jail_cards_pass_to_solvent_creditor(self) -> None:
        """Bankrupt to a player, the held card and its deck tag change hands."""
        game = make_game()
        debtor, creditor = game.players[0], game.players[1]
        card = hand_jail_card(game, debtor.index, "chance")
        debtor.cash = 0

        game.transfer(debtor, creditor, 50)

        self.assertTrue(debtor.bankrupt)
        self.assertEqual((debtor.jail_cards, debtor.jail_card_decks), (0, []))
        self.assertEqual((creditor.jail_cards, creditor.jail_card_decks), (1, ["chance"]))
        self.assertNotIn(card, game.chance.order)

    def test_jail_cards_return_to_decks_when_creditor_cannot_pay_interest(self) -> None:
        """A creditor bankrupted by the transfer interest gets no jail card."""
        game = make_game()
        debtor, creditor = game.players[0], game.players[1]
        card = hand_jail_card(game, debtor.index, "chest")
        give_group(game, debtor.index, (37, 39))
        game.mortgaged.update((37, 39))
        debtor.cash = 0
        creditor.cash = 0

        game.transfer(debtor, creditor, 50)

        self.assertTrue(creditor.bankrupt)
        self.assertEqual(creditor.jail_cards, 0)
        self.assertIn(card, game.chest.order)

    def test_jail_cards_return_to_decks_on_bank_bankruptcy(self) -> None:
        """Bankrupt to the Bank, held jail cards go back to their decks."""
        game = make_game()
        debtor = game.players[0]
        card = hand_jail_card(game, debtor.index, "chance")
        debtor.cash = 0

        game.charge(debtor, 100)

        self.assertTrue(debtor.bankrupt)
        self.assertEqual(debtor.jail_cards, 0)
        self.assertIn(card, game.chance.order)
        self.assertTrue(all(p.jail_cards == 0 for p in game.players))


if __name__ == "__main__":
    unittest.main()
