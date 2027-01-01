"""The rules engine of The Long Grass: all the game logic, and no graphics at all.

This file owns every rule: dice and movement, elections, coalitions, votes,
money and the score. It never imports pygame.

How other code drives it ------------------------ ``game.awaiting`` says what
input is needed next, and ``game.actor()`` says whose decision it is. The
window calls an action method when a human clicks; the AI and the tests call
the very same methods. Each one returns True if it did something and False if
it is not allowed right now, so a stray click can never break the rules.
``options()`` lists everything that is allowed (or, for the countless possible
coalitions, a few sensible ones).

===============  =====================================================
``awaiting``     the answer
===============  =====================================================
``draft``        ``pick_lobby``
``recount``      ``accept_result`` or ``demand_recount``
``formation``    ``propose_government`` or ``pass_formation``
``invitation``   ``answer_invitation``
``pre_roll``     ``roll``
``choose_die``   ``choose_die``
``rally``        ``hold_rally``
``scandal``      ``respond_scandal``
``debate_invite``  ``join_debate``
``debate``       ``answer_question``
``lobby``        ``sign_lobby``
``session``      ``table_bill``
``inquiry``      ``open_inquiry``
``resort``       ``poach``
``action``       ``campaign``, ``court``, ``table_bill``, ``water_grass``,
                 ``move_no_confidence``, ``save_money``
``vote``         ``cast_vote``
``game_over``    nothing: the game has ended
===============  =====================================================

Beginner note: one event often leads to several others. A motion brings down
the government, so somebody must form a new one, which may fail and cause an
election, and only then does play go on where it stopped. Instead of nesting
all that, the engine keeps an ``agenda``: a plain list of steps still to do.
``_advance`` takes the first step off the list and carries it out, again and
again, until a step has to wait for a player's decision. A step that causes
something else simply puts new steps at the front.

An example. Seat 2 is choosing this turn's action, and the agenda holds what
comes after it::

    [("turn", 3), ("year_end",)]

Seat 2 moves no confidence, and the government falls. That puts a step at the
front, so a new government is formed before seat 3 gets its turn::

    [("form", 2, 0), ("turn", 3), ("year_end",)]

How the file is laid out ------------------------ First come the agenda and the
methods that only read the game. Then each subject has a section of its own, in
the order in which a game meets them: elections, governments, dice, actions,
votes, bills, lobbies, scandals, news and debates, the calendar, and saving. A
few naming habits help to find one's way: ``_step_...`` carries out a step of
the agenda, ``_land_...`` a space of the board, ``can_...`` says whether
something is allowed, and a plain verb such as ``campaign`` is a decision that
a player takes.
"""

from __future__ import annotations

import random
from collections.abc import Collection, Iterable, Mapping
from dataclasses import asdict
from typing import Any

import parliament
from board_data import (
    BLOCS,
    CORNERS,
    MAJORITY,
    PARTIES,
    REGION_CAMPAIGNS,
    REGION_KEYS,
    SPACES,
    TOTAL_SEATS,
    region_name,
    region_place,
)
from cards import BILLS, HEADLINES, SCANDALS, BillCard, Deck, HeadlineCard, headline_news
from debate import LINE_KINDS, LOBBY_QUESTIONS, QUESTIONS, Question, award
from lobbies import LOBBIES, wanted_vote
from models import (
    Bulletin,
    BuriedFile,
    Debate,
    Formation,
    Government,
    LobbyDeal,
    PartyState,
    Scandal,
    Vote,
    VoteRecord,
)
from parliament import Holder
from settings import (
    ASSETS_PER_CRORE,
    BIG_RALLY_BONUS,
    BILL_GRUDGE,
    BREAKS_BEFORE_WALKOUT,
    CABINET_POSTS,
    CAMPAIGN_COST,
    CAMPAIGN_STEP,
    CONSCIENCE_GAIN,
    COURT_COST,
    DEBATE_QUESTIONS,
    DEBATE_REFUSAL_LOSS,
    DENY_BASE,
    DIGGERS_FUNDS,
    FAILED_MOTION_LOSS,
    FORMATION_TRIES,
    GARLAND_PROMISE,
    GARLAND_STEP,
    GIFTS_GAIN,
    INQUIRY_LOSS,
    KICK_COST,
    KURSI_RELIEF,
    LOBBY_TEA,
    LOST_BILL_LOSS,
    MAX_ECONOMY,
    MAX_GOODWILL,
    MAX_LOBBIES,
    MAX_RECOUNTS,
    MAX_SEVERITY,
    MAX_SUPPORT,
    MONEY_BILL_PARTNER,
    MONEY_BILL_PM,
    MONTHS_PARTNER,
    MONTHS_PM,
    NAME_LENGTH,
    OFFICE_GOODWILL,
    ORDER_PAPER,
    PARLIAMENT_ALLOWANCE,
    PM_SCRUTINY,
    POACH_BASE,
    POACH_COST,
    POACH_LEAK,
    POACH_SUCCESS,
    POPULIST_AYE,
    POPULIST_ECONOMY,
    POPULIST_MOVER,
    POPULIST_NO,
    PUBLIC_ASSETS,
    RALLY_COST,
    REFORM_ECONOMY,
    RESORT_PROMISE,
    SAVE_GAIN,
    SCANDAL_LOSS,
    SEATS_PER_CRORE,
    SEATS_PER_POST,
    SELL_OFF_FUNDS,
    STARTING_ECONOMY,
    SUGGESTED_POSTS,
    TOLL,
    TOTAL_PLAYERS,
    TOTAL_YEARS,
    WALKOUT_FUNDS,
    WATER_COST,
    WEARINESS_PARTNER,
    WEARINESS_PM,
    WORST_NEW_SCANDAL,
    YEARLY_FUNDS,
    YEARS_PER_TERM,
)

# Something a player may do: the name of an action method and its arguments.
Option = tuple[str, tuple]

# How each vote leans when blocs decide whom to follow. Its keys are also the three votes there are.
VOTES = {"aye": 1, "no": -1, "abstain": 0}

# Lines of history kept for the log panel.
LOG_LINES = 60

# Saves carry this number, so a future format change can upgrade old saves
# instead of guessing at them.
SAVE_VERSION = 1
# No real game gets near this many crores; a save that claims more is damaged.
MOST_FUNDS = 100_000


