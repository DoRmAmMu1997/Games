"""The rules engine of The Long Grass: all the game logic, and no graphics at all.

This file owns every rule: dice and movement, elections, coalitions, votes,
money and the score. It never imports pygame.

How other code drives it
------------------------
``game.awaiting`` says what input is needed next, and ``game.actor()`` says
whose decision it is. The window calls an action method when a human clicks;
the AI and the tests call the very same methods. Each one returns True if it
did something and False if it is not allowed right now, so a stray click can
never break the rules. ``options()`` lists everything that is allowed.

===============  =====================================================
``awaiting``     the answer
===============  =====================================================
``recount``      ``accept_result`` or ``demand_recount``
``formation``    ``propose_government`` or ``pass_formation``
``invitation``   ``answer_invitation``
``pre_roll``     ``roll``
``choose_die``   ``choose_die``
``rally``        ``hold_rally``
``resort``       ``poach``
``action``       ``campaign``, ``court``, ``move_no_confidence``, ``save_money``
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
"""

from __future__ import annotations

import random
from collections.abc import Collection, Iterable, Mapping

import parliament
from board_data import BLOCS, CORNERS, MAJORITY, PARTIES, REGION_KEYS, SPACES, region_name
from models import Bulletin, Formation, Government, PartyState, Vote, VoteRecord
from parliament import Holder
from settings import (
    ASSETS_PER_CRORE,
    BIG_RALLY_GAIN,
    CABINET_POSTS,
    CAMPAIGN_COST,
    CAMPAIGN_GAIN,
    COURT_COST,
    FAILED_MOTION_LOSS,
    FORMATION_TRIES,
    MAX_GOODWILL,
    MAX_RECOUNTS,
    MAX_SUPPORT,
    MONTHS_PARTNER,
    MONTHS_PM,
    OFFICE_GOODWILL,
    PARLIAMENT_ALLOWANCE,
    POACH_BASE,
    POACH_COST,
    POACH_SUCCESS,
    PUBLIC_ASSETS,
    RALLY_COST,
    RALLY_GAIN,
    SAVE_GAIN,
    SEATS_PER_CRORE,
    SEATS_PER_POST,
    STARTING_ECONOMY,
    TOTAL_PLAYERS,
    TOTAL_YEARS,
    WEARINESS_PARTNER,
    WEARINESS_PM,
    YEARLY_FUNDS,
    YEARS_PER_TERM,
)

# Something a player may do: the name of an action method and its arguments.
Option = tuple[str, tuple]

# How each vote leans when blocs decide whom to follow.
VOTES = {"aye": 1, "no": -1, "abstain": 0}

# Lines of history kept for the log panel.
LOG_LINES = 60


