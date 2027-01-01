"""AI checks: the computer players keep to the rules and play with some sense.

Whole games prove that no level ever gets stuck or tries something illegal.
The other tests set up one clear-cut situation each and use ``SHARP``, a
player without any random error, so they fail if the judgement itself breaks.
"""

from __future__ import annotations

import sys
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from table import (
    break_scandal,
    govern,
    load_dice,
    make_game,
    new_game,
    set_house,
    sign,
    skip_to,
    table_bill,
    to_action,
)

import ai
import settings
from board_data import MAJORITY
from cards import BILLS
from game import LongGrassGame
from models import BuriedFile, Formation, Government

SHARP = ai.Profile("Sharp", wit=1.0, noise=0.0)
# A game takes about 360 decisions; one that needs nearly ten times as many is stuck.
PATIENCE = 3000


def land_on(game: LongGrassGame, position: int) -> None:
    """Let the current player roll a double one onto this space."""

    game.players[game.current].position = position - 1
    load_dice(game, 1, 1)
    game.roll()


def play_out(game: LongGrassGame, profiles: tuple[ai.Profile, ...]) -> None:
    """Let the AI finish a game; each seat plays with its own profile."""

    for _ in range(PATIENCE):
        if game.phase != "playing":
            return
        ai.take_action(game, profiles[game.actor()])
    raise AssertionError(f"still {game.awaiting} after {PATIENCE} decisions")


class WholeGameTests(unittest.TestCase):
    """Complete games in which every seat is played by the computer."""

    def test_every_level_finishes_its_games(self) -> None:
        """No level gets stuck, and every decision is one the engine accepts."""

        for key, profile in ai.PROFILES.items():
            for seed in range(5):
                with self.subTest(level=key, seed=seed):
                    game = new_game(humans=(), seed=seed)
                    play_out(game, (profile,) * 4)
                    self.assertEqual(game.year, settings.TOTAL_YEARS)

    def test_the_game_s_own_level_is_the_default(self) -> None:
        """The window calls ``take_action(game)`` and the level chosen at the start applies."""

        game = new_game(humans=(), seed=1)
        game.ai_profile = "kingmaker"
        ai.take_action(game)
        self.assertEqual(len(game.players[0].lobbies), 1)

    def test_a_seed_always_plays_the_same_game(self) -> None:
        """The AI's errors come from the game's own luck, so a batch can be repeated."""

        endings = []
        for _ in range(2):
            game = new_game(humans=(), seed=3)
            play_out(game, (ai.PROFILES["minister"],) * 4)
            endings.append([(player.months, player.funds, player.support) for player in game.players])
        self.assertEqual(endings[0], endings[1])

    def test_better_players_win_more_often(self) -> None:
        """Two kingmakers and two backbenchers share a table, and change seats halfway."""

        wins: Counter[str] = Counter()
        for seed in range(24):
            keys = ("kingmaker", "backbencher") * 2 if seed % 2 else ("backbencher", "kingmaker") * 2
            game = new_game(humans=(), seed=seed)
            play_out(game, tuple(ai.PROFILES[key] for key in keys))
            wins[keys[game.standings()[0].index]] += 1
        self.assertGreaterEqual(wins["kingmaker"], 16, wins)


