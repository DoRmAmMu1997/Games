"""The computer players: how they judge their options, and three levels of skill.

``take_action(game)`` makes exactly one decision for whoever the engine is
waiting for, so the window can pause between two of them.

How a decision is made
----------------------
Everything is measured in the currency that wins the game: months in power. A
campaign is worth the seats it should win at the next election, times what a
seat is worth. Money is worth what it buys. A motion is worth the months that
a new government would bring, times its chance of success.

``Mind`` holds one decision. For every action of the engine it has a judge of
the same name: ``judge_campaign`` says what ``campaign`` is worth. The player
takes the best option, after a random error has been added to each judgement.
A weaker level is not told less. It misjudges more, and it says sillier things
on television.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cached_property

import parliament
from board_data import CORNERS, MAJORITY, REGION_CAMPAIGNS, REGION_SEATS, SPACES
from cards import BILLS, BillCard
from game import VOTES, LongGrassGame, Option
from models import Government, PartyState
from parliament import Holder
from settings import (
    ASSETS_PER_CRORE,
    BIG_RALLY_BONUS,
    BILL_GRUDGE,
    BREAKS_BEFORE_WALKOUT,
    CABINET_POSTS,
    CONSCIENCE_GAIN,
    COURT_COST,
    DEBATE_AWARDS,
    DEBATE_MARKS,
    DEBATE_QUESTIONS,
    DEBATE_REFUSAL_LOSS,
    DENY_BASE,
    DIGGERS_FUNDS,
    FAILED_MOTION_LOSS,
    GARLAND_PROMISE,
    GIFTS_GAIN,
    INQUIRY_LOSS,
    LOBBY_TEA,
    LOST_BILL_LOSS,
    MAX_ECONOMY,
    MAX_RECOUNTS,
    MAX_SEVERITY,
    MONEY_BILL_PARTNER,
    MONEY_BILL_PM,
    MONTHS_PARTNER,
    MONTHS_PM,
    PARLIAMENT_ALLOWANCE,
    POACH_BASE,
    POACH_COST,
    POACH_LEAK,
    POACH_SUCCESS,
    POPULIST_AYE,
    POPULIST_ECONOMY,
    POPULIST_MOVER,
    POPULIST_NO,
    RALLY_COST,
    REFORM_ECONOMY,
    RESORT_PROMISE,
    SAVE_GAIN,
    SCANDAL_LOSS,
    SELL_OFF_FUNDS,
    TOLL,
    TOTAL_YEARS,
    WALKOUT_FUNDS,
    WATER_COST,
    WEARINESS_PARTNER,
    WEARINESS_PM,
    WORST_NEW_SCANDAL,
    YEARS_PER_TERM,
)


@dataclass(frozen=True)
class Profile:
    """One level of skill.

    ``wit`` is the chance of finding the evasive line in a debate, and
    ``noise`` the size of the usual error in every judgement, in months.
    """

    name: str
    wit: float
    noise: float


PROFILES = {
    "backbencher": Profile("Backbencher", wit=0.55, noise=6.0),
    "minister": Profile("Minister", wit=0.75, noise=2.5),
    "kingmaker": Profile("Kingmaker", wit=0.9, noise=0.6),
}

# ---------------------------------------------------------------------------
# What things are worth, in months in power. These are rules of thumb, checked
# with simulation.py.
# ---------------------------------------------------------------------------
# One more expected seat at the next election.
SEAT_MONTHS = 1.0
# A point of support in a random region wins about this many seats.
SEATS_PER_POINT = 1.8
# In the last term only a snap election could still turn support into seats.
SNAP_HOPE = 0.05
# A crore for a party with an empty purse. With FULL_PURSE crores in hand the
# next one is worth half as much. In the last term it can still buy friends,
# and in the last year nothing.
CRORE_MONTHS = 0.35
FULL_PURSE = 30
LAST_TERM_MONEY = 0.1
# A rival's gain hurts by this share of what the same gain would be worth to
# the player. The leading rival counts fully, the others half.
RIVALRY = 0.4
# Plans for next year's votes count this much, because the House will have
# changed its mind by then.
PLOT_SHARE = 0.5
# A cushion of seats above the majority, for each seat and year, and how many
# seats of cushion are enough.
CUSHION_MONTHS = 0.04
FULL_CUSHION = 40
# Predictions of a vote are off by about this many seats.
VOTE_DOUBT = 20
# The usual gap between forecast and result on election night.
ELECTION_DOUBT = 15
# The PM's yearly bill comes before the action and does not replace it, so any
# bill worth tabling gets this much on top and is chosen first.
EXTRA_BILL = 50
# With nothing else to tell two votes apart, a party sides with its friends.
LOYALTY = 0.5
# Whoever votes against their own government has left it, even if the motion
# fails. A partner takes that risk only if it pays at these odds.
BETRAYAL_ODDS = 0.9
# Being asked first to form a government, and keeping a recount for later.
FIRST_TRY_MONTHS = 15
RECOUNT_MONTHS = 2
# One goodwill point, for each of the bloc's seats: it lowers a price later.
FRIEND_MONTHS = 0.04
# A buried file comes to light again this often before it stops mattering.
DIG_CHANCE = 0.6
# Each month of difference in judgement moves an offer by this many posts.
POSTS_PER_MONTH = 0.15
# A rival asks for one cabinet post, and another for so many of its seats.
SEATS_PER_ASK = 30
# What each perk brings in an average year: points of support, and crores.
# ``simulation.py`` shows whether the lobbies are worth about the same.
PERKS = {
    "kursi": (0.5, 0),
    "diggers": (0, DIGGERS_FUNDS),
    "paperwork": (0.7, 0),
    "gifts": (0.5, 0),
    "toll": (0, 2 * TOLL),
    "panel": (0.5, 0),
    "garland": (0, 5),
    "resort": (0.5, 0),
}
# A lobby's one warning is worth this share of what its walk-out would cost.
WARNING_SHARE = 0.3
# A second or third lobby makes every new scandal worse. About this many come
# out for each party in an average year.
SCANDALS_PER_YEAR = 0.3


@contextmanager
def only_looking(game: LongGrassGame) -> Iterator[None]:
    """Let somebody think about a game without using up its luck: afterwards the next dice are the same as before.

    Judging a situation takes a few random numbers. A computer player may use
    the game's own, because its thinking is a part of the game. Whoever only
    watches, or gives advice, must leave them where they are.
    """

    luck = game.rng.getstate()
    try:
        yield
    finally:
        game.rng.setstate(luck)


def take_action(game: LongGrassGame, profile: Profile | None = None) -> None:
    """Make one decision for the player the game is waiting for, at the game's own level unless told otherwise."""

    Mind(game, profile or PROFILES[game.ai_profile]).decide()


