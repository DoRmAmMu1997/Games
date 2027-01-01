"""Engine checks for TV debates and headline cards."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from table import govern, load_dice, make_game, set_house, skip_to

import debate
import settings
from cards import HEADLINES, Effect, HeadlineCard
from game import LongGrassGame


def support(game: LongGrassGame, seat: int = 0) -> int:
    """Return a player's support added up over all regions."""

    return sum(game.players[seat].support.values())


class DebateTests(unittest.TestCase):
    """Five questions, and the art of not answering them."""

    def invited(self) -> LongGrassGame:
        """Return a game in which seat 0 has just landed on a debate space."""

        game = make_game()
        game.players[0].position = 5
        load_dice(game, 1, 1)
        game.roll()
        return game

    def reply(self, game: LongGrassGame, kind: str | None) -> None:
        """Choose the line of this kind, wherever it is shown, or let the time run out."""

        assert game.debate is not None
        order = game.debate.orders[game.debate.index]
        game.answer_question(None if kind is None else order.index(kind))

    def test_refusing_to_appear_costs_a_little_support(self) -> None:
        """Then the turn goes on without a debate."""

        game = self.invited()
        self.assertEqual((game.awaiting, game.actor()), ("debate_invite", 0))
        before = support(game)
        self.assertTrue(game.join_debate(False))
        self.assertEqual(support(game), before - settings.DEBATE_REFUSAL_LOSS)
        self.assertEqual(game.awaiting, "action")

    def test_a_perfect_performance_wins_support(self) -> None:
        """Five evasions."""

        game = self.invited()
        before = support(game)
        game.join_debate(True)
        for number in range(settings.DEBATE_QUESTIONS):
            assert game.debate is not None
            self.assertEqual((game.awaiting, game.debate.index), ("debate", number))
            self.reply(game, "evasive")
        self.assertIsNone(game.debate)
        self.assertEqual((support(game), game.awaiting), (before + settings.DEBATE_AWARDS[0][1], "action"))

    def test_answers_gaffes_and_silence_cost_points(self) -> None:
        """Telling the truth, saying something awful and saying nothing in time."""

        game = self.invited()
        before = support(game)
        game.join_debate(True)
        for kind in ("answer", "gaffe", None, "gaffe", "answer"):
            self.reply(game, kind)
        self.assertEqual(debate.score(("answer", "gaffe", "silence", "gaffe", "answer")), -7)
        self.assertEqual(support(game), before + debate.award(("answer", "gaffe", "silence", "gaffe", "answer")))
        self.assertLess(support(game), before)

    def test_no_question_is_asked_twice_in_one_debate(self) -> None:
        """Not even if the pile runs out in the middle and is shuffled again."""

        for seed in range(40):
            game = self.invited()
            game.rng.seed(seed)
            game.question_deck.order = [3, 4]
            game.join_debate(True)
            assert game.debate is not None
            self.assertEqual(len(set(game.debate.questions)), settings.DEBATE_QUESTIONS, f"seed {seed}")

    def test_awards_grow_with_the_score(self) -> None:
        """A better score never wins less, and every possible score has an award."""

        awards = [debate.award(["evasive"] * good + ["gaffe"] * (5 - good)) for good in range(6)]
        self.assertEqual(awards, sorted(awards))
        self.assertLess(awards[0], 0)
        self.assertGreater(awards[-1], 0)

    def test_the_lines_are_shuffled_and_shown_in_that_order(self) -> None:
        """The good line is not always in the same place."""

        places = set()
        for seed in range(12):
            game = make_game(seed=seed)
            # One step before a debate.
            game.players[0].position = 5
            load_dice(game, 1, 1)
            # Loading the dice replaced the generator, so give it another seed for every game.
            game.rng.seed(seed)
            game.roll()
            game.join_debate(True)
            assert game.debate is not None
            question, lines = game.debate_lines()
            order = game.debate.orders[0]
            self.assertEqual(lines, [question.lines[kind] for kind in order])
            places.add(order.index("evasive"))
        # In a dozen debates the evasive line has been first, second and third.
        self.assertEqual(places, {0, 1, 2})

    def test_only_the_three_lines_can_be_chosen(self) -> None:
        """A fourth does nothing, and so does answering when there is no debate."""

        game = self.invited()
        self.assertFalse(game.answer_question(0))
        game.join_debate(True)
        self.assertFalse(game.answer_question(3))
        self.assertFalse(game.join_debate(True))


