"""Engine checks for elections, recounts, coalitions and motions of no confidence."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from table import finish_year, govern, make_game, new_house, set_house, settle, skip_to, to_action, vote

import parliament
import settings
from board_data import BLOCS, MAJORITY, TOTAL_SEATS
from game import LongGrassGame


class ElectionTests(unittest.TestCase):
    """The opening election, the scheduled ones and the recounts."""

    def test_the_game_opens_with_an_election(self) -> None:
        """All 543 seats are filled and seat 0 is asked first whether to accept."""

        game = new_house()
        self.assertEqual((game.awaiting, game.actor(), game.election_count), ("recount", 0, 1))
        self.assertEqual(sum(game.house().values()), TOTAL_SEATS)
        self.assertIsNone(game.government)

    def test_a_recount_draws_one_region_again(self) -> None:
        """Only that region changes, the House stays full, and the recount is used up."""

        game = new_house()
        assert game.results is not None
        before = {region: dict(result) for region, result in game.results.items()}
        with mock.patch.object(parliament, "SWING", 0.9):
            self.assertTrue(game.demand_recount("heartland"))
        self.assertEqual(game.actor(), 1)
        self.assertEqual(game.players[0].recounts, settings.STARTING_RECOUNTS - 1)
        for region, result in game.results.items():
            with self.subTest(region=region):
                (self.assertNotEqual if region == "heartland" else self.assertEqual)(result, before[region])
        self.assertEqual(sum(game.house().values()), TOTAL_SEATS)

    def test_a_party_without_recounts_is_not_asked(self) -> None:
        """Accepting keeps the recount for later; spending it means the next result just stands."""

        game = new_house()
        game.demand_recount("north")
        while game.awaiting == "recount":
            game.accept_result()
        self.assertEqual([player.recounts for player in game.players], [0, 1, 1, 1])
        game.agenda.insert(0, ("election", False))
        game._advance()
        asked = []
        while game.awaiting == "recount":
            asked.append(game.actor())
            game.accept_result()
        self.assertEqual(asked, [1, 2, 3])

    def test_the_government_in_office_is_judged_on_the_economy(self) -> None:
        """The count is told who governs and how the economy stands."""

        game = make_game()
        govern(game, 2, {3: 2})
        game.economy = 8
        game.year = settings.YEARS_PER_TERM - 1
        with mock.patch.object(parliament, "hold_election", wraps=parliament.hold_election) as count:
            finish_year(game)
        (_support, office, economy, _rng), _ = count.call_args
        self.assertEqual((set(office), economy), ({2, 3}, 8))

    def test_goodwill_fades_at_a_scheduled_election(self) -> None:
        """A bloc remembers a favour for one term, and then a little less."""

        game = make_game()
        game.goodwill["tdp"] = [3, 1, 0, 0]
        game.year = settings.YEARS_PER_TERM - 1
        finish_year(game)
        self.assertEqual(game.goodwill["tdp"], [2, 0, 0, 0])


class FormationTests(unittest.TestCase):
    """Turning seats into a government."""

    def hung_house(self, seats: tuple[int, int, int, int] = (150, 120, 90, 60), **blocs: int) -> LongGrassGame:
        """Return a game in which seat 0's party has been asked to form a government."""

        game = new_house()
        while game.awaiting == "recount":
            game.accept_result()
        set_house(game, seats, blocs or {"tdp": 40, "jdu": 30, "bjd": 20})
        game.agenda.insert(0, ("form", None, None))
        game._advance()
        return game

    def test_the_largest_party_is_asked_first(self) -> None:
        """Then the others in order of size."""

        game = self.hung_house((90, 150, 60, 120))
        asked = [game.actor()]
        while game.awaiting == "formation" and len(asked) < 4:
            game.pass_formation()
            asked.append(game.actor())
        self.assertEqual(asked, [1, 3, 0, 2])

    def test_a_party_with_a_majority_can_govern_alone(self) -> None:
        """272 seats need no partner."""

        game = self.hung_house((MAJORITY, 100, 90, 60), tdp=20)
        self.assertTrue(game.propose_government((), {}))
        assert game.government is not None
        self.assertEqual((game.government.pm, game.government.partners, game.government.blocs), (0, {}, {}))
        self.assertFalse(game.is_minority())

    def test_blocs_join_for_ministries(self) -> None:
        """A bloc's price is one post for every few seats, less any goodwill, and at least one."""

        game = self.hung_house((200, 100, 90, 60), tdp=40, jdu=30, bjd=10)
        price = -(-40 // settings.SEATS_PER_POST)
        self.assertEqual(game.bloc_price("tdp", 0), price)
        game.goodwill["tdp"][0] = 1
        self.assertEqual(game.bloc_price("tdp", 0), price - 1)
        game.goodwill["bjd"][0] = settings.MAX_GOODWILL
        self.assertEqual(game.bloc_price("bjd", 0), 1)
        self.assertTrue(game.propose_government(("tdp", "jdu", "bjd"), {}))
        assert game.government is not None
        self.assertEqual(game.government.blocs, {"tdp": price - 1, "jdu": game.bloc_price("jdu", 0), "bjd": 1})
        self.assertEqual(game.awaiting, "pre_roll")

    def test_the_news_says_with_whom_a_government_is_formed(self) -> None:
        """With partners, without a majority, or with nobody because nobody is needed."""

        for seats, blocs, words in (
            ((150, 120, 90, 60), ("tdp", "jdu", "bjd"), "It holds 280 seats, with TDP, JD(U), BJD."),
            ((280, 60, 40, 30), (), "It holds 280 seats, all of them its own."),
        ):
            with self.subTest(words):
                game = self.hung_house(seats, tdp=60, jdu=40, bjd=30)
                self.assertTrue(game.propose_government(blocs, {}))
                assert game.bulletin is not None
                self.assertEqual(game.bulletin.text, words)

    def test_all_the_news_can_be_told(self) -> None:
        """Several things can happen at once. The window gets every bulletin, oldest first, and each only once."""

        game = self.hung_house((280, 60, 40, 30))
        game.drain_news()
        game.agenda.insert(0, ("scandal", 1, 0, 1, False))
        game.propose_government((), {})
        news = game.drain_news()
        self.assertEqual([bulletin.kind for bulletin in news], ["government", "scandal"])
        self.assertEqual(news[-1], game.bulletin)
        self.assertEqual(game.drain_news(), [])

    def test_impossible_proposals_are_refused_with_a_reason(self) -> None:
        """Too few seats, too many posts, partners who do not exist: the engine says why."""

        game = self.hung_house((150, 120, 90, 60), tdp=40, jdu=30, bjd=20)
        # A word from the reason, the blocs that are asked, and the posts offered to rivals.
        for reason, blocs, offers in (
            ("272", ("tdp", "jdu", "bjd"), {}),
            ("posts", ("tdp", "jdu"), {1: settings.CABINET_POSTS}),
            ("no seats", ("sad",), {1: 3}),
            ("rival", (), {0: 3, 1: 3}),
            ("post", (), {1: 0}),
        ):
            with self.subTest(reason=reason):
                problem = game.proposal_error(blocs, offers)
                assert problem is not None
                self.assertIn(reason, problem)
                self.assertFalse(game.propose_government(blocs, offers))
        self.assertEqual(game.awaiting, "formation")

    def test_an_invited_rival_decides(self) -> None:
        """Accepting makes a coalition with the posts that were offered."""

        game = self.hung_house((150, 120, 90, 60))
        self.assertTrue(game.propose_government(("tdp",), {1: 4}))
        self.assertEqual((game.awaiting, game.actor()), ("invitation", 1))
        self.assertIsNone(game.government)
        self.assertTrue(game.answer_invitation(True))
        assert game.government is not None
        self.assertEqual((game.government.pm, game.government.partners), (0, {1: 4}))
        self.assertEqual(game.posts_of(1), 4)
        self.assertEqual(game.posts_of(0), settings.CABINET_POSTS - 4 - game.bloc_price("tdp", 0))
        self.assertEqual((game.posts_of(2), game.awaiting), (0, "pre_roll"))

    def test_a_refusal_leaves_one_more_try_and_then_the_next_party(self) -> None:
        """A rival who said no must be offered more posts to be asked again."""

        game = self.hung_house((150, 120, 90, 60))
        game.propose_government(("tdp",), {1: 4})
        game.answer_invitation(False)
        self.assertEqual((game.awaiting, game.actor()), ("formation", 0))
        self.assertIn("refused", str(game.proposal_error(("tdp",), {1: 4})))
        self.assertIsNone(game.proposal_error(("tdp",), {1: 5}))
        game.propose_government(("tdp",), {1: 5})
        game.answer_invitation(False)
        self.assertEqual((game.awaiting, game.actor()), ("formation", 1))
        self.assertIsNone(game.proposal_error(("tdp",), {0: 4}))

    def test_enough_acceptances_are_enough(self) -> None:
        """Two rivals are invited, one refuses, and the other still brings a majority."""

        game = self.hung_house((180, 120, 90, 60), tdp=40)
        game.propose_government((), {1: 4, 2: 3})
        game.answer_invitation(True)
        self.assertEqual(game.actor(), 2)
        game.answer_invitation(False)
        assert game.government is not None
        self.assertEqual(game.government.partners, {1: 4})

    def test_if_everybody_fails_the_largest_governs_without_a_majority(self) -> None:
        """Play never gets stuck: there is always a government."""

        game = self.hung_house((90, 150, 60, 120))
        for _ in range(4):
            self.assertTrue(game.pass_formation())
        assert game.government is not None
        self.assertEqual((game.government.pm, game.government.partners, game.government.blocs), (1, {}, {}))
        self.assertTrue(game.is_minority())
        self.assertEqual(game.awaiting, "pre_roll")

    def test_the_simple_coalitions_are_ready_to_propose(self) -> None:
        """Each of the suggestions is legal as it stands, and one needs no rival if the blocs are enough."""

        game = self.hung_house((200, 120, 80, 40), tdp=40, jdu=40, bjd=20)
        suggestions = game.simple_coalitions()
        self.assertGreaterEqual(len(suggestions), 4)
        for blocs, offers in suggestions:
            self.assertIsNone(game.proposal_error(blocs, offers))
        self.assertIn({}, [offers for _blocs, offers in suggestions])

    def test_a_government_needs_somebody_forming_it(self) -> None:
        """Outside a formation no proposal makes sense, and nobody holds a post while there is no government."""

        self.assertIsNotNone(make_game().proposal_error((), {}))
        self.assertEqual(self.hung_house().posts_of(0), 0)

    def test_a_party_without_seats_is_never_asked(self) -> None:
        """Nor can it be invited."""

        game = self.hung_house((200, 150, 0, 60))
        self.assertIsNotNone(game.proposal_error((), {1: 3, 2: 1}))
        for _ in range(3):
            game.pass_formation()
        self.assertEqual(game.awaiting, "pre_roll")


class MotionTests(unittest.TestCase):
    """A motion of no confidence and what follows."""

    def ready(self, mover: int = 1, partners: dict[int, int] | None = None,
              blocs: dict[str, int] | None = None) -> LongGrassGame:
        """Return a game in which seat 0 governs 150-120-90-60 and ``mover`` may act."""

        game = make_game()
        skip_to(game, mover)
        set_house(game, (150, 120, 90, 60), {"tdp": 60, "jdu": 40})
        govern(game, 0, partners, blocs)
        to_action(game)
        return game

    def test_only_the_opposition_can_move_and_once_a_year(self) -> None:
        """Neither the PM nor a partner may, and a second motion must wait."""

        self.assertFalse(self.ready(mover=0).move_no_confidence())
        self.assertFalse(self.ready(mover=1, partners={1: 2}).move_no_confidence())
        game = self.ready()
        game.motion_used = True
        self.assertFalse(game.move_no_confidence())
        game.motion_used = False
        self.assertTrue(game.move_no_confidence())
        self.assertTrue(game.motion_used)

    def test_the_mover_and_the_pm_vote_without_being_asked(self) -> None:
        """Only the other two parties have to decide."""

        game = self.ready()
        game.move_no_confidence()
        assert game.vote is not None
        self.assertEqual(game.vote.votes, {1: "aye", 0: "no"})
        self.assertEqual((game.awaiting, game.actor()), ("vote", 2))
        game.cast_vote("abstain")
        self.assertEqual(game.actor(), 3)

    def test_a_motion_that_carries_brings_the_government_down(self) -> None:
        """Then the mover's party is the first to try, and the fallen PM the last."""

        game = self.ready()
        game.move_no_confidence()
        vote(game, p2="aye", p3="aye")
        self.assertIsNone(game.government)
        asked = [game.actor()]
        while game.awaiting == "formation" and len(asked) < 4:
            game.pass_formation()
            asked.append(game.actor())
        self.assertEqual(asked, [1, 2, 3, 0])

    def test_a_motion_that_fails_embarrasses_the_mover(self) -> None:
        """The government carries on and the mover loses support."""

        game = self.ready(blocs={"tdp": 4, "jdu": 3})
        before = sum(game.players[1].support.values())
        game.move_no_confidence()
        vote(game, p2="abstain", p3="abstain")
        assert game.government is not None
        self.assertEqual(game.government.pm, 0)
        self.assertEqual(sum(game.players[1].support.values()), before - settings.FAILED_MOTION_LOSS)
        self.assertEqual((game.current, game.awaiting), (2, "pre_roll"))

    def test_blocs_in_the_government_stand_by_it(self) -> None:
        """150 + 60 + 40 beat 120 + 90."""

        game = self.ready(blocs={"tdp": 4, "jdu": 3})
        game.move_no_confidence()
        vote(game, p2="aye", p3="abstain")
        assert game.last_vote is not None
        self.assertEqual((game.last_vote.tally.ayes, game.last_vote.tally.noes), (210, 250))

    def test_a_courted_bloc_changes_sides(self) -> None:
        """Enough goodwill towards the mover outweighs a ministry, and the bloc leaves the government."""

        game = self.ready(blocs={"tdp": 4, "jdu": 3})
        game.goodwill["tdp"] = [0, settings.MAX_GOODWILL, 0, 0]
        game.move_no_confidence()
        vote(game, p2="abstain", p3="no")
        assert game.last_vote is not None and game.government is not None
        self.assertEqual(game.last_vote.votes["tdp"], "aye")
        self.assertEqual(game.last_vote.votes["jdu"], "no")
        self.assertNotIn("tdp", game.government.blocs)
        self.assertIn("jdu", game.government.blocs)

    def test_outside_blocs_follow_their_friends_or_stay_away(self) -> None:
        """Without goodwill they abstain."""

        game = self.ready()
        game.goodwill["jdu"] = [2, 0, 0, 0]
        game.move_no_confidence()
        vote(game, p2="abstain", p3="abstain")
        assert game.last_vote is not None
        self.assertEqual((game.last_vote.votes["jdu"], game.last_vote.votes["tdp"]), ("no", "abstain"))

    def test_a_partner_who_votes_for_the_motion_has_left(self) -> None:
        """Even if the government survives."""

        game = self.ready(mover=2, partners={1: 3, 3: 1}, blocs={"tdp": 4, "jdu": 3})
        game.move_no_confidence()
        vote(game, p1="no", p3="aye")
        assert game.government is not None
        self.assertEqual(game.government.partners, {1: 3})

    def test_if_nobody_can_govern_there_is_one_snap_election_a_term(self) -> None:
        """The second time in a term, the largest party carries on without a majority."""

        game = self.ready()
        # The government falls, and all four parties pass: a snap election.
        elections, year = game.election_count, game.year
        game.move_no_confidence()
        vote(game, p2="aye", p3="aye")
        for _ in range(4):
            game.pass_formation()
        self.assertEqual((game.election_count, game.awaiting), (elections + 1, "recount"))
        settle(game)
        # Then the same year goes on where it was.
        self.assertEqual((game.year, game.awaiting), (year, "pre_roll"))
        # The whole story once more in the same term.
        set_house(game, (150, 120, 90, 60))
        govern(game, 0)
        game.motion_used = False
        game.current = 1
        to_action(game)
        game.move_no_confidence()
        vote(game, p2="aye", p3="aye")
        settle(game)
        self.assertEqual(game.election_count, elections + 1)
        # This time there is no election, and the largest party governs without a majority.
        assert game.government is not None
        self.assertTrue(game.is_minority())

    def test_a_motion_can_be_moved_again_next_year(self) -> None:
        """The limit is one a year, not one a game."""

        game = self.ready(blocs={"tdp": 4, "jdu": 3})
        game.move_no_confidence()
        vote(game, p2="abstain", p3="abstain")
        finish_year(game)
        self.assertFalse(game.motion_used)

    def test_votes_must_be_real_votes(self) -> None:
        """Anything but aye, no or abstain is ignored."""

        game = self.ready()
        game.move_no_confidence()
        self.assertFalse(game.cast_vote("maybe"))
        self.assertEqual(game.actor(), 2)


class HouseTests(unittest.TestCase):
    """Reading the House."""

    def test_the_house_lists_players_and_blocs(self) -> None:
        """Seats by holder, always 543 in all."""

        game = make_game()
        self.assertEqual(set(game.house()), {0, 1, 2, 3, *BLOCS})

    def test_government_seats_count_every_member(self) -> None:
        """The PM's party, partner parties and blocs."""

        game = make_game()
        set_house(game, (150, 120, 90, 60), {"tdp": 30})
        govern(game, 0, {2: 3}, {"tdp": 2})
        self.assertEqual(game.government_seats(), 270)
        self.assertTrue(game.is_minority())


if __name__ == "__main__":
    unittest.main()