class GovernmentTests(unittest.TestCase):
    """Building coalitions, and joining them."""

    def forming(self, seats: tuple[int, int, int, int], order: tuple[int, ...] = (1, 0, 2, 3),
                **blocs: int) -> LongGrassGame:
        """Return a game in which ``order[0]`` is about to form a government."""

        game = make_game()
        set_house(game, seats, blocs)
        game.government = None
        game.formation = Formation(list(order), settings.FORMATION_TRIES, fallen=False)
        game.agenda.insert(0, ("designate",))
        game._advance()
        return game

    def test_it_governs_with_blocs_if_they_are_enough(self) -> None:
        """A rival partner scores months too, so the blocs come first."""

        game = self.forming((90, 210, 90, 33), tdp=40, jdu=40, bjd=20, ind=20)
        ai.take_action(game, SHARP)
        assert game.government is not None
        self.assertEqual((game.government.pm, game.government.partners), (1, {}))
        self.assertGreaterEqual(game.government_seats(), MAJORITY)

    def test_it_invites_a_rival_if_the_blocs_are_not_enough(self) -> None:
        """With 160 seats and a few small blocs there is no other way."""

        game = self.forming((130, 160, 120, 100), tdp=20, jdu=13)
        ai.take_action(game, SHARP)
        self.assertEqual(game.awaiting, "invitation")

    def test_it_offers_more_after_a_refusal(self) -> None:
        """The same rival is only asked again with a better offer."""

        game = self.forming((200, 200, 71, 72))
        ai.take_action(game, SHARP)
        assert game.formation is not None
        first = dict(game.formation.offers)
        game.answer_invitation(False)
        while game.awaiting == "invitation":
            game.answer_invitation(False)
        self.assertEqual((game.awaiting, game.actor()), ("formation", 1))
        ai.take_action(game, SHARP)
        second = game.formation.offers
        for rival in set(first) & set(second):
            self.assertGreater(second[rival], first[rival])

    def test_it_gives_up_when_nobody_can_be_persuaded(self) -> None:
        """If every rival has refused all it could offer, it lets the next party try."""

        game = self.forming((200, 200, 71, 72))
        assert game.formation is not None
        game.formation.refusals = {(1, rival): settings.CABINET_POSTS for rival in (0, 2, 3)}
        ai.take_action(game, SHARP)
        self.assertEqual((game.awaiting, game.actor()), ("formation", 0))

    def answer(self, posts: int, seats: tuple[int, int, int, int] = (170, 110, 120, 60), **blocs: int) -> bool:
        """Let human seat 0 offer AI seat 1 ``posts`` posts, and return whether it joins."""

        game = self.forming(seats, (0, 2, 1, 3), **(blocs or {"tdp": 40, "ind": 43}))
        self.assertTrue(game.propose_government(tuple(blocs) or ("tdp",), {1: posts}))
        self.assertEqual((game.awaiting, game.actor()), ("invitation", 1))
        ai.take_action(game, SHARP)
        return game.government is not None

    def test_it_joins_for_its_price_and_not_for_less(self) -> None:
        """``asking_posts`` is what the window shows a human, so it has to be true."""

        game = self.forming((170, 110, 120, 60), (0, 2, 1, 3), tdp=40, ind=43)
        price = ai.asking_posts(game, 1, 0)
        self.assertGreater(price, 1)
        self.assertTrue(self.answer(price))
        self.assertFalse(self.answer(price - 1))

    def test_it_would_rather_lead_than_follow(self) -> None:
        """Next in line, with friends among the blocs, it turns down a fair offer from a leader who needs it."""

        game = self.forming((138, 135, 60, 62), (0, 1, 2, 3), tdp=100, ind=48)
        assert game.formation is not None
        game.formation.refusals = {(0, 2): settings.CABINET_POSTS, (0, 3): settings.CABINET_POSTS}
        self.assertTrue(game.propose_government((), {1: ai.asking_posts(game, 1, 0)}))
        game.goodwill["tdp"][1] = game.goodwill["ind"][1] = settings.MAX_GOODWILL
        ai.take_action(game, SHARP)
        self.assertIsNone(game.government)