class LongGrassGame:
    """One whole game: the state, and every action that changes it.

    Key attributes:

    - ``players``: the four parties in seat order; ``current`` is whose turn it is.
    - ``bloc_seats`` and ``goodwill``: each bloc's members, and how much it
      likes each player (0 to 3).
    - ``government``: who governs. It is None only while one is being formed.
    - ``year``: 0 to 14. An election is held before years 0, 5 and 10.
    - ``economy`` (0 to 10) and ``assets`` (what is left to sell).
    - ``formation``, ``vote``: the process under way, if there is one.
    - ``results``: the last election by region, for the results screen.
    - ``bulletin``, ``log``: the latest news, and the history of the game.
    - ``events``: sound-worthy moments since the window last looked.
    """

    def __init__(self, table: list[tuple[str, bool, str]], seed: int | None = None,
                 ai_profile: str = "minister") -> None:
        """Start a game with the opening election.

        ``table`` lists four seats as (name, is human, party key); every party
        must be different. ``seed`` makes all luck repeatable.
        """

        parties = [party for _name, _human, party in table]
        if len(table) != TOTAL_PLAYERS or len(set(parties)) != len(parties) or not set(parties) <= set(PARTIES):
            raise ValueError(f"The game needs {TOTAL_PLAYERS} seats with different, known parties.")
        self.rng = random.Random(seed)
        self.ai_profile = ai_profile
        self.players = [PartyState(seat, name, human, party, dict(PARTIES[party].support))
                        for seat, (name, human, party) in enumerate(table)]
        self.bloc_seats = dict.fromkeys(BLOCS, 0)
        self.goodwill = {key: [0] * TOTAL_PLAYERS for key in BLOCS}
        self.government: Government | None = None
        # Every PM so far, in order; the same seat appears again if it returns.
        self.past_pms: list[int] = []
        self.economy = STARTING_ECONOMY
        self.assets = PUBLIC_ASSETS

        self.year = 0
        self.current = 0
        self.phase = "playing"
        self.awaiting = ""
        self._acting = 0
        self.dice = (0, 0)
        self.motion_used = False    # one motion of no confidence a year
        self.snap_used = False      # one snap election a term
        self.election_count = 0
        self.results: dict[str, dict[Holder, int]] | None = None
        self._judged: frozenset[int] = frozenset()    # who was in office at the last election

        self.formation: Formation | None = None
        self.vote: Vote | None = None
        self.last_vote: VoteRecord | None = None
        self.bulletin: Bulletin | None = None
        self.log: list[str] = []
        self.events: list[str] = []

        self.agenda: list[tuple] = [("election", False), *self._year_plan()]
        self._advance()

    # ------------------------------------------------------------------
    # The agenda
    # ------------------------------------------------------------------
    def _advance(self) -> None:
        """Carry out steps from the agenda until one has to wait for a player.

        A step called "election" is carried out by ``_step_election``. It
        returns True if it is now waiting for a decision.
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
        """Return the seat whose decision the game is waiting for."""

        return self._acting

    def turn_order(self) -> list[int]:
        """Return this year's order of play. A different seat opens each term."""

        term = self.year // YEARS_PER_TERM
        return [(term + place) % TOTAL_PLAYERS for place in range(TOTAL_PLAYERS)]

    def _year_plan(self) -> list[tuple]:
        """Return a year's agenda: a turn for everybody, and then the reckoning."""

        return [*(("turn", seat) for seat in self.turn_order()), ("year_end",)]

    # ------------------------------------------------------------------
    # Reading the game
    # ------------------------------------------------------------------
    def label(self, holder: Holder) -> str:
        """Return the short name of a player's party or a bloc, such as "BJP" or "TDP"."""

        return BLOCS[holder].name if isinstance(holder, str) else PARTIES[self.players[holder].party].short

    def house(self) -> dict[Holder, int]:
        """Return every holder's seats: the four players and all blocs."""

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
        """Return how many seats the government can count on."""

        return self.seats_of(holder for holder in self.house() if self.in_office(holder))

    def is_minority(self) -> bool:
        """True if the government holds fewer than 272 seats."""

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
        """Return the cabinet posts a bloc wants for joining a government led by ``seat``."""

        size = -(-self.bloc_seats[bloc] // SEATS_PER_POST)    # rounded up
        return max(1, size - self.goodwill[bloc][seat])

    def yearly_income(self, player: PartyState) -> int:
        """Return the crores a party will receive at the end of this year."""

        ministries = self.posts_of(player.index) * self.assets // ASSETS_PER_CRORE
        return YEARLY_FUNDS + player.seats // SEATS_PER_CRORE + ministries

    def standings(self) -> list[PartyState]:
        """Return the players from first to last: by months in power, then seats, then money."""

        return sorted(self.players, key=lambda player: (-player.months, -player.seats, -player.funds, player.index))

    def options(self) -> list[Option]:
        """Return everything the acting player may do now, as (method name, arguments).

        For forming a government this offers a few sensible proposals only;
        ``proposal_error`` judges any other. An empty list means the game is over.
        """

        player = self.players[self._acting]
        state = self.awaiting
        found: list[Option] = []
        if state == "recount":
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
        elif state == "resort":
            found = [("poach", (None,)), *(("poach", (target,)) for target in self.poach_targets(player))]
        elif state == "vote":
            found = [("cast_vote", (choice,)) for choice in VOTES]
        elif state == "action":
            found = self._action_options(player)
        return found

    def _action_options(self, player: PartyState) -> list[Option]:
        """Return the actions that can end this player's turn."""

        found: list[Option] = [("save_money", ())]
        found += [("campaign", (region,)) for region in REGION_KEYS if self.can_campaign(player, region)]
        found += [("court", (bloc,)) for bloc in BLOCS if self.can_court(player, bloc)]
        if self.can_move_motion(player):
            found.append(("move_no_confidence", ()))
        return found

    # ------------------------------------------------------------------
    # Small helpers
    # ------------------------------------------------------------------
    def _note(self, message: str) -> None:
        """Add one line to the log the side panel shows."""

        self.log = [*self.log, message][-LOG_LINES:]

    def _announce(self, kind: str, title: str, text: str = "") -> None:
        """Put news in the middle of the board, and its headline in the log."""

        self.bulletin = Bulletin(kind, title, text)
        self._note(title)

    def _emit(self, kind: str) -> None:
        """Queue one sound-worthy moment for ``drain_events``."""

        self.events.append(kind)

    def drain_events(self) -> list[str]:
        """Return every queued event, oldest first, and empty the queue.

        The window calls this once per frame and turns each kind into a
        sound. No rule ever reads the queue, so it cannot change the game.
        """

        events, self.events = self.events, []
        return events

    def _support(self) -> list[dict[str, int]]:
        """Return every player's support table, in seat order."""

        return [player.support for player in self.players]

    def _change_support(self, player: PartyState, region: str, points: int) -> None:
        """Add points of support (or take them away) in one region, staying within 0 and 20."""

        player.support[region] = max(0, min(MAX_SUPPORT, player.support[region] + points))

    def _lose_support(self, player: PartyState, points: int) -> None:
        """Take points away one at a time, most often where the party is popular."""

        for _ in range(points):
            table = player.support
            if not any(table.values()):
                return
            region = self.rng.choices(REGION_KEYS, weights=[table[key] for key in REGION_KEYS])[0]
            self._change_support(player, region, -1)

    # ------------------------------------------------------------------
    # Elections
    # ------------------------------------------------------------------
    def _step_election(self, snap: bool) -> bool:
        """Count the votes in every region, then let players ask for recounts."""

        self._judged = frozenset(player.index for player in self.players if self.in_office(player.index))
        self.results = parliament.hold_election(self._support(), self._judged, self.economy, self.rng)
        self.election_count += 1
        self.government = None
        self._seat_house()
        largest = max(self.players, key=lambda player: player.seats)
        self._announce("election", "A snap election!" if snap else "The votes are counted",
                       f"{self.label(largest.index)} is the largest party with {largest.seats} seats.")
        self._emit("election")
        recounts: list[tuple] = [("recount", player.index) for player in self.players if player.recounts]
        self.agenda[:0] = [*recounts, ("form", None, None)]
        return False

    def _seat_house(self) -> None:
        """Give everybody the seats they won in ``results``."""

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
        """Have one region counted again, for better or worse."""

        if self.awaiting != "recount" or region not in REGION_KEYS:
            return False
        assert self.results is not None, "a recount needs a result"
        player = self.players[self._acting]
        before = player.seats
        self.results[region] = parliament.count_region(region, self._support(), self._judged, self.economy, self.rng)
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
        down and ``last`` the fallen PM's.
        """

        order = sorted((player.index for player in self.players if player.seats),
                       key=lambda seat: (seat == last, seat != first, -self.players[seat].seats, seat))
        self.formation = Formation(order, FORMATION_TRIES, fallen=last is not None)
        self.agenda.insert(0, ("designate",))
        return False

    def _step_designate(self) -> bool:
        """Ask the next party in line to form a government, or give up on this House."""

        formation = self._require_formation()
        if formation.order:
            return self._wait("formation", formation.order[0])
        if formation.fallen and not self.snap_used:
            self.snap_used = True
            self.formation = None
            self.agenda.insert(0, ("election", True))
            return False
        largest = max(self.players, key=lambda player: player.seats)
        self._install(Government(largest.index))
        return False

    def _require_formation(self) -> Formation:
        """Return the formation under way, on code paths that only run during one."""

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
        if any(not self.house().get(partner) for partner in partners):
            return "A partner with no seats is no help."
        given = sum(offers.values()) + sum(self.bloc_price(bloc, seat) for bloc in blocs)
        if given >= CABINET_POSTS:
            return f"That is {given} posts. You can give away {CABINET_POSTS - 1}."
        seats = self.seats_of([seat, *partners])
        if seats < MAJORITY:
            return f"That is {seats} seats. You need {MAJORITY}."
        return None

    def propose_government(self, blocs: Collection[str], offers: Mapping[int, int]) -> bool:
        """Propose a coalition. Blocs join at once; invited rivals are asked in turn."""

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
        """Ask the next invited rival, or see whether the coalition stands."""

        formation = self._require_formation()
        if formation.queue:
            return self._wait("invitation", formation.queue[0])
        seat = formation.order[0]
        if self.seats_of([seat, *formation.blocs, *formation.accepted]) >= MAJORITY:
            self._install(Government(seat, {rival: formation.offers[rival] for rival in formation.accepted},
                                     {bloc: self.bloc_price(bloc, seat) for bloc in formation.blocs}))
            return False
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
        """

        seat = self._require_formation().order[0]
        rivals = [player for player in self.players if player.index != seat and player.seats]
        invitations: list[dict[int, int]] = [{}]
        invitations += [{rival.index: posts} for rival in rivals for posts in (3, 5)]
        found = []
        for offers in invitations:
            blocs = self._blocs_for_majority(seat, offers)
            if self.proposal_error(blocs, offers) is None:
                found.append((blocs, offers))
        return found

    def _blocs_for_majority(self, seat: int, offers: Mapping[int, int]) -> tuple[str, ...]:
        """Return the blocs with the best seats per post that would complete a majority."""

        seats = self.seats_of([seat, *offers])
        chosen: list[str] = []
        by_value = sorted((bloc for bloc in BLOCS if self.bloc_seats[bloc]),
                          key=lambda bloc: self.bloc_price(bloc, seat) / self.bloc_seats[bloc])
        for bloc in by_value:
            if seats >= MAJORITY:
                break
            chosen.append(bloc)
            seats += self.bloc_seats[bloc]
        return tuple(chosen)

    def _install(self, government: Government) -> None:
        """Swear in a new government."""

        self.government = government
        self.formation = None
        if not self.past_pms or self.past_pms[-1] != government.pm:
            self.past_pms.append(government.pm)
        members: list[Holder] = [*government.partners, *government.blocs]
        partners = [self.label(member) for member in members]
        kind = "without a majority" if self.is_minority() else "with"
        self._announce("government", f"{self.label(government.pm)} forms a government",
                       f"It holds {self.government_seats()} seats, {kind}"
                       + (f" {', '.join(partners)}." if partners and not self.is_minority() else "."))
        self._emit("government")

    # ------------------------------------------------------------------
    # Dice and movement
    # ------------------------------------------------------------------
    def _step_turn(self, seat: int) -> bool:
        """Begin a player's turn."""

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
        """Move by the first (0) or the second (1) die."""

        if self.awaiting != "choose_die" or index not in (0, 1):
            return False
        self._move(self.dice[index])
        return True

    def _move(self, steps: int) -> None:
        """Walk the current player's token forward, then land."""

        player = self.players[self.current]
        for _ in range(steps):
            player.position = (player.position + 1) % len(SPACES)
            if player.position == CORNERS[0]:
                player.funds += PARLIAMENT_ALLOWANCE
                self._note(f"{self.label(player.index)} draws its allowance (+{PARLIAMENT_ALLOWANCE})")
                self._emit("funds")
        self.agenda[:0] = [("land",), ("action",)]
        self._advance()

    def _step_land(self) -> bool:
        """Resolve the space the current player's token stands on.

        A space of kind "rally" is handled by ``_land_rally``.
        """

        player = self.players[self.current]
        space = SPACES[player.position]
        handler = getattr(self, f"_land_{space.kind}", None)
        return handler(player) if handler is not None else False

    def _land_rally(self, player: PartyState) -> bool:
        """A rally: a small one is free, a big one costs money."""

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
        gain = BIG_RALLY_GAIN if big else RALLY_GAIN
        if big:
            player.funds -= RALLY_COST
        self._change_support(player, region, gain)
        self._note(f"{self.label(player.index)} rallies in the {region_name(region)} (+{gain})")
        self._emit("rally")

    def _land_commission(self, player: PartyState) -> bool:
        """The Election Commission grants one more recount."""

        if player.recounts < MAX_RECOUNTS:
            player.recounts += 1
            self._note(f"{self.label(player.index)} may demand another recount")
        return False

    def poach_targets(self, player: PartyState) -> list[Holder]:
        """Return everybody whose members this player could invite to the resort."""

        if player.funds < POACH_COST:
            return []
        return [holder for holder, seats in self.house().items() if seats and holder != player.index]

    def _land_resort(self, player: PartyState) -> bool:
        """The resort: a chance to win over somebody's members."""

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
        """Pay for the rooms and roll to see who checks in."""

        player.funds -= POACH_COST
        if self.rng.randint(1, 6) < POACH_SUCCESS:
            self._announce("resort", f"Nobody from {self.label(target)} checks in",
                           f"{self.label(player.index)} pays for the rooms anyway.")
            self._emit("poach_fail")
            return
        moved = min(self.house()[target], POACH_BASE + self.rng.randint(1, 6))
        if isinstance(target, str):
            self.bloc_seats[target] -= moved
        else:
            self.players[target].seats -= moved
        player.seats += moved
        self._announce("resort", f"{moved} members leave {self.label(target)} for {self.label(player.index)}",
                       "They say it was a matter of principle, and the pool.")
        self._emit("poach")

    # ------------------------------------------------------------------
    # The action that ends a turn
    # ------------------------------------------------------------------
    def _step_action(self) -> bool:
        """Ask the current player for this turn's action."""

        return self._wait("action", self.current)

    def can_campaign(self, player: PartyState, region: str) -> bool:
        """True if the player can afford a campaign and the region has room for more support."""

        return player.funds >= CAMPAIGN_COST and player.support.get(region, MAX_SUPPORT) < MAX_SUPPORT

    def campaign(self, region: str) -> bool:
        """Spend money to win support in one region."""

        player = self.players[self._acting]
        if self.awaiting != "action" or not self.can_campaign(player, region):
            return False
        player.funds -= CAMPAIGN_COST
        self._change_support(player, region, CAMPAIGN_GAIN)
        self._note(f"{self.label(player.index)} campaigns in the {region_name(region)} (+{CAMPAIGN_GAIN})")
        self._emit("campaign")
        self._advance()
        return True

    def can_court(self, player: PartyState, bloc: str) -> bool:
        """True if the player can afford to win over a bloc that has seats and could like them more."""

        return (player.funds >= COURT_COST and self.bloc_seats.get(bloc, 0) > 0
                and self.goodwill[bloc][player.index] < MAX_GOODWILL)

    def court(self, bloc: str) -> bool:
        """Spend money on a bloc's goodwill."""

        player = self.players[self._acting]
        if self.awaiting != "action" or not self.can_court(player, bloc):
            return False
        player.funds -= COURT_COST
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
        """Ask the House to bring the government down."""

        player = self.players[self._acting]
        if self.awaiting != "action" or not self.can_move_motion(player):
            return False
        assert self.government is not None, "a motion needs a government"
        self.motion_used = True
        self._note(f"{self.label(player.index)} moves no confidence!")
        self._emit("motion")
        self._open_vote("motion", player.index, {player.index: "aye", self.government.pm: "no"})
        return True

    def _open_vote(self, kind: str, mover: int, votes: dict[Holder, str]) -> None:
        """Start a vote. Seats already in ``votes`` are not asked; the rest vote in turn after the mover."""

        after = [(mover + place) % TOTAL_PLAYERS for place in range(1, TOTAL_PLAYERS)]
        self.vote = Vote(kind, mover, votes,
                         [seat for seat in after if seat not in votes and self.players[seat].seats])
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
        """Vote "aye", "no" or "abstain" with all of the party's seats."""

        if self.awaiting != "vote" or choice not in VOTES:
            return False
        vote = self._require_vote()
        vote.votes[vote.queue.pop(0)] = choice
        self.agenda.insert(0, ("vote",))
        self._advance()
        return True

    def bloc_vote(self, bloc: str, votes: Mapping[Holder, str]) -> str:
        """Return how a bloc votes, given how the players voted.

        It weighs every player's vote by its goodwill towards them. A bloc in
        the government likes the PM ``OFFICE_GOODWILL`` more than it says.
        """

        pull = 0
        for seat, liking in enumerate(self.goodwill[bloc]):
            if self.government is not None and seat == self.government.pm and bloc in self.government.blocs:
                liking += OFFICE_GOODWILL
            pull += liking * VOTES[votes.get(seat, "abstain")]
        if pull == 0:
            return "abstain"
        return "aye" if pull > 0 else "no"

    def _count_vote(self, vote: Vote) -> None:
        """Let the blocs vote, count, and carry out the result."""

        self.vote = None
        house = self.house()
        votes = dict(vote.votes)
        votes.update((bloc, self.bloc_vote(bloc, vote.votes)) for bloc in BLOCS if self.bloc_seats[bloc])
        self.last_vote = VoteRecord(vote.kind, "No confidence", votes, parliament.tally(votes, house))
        self._settle_motion(vote.mover, self.last_vote)

    def _settle_motion(self, mover: int, record: VoteRecord) -> None:
        """Bring the government down, or let the mover pay for failing."""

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
        """End the government. ``first`` may try to form the next one before anybody else."""

        assert self.government is not None, "only a government can fall"
        fallen = self.government.pm
        self.government = None
        self._announce("fall", f"The {self.label(fallen)} government falls", reason)
        self._emit("fall")
        self.agenda.insert(0, ("form", first, fallen))

    # ------------------------------------------------------------------
    # The calendar
    # ------------------------------------------------------------------
    def _step_year_end(self) -> bool:
        """Score the year, pay everybody, and move the calendar on."""

        government = self.government
        assert government is not None, "somebody always governs at the end of a year"
        for player in self.players:
            player.funds += self.yearly_income(player)
            if player.index == government.pm:
                player.months += MONTHS_PM
                self._lose_support(player, WEARINESS_PM)
            elif player.index in government.partners:
                player.months += MONTHS_PARTNER
                self._lose_support(player, WEARINESS_PARTNER)
        self._note(f"Year {self.year + 1} ends: {self.label(government.pm)} was in power")
        self._emit("year_end")
        self.year += 1
        self.motion_used = False
        if self.year == TOTAL_YEARS:
            return self._finish()
        if self.year % YEARS_PER_TERM == 0:
            self._end_term()
        self.agenda += self._year_plan()
        return False

    def _end_term(self) -> None:
        """Let old favours fade and call the next election."""

        self.snap_used = False
        self.goodwill = {bloc: [max(0, liking - 1) for liking in row] for bloc, row in self.goodwill.items()}
        self.agenda.append(("election", False))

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
        """Return the whole game as plain data. Only the start of a turn can be saved."""

        if self.awaiting != "pre_roll":
            raise ValueError("Only the start of a turn can be saved.")
        return {"year": self.year}