class LongGrassGame:
    """One whole game: the state, and every action that changes it.

    Key attributes:

    - ``players``: the four parties in seat order; ``current`` is whose turn it
      is.
    - ``bloc_seats`` and ``goodwill``: each bloc's members, and how much it
      likes each player (0 to 3).
    - ``government``: who governs. It is None until the first one is formed,
      and between an election or a fall and the next.
    - ``year``: 0 to 14. An election is held before years 0, 5 and 10.
    - ``economy`` (0 to 10) and ``assets`` (what is left to sell).
    - ``deals`` and ``market``: the lobbies dealt at the start, and those that
      nobody has signed.
    - ``order_paper``: the bills lying open, as numbers in ``cards.BILLS``.
    - ``long_grass``: scandals that were kicked there and have not come back
      yet.
    - ``formation``, ``vote``, ``scandal``, ``debate``: the process under way,
      if there is one.
    - ``results``: the last election by region, for the results screen.
    - ``bulletin``, ``log``: the latest news, and the history of the game.
    - ``unread``, ``events``: news and sound-worthy moments since the window
      last looked.
    """

    def __init__(self, table: list[tuple[str, bool, str]], seed: int | None = None,
                 ai_profile: str = "minister") -> None:
        """Start a game with the lobby draft and the opening election.

        ``table`` lists four seats as (name, is human, party key); every party
        must be different. ``seed`` makes all luck repeatable: two games with
        the same seed and the same decisions are the same game. ``ai_profile``
        is the level of the computer players; the engine only keeps it for
        them.

        When this method returns, the game is already waiting for its first
        decision, the draft.
        """

        parties = [party for _name, _human, party in table]
        if len(table) != TOTAL_PLAYERS or len(set(parties)) != len(parties) or not set(parties) <= set(PARTIES):
            raise ValueError(f"The game needs {TOTAL_PLAYERS} seats with different, known parties.")
        # All luck of the game comes from this one generator. Nothing else may
        # use chance, or a seeded game could not be repeated.
        self.rng = random.Random(seed)
        self.ai_profile = ai_profile
        # ``dict(...)`` copies the party's table of support. Without a copy a
        # campaign would change the table in board_data.py, and with it every
        # later game.
        self.players = [PartyState(seat, name, human, party, dict(PARTIES[party].support))
                        for seat, (name, human, party) in enumerate(table)]
        self.bloc_seats = dict.fromkeys(BLOCS, 0)
        self.goodwill = {key: [0] * TOTAL_PLAYERS for key in BLOCS}
        self.government: Government | None = None
        # Every PM so far, in order; the same seat appears again if it returns.
        self.past_pms: list[int] = []
        self.economy = STARTING_ECONOMY
        self.assets = PUBLIC_ASSETS

        # Where the game stands: the year, whose turn it is, and which decision
        # by whom it is waiting for. ``_wait`` sets the last two.
        self.year = 0
        self.current = 0
        self.phase = "playing"
        self.awaiting = ""
        self._acting = 0
        self.dice = (0, 0)
        self.motion_used = False    # one motion of no confidence a year
        self.bill_used = False      # one government bill a year besides the action (sessions are extra)
        self.snap_used = False      # one snap election a term
        self.election_count = 0
        self.results: dict[str, dict[Holder, int]] | None = None
        self.judged: frozenset[int] = frozenset()    # who was in office at the last election

        # Shuffle the eight lobbies and deal two to each seat. ``[::2]`` takes
        # every second one from the first on and ``[1::2]`` from the second on,
        # so ``zip`` makes four pairs that have nothing in common.
        lobbies = list(LOBBIES)
        self.rng.shuffle(lobbies)
        self.deals = list(zip(lobbies[::2], lobbies[1::2], strict=True))
        self.market: list[str] = []
        self.long_grass: list[BuriedFile] = []
        # The four piles of cards, and the first bills. A deck holds only
        # numbers; the cards themselves are in cards.py and debate.py.
        self.scandal_deck = Deck(len(SCANDALS))
        self.headline_deck = Deck(len(HEADLINES))
        self.question_deck = Deck(len(QUESTIONS))
        self.bill_deck = Deck(len(BILLS))
        self.order_paper: list[int] = []
        self._fill_order_paper()

        # What is going on at the moment, if anything, and what there is to tell about the past.
        self.formation: Formation | None = None
        self.scandal: Scandal | None = None
        self.debate: Debate | None = None
        self.vote: Vote | None = None
        self.last_vote: VoteRecord | None = None
        self.bulletin: Bulletin | None = None
        self.unread: list[Bulletin] = []
        self.log: list[str] = []
        self.events: list[str] = []

        # The whole plan so far: everybody picks a lobby, the country votes,
        # and the first year begins.
        drafts: list[tuple] = [("draft", seat) for seat in range(TOTAL_PLAYERS)]
        self.agenda: list[tuple] = [*drafts, ("election", False), *self._year_plan()]
        self._advance()

    # ------------------------------------------------------------------
    # The agenda
    # ------------------------------------------------------------------
    def _advance(self) -> None:
        """Carry out steps from the agenda until one has to wait for a player.

        Nearly every action method ends with a call of this one: the decision
        has been carried out, so go on with whatever comes next.

        Beginner note: a step is a tuple such as ``("turn", 3)``: a name, and
        perhaps some details. ``step, *details`` takes it apart. ``getattr``
        then finds the method that belongs to the name; for "turn" that is
        ``_step_turn``, and it is called with the 3. Each of these methods
        returns True if it is now waiting for a decision, which ends the loop.
        """

        waiting = False
        while not waiting:
            step, *details = self.agenda.pop(0)
            waiting = getattr(self, f"_step_{step}")(*details)

    def _wait(self, awaiting: str, seat: int) -> bool:
        """Ask ``seat`` for a decision. Returns True, so a step can end with it."""

        self.awaiting = awaiting
        self._acting = seat
        return True

    def actor(self) -> int:
        """Return the seat whose decision the game is waiting for.

        That is not always the player whose turn it is. Everybody votes on a
        bill, and a file that somebody trips over has to be faced by its owner.
        """

        return self._acting

    def turn_order(self) -> list[int]:
        """Return this year's order of play. A different seat opens each term.

        The first term is played in the order 0, 1, 2, 3, the second 1, 2, 3, 0
        and the third 2, 3, 0, 1, so that nobody always moves first.
        """

        term = self.year // YEARS_PER_TERM
        # The remainder after dividing by 4 leads from the last seat back to seat 0.
        return [(term + place) % TOTAL_PLAYERS for place in range(TOTAL_PLAYERS)]

    def election_ahead(self) -> bool:
        """True if an election comes before the next turn. The calendar shows the new year already then."""

        return any(step[0] == "election" for step in self.agenda)

    def _year_plan(self) -> list[tuple]:
        """Return a year's agenda: a leak, a turn for everybody, and then the reckoning."""

        # Year 0 is spared: nobody has been in power long enough to hide anything.
        leak: list[tuple] = [("leak",)] if self.year else []
        return [*leak, *(("turn", seat) for seat in self.turn_order()), ("year_end",)]

    # ------------------------------------------------------------------
    # Reading the game
    # ------------------------------------------------------------------
    def label(self, holder: Holder) -> str:
        """Return the short name of a player's party or a bloc, such as "BJP" or "TDP"."""

        # A bloc is known by a text and a player by a number.
        return BLOCS[holder].name if isinstance(holder, str) else PARTIES[self.players[holder].party].short

    def house(self) -> dict[Holder, int]:
        """Return every holder's seats: the four players and all blocs, as {holder: seats}.

        The numbers always add up to 543 once the first election has been held.
        """

        house: dict[Holder, int] = {player.index: player.seats for player in self.players}
        house.update(self.bloc_seats)
        return house

    def seats_of(self, holders: Iterable[Holder]) -> int:
        """Return how many seats several holders have together."""

        house = self.house()
        return sum(house[holder] for holder in holders)

    def in_office(self, holder: Holder) -> bool:
        """True if a player or bloc is part of the government."""

        return self.government is not None and self.government.includes(holder)

    def government_seats(self) -> int:
        """Return how many seats the government can count on, if nobody breaks ranks."""

        return self.seats_of(holder for holder in self.house() if self.in_office(holder))

    def is_minority(self) -> bool:
        """True if the government holds fewer than 272 seats.

        Such a government can still rule. It only has to find other votes for
        its bills, and against a motion of no confidence.
        """

        return self.government_seats() < MAJORITY

    def posts_of(self, seat: int) -> int:
        """Return a player's cabinet posts. The PM's party keeps all that were not given away."""

        government = self.government
        if government is None:
            return 0
        if seat == government.pm:
            return CABINET_POSTS - sum(government.partners.values()) - sum(government.blocs.values())
        return government.partners.get(seat, 0)

    def bloc_price(self, bloc: str, seat: int) -> int:
        """Return the cabinet posts a bloc wants for joining a government led by ``seat``.

        The price grows with its size and falls with every point of goodwill,
        but nobody joins for nothing.
        """

        # Beginner note: ``//`` rounds down. Turning the number negative,
        # dividing, and turning it back rounds up instead: 30 seats are 3
        # posts, not 2.
        size = -(-self.bloc_seats[bloc] // SEATS_PER_POST)    # rounded up
        return max(1, size - self.goodwill[bloc][seat])

    def yearly_income(self, player: PartyState) -> int:
        """Return the crores a party will receive at the end of this year.

        It is made of four parts: a fixed sum, a share for its seats, the
        earnings of its ministries, and the road diggers' gift. Ministries earn
        less with every public asset that has been sold.
        """

        ministries = self.posts_of(player.index) * self.assets // ASSETS_PER_CRORE
        diggers = DIGGERS_FUNDS if self.has_perk(player, "diggers") else 0
        return YEARLY_FUNDS + player.seats // SEATS_PER_CRORE + ministries + diggers

    def standings(self) -> list[PartyState]:
        """Return the players from first to last: by months in power, then seats, then money.

        Beginner note: ``sorted`` puts small values first, so the numbers are
        turned negative to begin with the largest. A tuple is compared part by
        part: seats only matter if the months are equal, and so on. The seat
        number at the end makes sure that there is never a tie.
        """

        return sorted(self.players, key=lambda player: (-player.months, -player.seats, -player.funds, player.index))

    def options(self) -> list[Option]:
        """Return everything the acting player may do now, as (method name, arguments).

        The computer players choose from this list, the simulation and the
        random tests play from it, and the window uses it to see which actions
        are possible. A new kind of decision has to be added here, or nobody
        but a human could take it.

        For forming a government this offers a few sensible proposals only;
        ``proposal_error`` judges any other. An empty list means the game is
        over.
        """

        player = self.players[self._acting]
        state = self.awaiting
        found: list[Option] = []
        # One branch for each value of ``awaiting``, in the order in which a game meets them.
        if state == "draft":
            found = [("pick_lobby", (key,)) for key in self.deals[player.index]]
        elif state == "recount":
            found = [("accept_result", ()), *(("demand_recount", (region,)) for region in REGION_KEYS)]
        elif state == "formation":
            found = [("pass_formation", ()), *(("propose_government", plan) for plan in self.simple_coalitions())]
        elif state == "invitation":
            found = [("answer_invitation", (True,)), ("answer_invitation", (False,))]
        elif state == "pre_roll":
            found = [("roll", ())]
        elif state == "choose_die":
            found = [("choose_die", (0,)), ("choose_die", (1,))]
        elif state == "rally":
            found = [("hold_rally", (False,)), ("hold_rally", (True,))]
        elif state == "scandal":
            found = [("respond_scandal", (choice,)) for choice in self.scandal_choices()]
        elif state == "debate_invite":
            found = [("join_debate", (True,)), ("join_debate", (False,))]
        elif state == "debate":
            found = [("answer_question", (choice,)) for choice in (0, 1, 2, None)]
        elif state == "lobby":
            found = [("sign_lobby", (key,)) for key in (None, *self.lobby_offers(player))]
        elif state == "session":
            found = [("table_bill", (None,)), *(("table_bill", (index,)) for index in self.bills_for(player))]
        elif state == "inquiry":
            found = [("open_inquiry", (seat,)) for seat in range(TOTAL_PLAYERS) if seat != player.index]
        elif state == "resort":
            found = [("poach", (None,)), *(("poach", (target,)) for target in self.poach_targets(player))]
        elif state == "vote":
            found = [("cast_vote", (choice,)) for choice in VOTES]
        elif state == "action":
            found = self._action_options(player)
        return found

    def _action_options(self, player: PartyState) -> list[Option]:
        """Return the actions open to this player. All but the PM's bill end the turn."""

        found: list[Option] = [("save_money", ())]
        found += [("campaign", (region,)) for region in REGION_KEYS if self.can_campaign(player, region)]
        found += [("court", (bloc,)) for bloc in BLOCS if self.can_court(player, bloc)]
        found += [("table_bill", (index,)) for index in range(len(self.order_paper)) if self.can_table(player, index)]
        found += [("water_grass", (index,)) for index in range(len(self.long_grass)) if self.can_water(player, index)]
        if self.can_move_motion(player):
            found.append(("move_no_confidence", ()))
        return found

    # ------------------------------------------------------------------
    # Small helpers
    # ------------------------------------------------------------------
    def _note(self, message: str) -> None:
        """Add one line to the log the side panel shows."""

        # A slice from the end keeps the newest lines and drops the oldest.
        self.log = [*self.log, message][-LOG_LINES:]

    def _announce(self, kind: str, title: str, text: str = "") -> None:
        """Put news in the middle of the board, and its headline in the log."""

        self.bulletin = Bulletin(kind, title, text)
        # Nobody reads the news of a game without a window, so do not collect them for ever.
        self.unread = [*self.unread, self.bulletin][-LOG_LINES:]
        self._note(title)

    def _emit(self, kind: str) -> None:
        """Queue one sound-worthy moment for ``drain_events``.

        The engine knows nothing about sounds. It only says what has happened,
        and the window has a sound of the same name for every kind (see
        ``SFX_RECIPES`` in settings.py).
        """

        self.events.append(kind)

    def drain_events(self) -> list[str]:
        """Return every queued event, oldest first, and empty the queue.

        The window calls this once per frame and turns each kind into a sound.
        No rule ever reads the queue, so it cannot change the game.

        Beginner note: ``events, self.events = self.events, []`` swaps in a
        new, empty list and hands the old one out in a single step.
        """

        events, self.events = self.events, []
        return events

    def drain_news(self) -> list[Bulletin]:
        """Return the news since the last call, oldest first, and forget it.

        Several things can happen in one step: a government is formed, and a
        scandal breaks. ``bulletin`` holds only the last of them, so the window
        asks here to tell them all.
        """

        unread, self.unread = self.unread, []
        return unread

    def _support(self) -> list[dict[str, int]]:
        """Return every player's support table, in seat order. The election maths asks for them like this."""

        return [player.support for player in self.players]

    def _change_support(self, player: PartyState, region: str, points: int) -> int:
        """Add points of support (or take them away) in one region, staying within 0 and 20.

        Returns the change that this really made.
        """

        before = player.support[region]
        # Beginner note: ``max(0, min(limit, value))`` keeps a value between 0 and a limit.
        player.support[region] = max(0, min(MAX_SUPPORT, before + points))
        return player.support[region] - before

    def _lose_support(self, player: PartyState, points: int) -> None:
        """Take points away one at a time in random regions where the party has any.

        Point by point, so that a large loss is spread over the country and
        does not wipe out one region.
        """

        for _ in range(points):
            popular = [region for region in REGION_KEYS if player.support[region]]
            # There is nothing left to lose.
            if not popular:
                return
            self._change_support(player, self.rng.choice(popular), -1)

    def _gain_support(self, player: PartyState, points: int) -> None:
        """Give points one at a time in random regions that have room for them."""

        for _ in range(points):
            open_regions = [region for region in REGION_KEYS if player.support[region] < MAX_SUPPORT]
            # Everybody everywhere loves this party already.
            if not open_regions:
                return
            self._change_support(player, self.rng.choice(open_regions), 1)

    def _change_economy(self, points: int) -> None:
        """Move the economy up or down, staying within 0 and 10."""

        self.economy = max(0, min(MAX_ECONOMY, self.economy + points))

    # ------------------------------------------------------------------
    # Elections
    # ------------------------------------------------------------------
    def _step_election(self, snap: bool) -> bool:
        """Count the votes in every region, then let players ask for recounts.

        ``snap`` is True for an election between the regular ones. The
        government ends here. Forming a new one is put on the agenda, after the
        recounts.
        """

        # Voters judge whoever is in office by the economy. Remember who that
        # was, because a recount comes after the government has gone.
        self.judged = frozenset(player.index for player in self.players if self.in_office(player.index))
        self.results = parliament.hold_election(self._support(), self.judged, self.economy, self.rng)
        self.election_count += 1
        self.government = None
        if not snap:
            # The scandal that is dug up before an election still belongs to the old term, so not until now.
            for player in self.players:
                player.blamed = False
        self._seat_house()
        largest = max(self.players, key=lambda player: player.seats)
        self._announce("election", "A snap election!" if snap else "The votes are counted",
                       f"{self.label(largest.index)} is the largest party with {largest.seats} seats.")
        self._emit("election")
        recounts: list[tuple] = [("recount", player.index) for player in self.players if player.recounts]
        # Beginner note: assigning to the empty slice ``[:0]`` inserts several
        # items at the front of a list, in this order.
        self.agenda[:0] = [*recounts, ("form", None, None)]
        return False

    def _seat_house(self) -> None:
        """Give everybody the seats they won in ``results``. Used after an election and after a recount."""

        assert self.results is not None, "seats come from an election"
        totals = parliament.house_totals(self.results)
        for player in self.players:
            player.seats = totals[player.index]
        self.bloc_seats = {bloc: totals[bloc] for bloc in BLOCS}

    def _step_recount(self, seat: int) -> bool:
        """Ask a player who still has a recount whether to use it."""

        return self._wait("recount", seat)

    def accept_result(self) -> bool:
        """Let the election result stand and keep the recount for later."""

        if self.awaiting != "recount":
            return False
        self._advance()
        return True

    def demand_recount(self, region: str) -> bool:
        """Have one region counted again, for better or worse.

        The votes are drawn again with new luck, for everybody and not only for
        the player who asked. Support and the economy have not changed since
        the election, so only luck can make a difference.
        """

        if self.awaiting != "recount" or region not in REGION_KEYS:
            return False
        assert self.results is not None, "a recount needs a result"
        player = self.players[self._acting]
        # Only this region changes; the seats of the whole House are then added up again.
        before = player.seats
        self.results[region] = parliament.count_region(region, self._support(), self.judged, self.economy, self.rng)
        self._seat_house()
        player.recounts -= 1
        self._announce("recount", f"{self.label(player.index)} demands a recount: {region_name(region)}",
                       f"It had {before} seats. It now has {player.seats}.")
        self._emit("recount")
        self._advance()
        return True

    # ------------------------------------------------------------------
    # Forming a government
    # ------------------------------------------------------------------
    def _step_form(self, first: int | None, last: int | None) -> bool:
        """Start forming a government: largest party first.

        After a government has fallen, ``first`` is the party that brought it
        down and ``last`` the fallen PM's. After an election both are None.
        """

        self.formation = Formation(self.formation_order(first, last), FORMATION_TRIES, fallen=last is not None)
        self.agenda.insert(0, ("designate",))
        return False

    def formation_order(self, first: int | None, last: int | None) -> list[int]:
        """Return who may try to form a government, in order: by seats, except for ``first`` and ``last``."""

        # Beginner note: False sorts before True. The fallen PM's party
        # therefore comes last, whoever brought it down first, and everybody
        # else in between by size.
        return sorted((player.index for player in self.players if player.seats),
                      key=lambda seat: (seat == last, seat != first, -self.players[seat].seats, seat))

    def _step_designate(self) -> bool:
        """Ask the next party in line to form a government, or give up on this House.

        If nobody is left to ask, there are two ways out, and one of them is
        always open, so a game can never get stuck. After a government has
        fallen there is one snap election a term. Otherwise the largest party
        governs without a majority.
        """

        formation = self._require_formation()
        if formation.order:
            return self._wait("formation", formation.order[0])
        if formation.fallen and not self.snap_used:
            self.snap_used = True
            self.formation = None
            # Before every election somebody finds a file in the long grass.
            self.agenda[:0] = [("dig",), ("election", True)]
            return False
        largest = max(self.players, key=lambda player: player.seats)
        self._install(Government(largest.index))
        return False

    def _require_formation(self) -> Formation:
        """Return the formation under way, on code paths that only run during one.

        Beginner note: ``self.formation`` may be None, and Python cannot know
        that it is not None here. The ``assert`` states it, for the reader and
        for the type checker, and stops at once with a clear message should it
        ever be wrong.
        """

        assert self.formation is not None, "no government is being formed"
        return self.formation

    def pass_formation(self) -> bool:
        """Give up trying; the next party gets its chance."""

        if self.awaiting != "formation":
            return False
        self._note(f"{self.label(self._acting)} cannot form a government")
        self._drop_designate()
        self._advance()
        return True

    def _drop_designate(self) -> None:
        """Let the next party in line try, with a fresh set of proposals."""

        formation = self._require_formation()
        formation.order.pop(0)
        formation.tries = FORMATION_TRIES
        self.agenda.insert(0, ("designate",))

    def proposal_error(self, blocs: Collection[str], offers: Mapping[int, int]) -> str | None:
        """Return why the party now trying cannot propose this coalition, or None if it can.

        ``offers`` gives the cabinet posts offered to each invited rival. Blocs
        always join at their price, so naming one is enough.

        The answer is a sentence for the player. The coalition dialog asks
        after every click and shows it, so nobody has to guess what is still
        missing.
        """

        if self.awaiting != "formation":
            return "Nobody is forming a government now."
        formation = self._require_formation()
        seat = formation.order[0]
        partners: list[Holder] = [*blocs, *offers]
        for rival, posts in offers.items():
            if rival == seat or rival not in range(TOTAL_PLAYERS):
                return "You can only invite a rival party."
            if posts < 1:
                return "Offer at least one post."
            if posts <= formation.refusals.get((seat, rival), 0):
                return f"{self.label(rival)} has refused that. Offer more posts."
        # Now the coalition as a whole: does everybody bring something?
        if any(not self.house().get(partner) for partner in partners):
            return "A partner with no seats is no help."
        # Are there enough posts? The PM's party has to keep at least one.
        given = sum(offers.values()) + sum(self.bloc_price(bloc, seat) for bloc in blocs)
        if given >= CABINET_POSTS:
            return f"That is {given} posts. You can give away {CABINET_POSTS - 1}."
        # And does it add up to a majority?
        seats = self.seats_of([seat, *partners])
        if seats < MAJORITY:
            return f"That is {seats} seats. You need {MAJORITY}."
        return None

    def propose_government(self, blocs: Collection[str], offers: Mapping[int, int]) -> bool:
        """Propose a coalition. Blocs join at once; invited rivals are asked in turn.

        Nothing is decided yet when this returns, unless no rival had to be
        asked: ``_step_invite`` counts the answers.
        """

        if self.proposal_error(blocs, offers) is not None:
            return False
        formation = self._require_formation()
        formation.blocs = tuple(blocs)
        formation.offers = dict(offers)
        formation.queue = list(offers)
        formation.accepted = []
        self.agenda.insert(0, ("invite",))
        self._advance()
        return True

    def _step_invite(self) -> bool:
        """Ask the next invited rival, or see whether the coalition stands.

        A coalition can survive a refusal if the others are enough for a
        majority. If not, the proposal has failed, and the party may try again
        until it runs out of proposals.
        """

        formation = self._require_formation()
        if formation.queue:
            return self._wait("invitation", formation.queue[0])
        # Everybody has answered.
        seat = formation.order[0]
        if self.seats_of([seat, *formation.blocs, *formation.accepted]) >= MAJORITY:
            self._install(Government(seat, {rival: formation.offers[rival] for rival in formation.accepted},
                                     {bloc: self.bloc_price(bloc, seat) for bloc in formation.blocs}))
            return False
        # Not enough. The same party tries again, or the next one gets its chance.
        formation.tries -= 1
        if formation.tries:
            return self._wait("formation", seat)
        self._note(f"{self.label(seat)} runs out of friends")
        self._drop_designate()
        return False

    def answer_invitation(self, accept: bool) -> bool:
        """An invited rival joins the coalition or turns it down."""

        if self.awaiting != "invitation":
            return False
        formation = self._require_formation()
        rival = formation.queue.pop(0)
        if accept:
            formation.accepted.append(rival)
        else:
            # Remember the offer, because asking again makes sense only with a better one.
            formation.refusals[(formation.order[0], rival)] = formation.offers[rival]
            self._note(f"{self.label(rival)} turns {self.label(formation.order[0])} down")
        self.agenda.insert(0, ("invite",))
        self._advance()
        return True

    def simple_coalitions(self) -> list[tuple[tuple[str, ...], dict[int, int]]]:
        """Return a few legal proposals for the party now forming a government.

        Each rival is invited for a small and for a generous number of posts,
        with the cheapest blocs that make up the rest. A window can offer one
        of these as a starting point.

        Each proposal is a pair: the blocs, and the posts offered to rivals.
        The list is empty if no simple coalition reaches a majority.
        """

        seat = self._require_formation().order[0]
        rivals = [player for player in self.players if player.index != seat and player.seats]
        # Nobody at all, or one rival for 3 posts, or one rival for 5.
        invitations: list[dict[int, int]] = [{}]
        invitations += [{rival.index: posts} for rival in rivals for posts in SUGGESTED_POSTS]
        found = []
        for offers in invitations:
            blocs = self._blocs_for_majority(seat, offers)
            if self.proposal_error(blocs, offers) is None:
                found.append((blocs, offers))
        return found

    def _blocs_for_majority(self, seat: int, offers: Mapping[int, int]) -> tuple[str, ...]:
        """Return the blocs with the best seats per post that would complete a majority.

        If all of them together are not enough, all are returned, and
        ``proposal_error`` will turn the result down.
        """

        seats = self.seats_of([seat, *offers])
        chosen: list[str] = []
        # The fewest posts for each seat come first.
        by_value = sorted((bloc for bloc in BLOCS if self.bloc_seats[bloc]),
                          key=lambda bloc: self.bloc_price(bloc, seat) / self.bloc_seats[bloc])
        for bloc in by_value:
            if seats >= MAJORITY:
                break
            chosen.append(bloc)
            seats += self.bloc_seats[bloc]
        return tuple(chosen)

    def _install(self, government: Government) -> None:
        """Swear in a new government.

        It is entered in the list of prime ministers unless the same party goes
        on, because that list decides who can be blamed for the past.
        """

        self.government = government
        self.formation = None
        # A PM who carries on, with other partners perhaps, is not somebody new.
        if not self.past_pms or self.past_pms[-1] != government.pm:
            self.past_pms.append(government.pm)
        # The news says with whom it governs, or that it has to do without a majority.
        members: list[Holder] = [*government.partners, *government.blocs]
        partners = ", ".join(self.label(member) for member in members)
        if self.is_minority():
            backing = "without a majority"
        else:
            backing = f"with {partners}" if partners else "all of them its own"
        self._announce("government", f"{self.label(government.pm)} forms a government",
                       f"It holds {self.government_seats()} seats, {backing}.")
        self._emit("government")

    # ------------------------------------------------------------------
    # Dice and movement
    # ------------------------------------------------------------------
    def _step_turn(self, seat: int) -> bool:
        """Begin a player's turn, which always starts with a roll of the dice. This is where a game can be saved."""

        self.current = seat
        self.dice = (0, 0)
        return self._wait("pre_roll", seat)

    def roll(self) -> bool:
        """Roll two dice. The player then picks one, unless both show the same."""

        if self.awaiting != "pre_roll":
            return False
        self.dice = (self.rng.randint(1, 6), self.rng.randint(1, 6))
        self._emit("roll")
        if self.dice[0] == self.dice[1]:
            self._move(self.dice[0])
        else:
            self.awaiting = "choose_die"
        return True

    def choose_die(self, index: int) -> bool:
        """Move by the first (0) or the second (1) die. The other one is ignored."""

        if self.awaiting != "choose_die" or index not in (0, 1):
            return False
        self._move(self.dice[index])
        return True

    def _move(self, steps: int) -> None:
        """Walk the current player's token forward, then land.

        The token goes space by space, because a corner on the way counts as
        well: a toll may be due there, and Parliament pays its allowance to
        anybody who reaches or passes it.
        """

        player = self.players[self.current]
        for _ in range(steps):
            player.position = (player.position + 1) % len(SPACES)
            if player.position in CORNERS:
                self._pay_toll(player)
            if player.position == CORNERS[0]:
                player.funds += PARLIAMENT_ALLOWANCE
                self._note(f"{self.label(player.index)} draws its allowance (+{PARLIAMENT_ALLOWANCE})")
                self._emit("funds")
        # Whatever the space brings comes first, and then the action that ends the turn.
        self.agenda[:0] = [("land",), ("action",)]
        self._advance()

    def _step_land(self) -> bool:
        """Resolve the space the current player's token stands on.

        A space of kind "rally" is handled by ``_land_rally``. Each of these
        methods returns True if it asks for a decision and False if it is done.
        """

        player = self.players[self.current]
        return getattr(self, f"_land_{SPACES[player.position].kind}")(player)

    def _land_parliament(self, player: PartyState) -> bool:
        """Parliament: the allowance was paid on the way in, and nothing else happens here."""

        return False

    def _land_rally(self, player: PartyState) -> bool:
        """A rally: a small one is free, a big one costs money. Without the money there is nothing to decide."""

        if player.funds >= RALLY_COST:
            return self._wait("rally", player.index)
        self._rally(player, big=False)
        return False

    def hold_rally(self, big: bool) -> bool:
        """Hold a big rally for money, or a small one for nothing."""

        player = self.players[self._acting]
        if self.awaiting != "rally":
            return False
        self._rally(player, big)
        self._advance()
        return True

    def _rally(self, player: PartyState, big: bool) -> None:
        """Win support in the region whose rally space the player stands on."""

        region = SPACES[player.position].region
        assert region is not None, "every rally space has a region"
        # A big rally wins a little more than a campaign, and a small one half
        # as much, rounded down.
        gain = REGION_CAMPAIGNS[region] + BIG_RALLY_BONUS if big else REGION_CAMPAIGNS[region] // 2
        if big:
            player.funds -= RALLY_COST
        won = self._change_support(player, region, gain)
        self._note(f"{self.label(player.index)} rallies in {region_place(region)} (+{won})")
        self._emit("rally")

    def _land_commission(self, player: PartyState) -> bool:
        """The Election Commission grants one more recount, up to the limit."""

        if player.recounts < MAX_RECOUNTS:
            player.recounts += 1
            self._note(f"{self.label(player.index)} may demand another recount")
        return False

    def poach_targets(self, player: PartyState) -> list[Holder]:
        """Return everybody whose members this player could invite to the resort: rivals and blocs with seats."""

        if player.funds < POACH_COST:
            return []
        return [holder for holder, seats in self.house().items() if seats and holder != player.index]

    def _land_resort(self, player: PartyState) -> bool:
        """The resort: a chance to win over somebody's members, for those who can pay for the rooms."""

        return bool(self.poach_targets(player)) and self._wait("resort", player.index)

    def poach(self, target: Holder | None) -> bool:
        """Try to bring some of ``target``'s members over, or None to walk on."""

        player = self.players[self._acting]
        if self.awaiting != "resort" or (target is not None and target not in self.poach_targets(player)):
            return False
        if target is not None:
            self._try_poaching(player, target)
        self._advance()
        return True

    def _try_poaching(self, player: PartyState, target: Holder) -> None:
        """Pay for the rooms and roll to see who checks in.

        The money is gone in any case. A 4 or more brings members over, a 2 or
        3 brings nobody, and on a 1 somebody talks to the press.
        """

        player.funds -= POACH_COST
        player.deals += 1
        die = self.rng.randint(1, 6)
        if die < POACH_SUCCESS:
            self._announce("resort", f"Nobody from {self.label(target)} checks in",
                           f"{self.label(player.index)} has the pool to itself.")
            self._emit("poach_fail")
            if die <= POACH_LEAK:
                self._new_scandal(player)
            return
        # Nobody can lose more members than they have.
        moved = min(self.house()[target], POACH_BASE + self.rng.randint(1, 6))
        if isinstance(target, str):
            self.bloc_seats[target] -= moved
        else:
            self.players[target].seats -= moved
        player.seats += moved
        leavers = "1 member leaves" if moved == 1 else f"{moved} members leave"
        self._announce("resort", f"{leavers} {self.label(target)} for {self.label(player.index)}",
                       "They say it was a matter of principle, and the pool.")
        self._emit("poach")

    # ------------------------------------------------------------------
    # The action that ends a turn
    # ------------------------------------------------------------------
    def _step_action(self) -> bool:
        """Ask the current player for this turn's action, the last thing in a turn."""

        return self._wait("action", self.current)

    def can_campaign(self, player: PartyState, region: str) -> bool:
        """True if the player can afford a campaign and the region has room for more support."""

        # An unknown region counts as full, so a wrong key is refused instead of causing an error.
        return (player.funds >= self.campaign_price(player)
                and player.support.get(region, MAX_SUPPORT) < MAX_SUPPORT)

    def campaign_price(self, player: PartyState) -> int:
        """Return what a player's next campaign costs: more after each one this term, but not much with garlands."""

        return CAMPAIGN_COST + self.campaign_step(player) * player.campaigns

    def campaign_step(self, player: PartyState) -> int:
        """Return how much dearer each campaign makes this player's next one."""

        return GARLAND_STEP if self.has_perk(player, "garland") else CAMPAIGN_STEP

    def campaign(self, region: str) -> bool:
        """Spend money to win support in one region.

        Like all methods that carry out a decision, it first checks whether the
        decision is allowed now, then changes the game, then writes a line in
        the log and names a sound, and finally lets the agenda go on.
        """

        player = self.players[self._acting]
        if self.awaiting != "action" or not self.can_campaign(player, region):
            return False
        # Pay first: the price rises as soon as the campaign is counted.
        player.funds -= self.campaign_price(player)
        player.campaigns += 1
        # Close to the limit there may be room for less than the campaign could win.
        won = self._change_support(player, region, REGION_CAMPAIGNS[region])
        self._note(f"{self.label(player.index)} campaigns in {region_place(region)} (+{won})")
        self._emit("campaign")
        self._advance()
        return True

    def can_court(self, player: PartyState, bloc: str) -> bool:
        """True if the player can afford to win over a bloc that has seats and could like them more."""

        return (player.funds >= COURT_COST and self.bloc_seats.get(bloc, 0) > 0
                and self.goodwill[bloc][player.index] < MAX_GOODWILL)

    def court(self, bloc: str) -> bool:
        """Spend money on a bloc's goodwill, one point at a time.

        A bloc that likes a party votes with it and joins its government for
        fewer posts. Favours fade: at the end of every term each bloc forgets
        one point.
        """

        player = self.players[self._acting]
        if self.awaiting != "action" or not self.can_court(player, bloc):
            return False
        player.funds -= COURT_COST
        player.deals += 1
        self.goodwill[bloc][player.index] += 1
        self._note(f"{self.label(player.index)} has tea with {self.label(bloc)}")
        self._emit("court")
        self._advance()
        return True

    def save_money(self) -> bool:
        """Hold a fund-raising dinner: the action that is always possible."""

        player = self.players[self._acting]
        if self.awaiting != "action":
            return False
        player.funds += SAVE_GAIN
        self._note(f"{self.label(player.index)} holds a fund-raising dinner (+{SAVE_GAIN})")
        self._emit("funds")
        self._advance()
        return True

    # ------------------------------------------------------------------
    # Votes in the House
    # ------------------------------------------------------------------
    def can_move_motion(self, player: PartyState) -> bool:
        """True if a player in opposition may move no confidence: once a year for the whole table."""

        return (not self.motion_used and self.government is not None and player.seats > 0
                and not self.in_office(player.index))

    def move_no_confidence(self) -> bool:
        """Ask the House to bring the government down.

        Two votes are cast already: the mover is for it, and the PM against it.
        """

        player = self.players[self._acting]
        if self.awaiting != "action" or not self.can_move_motion(player):
            return False
        assert self.government is not None, "a motion needs a government"
        self.motion_used = True
        self._note(f"{self.label(player.index)} moves no confidence!")
        self._emit("motion")
        self._open_vote("motion", player.index, {player.index: "aye", self.government.pm: "no"})
        return True

    def _open_vote(self, kind: str, mover: int, votes: dict[Holder, str], bill: int | None = None) -> None:
        """Start a vote. Seats already in ``votes`` are not asked; the rest vote in turn after the mover.

        ``kind`` is "motion" or "bill", and ``bill`` a place in
        ``cards.BILLS``. A party without a single member in the House has no
        vote.
        """

        after = [(mover + place) % TOTAL_PLAYERS for place in range(1, TOTAL_PLAYERS)]
        self.vote = Vote(kind, mover, votes,
                         [seat for seat in after if seat not in votes and self.players[seat].seats], bill)
        self.agenda.insert(0, ("vote",))
        self._advance()

    def _step_vote(self) -> bool:
        """Ask the next party for its vote, or count once everybody has voted."""

        vote = self._require_vote()
        if vote.queue:
            return self._wait("vote", vote.queue[0])
        self._count_vote(vote)
        return False

    def _require_vote(self) -> Vote:
        """Return the vote being taken, on code paths that only run during one."""

        assert self.vote is not None, "no vote is being taken"
        return self.vote

    def cast_vote(self, choice: str) -> bool:
        """Vote "aye", "no" or "abstain" with all of the party's seats.

        Votes are open and cast one after the other, so whoever votes later
        knows how the others have voted.
        """

        if self.awaiting != "vote" or choice not in VOTES:
            return False
        vote = self._require_vote()
        vote.votes[vote.queue.pop(0)] = choice
        self.agenda.insert(0, ("vote",))
        self._advance()
        return True

    def bloc_vote(self, bloc: str, votes: Mapping[Holder, str]) -> str:
        """Return how a bloc votes, given how the players voted: with whoever pulls harder.

        If nobody pulls, or two sides pull equally hard, it stays out of it.
        """

        pull = self.bloc_pull(bloc, votes)
        if pull == 0:
            return "abstain"
        return "aye" if pull > 0 else "no"

    def bloc_pull(self, bloc: str, votes: Mapping[Holder, str]) -> int:
        """Return how strongly the players' votes draw a bloc towards aye (above 0) or no (below 0).

        It weighs every player's vote by its goodwill towards them. A bloc in
        the government likes the PM ``OFFICE_GOODWILL`` more than it says.

        For example, a bloc likes seat 0 two points and seat 1 one point. If
        seat 0 votes aye and seat 1 no, the pull is 2 - 1 = 1, and the bloc
        votes aye.
        """

        pull = 0
        for seat, liking in enumerate(self.goodwill[bloc]):
            if self.government is not None and seat == self.government.pm and bloc in self.government.blocs:
                liking += OFFICE_GOODWILL
            pull += liking * VOTES[votes.get(seat, "abstain")]
        return pull

    def _count_vote(self, vote: Vote) -> None:
        """Let the blocs vote, count, and carry out the result."""

        # The vote is over. The blocs are asked last, because they follow the players.
        self.vote = None
        house = self.house()
        votes = dict(vote.votes)
        votes.update((bloc, self.bloc_vote(bloc, vote.votes)) for bloc in BLOCS if self.bloc_seats[bloc])
        title = "No confidence" if vote.bill is None else BILLS[vote.bill].title
        self.last_vote = VoteRecord(vote.kind, title, votes, parliament.tally(votes, house), house)
        if vote.bill is None:
            self._settle_motion(vote.mover, self.last_vote)
        else:
            self._settle_bill(self.players[vote.mover], BILLS[vote.bill], self.last_vote)

    def _settle_motion(self, mover: int, record: VoteRecord) -> None:
        """Bring the government down, or let the mover pay for failing.

        ``mover`` is the seat of whoever moved it, and ``record`` the result.
        """

        government = self.government
        assert government is not None, "a motion needs a government"
        score = f"{record.tally.ayes} to {record.tally.noes}"
        # Whoever voted against their own government is no longer in it.
        government.partners = {seat: posts for seat, posts in government.partners.items()
                               if record.votes.get(seat) != "aye"}
        government.blocs = {bloc: posts for bloc, posts in government.blocs.items() if record.votes.get(bloc) != "aye"}
        if record.tally.carried:
            self._government_falls(f"The House votes {score} against it.", mover)
            return
        self._announce("vote", f"The government survives, {record.tally.noes} to {record.tally.ayes}",
                       f"{self.label(mover)} pretends that was the plan.")
        self._emit("vote_lost")
        self._lose_support(self.players[mover], FAILED_MOTION_LOSS)

    def _government_falls(self, reason: str, first: int | None = None) -> None:
        """End the government, and put the forming of a new one next on the agenda.

        ``reason`` is told in the news. ``first`` may try to form the next
        government before anybody else: whoever brings a government down has
        earned that. The fallen PM's party comes last.
        """

        assert self.government is not None, "only a government can fall"
        fallen = self.government.pm
        self.government = None
        self._announce("fall", f"The {self.label(fallen)} government falls", reason)
        self._emit("fall")
        self.agenda.insert(0, ("form", first, fallen))

    # ------------------------------------------------------------------
    # Bills
    # ------------------------------------------------------------------
    def _fill_order_paper(self) -> None:
        """Lay out bills until three are open, leaving out sell-offs once nothing is left to sell."""

        def sellable(bill: int) -> bool:
            """Return False for a sell-off without anything to sell."""

            return bool(self.assets) or BILLS[bill].kind != "sell_off"

        # Take away what can no longer be tabled, and then draw until three lie open.
        self.order_paper = [bill for bill in self.order_paper if sellable(bill)]
        while len(self.order_paper) < ORDER_PAPER:
            bill = self.bill_deck.draw(self.rng)
            if sellable(bill) and bill not in self.order_paper:
                self.order_paper.append(bill)

    def bills_for(self, player: PartyState) -> list[int]:
        """Return the places on the order paper this player may use: money bills are the PM's alone.

        A place is a position in ``order_paper``, from 0 to 2, and not the
        number of the bill. A party without members in the House cannot table
        anything.
        """

        is_pm = self.government is not None and self.government.pm == player.index
        return [index for index, bill in enumerate(self.order_paper)
                if player.seats and (is_pm or BILLS[bill].kind != "money")]

    def can_table(self, player: PartyState, index: int) -> bool:
        """True if the player may table this bill before their action: only the PM, once a year."""

        is_pm = self.government is not None and self.government.pm == player.index
        return is_pm and not self.bill_used and index in self.bills_for(player)

    def _land_session(self, player: PartyState) -> bool:
        """A session of Parliament: anybody may table a bill."""

        return bool(self.bills_for(player)) and self._wait("session", player.index)

    def table_bill(self, index: int | None) -> bool:
        """Bring a bill from the order paper to a vote.

        In a session, None passes up the chance. The PM can also do this
        before the turn's action, and still has the action afterwards.
        """

        player = self.players[self._acting]
        if self.awaiting == "session" and index is None:
            self._advance()
            return True
        # The same method serves two situations, a session and the PM's bill
        # before the action, and each has its own rule.
        allowed = {"session": index in self.bills_for(player),
                   "action": index is not None and self.can_table(player, index)}
        if index is None or not allowed.get(self.awaiting, False):
            return False
        # The PM's own bill is extra: put the action back on the agenda, to be
        # asked for after the vote.
        if self.awaiting == "action":
            self.bill_used = True
            self.agenda.insert(0, ("action",))
        # Take the bill, and lay out a new one in its place. Whoever tables a bill votes for it.
        bill = self.order_paper.pop(index)
        self._fill_order_paper()
        self._note(f"{self.label(player.index)} tables {BILLS[bill].title}")
        self._emit("bill")
        self._open_vote("bill", player.index, {player.index: "aye"}, bill)
        return True

    def lobby_wishes(self, kind: str) -> dict[int, tuple[str, str]]:
        """Return whose lobby expects which vote on a kind of bill: {seat: (lobby, "aye" or "no")}."""

        wishes = {}
        for player in self.players:
            for deal in player.lobbies:
                wanted = wanted_vote(deal.key, kind)
                if wanted is not None:
                    wishes[player.index] = (deal.key, wanted)
        return wishes

    def _settle_bill(self, mover: PartyState, bill: BillCard, record: VoteRecord) -> None:
        """Carry out a bill or bury it, and see who disappointed a lobby."""

        ayes, noes = record.tally.ayes, record.tally.noes
        if record.tally.carried:
            self._announce("vote", f"{bill.title} passes, {ayes} to {noes}", bill.text)
            self._emit("vote_won")
            # A bill of kind "reform" is carried out by ``_pass_reform``, and so on.
            getattr(self, f"_pass_{bill.kind}")(mover, bill, record.votes)
        else:
            self._announce("vote", f"{bill.title} is lost, {noes} to {ayes}", bill.text)
            self._emit("vote_lost")
            if bill.kind == "money":
                self._government_falls("A government that loses a money bill cannot stay.")
            else:
                self._lose_support(mover, LOST_BILL_LOSS)
        # Now the lobbies look at how their parties voted. A party without a
        # vote broke no promise. Defying one's own lobby wins a little respect,
        # because nobody saw it coming.
        for seat, (key, wanted) in self.lobby_wishes(bill.kind).items():
            said_aye = record.votes.get(seat) == "aye"
            if seat in record.votes and said_aye != (wanted == "aye"):
                self._break_string(self.players[seat], key)
                self._gain_support(self.players[seat], CONSCIENCE_GAIN)

    def _pass_populist(self, mover: PartyState, bill: BillCard, votes: Mapping[Holder, str]) -> None:
        """Everybody who helped is popular in the bill's regions, and the economy pays.

        The mover gains most, every other aye a little, and a no loses support.
        Leaving the room changes nothing.
        """

        for player in self.players:
            vote = votes.get(player.index)
            gain = POPULIST_MOVER if player is mover else {"aye": POPULIST_AYE, "no": POPULIST_NO}.get(vote or "", 0)
            for region in bill.regions:
                self._change_support(player, region, gain)
            # The gift suppliers thank their party, however it voted.
            if self.has_perk(player, "gifts"):
                self._change_support(player, bill.regions[0], GIFTS_GAIN)
        self._change_economy(POPULIST_ECONOMY)

    def _pass_reform(self, mover: PartyState, bill: BillCard, votes: Mapping[Holder, str]) -> None:
        """The economy gains, and one region never forgives the mover."""

        self._change_economy(REFORM_ECONOMY)
        self._change_support(mover, bill.regions[0], -BILL_GRUDGE)

    def _pass_sell_off(self, mover: PartyState, bill: BillCard, votes: Mapping[Holder, str]) -> None:
        """Money now, and one public asset fewer for every ministry to live on."""

        mover.funds += SELL_OFF_FUNDS
        self.assets -= 1
        self._change_support(mover, bill.regions[0], -BILL_GRUDGE)
        # This may have been the last asset, and then no other sell-off can stay open.
        self._fill_order_paper()

    def _pass_money(self, mover: PartyState, bill: BillCard, votes: Mapping[Holder, str]) -> None:
        """The government pays itself."""

        assert self.government is not None, "only a PM can bring a money bill"
        mover.funds += MONEY_BILL_PM
        for seat in self.government.partners:
            self.players[seat].funds += MONEY_BILL_PARTNER

    # ------------------------------------------------------------------
    # Lobbies
    # ------------------------------------------------------------------
    def _step_draft(self, seat: int) -> bool:
        """Offer a player the two lobbies they were dealt."""

        return self._wait("draft", seat)

    def pick_lobby(self, key: str) -> bool:
        """Keep one of the two lobbies dealt at the start; the other goes on offer."""

        if self.awaiting != "draft" or key not in self.deals[self._acting]:
            return False
        self.players[self._acting].lobbies.append(LobbyDeal(key))
        self.market += [other for other in self.deals[self._acting] if other != key]
        self._note(f"{self.label(self._acting)} signs the {LOBBIES[key].name}")
        self._emit("lobby")
        self._advance()
        return True

    def has_perk(self, player: PartyState, key: str) -> bool:
        """True if the player has signed this lobby and it is not sulking.

        Every rule that depends on a lobby's help asks here, so that a perk
        stops everywhere at once when the lobby is upset.
        """

        return any(deal.key == key and deal.upset_until < self.year for deal in player.lobbies)

    def lobby_offers(self, player: PartyState) -> list[str]:
        """Return the lobbies this player could sign: those on offer, and rivals' upset ones."""

        if len(player.lobbies) >= MAX_LOBBIES:
            return []
        upset = [deal.key for rival in self.players if rival is not player
                 for deal in rival.lobbies if deal.upset_until >= self.year]
        return [*self.market, *upset]

    def _land_lobby(self, player: PartyState) -> bool:
        """A quiet word with a lobby, or only tea if there is nobody to sign."""

        if self.lobby_offers(player):
            return self._wait("lobby", player.index)
        player.funds += LOBBY_TEA
        self._note(f"{self.label(player.index)} is given tea and a small donation (+{LOBBY_TEA})")
        self._emit("funds")
        return False

    def sign_lobby(self, key: str | None) -> bool:
        """Sign a lobby that is on offer or unhappy with a rival; None declines."""

        player = self.players[self._acting]
        if self.awaiting != "lobby" or (key is not None and key not in self.lobby_offers(player)):
            return False
        if key is not None:
            # Take it off the market, or away from the rival who upset it. A
            # lobby is always in exactly one place.
            self.market = [other for other in self.market if other != key]
            for rival in self.players:
                rival.lobbies = [deal for deal in rival.lobbies if deal.key != key]
            self._add_lobby(player, key)
            self._note(f"{self.label(player.index)} signs the {LOBBIES[key].name}")
            self._emit("lobby")
        self._advance()
        return True

    def _add_lobby(self, player: PartyState, key: str) -> None:
        """Give a player a lobby in the middle of the game.

        What it wants to see done in a whole term, such as two campaigns,
        counts only from the next term on. All its other wishes count at once.
        """

        player.lobbies.append(LobbyDeal(key, since_term=self.year // YEARS_PER_TERM + 1))

    def _break_string(self, player: PartyState, key: str) -> None:
        """A promise to a lobby was broken: it sulks, or after the second time walks out.

        ``key`` names the lobby, which the player must have signed. A sulking
        lobby gives no help for the rest of this year and all of the next, and
        a rival may sign it.
        """

        deal = next(deal for deal in player.lobbies if deal.key == key)
        deal.breaks += 1
        if deal.breaks < BREAKS_BEFORE_WALKOUT:
            deal.upset_until = self.year + 1
            self._note(f"{self.label(player.index)} upsets the {LOBBIES[key].name}")
            self._emit("lobby_upset")
            return
        # The second broken promise: it takes some money along and moves in with a rival.
        player.lobbies.remove(deal)
        taken = min(WALKOUT_FUNDS, player.funds)
        player.funds -= taken
        # There are eight lobbies and three rivals with room for three each, so
        # somebody always has a free place. The one with the fewest lobbies
        # gets it; between equals, whoever sits next after the player.
        after = [self.players[(player.index + place) % TOTAL_PLAYERS] for place in range(1, TOTAL_PLAYERS)]
        host = min((rival for rival in after if len(rival.lobbies) < MAX_LOBBIES),
                   key=lambda rival: len(rival.lobbies))
        self._add_lobby(host, key)
        self._announce("lobby", f"The {LOBBIES[key].name} walks out",
                       f"It leaves {self.label(player.index)} for {self.label(host.index)}"
                       + (f" and takes Rs {taken} cr along." if taken else "."))
        self._emit("lobby_walkout")

    def _check_term_promises(self, player: PartyState) -> None:
        """At the end of a term, see whether the garland makers and the resort owners got enough."""

        term = self.year // YEARS_PER_TERM
        # Only these two lobbies look at a whole term. All others are judged on
        # the spot, when a vote is cast or a question refused.
        kept = {"garland": player.campaigns >= GARLAND_PROMISE, "resort": player.deals >= RESORT_PROMISE}
        # A copy of the list, because a lobby that walks out is taken off it.
        for deal in list(player.lobbies):
            if deal.since_term <= term and not kept.get(deal.key, True):
                self._break_string(player, deal.key)

    def _pay_toll(self, player: PartyState) -> None:
        """At a corner, pay the rival whose lobby runs the toll plaza, as far as the money reaches."""

        for owner in self.players:
            if owner is not player and self.has_perk(owner, "toll"):
                fee = min(TOLL, player.funds)
                player.funds -= fee
                owner.funds += fee
                self._note(f"{self.label(player.index)} pays {self.label(owner.index)} a toll ({fee})")
                self._emit("toll")

    # ------------------------------------------------------------------
    # Scandals and the long grass
    # ------------------------------------------------------------------
    def _land_scandal(self, player: PartyState) -> bool:
        """Something has come out. The scandal itself is put on the agenda."""

        self._new_scandal(player)
        return False

    def _step_leak(self) -> bool:
        """Every year somebody's secret gets out, and the press looks at the PM first."""

        # ``choices`` draws one player, and these weights say how likely each
        # one is: the PM counts double.
        scrutiny = [PM_SCRUTINY if self.government is not None and self.government.pm == player.index else 1
                    for player in self.players]
        self._new_scandal(self.rng.choices(self.players, scrutiny)[0])
        return False

    def _new_scandal(self, player: PartyState) -> None:
        """Draw a scandal. Each lobby after the first makes it worse, because somebody asks who paid.

        It is put at the front of the agenda, so it has to be answered before
        anything else happens.
        """

        card = self.scandal_deck.draw(self.rng)
        severity = SCANDALS[card].severity + max(0, len(player.lobbies) - 1)
        self.agenda.insert(0, ("scandal", player.index, card, min(WORST_NEW_SCANDAL, severity), False))

    def _step_scandal(self, seat: int, card: int, severity: int, dug_up: bool) -> bool:
        """Confront a party with a scandal.

        ``card`` is a place in ``cards.SCANDALS``. ``dug_up`` is True if the
        file comes from the long grass, and then it cannot be kicked back
        there.
        """

        self.scandal = Scandal(seat, card, severity, dug_up)
        origin = "Dug up from the long grass. " if dug_up else ""
        self._announce("scandal", f"{self.label(seat)}: {SCANDALS[card].title}", origin + SCANDALS[card].text)
        self._emit("scandal")
        return self._wait("scandal", seat)

    def _require_scandal(self) -> Scandal:
        """Return the open scandal, on code paths that only run during one."""

        assert self.scandal is not None, "there is no scandal"
        return self.scandal

    def deny_needs(self) -> int:
        """Return the lowest die that makes denying the open scandal work."""

        return self._require_scandal().severity + DENY_BASE

    def kick_price(self) -> int:
        """Return the crores it takes to kick the open scandal into the long grass."""

        scandal = self._require_scandal()
        return 0 if self.has_perk(self.players[scandal.owner], "paperwork") else scandal.severity * KICK_COST

    def predecessor(self, seat: int) -> int | None:
        """Return the last other party that led a government before the present one, or None.

        ``past_pms`` lists every PM in order, so the search goes from its end
        and skips two parties: the one that asks, and the one that governs now.
        """

        sitting = None if self.government is None else self.government.pm
        return next((pm for pm in reversed(self.past_pms) if pm not in (seat, sitting)), None)

    def scandal_choices(self) -> list[str]:
        """Return the answers open to the party in trouble. Admitting it is always possible."""

        scandal = self._require_scandal()
        player = self.players[scandal.owner]
        before = self.predecessor(scandal.owner)
        choices = ["admit"]
        # The worst scandals cannot be denied any more: no die shows a 7.
        if scandal.severity < MAX_SEVERITY:
            choices.append("deny")
        # Only somebody in office can blame a predecessor, the PM or a partner,
        # only once a term, and not if that party now sits in the same
        # government.
        if (before is not None and self.in_office(scandal.owner) and not self.in_office(before)
                and not player.blamed):
            choices.append("blame")
        # What has been found once cannot be buried again.
        if not scandal.dug_up and player.funds >= self.kick_price():
            choices.append("kick")
        return choices

    def respond_scandal(self, choice: str) -> bool:
        """Answer the open scandal: "admit", "deny", "blame" or "kick" it into the long grass.

        A denial that nobody believes does not end the scandal. It gets one
        step worse, and the same player has to answer again.
        """

        if self.awaiting != "scandal" or choice not in self.scandal_choices():
            return False
        scandal = self._require_scandal()
        player = self.players[scandal.owner]
        # The die is only rolled for a denial.
        if choice == "deny" and self.rng.randint(1, 6) < self.deny_needs():
            scandal.severity += 1
            self._note(f"Nobody believes {self.label(player.index)}. It gets worse.")
            self._emit("deny_fail")
            return True
        # All other answers, and a denial that works, end it: "kick" is carried
        # out by ``_answer_kick``.
        getattr(self, f"_answer_{choice}")(player, scandal)
        self.scandal = None
        self._advance()
        return True

    def _answer_admit(self, player: PartyState, scandal: Scandal) -> None:
        """Own up. It costs support, and the kursi makers hate it."""

        self._lose_support(player, scandal.severity * SCANDAL_LOSS)
        self._note(f"{self.label(player.index)} admits it (-{scandal.severity * SCANDAL_LOSS})")
        self._emit("admit")
        if self.in_office(player.index) and any(deal.key == "kursi" for deal in player.lobbies):
            self._break_string(player, "kursi")

    def _answer_deny(self, player: PartyState, scandal: Scandal) -> None:
        """The denial worked. Nothing else happens, and the matter is closed."""

        self._note(f"{self.label(player.index)} denies it, and it works")
        self._emit("deny_ok")

    def _answer_blame(self, player: PartyState, scandal: Scandal) -> None:
        """Share the damage with whoever governed before."""

        before = self.predecessor(player.index)
        assert before is not None, "blaming needs a predecessor"
        total = scandal.severity * SCANDAL_LOSS
        # If the loss is an odd number, the predecessor takes the larger half.
        self._lose_support(player, total // 2)
        self._lose_support(self.players[before], total - total // 2)
        player.blamed = True
        self._note(f"{self.label(player.index)} blames {self.label(before)}. Both suffer.")
        self._emit("blame")

    def _answer_kick(self, player: PartyState, scandal: Scandal) -> None:
        """Pay to make the file disappear, for now. The paperwork union does it for nothing, and for good."""

        player.funds -= self.kick_price()
        self._emit("kick")
        if self.has_perk(player, "paperwork"):
            self._note(f"{self.label(player.index)} hands the file to the union. What file?")
            return
        self.long_grass.append(BuriedFile(player.index, scandal.card, scandal.severity))
        self._note(f"{self.label(player.index)} kicks it into the long grass")

    def _grow_grass(self) -> None:
        """Every buried file gets worse with the years. Called at the end of each one."""

        for file in self.long_grass:
            file.severity = min(MAX_SEVERITY, file.severity + 1)

    def _dig_up(self, file: BuriedFile) -> None:
        """Bring a file back into the light. Its owner has to answer at once, whoever found it."""

        self.long_grass.remove(file)
        self._emit("dig")
        self.agenda.insert(0, ("scandal", file.owner, file.card, file.severity, True))

    def _step_dig(self) -> bool:
        """Before an election somebody finds the worst file in the long grass."""

        if self.long_grass:
            self._dig_up(max(self.long_grass, key=lambda file: file.severity))
        return False

    def _land_long_grass(self, player: PartyState) -> bool:
        """The Long Grass: whoever walks here trips over a file, and it may be anybody's."""

        if self.long_grass:
            self._dig_up(self.rng.choice(self.long_grass))
        else:
            self._note(f"{self.label(player.index)} finds only grass in the long grass")
        return False

    def can_water(self, player: PartyState, index: int) -> bool:
        """True if the player can afford to water the grass over this file, and it is theirs."""

        return (player.funds >= WATER_COST and 0 <= index < len(self.long_grass)
                and self.long_grass[index].owner == player.index)

    def water_grass(self, index: int) -> bool:
        """Water the long grass: one of your files gets harder to find, or is forgotten.

        ``index`` is the file's place in ``long_grass``.
        """

        player = self.players[self._acting]
        if self.awaiting != "action" or not self.can_water(player, index):
            return False
        player.funds -= WATER_COST
        file = self.long_grass[index]
        file.severity -= 1
        if not file.severity:
            self.long_grass.pop(index)
        self._note(f"{self.label(player.index)} waters the long grass")
        self._emit("water")
        self._advance()
        return True

    def _land_inquiry(self, player: PartyState) -> bool:
        """The Inquiry Committee: this player chooses whom to investigate."""

        return self._wait("inquiry", player.index)

    def open_inquiry(self, target: int) -> bool:
        """Investigate a rival: find their worst buried file, or at least embarrass them."""

        if self.awaiting != "inquiry" or target == self._acting or target not in range(TOTAL_PLAYERS):
            return False
        # Either the target has something to hide, or the suspicion alone has to do.
        files = [file for file in self.long_grass if file.owner == target]
        name = self.label(target)
        if files:
            self._note(f"The inquiry into {name} finds something")
            self._dig_up(max(files, key=lambda file: file.severity))
        else:
            self._announce("inquiry", f"The inquiry into {name} finds nothing", "Which looks suspicious.")
            self._lose_support(self.players[target], INQUIRY_LOSS)
            self._emit("inquiry")
        self._advance()
        return True

    # ------------------------------------------------------------------
    # News and debates
    # ------------------------------------------------------------------
    def _land_headline(self, player: PartyState) -> bool:
        """Breaking news."""

        card = HEADLINES[self.headline_deck.draw(self.rng)]
        self._announce("headline", *headline_news(card, self.label(player.index)))
        self._emit("headline")
        self._apply_headline(player, card)
        return False

    def _apply_headline(self, player: PartyState, card: HeadlineCard) -> None:
        """Carry out a headline's effects; ``player`` is the "you" of the card."""

        # Who is meant by "the leader" or "last place"? That is settled before
        # the first effect, or one effect could change who the next one hits.
        ranking = self.standings()
        targets = {
            "you": [player],
            "government": [other for other in self.players if self.in_office(other.index)],
            "opposition": [other for other in self.players if not self.in_office(other.index)],
            "everyone": self.players,
            "leader": ranking[:1],
            "last": ranking[-1:],
        }
        for effect in card.effects:
            if effect.what == "economy":
                self._change_economy(effect.amount)
            elif effect.what == "goodwill":
                self._make_a_friend(player)
            # The other two kinds of effect touch every party that the card means.
            for target in targets[effect.who]:
                if effect.what == "funds":
                    target.funds = max(0, target.funds + effect.amount)
                elif effect.what == "support":
                    self._gain_support(target, max(0, effect.amount))
                    self._lose_support(target, max(0, -effect.amount))

    def _make_a_friend(self, player: PartyState) -> None:
        """Let a random bloc like the player a little more, if one still can."""

        open_blocs = [bloc for bloc, seats in self.bloc_seats.items()
                      if seats and self.goodwill[bloc][player.index] < MAX_GOODWILL]
        if open_blocs:
            self.goodwill[self.rng.choice(open_blocs)][player.index] += 1

    def _land_debate(self, player: PartyState) -> bool:
        """An invitation to a TV debate."""

        return self._wait("debate_invite", player.index)

    def join_debate(self, attend: bool) -> bool:
        """Go on air, or refuse to appear.

        Refusing costs a little support, and the panel shows never forgive it.
        """

        player = self.players[self._acting]
        if self.awaiting != "debate_invite":
            return False
        # Staying away costs support, and is a broken promise for friends of the panel shows.
        if not attend:
            self._lose_support(player, DEBATE_REFUSAL_LOSS)
            self._note(f"{self.label(player.index)} refuses to appear (-{DEBATE_REFUSAL_LOSS})")
            self._emit("debate_refused")
            if any(deal.key == "panel" for deal in player.lobbies):
                self._break_string(player, "panel")
            self._advance()
            return True
        self._go_live(player)
        return True

    def _go_live(self, player: PartyState) -> None:
        """Pick the questions, shuffle their lines and start the debate.

        A party that has signed lobbies is asked about one of them, in place of
        one of the ordinary questions.
        """

        questions: list[int | str] = []
        while len(questions) < DEBATE_QUESTIONS:
            # The pile may run out here and be shuffled again, with the questions that have just been drawn.
            number = self.question_deck.draw(self.rng)
            if number not in questions:
                questions.append(number)
        # Somebody in the studio knows who pays for the party.
        if player.lobbies:
            questions[self.rng.randrange(DEBATE_QUESTIONS)] = self.rng.choice(player.lobbies).key
        # ``sample`` with the full length returns a shuffled copy: a new order for every question.
        self.debate = Debate(questions, [self.rng.sample(LINE_KINDS, len(LINE_KINDS)) for _ in questions])
        self._emit("debate")
        self._wait("debate", player.index)

    def debate_questions(self) -> list[Question]:
        """Return the questions of the debate under way."""

        assert self.debate is not None, "nobody is on air"
        return [LOBBY_QUESTIONS[key] if isinstance(key, str) else QUESTIONS[key] for key in self.debate.questions]

    def debate_lines(self) -> tuple[Question, list[str]]:
        """Return the question being asked and its three lines in the order they are shown."""

        questions = self.debate_questions()
        assert self.debate is not None, "nobody is on air"
        question = questions[self.debate.index]
        return question, [question.lines[kind] for kind in self.debate.orders[self.debate.index]]

    def answer_question(self, choice: int | None) -> bool:
        """Say one of the three lines (0 to 2), or None if time ran out.

        The line is given by its place on the screen. ``orders`` knows which
        kind of line stands there.
        """

        if self.awaiting != "debate" or choice not in (0, 1, 2, None):
            return False
        debate = self.debate
        assert debate is not None, "nobody is on air"
        player = self.players[self._acting]
        mark = "silence" if choice is None else debate.orders[debate.index][choice]
        # Friends in the panel shows mistake the first gaffe of the evening for wisdom.
        if mark == "gaffe" and "wisdom" not in debate.marks and self.has_perk(player, "panel"):
            mark = "wisdom"
        debate.marks.append(mark)
        debate.index += 1
        self._emit(f"mark_{mark}")
        if debate.index == len(debate.questions):
            self._end_debate(player, debate)
            self._advance()
        return True

    def _end_debate(self, player: PartyState, debate: Debate) -> None:
        """Count what the evening was worth."""

        points = award(debate.marks)
        # Only one of these two lines does anything, depending on the sign.
        self._gain_support(player, max(0, points))
        self._lose_support(player, max(0, -points))
        self.debate = None
        dodged = debate.marks.count("evasive")
        verdict = ("The country has learnt nothing, and loved it." if points > 0
                   else "The country has learnt something. It was not impressed." if points < 0
                   else "Opinions differ on what was said, if anything was.")
        self._announce("debate", f"{self.label(player.index)} dodges {dodged} of {len(debate.marks)} questions",
                       f"{verdict} Support {points:+d}." if points else verdict)
        self._emit("debate_over")

    # ------------------------------------------------------------------
    # The calendar
    # ------------------------------------------------------------------
    def _step_year_end(self) -> bool:
        """Score the year, pay everybody, and move the calendar on.

        This is where months in power are won. After the last year the game
        ends, and after every fifth one there is an election first.
        """

        government = self.government
        assert government is not None, "somebody always governs at the end of a year"
        for player in self.players:
            player.funds += self.yearly_income(player)
            if self.has_perk(player, "resort"):
                self._make_a_friend(player)
            # Office is worth months and costs support, more for the PM than for a partner.
            if player.index == government.pm:
                player.months += MONTHS_PM
                self._lose_support(player, WEARINESS_PM - KURSI_RELIEF * self.has_perk(player, "kursi"))
            elif player.index in government.partners:
                player.months += MONTHS_PARTNER
                self._lose_support(player, WEARINESS_PARTNER)
        self._grow_grass()
        self._note(f"Year {self.year + 1} ends: {self.label(government.pm)} was in power")
        self._emit("year_end")
        # Was that the last year of the game, or at least of this term?
        if self.year + 1 == TOTAL_YEARS:
            self.year += 1
            return self._finish()
        if (self.year + 1) % YEARS_PER_TERM == 0:
            self._end_term()
        self.year += 1
        # A new year: everything that is allowed once a year is allowed again.
        self.motion_used = False
        self.bill_used = False
        self.agenda += self._year_plan()
        return False

    def _end_term(self) -> None:
        """Check the promises made for a term, let old favours fade, and call the next election."""

        for player in self.players:
            self._check_term_promises(player)
            player.campaigns = 0
            player.deals = 0
        self.snap_used = False
        # Every bloc forgets one point of goodwill towards everybody.
        self.goodwill = {bloc: [max(0, liking - 1) for liking in row] for bloc, row in self.goodwill.items()}
        self.agenda += [("dig",), ("election", False)]

    def _finish(self) -> bool:
        """End the game after the last year."""

        self.phase = "game_over"
        winner = self.standings()[0]
        self._announce("game_over", f"{self.label(winner.index)} wins",
                       f"{winner.name} spent {winner.months} months in power.")
        self._emit("game_over")
        return self._wait("game_over", winner.index)

    # ------------------------------------------------------------------
    # Save and load
    # ------------------------------------------------------------------
    def to_dict(self) -> dict:
        """Return the whole game as plain data. Only the start of a turn can be saved.

        At that moment nothing is half done: no vote, no debate, no scandal.
        All that matters fits into numbers, texts, lists and dicts, which is
        what a JSON file can hold. The rest of the agenda follows from the year
        and the current seat. The log and the last news are not kept.
        """

        government = self.government
        if self.awaiting != "pre_roll" or government is None:
            raise ValueError("Only the start of a turn can be saved.")
        return {
            "version": SAVE_VERSION,
            "ai_profile": self.ai_profile,
            # ``asdict`` turns a dataclass into a dict of its fields.
            "players": [asdict(player) for player in self.players],
            "bloc_seats": dict(self.bloc_seats),
            "goodwill": {bloc: list(row) for bloc, row in self.goodwill.items()},
            "government": {
                "pm": government.pm,
                # JSON keys are always text, so seat 2 is written as "2" and read back as a number.
                "partners": {str(seat): posts for seat, posts in government.partners.items()},
                "blocs": dict(government.blocs),
            },
            "past_pms": list(self.past_pms),
            "economy": self.economy,
            "assets": self.assets,
            "year": self.year,
            "current": self.current,
            "motion_used": self.motion_used,
            "bill_used": self.bill_used,
            "snap_used": self.snap_used,
            "election_count": self.election_count,
            "market": list(self.market),
            "order_paper": list(self.order_paper),
            "decks": {name: list(deck.order) for name, deck in self._decks().items()},
            "long_grass": [asdict(file) for file in self.long_grass],
        }

    def _decks(self) -> dict[str, Deck]:
        """Return the four decks by the name they are saved under. Saving and loading both use it."""

        return {"scandal": self.scandal_deck, "headline": self.headline_deck,
                "question": self.question_deck, "bill": self.bill_deck}

    @classmethod
    def from_dict(cls, data: dict) -> LongGrassGame:
        """Rebuild a game from ``to_dict``'s data, waiting for the same player to roll.

        Values that a real game could not have saved raise ValueError. Where a
        part is missing or misshapen, the attempt to read it raises KeyError,
        TypeError or AttributeError. The window treats them all alike, so a
        damaged file can never lead to a broken game. (It also checks the
        level, which the engine does not know.)

        Beginner note: a ``@classmethod`` belongs to the class and not to one
        game, so it can be called before there is a game:
        ``LongGrassGame.from_dict(data)``. It starts an ordinary new game and
        then replaces everything in it.
        """

        if data["version"] != SAVE_VERSION:
            raise ValueError(f"Unknown save version: {data['version']!r}")
        game = cls([(_name(saved["name"]), saved["is_human"] is True, saved["party"]) for saved in data["players"]],
                   ai_profile=str(data["ai_profile"]))
        for player, saved in zip(game.players, data["players"], strict=True):
            _load_player(player, saved)
        game.bloc_seats = {bloc: _whole(seats, 0, TOTAL_SEATS) for bloc, seats in data["bloc_seats"].items()}
        if set(game.bloc_seats) != set(BLOCS) or sum(game.house().values()) != TOTAL_SEATS:
            raise ValueError("The saved House is not full.")
        game.goodwill = {bloc: [_whole(liking, 0, MAX_GOODWILL) for liking in data["goodwill"][bloc]] for bloc in BLOCS}
        if any(len(row) != TOTAL_PLAYERS for row in game.goodwill.values()):
            raise ValueError("Saved goodwill does not match the players.")
        game.government = _load_government(data["government"])
        game.past_pms = [_whole(seat, 0, TOTAL_PLAYERS - 1) for seat in data["past_pms"]]
        game.economy = _whole(data["economy"], 0, MAX_ECONOMY)
        game.assets = _whole(data["assets"], 0, PUBLIC_ASSETS)
        game.year = _whole(data["year"], 0, TOTAL_YEARS - 1)
        game.motion_used, game.bill_used, game.snap_used = (
            data[name] is True for name in ("motion_used", "bill_used", "snap_used"))
        game.election_count = _whole(data["election_count"], 1, TOTAL_YEARS * TOTAL_PLAYERS)
        # Each of the eight lobbies has to be somewhere, and nowhere twice.
        # Comparing two sorted lists checks both at once.
        game.market = list(data["market"])
        if sorted([*game.market, *(deal.key for player in game.players for deal in player.lobbies)]) != sorted(LOBBIES):
            raise ValueError("Every lobby must be signed once or on offer.")
        for name, deck in game._decks().items():
            deck.order = _load_pile(data["decks"][name], deck.size)
        game.order_paper = _load_pile(data["order_paper"], len(BILLS))
        if len(game.order_paper) != ORDER_PAPER:
            raise ValueError("The saved order paper is not full.")
        if not game.assets and any(BILLS[bill].kind == "sell_off" for bill in game.order_paper):
            raise ValueError("A saved bill sells what is no longer there.")
        game.long_grass = [
            BuriedFile(_whole(saved["owner"], 0, TOTAL_PLAYERS - 1), _whole(saved["card"], 0, len(SCANDALS) - 1),
                       _whole(saved["severity"], 1, MAX_SEVERITY))
            for saved in data["long_grass"]
        ]

        # What is still to come this year: a turn for everybody after the
        # current player, and the end of the year.
        current = _whole(data["current"], 0, TOTAL_PLAYERS - 1)
        order = game.turn_order()
        still_to_play = order[order.index(current) + 1:]
        game.agenda = [*(("turn", seat) for seat in still_to_play), ("year_end",)]
        game.log, game.events, game.unread, game.bulletin, game.results = [], [], [], None, None
        game._note("A saved game is resumed")
        game._step_turn(current)
        return game


def _whole(value: Any, low: int, high: int) -> int:
    """Return ``value`` if it is a whole number from ``low`` to ``high``; raise ValueError if not.

    Beginner note: in Python True counts as the number 1, so a damaged file
    could smuggle it in as one. That is why it is ruled out first.
    """

    if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
        raise ValueError(f"{value!r} should be a whole number from {low} to {high}.")
    return value


def _name(value: Any) -> str:
    """Return a saved name if it could have been typed on the setup screen; raise ValueError if not.

    A NUL character, for example, cannot be drawn, and a name with ten thousand
    letters would take for ever to shorten. The message quotes no more than the
    first 40 characters.
    """

    if not isinstance(value, str) or not value.isprintable() or not 0 < len(value) <= NAME_LENGTH:
        raise ValueError(f"{value!r:.40} is no name for a player.")
    return value


def _load_pile(numbers: Any, size: int) -> list[int]:
    """Return a saved pile of cards, checking that each card exists and none appears twice."""

    checked = [_whole(number, 0, size - 1) for number in numbers]
    # A set keeps every number only once, so it is shorter if one was there twice.
    if len(set(checked)) != len(checked):
        raise ValueError("The same card appears twice in a saved pile.")
    return checked


def _load_player(player: PartyState, saved: dict) -> None:
    """Fill a fresh player with saved values, checking each."""

    # Every number has to lie in the range that the rules allow. A flag has to
    # be a real true or false.
    player.support = {region: _whole(saved["support"][region], 0, MAX_SUPPORT) for region in REGION_KEYS}
    player.seats = _whole(saved["seats"], 0, TOTAL_SEATS)
    player.funds = _whole(saved["funds"], 0, MOST_FUNDS)
    player.months = _whole(saved["months"], 0, TOTAL_YEARS * MONTHS_PM)
    player.position = _whole(saved["position"], 0, len(SPACES) - 1)
    player.recounts = _whole(saved["recounts"], 0, MAX_RECOUNTS)
    player.blamed = saved["blamed"] is True
    player.campaigns = _whole(saved["campaigns"], 0, MOST_FUNDS)
    player.deals = _whole(saved["deals"], 0, MOST_FUNDS)
    player.lobbies = [
        LobbyDeal(str(deal["key"]), _whole(deal["breaks"], 0, BREAKS_BEFORE_WALKOUT - 1),
                  _whole(deal["upset_until"], -1, TOTAL_YEARS), _whole(deal["since_term"], 0, TOTAL_YEARS))
        for deal in saved["lobbies"]
    ]
    if len(player.lobbies) > MAX_LOBBIES:
        raise ValueError("A saved party has too many lobbies.")


def _load_government(saved: dict) -> Government:
    """Rebuild a government, checking its members and that its cabinet posts add up."""

    government = Government(
        _whole(saved["pm"], 0, TOTAL_PLAYERS - 1),
        {_whole(int(seat), 0, TOTAL_PLAYERS - 1): _whole(posts, 1, CABINET_POSTS)
         for seat, posts in saved["partners"].items()},
        {bloc: _whole(posts, 1, CABINET_POSTS) for bloc, posts in saved["blocs"].items()},
    )
    given = sum(government.partners.values()) + sum(government.blocs.values())
    if government.pm in government.partners or not set(government.blocs) <= set(BLOCS) or given >= CABINET_POSTS:
        raise ValueError("The saved government is impossible.")
    return government