class VoteTests(unittest.TestCase):
    """Motions and bills."""

    def opposition(self, pm_seats: int) -> LongGrassGame:
        """Return a game in which seat 0 may act against seat 3's one-party government."""

        game = make_game()
        rest = 543 - pm_seats
        set_house(game, (rest // 2, rest // 4, rest // 4, pm_seats), {"tdp": rest - rest // 2 - 2 * (rest // 4)})
        govern(game, 3)
        to_action(game)
        return game

    def test_it_brings_down_a_government_that_cannot_win(self) -> None:
        """A PM with 90 seats of 543 is an invitation."""

        game = self.opposition(90)
        ai.take_action(game, SHARP)
        self.assertTrue(game.motion_used)

    def test_it_does_not_waste_a_motion(self) -> None:
        """Against 330 seats a motion would only cost support."""

        game = self.opposition(330)
        ai.take_action(game, SHARP)
        self.assertFalse(game.motion_used)

    def test_it_knows_what_follows_if_nobody_can_govern(self) -> None:
        """Then there is an election, or after this term's only snap election the largest party carries on alone."""

        for snap_used, seats, tempted in ((False, 200, True), (True, 200, True), (True, 100, False)):
            with self.subTest(snap_used=snap_used, seats=seats):
                game = make_game()
                set_house(game, (seats, 90, 543 - 180 - seats, 90))
                govern(game, 3)
                game.snap_used = snap_used
                to_action(game)
                # Rivals who all want more posts than a cabinet has.
                with mock.patch.object(ai, "SEATS_PER_ASK", 1):
                    worth = ai.Mind(game, SHARP).judge_move_no_confidence()
                self.assertEqual(worth > 0, tempted)

    def ambitious_partner(self, *seats: int) -> LongGrassGame:
        """Return a game in which seat 0 governs with seat 1 and TDP, and may table a budget."""

        game = make_game()
        set_house(game, seats, {"tdp": 543 - sum(seats)})
        govern(game, 0, {1: 5}, {"tdp": 2})
        table_bill(game, "money")
        to_action(game)
        return game

    def test_a_pm_sees_who_would_gain_by_its_fall(self) -> None:
        """The second largest party would form the next government, so it cannot be trusted with a budget.

        With a small partner, who could only lose its seat at the table, the same budget is safe.
        """

        for seats, tabled in (((150, 130, 110, 100), False), ((200, 80, 110, 100), True)):
            with self.subTest(partner_seats=seats[1]):
                game = self.ambitious_partner(*seats)
                self.assertEqual(ai.Mind(game, SHARP).judge_table_bill(0) > 0, tabled)
                self.assertTrue(game.table_bill(0))
                self.assertEqual((game.awaiting, game.actor()), ("vote", 1))
                ai.take_action(game, SHARP)
                assert game.vote is not None
                self.assertEqual(game.vote.votes[1], "aye" if tabled else "no", "the forecast was right")

    def test_ambition_beats_a_lobby(self) -> None:
        """The road diggers want every budget passed. Seat 2 would be in the next government, and seat 3 would not."""

        for seat, vote in ((2, "no"), (3, "aye")):
            with self.subTest(seat=seat):
                game = self.ambitious_partner(150, 130, 110, 100)
                sign(game, seat, "diggers")
                self.assertEqual(ai.Mind(game, SHARP)._likely_vote(game.players[seat], 0, game.order_paper[0]), vote)

    def test_a_partner_does_not_risk_its_place_for_a_single_post(self) -> None:
        """Whoever votes against their own government has left it, even if the motion fails.

        Seat 2 would have to offer the partners one post more than they have now,
        because it is ahead. That is a gain, but too small for such a risk, and the
        mover has to know that.
        """

        game = make_game()
        # Four parties of nearly the same size. Three of them govern together.
        set_house(game, (115, 94, 116, 108), {"jdu": 22, "sad": 18, "ss": 18, "tdp": 12, "bjd": 7, "npp": 6})
        govern(game, 0, {1: 4, 3: 4})
        game.year = 2
        # Nobody likes to help a party that is so far ahead, so its offers have to be better.
        game.players[2].months = 24
        skip_to(game, 2)
        to_action(game)
        mind = ai.Mind(game, SHARP)
        self.assertEqual([mind._likely_vote(game.players[seat], 2, None) for seat in (1, 3)], ["no", "no"])
        self.assertLess(mind._motion_carried(2), 0.1)
        # Now ask the partners for their real votes.
        game.move_no_confidence()
        for seat in (3, 1):
            self.assertEqual((game.awaiting, game.actor()), ("vote", seat))
            ai.take_action(game, SHARP)
        assert game.last_vote is not None
        self.assertEqual([game.last_vote.votes[seat] for seat in (1, 3)], ["no", "no"], "the forecast was right")

    def test_a_partner_who_would_lead_helps_to_bring_the_government_down(self) -> None:
        """If the mover cannot find a majority, the largest partner is next, and that is worth the risk."""

        game = make_game()
        set_house(game, (110, 200, 33, 200))
        govern(game, 0, {1: 4, 3: 4})
        to_action(game)
        mind = ai.Mind(game, SHARP)
        with mock.patch.object(ai.Mind, "_successor", lambda self, first: Government(1, {3: 4})):
            self.assertEqual(mind._likely_vote(game.players[1], 2, None), "aye")
            self.assertEqual(mind._likely_vote(game.players[3], 2, None), "no")

    def test_a_small_gain_is_not_worth_an_angry_lobby(self) -> None:
        """The same fall tempts a partner without a lobby, and not one that has promised to vote for budgets."""

        for lobbies, vote in (((), "no"), (("diggers",), "aye")):
            with self.subTest(lobbies=lobbies):
                game = self.ambitious_partner(150, 130, 110, 100)
                sign(game, 1, *lobbies)
                mind = ai.Mind(game, SHARP)
                now = game.government
                assert now is not None
                # After the fall seat 2 would govern, and this partner would
                # have one post more than now.
                with mock.patch.object(ai.Mind, "_successor", lambda self, first: Government(2, {1: 6})):
                    self.assertEqual(mind._likely_vote(game.players[1], 0, game.order_paper[0]), vote)

    def test_a_partner_keeps_its_seat_at_the_table(self) -> None:
        """A well-paid partner of a safe government votes against the motion."""

        game = make_game()
        set_house(game, (130, 150, 130, 73), {"tdp": 60})
        govern(game, 1, {2: 5}, {"tdp": 3})
        to_action(game)
        game.move_no_confidence()
        self.assertEqual((game.awaiting, game.actor()), ("vote", 2))
        ai.take_action(game, SHARP)
        assert game.vote is not None
        self.assertEqual(game.vote.votes[2], "no")

    def money_vote(self, *lobbies: str) -> str:
        """Return how opposition seat 2 votes on the PM's money bill, given its lobbies."""

        game = make_game()
        set_house(game, (200, 90, 130, 83), {"tdp": 40})
        govern(game, 0, {3: 4})
        sign(game, 2, *lobbies)
        table_bill(game, "money")
        to_action(game)
        self.assertTrue(game.table_bill(0))
        game.cast_vote("no")
        self.assertEqual(game.actor(), 2)
        ai.take_action(game, SHARP)
        assert game.vote is not None
        return game.vote.votes[2]

    def test_a_lobby_can_turn_a_vote(self) -> None:
        """An opposition party would vote a budget down, unless the road diggers are listening."""

        self.assertEqual(self.money_vote(), "no")
        self.assertEqual(self.money_vote("diggers"), "aye")

    def test_a_pm_does_not_risk_a_budget_it_would_lose(self) -> None:
        """Losing a money bill ends the government, so a weak PM leaves the budget alone."""

        for seats, tabled in (((90, 200, 150, 103), False), ((330, 90, 70, 53), True)):
            with self.subTest(pm_seats=seats[0]):
                game = make_game()
                set_house(game, seats)
                govern(game, 0)
                budgets = [number for number, bill in enumerate(BILLS) if bill.kind == "money"]
                game.order_paper = budgets[:settings.ORDER_PAPER]
                land_on(game, 8)
                self.assertEqual(game.awaiting, "session")
                ai.take_action(game, SHARP)
                self.assertEqual(game.order_paper != budgets[:settings.ORDER_PAPER], tabled)


class ScandalTests(unittest.TestCase):
    """Facing the press."""

    def test_it_never_admits_a_small_scandal_in_office_with_the_kursi_makers(self) -> None:
        """An admission would cost support and the lobby's favour; a denial might cost nothing."""

        game = make_game()
        govern(game, 0)
        sign(game, 0, "kursi")
        break_scandal(game, 0, 1)
        load_dice(game, 6)
        ai.take_action(game, SHARP)
        self.assertIsNone(game.scandal)
        self.assertEqual(game.players[0].lobbies[0].breaks, 0)

    def test_it_blames_its_predecessor_for_the_worst(self) -> None:
        """At severity 4 nothing can be denied, and half the damage is better than all of it."""

        game = make_game()
        govern(game, 1)
        govern(game, 0)
        break_scandal(game, 0, settings.MAX_SEVERITY, dug_up=True)
        ai.take_action(game, SHARP)
        self.assertTrue(game.players[0].blamed)

    def test_an_inquiry_goes_where_the_files_are(self) -> None:
        """A rival with a buried file has more to lose than one without."""

        game = make_game()
        game.long_grass = [BuriedFile(2, 0, 3)]
        land_on(game, 7)
        self.assertEqual(game.awaiting, "inquiry")
        ai.take_action(game, SHARP)
        self.assertEqual((game.awaiting, game.actor()), ("scandal", 2))


class OtherDecisionTests(unittest.TestCase):
    """Dice, lobbies and debates."""

    def test_it_walks_around_a_scandal(self) -> None:
        """From space 0 a five leads to a leaked file and a four to a rally."""

        for dice in ((5, 4), (4, 5)):
            with self.subTest(dice=dice):
                game = make_game()
                load_dice(game, *dice)
                game.roll()
                ai.take_action(game, SHARP)
                self.assertEqual(game.players[0].position, 4)

    def test_it_signs_lobbies_only_while_they_can_still_pay_off(self) -> None:
        """Early on a lobby is worth having; in the last year it only brings trouble."""

        for year, signed in ((0, 1), (settings.TOTAL_YEARS - 1, 0)):
            with self.subTest(year=year):
                game = make_game()
                game.year = year
                land_on(game, 3)
                self.assertEqual(game.awaiting, "lobby")
                ai.take_action(game, SHARP)
                self.assertEqual(len(game.players[game.current].lobbies), signed)

    def test_a_full_economy_cannot_be_reformed_any_further(self) -> None:
        """The bill would still cost support in one region, so it stays on the paper."""

        game = make_game()
        set_house(game, (300, 100, 80, 63))
        govern(game, 0)
        table_bill(game, "reform")
        to_action(game)
        self.assertGreater(ai.Mind(game, SHARP).judge_table_bill(0), 0)
        game.economy = settings.MAX_ECONOMY
        mind = ai.Mind(game, SHARP)
        self.assertEqual(mind._economy(settings.REFORM_ECONOMY), 0)
        self.assertLess(mind.judge_table_bill(0), 0)

    def test_tea_is_wasted_if_it_will_be_forgotten_before_it_helps(self) -> None:
        """Every bloc forgets a point at the end of a term. A first one, won in the last year, does not last."""

        game = make_game()
        set_house(game, (150, 120, 90, 60), {"tdp": 60})
        govern(game, 1)
        game.year = settings.YEARS_PER_TERM - 1
        to_action(game)
        mind = ai.Mind(game, SHARP)
        self.assertEqual(mind.judge_court("tdp"), -mind._money(settings.COURT_COST))
        game.goodwill["tdp"][0] = 1
        self.assertGreater(ai.Mind(game, SHARP).judge_court("tdp"), mind.judge_court("sad"))

    def test_wit_decides_how_a_debate_goes(self) -> None:
        """A perfect player dodges everything, and one without wit dodges nothing."""

        for wit, dodged in ((1.0, settings.DEBATE_QUESTIONS), (0.0, 0)):
            with self.subTest(wit=wit):
                game = make_game()
                land_on(game, 6)
                game.join_debate(True)
                assert game.debate is not None
                marks = game.debate.marks
                while game.awaiting == "debate":
                    ai.take_action(game, ai.Profile("Test", wit=wit, noise=0.0))
                self.assertEqual(marks.count("evasive"), dodged)

    def test_the_largest_party_does_not_contest_its_own_victory(self) -> None:
        """It can only lose by a recount. Not even a careless player asks for one, except perhaps a Backbencher."""

        for seed in range(12):
            game = new_game(humans=(), seed=seed)
            while game.awaiting == "draft":
                ai.take_action(game)
            largest = max(game.players, key=lambda player: player.seats).index
            while game.awaiting == "recount" and game.actor() != largest:
                game.accept_result()
            ai.take_action(game, ai.PROFILES["minister"])
            self.assertEqual(game.players[largest].recounts, settings.STARTING_RECOUNTS, f"seed {seed}")

    def test_a_recount_is_judged_like_the_election_was(self) -> None:
        """In a poor country a party that governed won fewer seats for a reason, and not by bad luck."""

        game = new_game()
        while game.awaiting == "draft":
            ai.take_action(game, SHARP)
        game.players[1].seats = game.players[0].seats + 5
        game.economy = 0
        hopes = []
        for judged in ((), (0,)):
            game.judged = frozenset(judged)
            hopes.append(ai.Mind(game, SHARP).judge_demand_recount("south"))
        self.assertGreater(hopes[0], hopes[1])

    def test_a_recount_is_demanded_only_to_gain_something(self) -> None:
        """The largest party is happy with the count."""

        game = new_game()
        while game.awaiting == "draft":
            ai.take_action(game, SHARP)
        largest = max(game.players, key=lambda player: player.seats).index
        while game.awaiting == "recount" and game.actor() != largest:
            game.accept_result()
        ai.take_action(game, SHARP)
        self.assertEqual(game.players[largest].recounts, settings.STARTING_RECOUNTS)


if __name__ == "__main__":
    unittest.main()
