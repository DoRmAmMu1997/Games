"""Engine checks for the lobbies: the draft, signing, every perk and every string."""

from __future__ import annotations

import sys
import unittest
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
    sign,
    skip_to,
    table_bill,
    to_action,
    vote,
)

import debate
import settings
from board_data import REGION_KEYS
from cards import BILLS
from game import LongGrassGame
from lobbies import LOBBIES


def happy(game: LongGrassGame, seat: int, key: str) -> bool:
    """Return whether a player's lobby is giving its perk."""

    return game.has_perk(game.players[seat], key)


class DraftTests(unittest.TestCase):
    """Before the first election, everybody signs their first lobby."""

    def test_everybody_is_dealt_two_and_keeps_one(self) -> None:
        """All eight are dealt. The four that are turned down go on offer."""

        game = new_game()
        self.assertEqual({key for deal in game.deals for key in deal}, set(LOBBIES))
        for seat in range(4):
            self.assertEqual((game.awaiting, game.actor(), game.election_count), ("draft", seat, 0))
            kept, left = game.deals[seat]
            self.assertFalse(game.pick_lobby(game.deals[(seat + 1) % 4][0]))
            self.assertTrue(game.pick_lobby(kept))
            self.assertEqual([deal.key for deal in game.players[seat].lobbies], [kept])
            self.assertIn(left, game.market)
        self.assertEqual((len(game.market), game.election_count), (4, 1))


class SigningTests(unittest.TestCase):
    """The lobby spaces."""

    def land(self, *mine: str, market: tuple[str, ...] = ("toll", "panel")) -> LongGrassGame:
        """Return a game in which seat 0, with these lobbies, has just landed on a lobby space."""

        game = make_game()
        sign(game, 0, *mine)
        sign(game, 1, *(key for key in LOBBIES if key not in mine and key not in market))
        game.players[0].position = 2
        load_dice(game, 1, 1)
        game.roll()
        return game

    def test_a_lobby_on_offer_can_be_signed(self) -> None:
        """It leaves the market and is happy from the start."""

        game = self.land("kursi")
        self.assertEqual((game.awaiting, game.actor()), ("lobby", 0))
        self.assertEqual(set(game.lobby_offers(game.players[0])), {"toll", "panel"})
        self.assertFalse(game.sign_lobby("gifts"))
        self.assertTrue(game.sign_lobby("toll"))
        self.assertEqual([deal.key for deal in game.players[0].lobbies], ["kursi", "toll"])
        self.assertEqual((game.market, happy(game, 0, "toll")), (["panel"], True))

    def test_an_offer_can_be_declined(self) -> None:
        """Every lobby has a string, so sometimes the best deal is none."""

        game = self.land()
        self.assertTrue(game.sign_lobby(None))
        self.assertEqual((game.players[0].lobbies, game.awaiting), ([], "action"))

    def test_an_upset_lobby_can_be_lured_away(self) -> None:
        """From whichever rival has disappointed it; a happy one stays where it is."""

        game = make_game()
        sign(game, 1, "toll", "panel")
        game.market = []
        game.players[1].lobbies[0].upset_until = game.year + 1
        self.assertEqual(game.lobby_offers(game.players[0]), ["toll"])
        game.players[0].position = 2
        load_dice(game, 1, 1)
        game.roll()
        game.sign_lobby("toll")
        self.assertEqual([deal.key for deal in game.players[1].lobbies], ["panel"])
        self.assertEqual((game.players[0].lobbies[0].breaks, happy(game, 0, "toll")), (0, True))

    def test_three_lobbies_are_the_limit(self) -> None:
        """With a full house, or nothing on offer, there is only tea and a small donation."""

        for game in (self.land("kursi", "gifts", "resort"), self.land(market=())):
            self.assertEqual(game.awaiting, "action")
            self.assertEqual(game.players[0].funds, settings.STARTING_FUNDS + settings.LOBBY_TEA)