def asking_posts(game: LongGrassGame, seat: int, leader: int) -> int:
    """Return the cabinet posts for which a computer player usually joins a government led by ``leader``.

    More seats mean a higher price, and so does helping somebody who is ahead.
    """

    player, chief = game.players[seat], game.players[leader]
    return 1 + player.seats // SEATS_PER_ASK + (chief.months > player.months)


def scandal_loss(severity: int) -> float:
    """Return the points of support a scandal of this severity costs a sensible party on average.

    It may admit it, or deny it and risk having to face something worse.
    """

    admitted = severity * SCANDAL_LOSS
    if severity >= MAX_SEVERITY:
        return admitted
    return min(admitted, _denial_loss(severity))


def _denial_loss(severity: int) -> float:
    """Return the points that denying a scandal costs on average."""

    works = max(0, 7 - severity - DENY_BASE) / 6
    return (1 - works) * scandal_loss(severity + 1)


def _odds(margin: float, doubt: float) -> float:
    """Turn a predicted margin into a chance between 0 and 1; ``doubt`` is the usual error."""

    return 1 / (1 + math.exp(-margin / doubt))


class Mind:
    """One decision, as the player who has to make it sees the game."""

    def __init__(self, game: LongGrassGame, profile: Profile) -> None:
        """Look at the game through the eyes of whoever has to act."""

        self.game = game
        self.profile = profile
        self.me = game.players[game.actor()]
        self._successors: dict[int | None, Government | None] = {}
        self._others: dict[int, Mind] = {}

    def decide(self) -> None:
        """Do whatever looks best."""

        game = self.game
        if game.awaiting == "formation":
            self._form_government()
        elif game.awaiting == "debate":
            self._answer_question()
        else:
            options = game.options()
            name, arguments = max(options, key=self._guess) if len(options) > 1 else options[0]
            getattr(game, name)(*arguments)

    def _guess(self, option: Option) -> float:
        """Judge one option, with this player's usual error."""

        name, arguments = option
        return getattr(self, f"judge_{name}")(*arguments) + self.game.rng.gauss(0, self.profile.noise)

    # ------------------------------------------------------------------
    # The worth of support, money and office
    # ------------------------------------------------------------------
    @cached_property
    def years(self) -> int:
        """How many more years this House will sit, the present one included."""

        return YEARS_PER_TERM - self.game.year % YEARS_PER_TERM

    @cached_property
    def years_to_play(self) -> int:
        """How many years are left in the game, the present one included."""

        return TOTAL_YEARS - self.game.year

    @cached_property
    def election_weight(self) -> float:
        """How much support still counts: fully before the last regular election, and little after it."""

        if self.years_to_play > YEARS_PER_TERM or self.game.election_ahead():
            return 1.0
        return 0.0 if self.game.snap_used else SNAP_HOPE

    def _seats(self, player: PartyState, region: str, points: int) -> float:
        """Return the seats a player should win (or lose) at the next election with points of support."""

        game = self.game
        office = [other.index for other in game.players if game.in_office(other.index)]
        return parliament.seats_gained(region, [other.support for other in game.players], office, game.economy,
                                       player.index, points)

    def _support(self, region: str, points: int) -> float:
        """Return what points of support in one region are worth to this player."""

        return self._seats(self.me, region, points) * SEAT_MONTHS * self.election_weight

    def _points(self, points: float) -> float:
        """Return what points of support in random regions are worth."""

        return points * SEATS_PER_POINT * SEAT_MONTHS * self.election_weight

    def _economy(self, points: int) -> float:
        """Return what a change in the economy is worth: it helps or hurts whoever is in office."""

        game = self.game
        tables = [player.support for player in game.players]
        office = [seat for seat in range(len(tables)) if game.in_office(seat)]
        before = parliament.expected_seats(tables, office, game.economy)
        after = parliament.expected_seats(tables, office, max(0, min(MAX_ECONOMY, game.economy + points)))
        return (after[self.me.index] - before[self.me.index]) * SEAT_MONTHS * self.election_weight

    def _money(self, crores: float) -> float:
        """Return what crores are worth. The more a party has, the less it needs another."""

        use = max(self.election_weight, LAST_TERM_MONEY) if self.years_to_play > 1 else 0.0
        return crores * use * CRORE_MONTHS * FULL_PURSE / (FULL_PURSE + self.me.funds)

    def _yearly(self, government: Government) -> float:
        """Return what a year under this government is worth to this player."""

        me = self.me.index
        if not government.includes(me):
            return 0.0
        if government.pm == me:
            posts = CABINET_POSTS - sum(government.partners.values()) - sum(government.blocs.values())
            months, weariness = MONTHS_PM, WEARINESS_PM
        else:
            posts, months, weariness = government.partners[me], MONTHS_PARTNER, WEARINESS_PARTNER
        return months - self._points(weariness) + self._money(posts * self.game.assets / ASSETS_PER_CRORE)

    def _rivalry(self, rival: PartyState) -> float:
        """Return how much a rival's gain hurts: the closest rival counts most."""

        ahead = next(player for player in self.game.standings() if player is not self.me)
        return RIVALRY if rival is ahead else RIVALRY / 2

    # ------------------------------------------------------------------
    # Governments
    # ------------------------------------------------------------------
    def best_plan(self, leader: int, without: int | None = None) -> Government | None:
        """Return the coalition that suits a leader best, or None if there is no majority to be had.

        Every combination of blocs and rivals is tried, leaving out the player
        ``without``. A good one keeps many posts, has a few seats to spare and
        gives no rival a share.
        """

        game = self.game
        refused = game.formation.refusals if game.formation is not None else {}
        house = game.house()
        post = self._money(game.assets / ASSETS_PER_CRORE)
        ahead = next(player.index for player in game.standings() if player.index != leader)
        # For everybody who could join: the posts it takes, and what that costs in months a year.
        prices: dict[Holder, tuple[int, float]] = {}
        # In a random order, so that no seat at the table is always asked first.
        for player in game.rng.sample(game.players, len(game.players)):
            if player.index not in (leader, without) and player.seats:
                posts = max(asking_posts(game, player.index, leader), refused.get((leader, player.index), 0) + 1)
                share = MONTHS_PARTNER * (RIVALRY if player.index == ahead else RIVALRY / 2)
                prices[player.index] = (posts, posts * post + share)
        for bloc, seats in game.bloc_seats.items():
            if seats:
                posts = game.bloc_price(bloc, leader)
                prices[bloc] = (posts, posts * post)

        coalitions: list[tuple[tuple[Holder, ...], int, int, float]] = [((), house[leader], 0, 0.0)]
        for holder, (price, cost) in prices.items():
            more = house[holder]
            coalitions += [((*members, holder), seats + more, posts + price, spent + cost)
                           for members, seats, posts, spent in coalitions if posts + price < CABINET_POSTS]
        able = [coalition for coalition in coalitions if coalition[1] >= MAJORITY]
        if not able:
            return None
        members = max(able, key=lambda one: CUSHION_MONTHS * min(FULL_CUSHION, one[1] - MAJORITY) - one[3])[0]
        return Government(leader, {member: prices[member][0] for member in members if isinstance(member, int)},
                          {member: prices[member][0] for member in members if isinstance(member, str)})

    def _form_government(self) -> None:
        """Propose the best coalition there is, or let the next party try."""

        game = self.game
        plan = self.best_plan(self.me.index)
        if plan is None:
            game.pass_formation()
            return
        blocs = tuple(plan.blocs)
        error = game.rng.gauss(0, self.profile.noise * POSTS_PER_MONTH)
        offers = {rival: max(1, posts + round(error)) for rival, posts in plan.partners.items()}
        if game.proposal_error(blocs, offers) is not None:
            offers = plan.partners
        game.propose_government(blocs, offers)

    def judge_answer_invitation(self, accept: bool) -> float:
        """Joining is worth a partner's share, but only at a fair price. Refusing may mean leading instead."""

        game = self.game
        formation = game.formation
        assert formation is not None, "an invitation belongs to a formation"
        leader, me = formation.order[0], self.me.index
        posts = formation.offers[me]
        if accept:
            missing = asking_posts(game, me, leader) - posts
            return -MONTHS_PARTNER * missing if missing > 0 else self.years * self._yearly(
                Government(leader, {me: posts}))
        if formation.order[1:2] != [me] or self.best_plan(leader, without=me) is not None:
            return 0.0
        own = self.best_plan(me)
        return 0.0 if own is None else self.years * self._yearly(own)

    def _successor(self, first: int | None) -> Government | None:
        """Guess who would govern if the government fell and ``first`` could try first. None means an election."""

        if first not in self._successors:
            game = self.game
            assert game.government is not None, "only a government can fall"
            plans = (self.best_plan(leader) for leader in game.formation_order(first, game.government.pm))
            largest = max(game.players, key=lambda player: player.seats)
            alone = Government(largest.index) if game.snap_used else None
            self._successors[first] = next((plan for plan in plans if plan is not None), alone)
        return self._successors[first]

    def _after_fall(self, first: int | None) -> float:
        """Return what the rest of the term is worth if the government falls and ``first`` may try first."""

        game = self.game
        plan = self._successor(first)
        if plan is not None:
            return self.years * self._yearly(plan)
        tables = [player.support for player in game.players]
        forecast = parliament.expected_seats(tables, (), game.economy)
        chances = [math.exp(forecast[player.index] / ELECTION_DOUBT) for player in game.players]
        return self.years * self._yearly(Government(self.me.index)) * chances[self.me.index] / sum(chances)

    @cached_property
    def _staying(self) -> float:
        """What the rest of the term is worth if this government lasts."""

        assert self.game.government is not None, "somebody governs"
        return self.years * self._yearly(self.game.government)

    # ------------------------------------------------------------------
    # Votes
    # ------------------------------------------------------------------
    def _party_line(self, player: PartyState, mover: int, bill: int | None) -> str:
        """Return the vote that goes with where a player sits in the House."""

        in_office = self.game.in_office(player.index)
        if bill is None:
            return "no" if in_office else "aye"
        friends = in_office and self.game.in_office(mover)
        return "aye" if friends or BILLS[bill].kind == "populist" else "no"

    def _as(self, player: PartyState) -> Mind:
        """Return this situation as another player would see it."""

        if player.index not in self._others:
            other = Mind(self.game, self.profile)
            other.me = player
            # Who would govern next does not depend on who is asking, and it takes long to find out.
            other._successors = self._successors
            self._others[player.index] = other
        return self._others[player.index]

    def _gains_by_a_fall(self, player: PartyState, mover: int, bill: int | None) -> bool:
        """True if a player would be better off without this government, even if it has to defy a lobby for it."""

        other = self._as(player)
        if bill is None:
            return BETRAYAL_ODDS * other._after_fall(mover) > other._staying + LOYALTY
        return other._after_fall(None) + other.lobby_pull(BILLS[bill].kind, "no") > other._staying

    def _likely_vote(self, player: PartyState, mover: int, bill: int | None) -> str:
        """Guess a player's vote: what it would gain, what its lobby wants, or else the party line."""

        at_stake = bill is None or BILLS[bill].kind == "money"
        if at_stake and self._gains_by_a_fall(player, mover, bill):
            return "aye" if bill is None else "no"
        wish = None if bill is None else self.game.lobby_wishes(BILLS[bill].kind).get(player.index)
        return self._party_line(player, mover, bill) if wish is None else wish[1]

    def _carried(self, votes: Mapping[Holder, str], mover: int, bill: int | None,
                 courted: str | None = None, moved: int = 0) -> float:
        """Return the chance that a vote is carried.

        ``votes`` are those already known; the rest is guessed. ``courted``
        is a bloc that would like this player one point more, and ``moved``
        a number of seats added to the margin.
        """

        game = self.game
        known = dict(votes)
        for player in game.players:
            if player.seats and player.index not in known:
                known[player.index] = self._likely_vote(player, mover, bill)
        margin = moved
        for holder, seats in game.house().items():
            if isinstance(holder, int):
                margin += seats * VOTES[known.get(holder, "abstain")]
                continue
            pull = game.bloc_pull(holder, known)
            if holder == courted:
                pull += VOTES[known.get(self.me.index, "abstain")]
            margin += seats * ((pull > 0) - (pull < 0))
        return _odds(margin, VOTE_DOUBT)

    def _motion_carried(self, mover: int, courted: str | None = None, moved: int = 0) -> float:
        """Return the chance that a motion of no confidence by ``mover`` would bring the government down."""

        assert self.game.government is not None, "a motion needs a government"
        return self._carried({mover: "aye", self.game.government.pm: "no"}, mover, None, courted, moved)

    def _intrigue(self, courted: str | None = None, moved: int = 0) -> float:
        """Return what a change in the House is worth to a party that fears a motion, or plans one.

        The change takes this year's action, so it pays from next year on.
        """

        game = self.game
        if game.government is None or self.years < 2:
            return 0.0
        later = PLOT_SHARE * (self.years - 1) / self.years
        if not game.in_office(self.me.index):
            gain = max(0.0, self._after_fall(self.me.index))
            return later * gain * (self._motion_carried(self.me.index, courted, moved)
                                   - self._motion_carried(self.me.index))
        safer = [(self._motion_carried(rival.index) - self._motion_carried(rival.index, courted, -moved))
                 * max(0.0, self._staying - self._after_fall(rival.index))
                 for rival in game.players if rival.seats and not game.in_office(rival.index)]
        return later * max(safer, default=0.0)

    def judge_move_no_confidence(self) -> float:
        """Bringing the government down may put this player in charge; failing costs support."""

        odds = self._motion_carried(self.me.index)
        return odds * self._after_fall(self.me.index) - (1 - odds) * self._points(FAILED_MOTION_LOSS)

    def judge_cast_vote(self, choice: str) -> float:
        """Weigh what passes and what fails, and who will be offended."""

        vote = self.game.vote
        assert vote is not None, "no vote is being taken"
        votes = {**vote.votes, self.me.index: choice}
        loyal = LOYALTY * (choice == self._party_line(self.me, vote.mover, vote.bill))
        if vote.bill is not None:
            return loyal + self._bill(vote.bill, vote.mover, votes)
        odds = self._carried(votes, vote.mover, None)
        # A partner that votes against its own government has left it.
        staying = 0.0 if choice == "aye" else self._staying
        return loyal + odds * self._after_fall(vote.mover) + (1 - odds) * staying

    def judge_table_bill(self, index: int | None) -> float:
        """A bill is worth what it brings if it passes, less what losing it costs.

        Before the action it costs nothing else, so any bill with a good
        chance comes first.
        """

        if index is None:
            return 0.0
        me = self.me.index
        worth = self._bill(self.game.order_paper[index], me, {me: "aye"})
        return worth + EXTRA_BILL if self.game.awaiting == "action" and worth > 0 else worth

    def _bill(self, number: int, mover: int, votes: Mapping[Holder, str]) -> float:
        """Return what a bill is worth to this player, given its own vote and any others that are known."""

        card = BILLS[number]
        choice = votes[self.me.index]
        odds = self._carried(votes, mover, number)
        worth = odds * getattr(self, f"_if_{card.kind}_passes")(card, mover, choice)
        worth += (1 - odds) * self._if_lost(card, mover)
        return worth + self.lobby_pull(card.kind, choice)

    def lobby_pull(self, kind: str, choice: str) -> float:
        """Return what this player's lobby adds to a vote: an angry lobby costs more than a clear conscience wins."""

        wish = self.game.lobby_wishes(kind).get(self.me.index)
        if wish is None or (choice == "aye") == (wish[1] == "aye"):
            return 0.0
        return self._points(CONSCIENCE_GAIN) - self._anger(wish[0])

    def _if_lost(self, card: BillCard, mover: int) -> float:
        """A lost money bill ends the government; any other embarrasses its mover."""

        if card.kind == "money":
            return self._after_fall(None) - self._staying
        loss = self._points(LOST_BILL_LOSS)
        return -loss if mover == self.me.index else loss * self._rivalry(self.game.players[mover])

    def _if_populist_passes(self, card: BillCard, mover: int, choice: str) -> float:
        """Support in the bill's regions by how one voted, more for the mover, and a poorer country."""

        author = self.game.players[mover]
        points = (POPULIST_MOVER if author is self.me
                  else {"aye": POPULIST_AYE, "no": POPULIST_NO, "abstain": 0}[choice])
        worth = sum(self._support(region, points) for region in card.regions) + self._economy(POPULIST_ECONOMY)
        worth += self._support(card.regions[0], GIFTS_GAIN) if self.game.has_perk(self.me, "gifts") else 0.0
        if author is not self.me:
            seats = sum(self._seats(author, region, POPULIST_MOVER) for region in card.regions)
            worth -= seats * SEAT_MONTHS * self.election_weight * self._rivalry(author)
        return worth

    def _if_reform_passes(self, card: BillCard, mover: int, choice: str) -> float:
        """A better economy helps those in office; the mover pays for it in one region."""

        price = self._support(card.regions[0], -BILL_GRUDGE) if mover == self.me.index else 0.0
        return self._economy(REFORM_ECONOMY) + price

    def _if_sell_off_passes(self, card: BillCard, mover: int, choice: str) -> float:
        """Cash for the mover, and less from every ministry for ever after."""

        years = min(self.years_to_play, YEARS_PER_TERM)
        lost_income = self._money(self.game.posts_of(self.me.index) / ASSETS_PER_CRORE * years)
        cash = self._money(SELL_OFF_FUNDS)
        if mover == self.me.index:
            return cash + self._support(card.regions[0], -BILL_GRUDGE) - lost_income
        return -cash * self._rivalry(self.game.players[mover]) - lost_income

    def _if_money_passes(self, card: BillCard, mover: int, choice: str) -> float:
        """The government is paid."""

        if mover == self.me.index:
            return self._money(MONEY_BILL_PM)
        share = self._money(MONEY_BILL_PARTNER) if self.game.in_office(self.me.index) else 0.0
        return share - self._money(MONEY_BILL_PM) * self._rivalry(self.game.players[mover])

    # ------------------------------------------------------------------
    # Lobbies
    # ------------------------------------------------------------------
    def _perk(self, key: str) -> float:
        """Return what a lobby's perk brings in an average year."""

        points, crores = PERKS[key]
        return self._points(points) + self._money(crores)

    def _anger(self, key: str) -> float:
        """Return what breaking a promise to a lobby would cost now."""

        deal = next(deal for deal in self.me.lobbies if deal.key == key)
        walkout = (min(YEARS_PER_TERM, self.years_to_play) * self._perk(key) * (1 + RIVALRY)
                   + self._money(min(WALKOUT_FUNDS, self.me.funds)))
        if deal.breaks + 1 >= BREAKS_BEFORE_WALKOUT:
            return walkout
        return min(2, self.years_to_play) * self._perk(key) + WARNING_SHARE * walkout

    def judge_pick_lobby(self, key: str) -> float:
        """The first lobby: only its perk matters."""

        return self.years_to_play * self._perk(key)

    def judge_sign_lobby(self, key: str | None) -> float:
        """Another lobby brings another perk, and makes every new scandal worse."""

        if key is None:
            return 0.0
        worse = scandal_loss(WORST_NEW_SCANDAL) - scandal_loss(WORST_NEW_SCANDAL - 1)
        trouble = SCANDALS_PER_YEAR * self._points(worse) if self.me.lobbies else 0.0
        return self.years_to_play * (self._perk(key) - trouble) - LOYALTY

    def _promise(self, key: str, done: int, wanted: int) -> float:
        """Return what it is worth to do this year what a lobby wants to see done this term."""

        term = self.game.year // YEARS_PER_TERM
        held = any(deal.key == key and deal.since_term <= term for deal in self.me.lobbies)
        return self._anger(key) / self.years if held and done < wanted else 0.0

    # ------------------------------------------------------------------
    # The action of a turn, and rallies
    # ------------------------------------------------------------------
    def judge_save_money(self) -> float:
        """A dinner brings money, and nothing else."""

        return self._money(SAVE_GAIN)

    def judge_campaign(self, region: str) -> float:
        """Support in one region, for money."""

        promise = self._promise("garland", self.me.campaigns, GARLAND_PROMISE)
        price = self._money(self.game.campaign_price(self.me))
        return self._support(region, REGION_CAMPAIGNS[region]) + promise - price

    def judge_hold_rally(self, big: bool) -> float:
        """A big rally is a cheap campaign that needs no action."""

        region = SPACES[self.me.position].region
        assert region is not None, "every rally space has a region"
        return self._rally(region, big)

    def _rally(self, region: str, big: bool) -> float:
        """Return what a rally in this region is worth."""

        gain = REGION_CAMPAIGNS[region]
        if not big:
            return self._support(region, gain // 2)
        return self._support(region, gain + BIG_RALLY_BONUS) - self._money(RALLY_COST)

    def judge_court(self, bloc: str) -> float:
        """A friendly bloc is cheaper to govern with, and may change sides in a vote."""

        # Every bloc forgets a point at the end of a term, so a first one won in its last year does not last.
        lasting = self.years_to_play > 1 and (self.years > 1 or self.game.goodwill[bloc][self.me.index] > 0)
        friend = FRIEND_MONTHS * self.game.bloc_seats[bloc] if lasting else 0.0
        promise = self._promise("resort", self.me.deals, RESORT_PROMISE)
        return friend + self._intrigue(courted=bloc) + promise - self._money(COURT_COST)

    def judge_poach(self, target: Holder | None) -> float:
        """Moved members change the balance in the House, unless nobody checks in or somebody talks."""

        if target is None:
            return 0.0
        game = self.game
        works = (7 - POACH_SUCCESS) / 6
        members = min(game.house()[target], POACH_BASE + 3)
        # They count twice if they used to vote for the other side.
        across = game.in_office(target) != game.in_office(self.me.index)
        worth = works * self._intrigue(moved=members * (1 + across))
        exposed = self._points(scandal_loss(WORST_NEW_SCANDAL - 1)) * POACH_LEAK / 6
        return worth + self._promise("resort", self.me.deals, RESORT_PROMISE) - exposed - self._money(POACH_COST)

    def judge_water_grass(self, index: int) -> float:
        """A smaller file does less harm when it is found."""

        severity = self.game.long_grass[index].severity
        return self._buried(severity) - self._buried(severity - 1) - self._money(WATER_COST)

    # ------------------------------------------------------------------
    # Scandals, inquiries and debates
    # ------------------------------------------------------------------
    def _buried(self, severity: int) -> float:
        """Return the harm to expect from a file in the long grass, which grows while it lies there."""

        if not severity:
            return 0.0
        return DIG_CHANCE * self._points(scandal_loss(min(MAX_SEVERITY, severity + 1)))

    def judge_respond_scandal(self, choice: str) -> float:
        """Every answer costs something. The question is how much, and when."""

        game = self.game
        scandal = game.scandal
        assert scandal is not None, "there is no scandal"
        full = scandal.severity * SCANDAL_LOSS
        if choice == "deny":
            return -self._points(_denial_loss(scandal.severity))
        if choice == "blame":
            before = game.predecessor(self.me.index)
            assert before is not None, "blaming needs a predecessor"
            return self._points(full / 2 * (self._rivalry(game.players[before]) - 1))
        if choice == "kick":
            lost = game.has_perk(self.me, "paperwork")
            return 0.0 if lost else -self._money(game.kick_price()) - self._buried(scandal.severity)
        broken = game.in_office(self.me.index) and any(deal.key == "kursi" for deal in self.me.lobbies)
        return -self._points(full) - (self._anger("kursi") if broken else 0.0)

    def judge_open_inquiry(self, target: int) -> float:
        """Look where it hurts a strong rival most."""

        game = self.game
        worst = max((file.severity for file in game.long_grass if file.owner == target), default=0)
        points = scandal_loss(worst) if worst else INQUIRY_LOSS
        return self._points(points) * self._rivalry(game.players[target])

    @cached_property
    def _debate_hope(self) -> float:
        """The points of support this player expects from a debate.

        Of the lines that are not evasive half answer the question and half
        are gaffes. The award is close to the score.
        """

        wit = self.profile.wit
        blunder = (DEBATE_MARKS["answer"] + DEBATE_MARKS["gaffe"]) / 2
        score = DEBATE_QUESTIONS * (wit * DEBATE_MARKS["evasive"] + (1 - wit) * blunder)
        return max(DEBATE_AWARDS[-1][1], min(DEBATE_AWARDS[0][1], score))

    def judge_join_debate(self, attend: bool) -> float:
        """Appear if that is likely to go better than staying away."""

        if attend:
            return self._points(self._debate_hope)
        offended = any(deal.key == "panel" for deal in self.me.lobbies)
        return -self._points(DEBATE_REFUSAL_LOSS) - (self._anger("panel") if offended else 0.0)

    def _answer_question(self) -> None:
        """Find the evasive line, or blurt out one of the others."""

        game = self.game
        debate = game.debate
        assert debate is not None, "nobody is on air"
        order = debate.orders[debate.index]
        evasive = order.index("evasive")
        others = [line for line in range(len(order)) if line != evasive]
        game.answer_question(evasive if game.rng.random() < self.profile.wit else game.rng.choice(others))

    # ------------------------------------------------------------------
    # Elections and dice
    # ------------------------------------------------------------------
    def judge_accept_result(self) -> float:
        """A recount that is not used can be used later."""

        return RECOUNT_MONTHS * self.election_weight

    def judge_demand_recount(self, region: str) -> float:
        """Count again where luck was unkind, if that could make this party the largest."""

        game = self.game
        assert game.results is not None, "a recount needs a result"
        rival = max((player for player in game.players if player is not self.me), key=lambda player: player.seats)
        gap = rival.seats - self.me.seats
        if gap < 0:
            # This party is the largest already, and could only lose that.
            return -FIRST_TRY_MONTHS
        tables = [player.support for player in game.players]
        weights = parliament.region_weights(region, tables, game.judged, game.economy)
        fair = REGION_SEATS[region] / sum(weights.values())
        closer = sum(sign * (weights[player.index] * fair - game.results[region][player.index])
                     for player, sign in ((self.me, 1), (rival, -1)))
        return FIRST_TRY_MONTHS * _odds(closer - gap, ELECTION_DOUBT / 2)

    def judge_choose_die(self, index: int) -> float:
        """Compare what waits at the end of each die, and at any corner on the way."""

        game = self.game
        worth = 0.0
        position = self.me.position
        tolls = sum(game.has_perk(rival, "toll") for rival in game.players if rival is not self.me)
        for _ in range(game.dice[index]):
            position = (position + 1) % len(SPACES)
            if position in CORNERS:
                worth -= self._money(TOLL * tolls)
            if position == CORNERS[0]:
                worth += self._money(PARLIAMENT_ALLOWANCE)
        return worth + self._landing(position)

    def _landing(self, position: int) -> float:
        """Return what landing on a space is worth."""

        game = self.game
        space = SPACES[position]
        if space.kind == "rally":
            assert space.region is not None, "every rally space has a region"
            affordable = self.me.funds >= RALLY_COST
            return max(self._rally(space.region, big) for big in (False, affordable))
        if space.kind == "scandal":
            severity = min(WORST_NEW_SCANDAL, 1 + len(self.me.lobbies))
            return -self._points(scandal_loss(severity))
        if space.kind == "debate":
            return self._points(self._debate_hope)
        if space.kind == "session":
            return max((self.judge_table_bill(bill) for bill in (None, *game.bills_for(self.me))), default=0.0)
        if space.kind == "lobby":
            offers = game.lobby_offers(self.me)
            return max(self.judge_sign_lobby(key) for key in (None, *offers)) if offers else self._money(LOBBY_TEA)
        if space.kind == "inquiry":
            return max(self.judge_open_inquiry(rival.index) for rival in game.players if rival is not self.me)
        if space.kind == "long_grass":
            harm = [self._points(scandal_loss(file.severity))
                    * (-1 if file.owner == self.me.index else self._rivalry(game.players[file.owner]))
                    for file in game.long_grass]
            return sum(harm) / len(harm) if harm else 0.0
        if space.kind == "resort":
            return max(self.judge_poach(target) for target in (None, *game.poach_targets(self.me)))
        if space.kind == "commission" and self.me.recounts < MAX_RECOUNTS:
            return self.judge_accept_result()
        return 0.0