class HeadlineTests(unittest.TestCase):
    """Breaking news changes things at once."""

    def apply(self, *effects: Effect) -> tuple[LongGrassGame, list[int], list[int]]:
        """Return a game after seat 0 drew these effects, with each player's change in support and funds.

        Seat 1 governs with seat 2; seat 3 has the most months and seat 0 the fewest.
        """

        game = make_game()
        set_house(game, (150, 120, 90, 60), {"tdp": 30})
        govern(game, 1, {2: 3})
        for player, months in zip(game.players, (0, 12, 5, 24), strict=True):
            player.months = months
        before = [(support(game, seat), game.players[seat].funds) for seat in range(4)]
        game._apply_headline(game.players[0], HeadlineCard("News", "It happens.", effects))
        return (game, [support(game, seat) - before[seat][0] for seat in range(4)],
                [game.players[seat].funds - before[seat][1] for seat in range(4)])

    def test_support_changes_for_the_right_parties(self) -> None:
        """Every target means what its name says."""

        for who, changed in (("you", (0,)), ("government", (1, 2)), ("opposition", (0, 3)),
                             ("everyone", (0, 1, 2, 3)), ("leader", (3,)), ("last", (0,))):
            for amount in (2, -2):
                with self.subTest(who=who, amount=amount):
                    _game, changes, _funds = self.apply(Effect(who, "support", amount))
                    self.assertEqual(changes, [amount if seat in changed else 0 for seat in range(4)])

    def test_funds_change_but_never_below_zero(self) -> None:
        """Nobody goes into debt over a headline."""

        self.assertEqual(self.apply(Effect("everyone", "funds", 5))[2], [5, 5, 5, 5])
        self.assertEqual(self.apply(Effect("you", "funds", -900))[0].players[0].funds, 0)

    def test_the_economy_and_goodwill(self) -> None:
        """The economy changes for everybody; goodwill is one bloc's feeling for the player."""

        game, changes, _funds = self.apply(Effect("everyone", "economy", -1))
        self.assertEqual((game.economy, changes), (settings.STARTING_ECONOMY - 1, [0, 0, 0, 0]))
        game, _changes, _funds = self.apply(Effect("you", "goodwill", 1))
        self.assertEqual(sum(row[0] for row in game.goodwill.values()), 1)
        liked = next(bloc for bloc, row in game.goodwill.items() if row[0])
        self.assertGreater(game.bloc_seats[liked], 0)

    def test_landing_on_the_news_shows_it(self) -> None:
        """The card is announced in the middle of the board and the turn goes on."""

        game = make_game()
        game.headline_deck.order = [0]
        game.players[0].position = 1
        load_dice(game, 1, 1)
        game.roll()
        assert game.bulletin is not None
        self.assertEqual((game.bulletin.kind, game.bulletin.title), ("headline", HEADLINES[0].title))
        self.assertIn("Government +2 support", game.bulletin.text)
        self.assertEqual(game.awaiting, "action")

    def test_a_card_about_you_names_the_party(self) -> None:
        """Everybody reads the news, so "you" could be anybody. The title says who is meant, as for a scandal."""

        for title, words in (("Think tank praises think tanks", "Congress +Rs 10 cr"),
                             ("Bloc is open to talks, closed to talks and busy", "A bloc likes Congress more")):
            with self.subTest(title):
                game = make_game()
                skip_to(game, 1)
                # Seat 1, led by the computer, lands on Breaking News and draws this very card.
                game.headline_deck.order = [[card.title for card in HEADLINES].index(title)]
                game.players[1].position = 1
                load_dice(game, 1, 1)
                game.roll()
                assert game.bulletin is not None
                self.assertEqual(game.bulletin.title, f"Congress: {title}")
                self.assertIn(words, game.bulletin.text)
                self.assertNotIn("You +", game.bulletin.text)


if __name__ == "__main__":
    unittest.main()