class PerkTests(unittest.TestCase):
    """What each lobby is good for."""

    def test_kursi_makers_slow_the_loss_of_support(self) -> None:
        """A PM loses less each year. It is one chair, so a partner gets nothing out of it."""

        losses = []
        for lobbies, pm in (((), 0), (("kursi",), 0), (("kursi",), 1)):
            game = make_game()
            govern(game, pm, {1 - pm: 3})
            sign(game, 0, *lobbies)
            before = sum(game.players[0].support.values())
            finish_year(game)
            losses.append(before - sum(game.players[0].support.values()))
        self.assertEqual(losses, [settings.WEARINESS_PM, settings.WEARINESS_PM - settings.KURSI_RELIEF,
                                  settings.WEARINESS_PARTNER])

    def test_road_diggers_pay_every_year(self) -> None:
        """On top of the ordinary income."""

        game = make_game()
        plain = game.yearly_income(game.players[0])
        sign(game, 0, "diggers")
        self.assertEqual(game.yearly_income(game.players[0]), plain + settings.DIGGERS_FUNDS)

    def test_gift_suppliers_reward_populist_bills(self) -> None:
        """One point in the first region the bill names, whoever brought it."""

        game = make_game()
        set_house(game, (150, 120, 90, 60))
        govern(game, 0)
        sign(game, 2, "gifts")
        bill = BILLS[table_bill(game, "populist")]
        before = dict(game.players[2].support)
        to_action(game)
        game.table_bill(0)
        vote(game, p1="abstain", p2="aye", p3="abstain")
        gains = [game.players[2].support[region] - before[region] for region in bill.regions]
        self.assertEqual(gains, [settings.POPULIST_AYE + settings.GIFTS_GAIN, settings.POPULIST_AYE])

    def test_toll_operators_collect_at_every_corner(self) -> None:
        """A rival that reaches or passes a corner pays; the owner does not, and nobody goes into debt."""

        for seat, start, funds, paid in ((1, 5, 40, settings.TOLL), (1, 8, 40, 0), (1, 5, 2, 2), (0, 5, 40, 0)):
            with self.subTest(seat=seat, start=start, funds=funds):
                game = make_game()
                skip_to(game, seat)
                sign(game, 0, "toll")
                game.players[seat].position, game.players[seat].funds = start, funds
                owner = game.players[0].funds
                load_dice(game, 3, 3)
                game.roll()
                self.assertEqual(game.players[0].funds, owner + paid)
                if seat:
                    self.assertEqual(game.players[seat].funds, funds - paid)

    def test_panel_shows_mistake_one_gaffe_for_wisdom(self) -> None:
        """The first is as good as an evasion, the second counts in full."""

        game = make_game()
        sign(game, 0, "panel")
        game.players[0].position = 5
        load_dice(game, 1, 1)
        game.roll()
        game.join_debate(True)
        assert game.debate is not None
        for _ in range(2):
            game.answer_question(game.debate.orders[game.debate.index].index("gaffe"))
        self.assertEqual(game.debate.marks, ["wisdom", "gaffe"])
        self.assertEqual(settings.DEBATE_MARKS["wisdom"], settings.DEBATE_MARKS["evasive"])

    def test_garland_makers_keep_campaigns_cheap(self) -> None:
        """Each further one this term costs a little more, but not as much more as everybody else pays."""

        game = make_game()
        game.players[0].campaigns = game.players[1].campaigns = 3
        sign(game, 0, "garland")
        steps = (settings.GARLAND_STEP, settings.CAMPAIGN_STEP)
        self.assertLess(*steps)
        self.assertEqual([game.campaign_price(player) for player in game.players[:2]],
                         [settings.CAMPAIGN_COST + 3 * step for step in steps])

    def test_the_paperwork_union_loses_files_for_good(self) -> None:
        """Kicking costs nothing, and the file never reaches the long grass."""

        game = make_game()
        sign(game, 0, "paperwork")
        game.players[0].funds = 0
        break_scandal(game, 0, 3)
        self.assertEqual(game.kick_price(), 0)
        self.assertTrue(game.respond_scandal("kick"))
        self.assertEqual((game.players[0].funds, game.long_grass, game.scandal), (0, [], None))

    def test_resort_owners_win_a_friend_every_year(self) -> None:
        """One bloc with members enjoys the hospitality and likes the party more."""

        game = make_game()
        set_house(game, (150, 120, 90, 60), {"tdp": 30, "jdu": 20})
        sign(game, 0, "resort")
        for _ in range(3):
            finish_year(game)
        liking = {bloc: row for bloc, row in game.goodwill.items() if any(row)}
        self.assertLessEqual(set(liking), {"tdp", "jdu", "ind"})
        self.assertEqual([sum(row[seat] for row in liking.values()) for seat in range(4)], [3, 0, 0, 0])


