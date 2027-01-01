"""Wording checks: the explanations agree with the rules they explain."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from table import govern, make_game, new_game, set_house, settle, sign, skip_to, to_action, vote

import settings
import wording
from board_data import SPACES
from cards import BILLS, BillCard
from models import BuriedFile, LobbyDeal


class PhraseTests(unittest.TestCase):
    """Small building blocks."""

    def test_numbers_agree_with_their_nouns(self) -> None:
        """One seat, two seats, no seats."""

        self.assertEqual([wording.count(number, "seat") for number in (0, 1, 2)], ["0 seats", "1 seat", "2 seats"])

    def test_names_are_listed_as_people_say_them(self) -> None:
        """With one "and", before the last."""

        self.assertEqual([wording.listing(list(names)) for names in ("A", "AB", "ABC")], ["A", "A and B", "A, B and C"])


class GameTests(unittest.TestCase):
    """Texts about a game in progress."""

    def test_every_kind_of_space_is_explained(self) -> None:
        """Rallies name their region, and no explanation is left over."""

        kinds = {space.kind for space in SPACES}
        self.assertEqual(kinds, {*wording.SPACE_HELP, "rally"})
        for space in SPACES:
            self.assertTrue(wording.space_help(space).endswith("."))
        self.assertIn("the North", wording.space_help(wording.space_of(1)))

    def test_the_calendar_counts_down(self) -> None:
        """To the next election, and in the last term to the end."""

        game = make_game()
        for year, first, second in ((0, "Year 1 of 15", "5 years to the election"),
                                    (4, "Year 5 of 15", "1 year to the election"),
                                    (14, "Year 15 of 15", "1 year to the end")):
            game.year = year
            self.assertEqual(wording.calendar(game), (first, second))

    def test_an_election_that_comes_next_is_announced(self) -> None:
        """The year has changed already when the last file is found, but the voters have not been asked yet."""

        # Before the first election the lobbies pick their parties.
        game = new_game()
        self.assertEqual(wording.calendar(game), ("Year 1 of 15", "the election comes first"))
        # The last action of the second term. The file in the grass is found in the same step.
        game = make_game()
        game.year = 9
        skip_to(game, 3)
        game.long_grass = [BuriedFile(0, 0, 2)]
        to_action(game)
        game.save_money()
        self.assertEqual((game.awaiting, game.year), ("scandal", 10))
        self.assertEqual(wording.calendar(game), ("Year 11 of 15", "the election comes first"))
        self.assertFalse(wording.is_last_term(game), "support still counts")
        # Answer the scandal and everything else until the next turn begins.
        settle(game)
        self.assertEqual(wording.calendar(game), ("Year 11 of 15", "5 years to the end"))
        self.assertTrue(wording.is_last_term(game))

    def test_roles_follow_the_government(self) -> None:
        """The PM, a partner, the opposition, and everybody before the first government."""

        game = make_game()
        govern(game, 0, {1: 1})
        self.assertEqual([wording.role(game, seat) for seat in range(3)],
                         ["Prime Minister, 11 posts", "In government, 1 post", "Opposition"])
        self.assertEqual(wording.role(new_game(), 0), "Waiting for a government")

    def test_a_lobby_s_mood_is_told(self) -> None:
        """Happy, upset, or on its last warning."""

        game = make_game()
        for deal, word in ((LobbyDeal("toll"), "happy"), (LobbyDeal("toll", 1, 3), "upset"),
                           (LobbyDeal("toll", 1, -1), "One more")):
            game.players[0].lobbies = [deal]
            self.assertIn(word, wording.lobby_mood(game, 0, "toll"))

    def test_wishes_name_the_lobby_and_the_party(self) -> None:
        """So everybody knows whose vote is spoken for."""

        game = make_game()
        sign(game, 1, "toll")
        sign(game, 2, "paperwork")
        self.assertEqual(wording.wishes(game, "sell_off"), ["Toll Plaza Operators' Club expects Congress to vote aye."])
        self.assertIn("no, or not at all", wording.wishes(game, "reform")[0])
        self.assertEqual(wording.wishes(game, "money"), [])


class HelpTests(unittest.TestCase):
    """The rules on one page leave out nothing that a player has to know before deciding."""

    def section(self, title: str) -> str:
        """Return the text below this heading of the help page."""

        return dict(wording.HELP)[title]

    def test_it_says_what_follows_when_a_government_falls(self) -> None:
        """The order of asking is another one than after an election, and there may be a snap election."""

        self.assertIn("brought it down tries first", self.section("Governments"))
        self.assertIn("snap election", self.section("Governments"))

    def test_it_says_how_blocs_vote_and_forget(self) -> None:
        """They add up their goodwill on both sides, and lose a point of it with every term."""

        self.assertIn("more in total", self.section("Votes"))
        self.assertIn("forgets a point", self.section("Votes"))


class BillTests(unittest.TestCase):
    """What a bill says it does is what it does."""

    def passed(self, card: BillCard) -> tuple[int, int, int, int]:
        """Return what the mover gained in money and support, and the change in economy and assets."""

        game = make_game()
        set_house(game, (300, 100, 90, 53))
        govern(game, 0, {3: 3})
        player = game.players[0]
        before = (player.funds, sum(player.support.values()), game.economy, game.assets)
        game.agenda.insert(0, ("action",))
        game._open_vote("bill", 0, {0: "aye"}, BILLS.index(card))
        vote(game, p1="no", p2="no", p3="aye")
        after = (player.funds, sum(player.support.values()), game.economy, game.assets)
        funds, support, economy, assets = (new - old for new, old in zip(after, before, strict=True))
        return funds, support, economy, assets

    def test_every_effect_is_told_truthfully(self) -> None:
        """Each number in the text is one that the engine applies."""

        for card in BILLS:
            # Pass the bill in a real game, and compare what has changed with
            # what the text promises.
            funds, support, economy, assets = self.passed(card)
            text = wording.bill_effect(card)
            with self.subTest(card.title):
                if funds:
                    self.assertIn(f"Rs {funds} cr", text)
                if economy:
                    self.assertIn(f"economy {'gains' if economy > 0 else 'loses'} {abs(economy)}", text)
                if card.kind == "populist":
                    self.assertEqual(support, settings.POPULIST_MOVER * len(card.regions))
                    self.assertIn(f"+{settings.POPULIST_MOVER} for the mover", text)
                if card.kind == "reform":
                    self.assertIn(f"not above {settings.MAX_ECONOMY}", text)
                if card.kind in ("reform", "sell_off"):
                    self.assertIn(f"The mover loses {-support} support", text)
                self.assertEqual(assets < 0, "public asset less" in text)


if __name__ == "__main__":
    unittest.main()