class StringTests(unittest.TestCase):
    """What breaks a promise, and what a broken promise costs."""

    def after_vote(self, lobby: str, kind: str, choice: str) -> LongGrassGame:
        """Return a game after seat 1, holding ``lobby``, has voted on the PM's bill."""

        game = make_game()
        set_house(game, (300, 120, 90, 30))
        govern(game, 0)
        sign(game, 1, lobby)
        table_bill(game, kind)
        to_action(game)
        game.table_bill(0)
        vote(game, p1=choice, p2="abstain", p3="abstain")
        return game

    def test_four_lobbies_watch_the_votes(self) -> None:
        """Three want an aye, so abstaining will not do; the paperwork union only minds an aye."""

        for lobby, kind, good, bad in (
            ("diggers", "money", ("aye",), ("no", "abstain")),
            ("gifts", "populist", ("aye",), ("no", "abstain")),
            ("toll", "sell_off", ("aye",), ("no", "abstain")),
            ("paperwork", "reform", ("no", "abstain"), ("aye",)),
        ):
            for choice in (*good, *bad):
                with self.subTest(lobby=lobby, choice=choice):
                    game = self.after_vote(lobby, kind, choice)
                    self.assertEqual(happy(game, 1, lobby), choice in good)
                    self.assertEqual(game.players[1].lobbies[0].breaks, int(choice in bad))

    def test_a_lobby_does_not_mind_other_kinds_of_bill(self) -> None:
        """The gift suppliers have no view on reforms."""

        self.assertTrue(happy(self.after_vote("gifts", "reform", "no"), 1, "gifts"))

    def test_the_mover_is_bound_too(self) -> None:
        """Bringing a reform while the paperwork union pays you is a broken promise."""

        game = make_game()
        set_house(game, (300, 120, 90, 30))
        govern(game, 0)
        sign(game, 0, "paperwork")
        table_bill(game, "reform")
        to_action(game)
        game.table_bill(0)
        vote(game, p1="no", p2="no", p3="no")
        self.assertFalse(happy(game, 0, "paperwork"))

    def test_a_party_that_has_no_vote_breaks_no_promise(self) -> None:
        """Without a single seat it is not asked, and the lobby understands."""

        game = make_game()
        set_house(game, (300, 0, 90, 30))
        govern(game, 0)
        sign(game, 1, "toll")
        table_bill(game, "sell_off")
        to_action(game)
        game.table_bill(0)
        vote(game, p2="abstain", p3="abstain")
        self.assertTrue(happy(game, 1, "toll"))

    def test_voting_your_conscience_impresses_the_voters(self) -> None:
        """Defying a lobby in a vote wins a point of support."""

        loyal, rebel = (self.after_vote("toll", "sell_off", choice) for choice in ("aye", "no"))
        self.assertEqual(sum(rebel.players[1].support.values()),
                         sum(loyal.players[1].support.values()) + settings.CONSCIENCE_GAIN)

    def test_kursi_makers_never_want_to_hear_an_admission(self) -> None:
        """While in office, that is. In opposition nobody minds."""

        for pm, still_happy in ((0, False), (1, True)):
            with self.subTest(pm=pm):
                game = make_game()
                govern(game, pm)
                sign(game, 0, "kursi")
                break_scandal(game, 0)
                game.respond_scandal("admit")
                self.assertEqual(happy(game, 0, "kursi"), still_happy)

    def test_panel_shows_expect_you_to_appear(self) -> None:
        """Refusing a debate breaks the promise."""

        game = make_game()
        sign(game, 0, "panel")
        game.players[0].position = 5
        load_dice(game, 1, 1)
        game.roll()
        game.join_debate(False)
        self.assertFalse(happy(game, 0, "panel"))

    def end_term(self, lobby: str, **counts: int) -> LongGrassGame:
        """Return a game just after a term in which seat 0, holding ``lobby``, did so much."""

        game = make_game()
        sign(game, 0, lobby)
        game.year = settings.YEARS_PER_TERM - 1
        for name, count in counts.items():
            setattr(game.players[0], name, count)
        finish_year(game)
        return game

    def test_some_promises_are_checked_at_the_end_of_a_term(self) -> None:
        """Two campaigns for the garland makers, one deal for the resort owners."""

        self.assertFalse(happy(self.end_term("garland", campaigns=1), 0, "garland"))
        self.assertTrue(happy(self.end_term("garland", campaigns=2), 0, "garland"))
        self.assertFalse(happy(self.end_term("resort", deals=0), 0, "resort"))
        self.assertTrue(happy(self.end_term("resort", deals=1), 0, "resort"))

    def test_campaigns_courting_and_poaching_are_counted(self) -> None:
        """A rally is not a campaign, and the counters start again with a new term."""

        game = make_game()
        player = game.players[0]
        set_house(game, (150, 120, 90, 60), {"tdp": 30})
        # The first space is a rally. It is followed by a campaign, and only that one counts.
        load_dice(game, 1, 1)
        game.roll()
        game.hold_rally(False)
        game.campaign("south")
        self.assertEqual((player.campaigns, player.deals), (1, 0))
        # Now seat 1 has tea with a bloc.
        to_action(game)
        player.funds = 100
        game.players[game.current].funds = 100
        game.court("tdp")
        self.assertEqual(game.players[1].deals, 1)
        # Another game, at the end of its term: both counters are back at 0.
        fresh = self.end_term("garland", campaigns=4, deals=3).players[0]
        self.assertEqual((fresh.campaigns, fresh.deals), (0, 0))

    def test_a_new_lobby_waits_for_the_next_full_term(self) -> None:
        """A promise for a term cannot be broken by signing in its last year."""

        game = make_game()
        game.year = settings.YEARS_PER_TERM - 1
        game.market = ["garland"]
        game.players[0].position = 2
        load_dice(game, 1, 1)
        game.roll()
        game.sign_lobby("garland")
        finish_year(game)
        self.assertTrue(happy(game, 0, "garland"))
        self.assertEqual(game.players[0].lobbies[0].breaks, 0)


class MoodTests(unittest.TestCase):
    """Upset lobbies, and lobbies that walk out."""

    def test_an_upset_lobby_sulks_for_a_year(self) -> None:
        """The perk is gone for the rest of this year and all of the next, and then comes back."""

        game = make_game()
        sign(game, 0, "diggers")
        game._break_string(game.players[0], "diggers")
        moods = []
        for _ in range(3):
            moods.append(happy(game, 0, "diggers"))
            finish_year(game)
        self.assertEqual(moods, [False, False, True])

    def test_a_second_broken_promise_and_it_walks_out(self) -> None:
        """With some of the funds, to the rival with the fewest lobbies, where it starts afresh."""

        game = make_game()
        sign(game, 0, "diggers", "kursi")
        sign(game, 1, "toll")
        sign(game, 2, "gifts")
        funds = [player.funds for player in game.players]
        for _ in range(2):
            game._break_string(game.players[0], "diggers")
        self.assertEqual([deal.key for deal in game.players[0].lobbies], ["kursi"])
        self.assertEqual([(deal.key, deal.breaks) for deal in game.players[3].lobbies], [("diggers", 0)])
        self.assertTrue(happy(game, 3, "diggers"))
        self.assertEqual([player.funds - old for player, old in zip(game.players, funds, strict=True)],
                         [-settings.WALKOUT_FUNDS, 0, 0, 0])

    def test_a_walk_out_never_leaves_a_party_in_debt(self) -> None:
        """It takes what there is."""

        game = make_game()
        sign(game, 0, "diggers")
        game.players[0].funds = 4
        for _ in range(2):
            game._break_string(game.players[0], "diggers")
        self.assertEqual(game.players[0].funds, 0)

    def test_wishes_are_shown_before_a_vote(self) -> None:
        """Who is expected to vote how, and by which lobby: only for bills somebody cares about."""

        game = make_game()
        sign(game, 0, "gifts", "toll")
        sign(game, 2, "paperwork")
        self.assertEqual(game.lobby_wishes("populist"), {0: ("gifts", "aye")})
        self.assertEqual(game.lobby_wishes("reform"), {2: ("paperwork", "no")})
        self.assertEqual(game.lobby_wishes("money"), {})


class LobbyQuestionTests(unittest.TestCase):
    """Each lobby has its own awkward question."""

    def test_only_a_party_with_a_lobby_is_asked_about_one(self) -> None:
        """One of the five questions is about a lobby it has signed."""

        for lobbies in ((), ("garland",), ("kursi", "toll")):
            game = make_game()
            sign(game, 0, *lobbies)
            # One step before a debate.
            game.players[0].position = 5
            load_dice(game, 1, 1)
            game.roll()
            game.join_debate(True)
            assert game.debate is not None
            texts = [question.text for question in game.debate_questions()]
            # Which lobbies the evening's questions are about.
            about = [key for key, question in debate.LOBBY_QUESTIONS.items() if question.text in texts]
            with self.subTest(lobbies=lobbies):
                self.assertEqual(len(about), min(1, len(lobbies)))
                self.assertLessEqual(set(about), set(lobbies))
                self.assertEqual(len(set(texts)), settings.DEBATE_QUESTIONS)


class RegionTests(unittest.TestCase):
    """A guard for the numbers above."""

    def test_every_region_leaves_room_for_the_gains_tested_here(self) -> None:
        """No party starts at the maximum anywhere, or a gain could be cut short."""

        for player in make_game().players:
            self.assertLessEqual(max(player.support[key] for key in REGION_KEYS), settings.MAX_SUPPORT - 3)


if __name__ == "__main__":
    unittest.main()
