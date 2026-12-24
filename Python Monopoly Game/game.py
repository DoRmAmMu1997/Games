"""The Monopoly rules engine -- all the game logic, and no graphics at all.

This file owns every rule: dice, movement, rent, buying, auctions, building,
mortgages, trades, jail, bankruptcy and the win check. It never imports pygame.

How other code drives it
------------------------
The engine is a turn-based state machine. `game.awaiting` says what input is
needed next ("pre_roll", "buy_or_auction", "auction", "post_roll",
"trade_response", "raise_funds" or "game_over"), and `game.actor()` says which
player must provide it. The UI calls action methods when a human clicks; the
AI calls the exact same action methods. Because nothing here touches the
screen, a whole 4-player AI game can be played in a loop with no window --
which is how the engine is tested.

Beginner note:
- "the bank" is not a player. It has unlimited cash; it just hands out or
  collects money. Houses and hotels, though, are limited (see BANK_HOUSES).
"""

from __future__ import annotations

import random
from typing import TypedDict

import board_data
import cards as cards_module
from player import Player
from settings import (
    BANK_HOTELS,
    BANK_HOUSES,
    GO_SALARY,
    INCOME_TAX,
    JAIL_FINE,
    JAIL_POSITION,
    LUXURY_TAX,
    MAX_JAIL_TURNS,
    TOKEN_COLORS,
)

# Rent a railroad charges for 1/2/3/4 railroads owned by the same player.
RAILROAD_RENT = {1: 25, 2: 50, 3: 100, 4: 200}
# A game that somehow never ends is force-finished after this many turns
# (a safety net for the headless AI test; real games end long before this).
TURN_SAFETY_CAP = 3000
# Saves without this field came from the initial game release. Version 2 adds
# named AI profiles and guards future loaders from guessing at unknown payloads.
SAVE_VERSION = 2

# The event kinds ``MonopolyGame`` queues for the window's sounds (see
# ``drain_events``), one per sound-worthy moment:
# - roll: any dice roll, even one equal to the previous roll;
# - doubles: the roll was a double (queued right after its roll);
# - three_doubles_jail: a third double in a row, which sends the player to Jail;
# - go_salary: a token passed or landed on GO and collected the salary;
# - buy: a title was bought at list price;
# - rent: a landing charged rent to another player;
# - tax: a landing charged Income or Luxury Tax;
# - card_chance / card_chest: a card was drawn from that deck;
# - go_to_jail: a player was sent to Jail;
# - leave_jail: a player left Jail (doubles, the fine, or a card);
# - build_house / build_hotel: a building went up;
# - sell_building: a building was sold back to the Bank;
# - mortgage / unmortgage: a title was mortgaged / its mortgage was lifted;
# - auction_start / auction_bid / auction_won: an auction opened, took a
#   bid, or ended with a winner;
# - trade_proposed / trade_accepted / trade_rejected: a trade offer and its answer;
# - raise_funds: a short human must raise cash (queued on entering that state);
# - bankrupt: a player went bankrupt;
# - game_over: the game ended.
#
# Beginner note:
# - The engine never plays a sound itself (it must not import pygame), so it
#   only *reports* what happened by appending a kind string to a list. The
#   window reads that list once per frame and chooses the sounds. This keeps
#   the rules testable without audio, and an AI move is heard exactly like
#   a human one because both go through the same engine methods.
EVENT_KINDS = (
    "roll",
    "doubles",
    "three_doubles_jail",
    "go_salary",
    "buy",
    "rent",
    "tax",
    "card_chance",
    "card_chest",
    "go_to_jail",
    "leave_jail",
    "build_house",
    "build_hotel",
    "sell_building",
    "mortgage",
    "unmortgage",
    "auction_start",
    "auction_bid",
    "auction_won",
    "trade_proposed",
    "trade_accepted",
    "trade_rejected",
    "raise_funds",
    "bankrupt",
    "game_over",
)


class TradeSide(TypedDict):
    """One side of a trade offer: the titles, cash and jail cards handed over."""

    props: list[int]
    cash: int
    jail: int


class Debt(TypedDict):
    """One unpaid debt a human is raising funds for: who owes whom, how much."""

    payer: int
    payee: int | None     # None means the Bank
    amount: int


# A trade offer: `from` proposes it to `to`. `give` is what `from` hands over
# and `get` is what `from` receives. "from" is a Python keyword, so this
# TypedDict has to use the functional syntax.
TradeOffer = TypedDict("TradeOffer", {"from": int, "to": int, "give": TradeSide, "get": TradeSide})


class MonopolyGame:
    """A full game of Monopoly: state plus every action that changes it.

    One instance holds everything about a game in progress, and its public
    methods (`roll_dice`, `buy_property`, `auction_bid`, `build_house`,
    `propose_trade`, `pay_debts`, ...) are the only way the UI, the AI and
    the tests change it. Each action first checks `awaiting` and quietly
    does nothing when it is not allowed, so a stray click can never break
    the rules.

    Key attributes:
    - `players`: the seats, in turn order; `current` is whose turn it is.
    - `board`: the 40 `Space` objects of the chosen theme (fixed data).
    - `owners`, `houses`, `mortgaged`: the live property state, keyed by
      board position (0-39). `houses` holds 0-4 houses, or 5 for a hotel.
    - `bank_houses`, `bank_hotels`: the Bank's limited building supply.
    - `awaiting` / `phase`: the state machine (see the module docstring).
    - `auction`, `pending_purchase`, `pending_trade`, `debts`: the context
      of whichever decision is open right now.
    - `rng`: the seeded random generator behind every die and shuffle.
    - `log`: the short event history the side panel shows.
    - `events`: sound-worthy moments since the shell last called
      `drain_events`, as short kind strings in the order they happened
      (see `EVENT_KINDS`). Never saved.
    """

    # ----------------------------------------------------------------------
    # Construction
    # ----------------------------------------------------------------------
    def __init__(self, player_specs: list[tuple[str, bool]], theme: str = "classic",
                 seed: int | None = None, ai_profile: str = "standard"):
        """Start a fresh game.

        `player_specs` is a list of (name, is_human) pairs, one per player.
        `theme` is a board theme key from board_data. `seed` makes the dice
        and shuffles repeatable, which the automated tests rely on.
        """
        self.rng = random.Random(seed)
        self.theme = theme
        self.ai_profile = ai_profile
        self.board = board_data.build_board(theme)

        self.players = [
            Player(index=i, name=name, is_human=is_human)
            for i, (name, is_human) in enumerate(player_specs)
        ]

        # Dynamic property state. `owners` maps a board position to the index
        # of the player who owns it; unowned spaces simply are not in the map.
        self.owners: dict[int, int] = {}
        self.houses: dict[int, int] = {}        # position -> 0-4 houses, 5 = hotel
        self.mortgaged: set[int] = set()

        # The bank's limited supply of buildings.
        self.bank_houses = BANK_HOUSES
        self.bank_hotels = BANK_HOTELS

        # The two card decks.
        self.chance = cards_module.Deck("chance", cards_module.CHANCE_CARDS, rng=self.rng)
        self.chest = cards_module.Deck("chest", cards_module.CHEST_CARDS, rng=self.rng)

        # Turn / state-machine bookkeeping.
        self.current = 0
        self.phase = "playing"          # "playing" or "game_over"
        self.awaiting = "pre_roll"
        self.dice = (0, 0)
        self.doubles_count = 0
        self.turn_count = 0
        self.winner: int | None = None

        # Pending-decision context (only one is active at a time).
        self.pending_purchase: int | None = None
        self.auction: dict | None = None
        self.bankruptcy_auction_queue: list[int] = []
        self.pending_trade: TradeOffer | None = None
        self._awaiting_before_trade = "pre_roll"
        self._trades_proposed = 0       # trade offers made this turn (AI cap)
        # (from, to, wanted title) -> turn_count when that offer was rejected.
        # The AI reads it to wait before asking again; it is transient and
        # never saved.
        self._rejected_offers: dict[tuple[int, int, int], int] = {}

        # Debts a short human is raising funds for (paid first-in, first-out)
        # and the dice total a player freed by a jail-fine debt still has to
        # move once it is paid. Both are transient and never saved.
        self.debts: list[Debt] = []
        self._pending_jail_move: int | None = None

        # Internal flags used while resolving a single roll.
        self._normal_double = False     # may the current player roll again?
        self.last_card: dict | None = None  # most recent card drawn (for the UI)

        self.log: list[str] = []
        # Not part of the game state: `to_dict` leaves it out, so a loaded
        # game always starts with an empty queue. Events are moments to be
        # heard once; saving them would replay a past roll or rent payment
        # the next time the game is opened.
        self.events: list[str] = []
        self._note(f"New game on the {board_data.THEMES[theme]['name']} board.")

    # ----------------------------------------------------------------------
    # Small helpers
    # ----------------------------------------------------------------------
    def _note(self, message: str) -> None:
        """Add a short message to the event log the UI shows the player."""
        self.log.append(message)
        # Keep only the newest 60 lines: the panel shows far fewer, and an
        # unbounded list would grow for the whole game.
        if len(self.log) > 60:
            self.log = self.log[-60:]

    def _emit(self, kind: str) -> None:
        """Queue one event kind (one of `EVENT_KINDS`) for `drain_events`."""
        self.events.append(kind)

    def drain_events(self) -> list[str]:
        """Return every queued event, oldest first, and empty the queue.

        The window calls this once per frame and turns each kind into a
        sound. Humans, the AI, tests and simulations all change the game
        through the same methods, so their actions queue the same events.
        One frame can hold several events (a roll, passing GO and a rent
        payment all happen inside one `roll_dice` call); they come back in
        the order they happened, so the window can play them in that order.
        No rule ever reads the queue, so it cannot change how a game plays.

        Beginner note:
        - `events, self.events = self.events, []` hands the old list to the
          caller and gives the game a fresh empty one in a single step, so
          nothing can be both returned and still left queued.
        """
        events, self.events = self.events, []
        return events

    @property
    def current_player(self) -> Player:
        """The player whose turn it currently is."""
        return self.players[self.current]

    def actor(self) -> int:
        """Return the index of the player who must act for the current state.

        For most states that is the current player; during an auction it is
        whoever's bid it is; during a trade response it is the trade's target;
        while raising funds it is the payer of the oldest unpaid debt.
        """
        if self.awaiting == "auction" and self.auction is not None:
            return self.auction["current"]
        if self.awaiting == "raise_funds" and self.debts:
            return self.debts[0]["payer"]
        if self.awaiting == "trade_response" and self.pending_trade is not None:
            return self.pending_trade["to"]
        return self.current

    def active_players(self) -> list[Player]:
        """Every player who has not gone bankrupt."""
        return [p for p in self.players if not p.bankrupt]

    def other_players(self, player: Player) -> list[Player]:
        """Every non-bankrupt player except `player` (used by card effects)."""
        return [p for p in self.players if not p.bankrupt and p is not player]

    def properties_of(self, player: Player) -> list[int]:
        """The board positions owned by `player` (the single source of truth)."""
        return [pos for pos, owner in self.owners.items() if owner == player.index]

    def owner_of(self, position: int) -> Player | None:
        """The Player who owns a space, or None if it is unowned."""
        idx = self.owners.get(position)
        return None if idx is None else self.players[idx]

    def count_in_group(self, player: Player, group: str) -> int:
        """How many spaces of a colour group `player` owns."""
        return sum(1 for pos in board_data.COLOR_GROUPS[group]
                   if self.owners.get(pos) == player.index)

    def has_monopoly(self, player: Player, group: str) -> bool:
        """True if `player` owns every space in a colour group."""
        members = board_data.COLOR_GROUPS[group]
        return all(self.owners.get(pos) == player.index for pos in members)

    def count_railroads(self, player: Player) -> int:
        """How many railroads `player` owns."""
        return sum(1 for pos in board_data.RAILROAD_POSITIONS
                   if self.owners.get(pos) == player.index)

    def count_utilities(self, player: Player) -> int:
        """How many utilities `player` owns."""
        return sum(1 for pos in board_data.UTILITY_POSITIONS
                   if self.owners.get(pos) == player.index)

    def count_buildings(self, player: Player) -> tuple[int, int]:
        """Return (total houses, total hotels) across all of `player`'s land."""
        houses = hotels = 0
        for pos in self.properties_of(player):
            level = self.houses.get(pos, 0)
            if level == 5:
                hotels += 1
            else:
                houses += level
        return houses, hotels

    def net_worth(self, player: Player) -> int:
        """Estimate a player's total value: cash + property + buildings.

        Mortgaged land counts at its mortgage value; buildings count at the
        half-price they would sell back for. This drives AI valuations and the
        end-of-game ranking.
        """
        worth = player.cash
        for pos in self.properties_of(player):
            space = self.board[pos]
            if pos in self.mortgaged:
                worth += space.mortgage
            else:
                worth += space.price
            level = self.houses.get(pos, 0)
            worth += level * space.house_cost // 2
        return worth

    # ----------------------------------------------------------------------
    # Money: gaining, paying the bank, paying another player
    # ----------------------------------------------------------------------
    def gain(self, player: Player, amount: int) -> None:
        """The bank pays `player`. The bank never runs out of cash."""
        if amount <= 0:
            return
        player.cash += amount

    def charge(self, player: Player, amount: int) -> None:
        """`player` must pay the bank `amount` (raising funds if short)."""
        self._settle(player, amount, None)

    def transfer(self, payer: Player, payee: Player, amount: int) -> None:
        """`payer` must pay `payee` `amount` (raising funds if short)."""
        self._settle(payer, amount, payee)

    def _settle(self, payer: Player, amount: int, payee: Player | None) -> None:
        """Pay a debt; if `payer` cannot, raise funds, then maybe go bankrupt.

        `payee` is the player who is owed the money, or None for the bank.
        A bankrupt player has nothing left and owes nothing more, so any
        later debt aimed at them is ignored -- and nobody owes anything to a
        player who has already gone bankrupt.

        A HUMAN who is short but could cover the debt by selling buildings
        and mortgaging titles (or who is already raising funds for an
        earlier debt) is not stripped automatically: the debt is queued and
        the game waits in "raise_funds" for them to pay or concede. A
        running auction finishes first, then play resumes into raise_funds.
        Every AI payer, and a hopeless human, is settled automatically.
        """
        if amount <= 0 or payer.bankrupt or (payee is not None and payee.bankrupt):
            return
        # A human chooses for themselves what to sell. The chained comparison
        # reads: too little cash now, but enough if everything were sold.
        if payer.is_human and (
                any(debt["payer"] == payer.index for debt in self.debts)
                or payer.cash < amount <= self._liquidation_value(payer)):
            self.debts.append({"payer": payer.index,
                               "payee": None if payee is None else payee.index,
                               "amount": amount})
            self._note(f"{payer.name} must raise ${amount} to pay "
                       f"{'the Bank' if payee is None else payee.name}.")
            if self.awaiting != "auction":
                self._enter_raise_funds()
            return
        if payer.cash < amount:
            # Try to cover the shortfall by selling houses and mortgaging.
            self._raise_funds(payer, amount)
        if payer.cash >= amount:
            payer.cash -= amount
            if payee is not None:
                payee.cash += amount
        else:
            # Even stripped bare the player cannot pay -- they are bankrupt.
            paid = payer.cash
            payer.cash = 0
            if payee is not None:
                payee.cash += paid
            self._bankrupt(payer, payee)

    def _group_developed(self, position: int) -> bool:
        """True if `position` is a street whose colour group has any building."""
        space = self.board[position]
        return space.kind == "street" and any(
            self.houses.get(pos, 0) > 0 for pos in board_data.COLOR_GROUPS[space.group])

    def spendable_cash(self, player: Player) -> int:
        """Cash `player` may spend now: their balance minus any debt they still owe.

        A human's debt can be queued while an auction is running (raise_funds
        starts once it ends). The cash they owe is spoken for, so it must not
        be bid away in that auction.
        """
        owed = sum(debt["amount"] for debt in self.debts if debt["payer"] == player.index)
        return max(0, player.cash - owed)

    def _liquidation_value(self, player: Player) -> int:
        """Cash `player` could hold after selling up: what a debt is measured against.

        That is their cash, plus every building sold back at half price,
        plus the mortgage value of every title not yet mortgaged.
        """
        value = player.cash
        for pos in self.properties_of(player):
            space = self.board[pos]
            value += self.houses.get(pos, 0) * (space.house_cost // 2)
            if pos not in self.mortgaged:
                value += space.mortgage
        return value

    def _raise_funds(self, player: Player, target: int) -> None:
        """Auto-sell houses and mortgage land until `player` has `target` cash.

        Used for every AI payer and for a human who could not cover the debt
        even by selling everything; other humans raise funds by hand. The
        order keeps rent-earning assets longest: first mortgage idle land
        (undeveloped titles outside any held monopoly, lowest mortgage value
        first), then sell buildings, then mortgage whatever land is left.
        """
        idle = sorted((pos for pos in self.properties_of(player)
                       if pos not in self.mortgaged and not self._group_developed(pos)
                       and not (self.board[pos].kind == "street"
                                and self.has_monopoly(player, self.board[pos].group))),
                      key=lambda pos: self.board[pos].mortgage)
        for pos in idle:
            if player.cash >= target:
                break
            self.mortgage(pos, forced=True)

        # Then sell houses -- a property must be house-free before mortgaging.
        # Always sell from the most-built property to respect even-selling.
        while player.cash < target:
            best = None
            for pos in self.properties_of(player):
                if self.houses.get(pos, 0) > 0 and (best is None or self.houses[pos] > self.houses[best]):
                    best = pos
            if best is None:
                break
            self.sell_house(best, forced=True)

        # Then mortgage any un-mortgaged land.
        while player.cash < target:
            candidate = None
            for pos in self.properties_of(player):
                if pos not in self.mortgaged and self.houses.get(pos, 0) == 0:
                    candidate = pos
                    break
            if candidate is None:
                break
            self.mortgage(candidate, forced=True)

    def _bankrupt(self, player: Player, creditor: Player | None) -> None:
        """Remove `player` from the game, handing their estate to the creditor.

        `creditor` is the player the unpaid debt was owed to, or None when it
        was owed to the Bank. The steps follow the standard rules:
        - Every building goes back to the Bank's supply. A player creditor is
          paid the half-price value those buildings would have sold for.
        - Owed to a player: that player receives the remaining cash and every
          title, still mortgaged where it was, and then owes the 10% transfer
          interest on the mortgaged ones (unless they have just won).
        - Owed to the Bank: mortgages are cleared and every title is sold to
          the other players in one Bank auction after another.
        - Get Out of Jail Free cards go to a solvent player creditor, or back
          to their decks.
        Finally the game checks whether only one player is left.
        """
        player.bankrupt = True
        self._note(f"{player.name} has gone bankrupt!")
        self._emit("bankrupt")

        # Buildings always go back to the bank's supply; a player creditor is
        # paid their half-price value. (On the automatic path every building
        # has already been sold, so that value is zero there.)
        building_value = 0
        for pos in self.properties_of(player):
            level = self.houses.get(pos, 0)
            building_value += level * (self.board[pos].house_cost // 2)
            if level == 5:
                self.bank_hotels += 1
            else:
                self.bank_houses += level
            self.houses[pos] = 0

        owned = self.properties_of(player)
        if creditor is not None and not creditor.bankrupt:
            # The estate -- remaining cash, building value and land -- passes
            # to the creditor. Titles keep their mortgage state.
            creditor.cash += player.cash + building_value
            for pos in owned:
                self.owners[pos] = creditor.index
            # If that was the last opponent, the creditor has already won;
            # transfer interest is only owed while the game goes on.
            self._check_for_winner()
            if self.phase == "playing":
                self._charge_mortgage_transfer_interest(creditor, owned)
        else:
            # Bankrupt to the bank: the Bank clears mortgages, then offers
            # every released property through the same public auction flow.
            for pos in owned:
                self.owners.pop(pos, None)
                self.mortgaged.discard(pos)
            self.bankruptcy_auction_queue.extend(owned)
            self._start_next_bankruptcy_auction()
        player.cash = 0

        # Held jail cards pass to a creditor who is still solvent after the
        # transfer interest; otherwise they go back to their decks.
        if creditor is not None and not creditor.bankrupt:
            creditor.jail_cards += player.jail_cards
            creditor.jail_card_decks.extend(player.jail_card_decks)
        else:
            for deck_name in player.jail_card_decks:
                self._deck(deck_name).return_jail_card()
        player.jail_cards = 0
        player.jail_card_decks = []

        self._check_for_winner()

    def _check_for_winner(self) -> None:
        """End the game if only one solvent player is left standing."""
        survivors = self.active_players()
        if len(survivors) <= 1 and self.phase == "playing":
            self.phase = "game_over"
            self.awaiting = "game_over"
            self.winner = survivors[0].index if survivors else None
            self._emit("game_over")
            if self.winner is not None:
                self._note(f"{self.players[self.winner].name} wins the game!")

    def mortgage_transfer_interest(self, positions: list[int]) -> int:
        """Return interest due now if `positions` transfer while mortgaged.

        This 10% is rounded DOWN (a $75 mortgage owes $7): it is a one-off
        charge that the new owner pays on top of later lifting the mortgage
        at the full `unmortgage_cost`, so the smaller figure is the kinder
        reading of the rule.
        """
        return sum(self.board[pos].mortgage // 10
                   for pos in positions if pos in self.mortgaged)

    def unmortgage_cost(self, position: int) -> int:
        """Return the cash needed to lift the mortgage on `position`.

        That is the mortgage value plus 10% interest, rounded UP to whole
        dollars with integer maths ($75 -> $83, $175 -> $193). Every caller
        -- the blocker, the action and the AI -- uses this one helper, so
        they can never disagree by a dollar the way float rounding did.
        """
        mortgage = self.board[position].mortgage
        return mortgage + (mortgage + 9) // 10

    def _charge_mortgage_transfer_interest(self, recipient: Player,
                                           positions: list[int]) -> None:
        """Charge the 10% interest due when mortgaged land changes hands.

        The classic rules require the new owner to pay the interest at once.
        This game keeps the transferred title mortgaged after that payment;
        the owner may lift it later through the normal unmortgage action.
        """
        interest = self.mortgage_transfer_interest(positions)
        if interest <= 0:
            return
        self._note(f"{recipient.name} pays ${interest} mortgage transfer interest.")
        self.charge(recipient, interest)

    # ----------------------------------------------------------------------
    # Turn flow
    # ----------------------------------------------------------------------
    def _start_turn(self) -> None:
        """Begin the current player's turn (skipping bankrupt players)."""
        if self.phase == "game_over":
            return
        # Skip over anyone who is out of the game. `guard` stops the loop
        # after one full lap, so it can never spin forever.
        guard = 0
        while self.current_player.bankrupt and guard < len(self.players):
            self.current = (self.current + 1) % len(self.players)
            guard += 1
        self.doubles_count = 0
        self._normal_double = False
        self._trades_proposed = 0
        self.awaiting = "pre_roll"
        self.turn_count += 1
        if self.turn_count > TURN_SAFETY_CAP:
            self._force_finish()

    def _force_finish(self) -> None:
        """End an over-long game by ranking the survivors on net worth."""
        survivors = self.active_players()
        survivors.sort(key=self.net_worth, reverse=True)
        self.phase = "game_over"
        self.awaiting = "game_over"
        self.winner = survivors[0].index if survivors else None
        self._emit("game_over")
        self._note("Turn limit reached -- the richest player wins.")

    def end_turn(self) -> None:
        """Finish the current player's turn and pass play to the next player."""
        if self.awaiting != "post_roll":
            return
        self.current = (self.current + 1) % len(self.players)
        self._start_turn()

    def roll_dice(self) -> tuple[int, int]:
        """Roll the two dice for the current player and resolve what happens.

        Only allowed in "pre_roll"; otherwise the last roll is returned
        unchanged. A jailed player's roll is handed to `_roll_in_jail`. A
        third double in a row sends the player straight to Jail without
        moving. Otherwise the token moves, the landing is resolved (rent,
        tax, a card, or an offer to buy), and `_continue_after_landing`
        decides whether the player rolls again, waits to pay a debt, or
        moves on to "post_roll". Returns the two dice values.

        Beginner note:
        - Rolling doubles earns another roll in Monopoly, but three doubles
          in one turn is treated as speeding and sends you to Jail.
        """
        if self.awaiting != "pre_roll":
            return self.dice
        player = self.current_player
        die_a = self.rng.randint(1, 6)
        die_b = self.rng.randint(1, 6)
        self.dice = (die_a, die_b)
        is_double = die_a == die_b
        total = die_a + die_b
        self._normal_double = False
        self._emit("roll")
        if is_double:
            self._emit("doubles")

        if player.in_jail:
            self._roll_in_jail(player, total, is_double)
            return self.dice

        if is_double:
            self.doubles_count += 1
            if self.doubles_count >= 3:
                # Three doubles in a row sends you straight to jail.
                self._note(f"{player.name} rolled three doubles and goes to Jail.")
                self._emit("three_doubles_jail")
                self.go_to_jail(player)
                self._continue_after_landing()
                return self.dice

        self._note(f"{player.name} rolled {die_a} + {die_b} = {total}.")
        self._step_forward(player, total)
        self._normal_double = is_double  # an extra roll, unless landing changes it
        self._resolve_landing(player)
        # If the landing opened a buy-or-auction decision, pause there;
        # otherwise work out whether the turn continues or ends.
        if self.awaiting != "buy_or_auction":
            self._continue_after_landing()
        return self.dice

    def _roll_in_jail(self, player: Player, total: int, is_double: bool) -> None:
        """Resolve a dice roll made while the player is sitting in jail.

        The three outcomes follow the standard rules:
        - Doubles: the player leaves Jail at once and moves the rolled total,
          but does not roll again.
        - No doubles on the last allowed attempt (MAX_JAIL_TURNS): the fine
          is charged, then the player moves the rolled total. If a human has
          to raise funds for the fine first, the move waits in
          `_pending_jail_move` until the debt is paid.
        - Otherwise the player stays in Jail and the turn moves to
          "post_roll".
        """
        if is_double:
            self._note(f"{player.name} rolled doubles and leaves Jail.")
            player.in_jail = False
            player.jail_turns = 0
            self._emit("leave_jail")
            self._step_forward(player, total)
            self._resolve_landing(player)
            # Escaping on doubles does NOT grant an extra roll.
            if self.awaiting != "buy_or_auction":
                self._continue_after_landing()
            return
        player.jail_turns += 1
        if player.jail_turns >= MAX_JAIL_TURNS:
            # Out of attempts: pay the fine and move the rolled amount.
            self._note(f"{player.name} pays the ${JAIL_FINE} fine and leaves Jail.")
            self.charge(player, JAIL_FINE)
            player.in_jail = False
            player.jail_turns = 0
            if player.bankrupt:
                # The fine bankrupted them: only a solvent player steps
                # forward and resolves the landing.
                self._continue_after_landing()
                return
            # Only a player who is still in the game is heard leaving Jail;
            # a fine that bankrupted them has already queued "bankrupt".
            self._emit("leave_jail")
            if self.debts:
                # A human is raising funds for the fine: they move the rolled
                # amount once it is paid (see _continue_after_landing).
                self._pending_jail_move = total
                self._continue_after_landing()
                return
            self._step_forward(player, total)
            self._resolve_landing(player)
            if self.awaiting != "buy_or_auction":
                self._continue_after_landing()
        else:
            self._note(f"{player.name} stays in Jail.")
            self.awaiting = "post_roll"

    def pay_jail_fine(self) -> None:
        """Current player pays the fine to get out of jail before rolling.

        Paying early is optional, so it is refused (like `buy_property`)
        unless the fine is covered by the cash in hand -- it can never
        bankrupt anyone.
        """
        player = self.current_player
        if self.awaiting != "pre_roll" or not player.in_jail or player.cash < JAIL_FINE:
            return
        self.charge(player, JAIL_FINE)
        player.in_jail = False
        player.jail_turns = 0
        self._note(f"{player.name} pays the ${JAIL_FINE} fine and is free.")
        self._emit("leave_jail")

    def use_jail_card(self) -> None:
        """Current player spends a Get Out of Jail Free card before rolling."""
        player = self.current_player
        if self.awaiting != "pre_roll" or not player.in_jail or player.jail_cards <= 0:
            return
        player.jail_cards -= 1
        deck_name = player.jail_card_decks.pop() if player.jail_card_decks else "chance"
        self._deck(deck_name).return_jail_card()
        player.in_jail = False
        player.jail_turns = 0
        self._note(f"{player.name} uses a Get Out of Jail Free card.")
        self._emit("leave_jail")

    def _continue_after_landing(self) -> None:
        """Decide what happens after a landing fully resolves.

        This is the single resume point after anything that can interrupt a
        turn (a landing, an auction, a paid or conceded debt). While unpaid
        debts remain the game waits in raise_funds. Once they clear, a player
        freed by a jail-fine debt steps forward and resolves that landing.
        Otherwise the player either rolls again (a normal double) or moves on
        to the post-roll phase where they may build/trade and end the turn.
        """
        if self.phase == "game_over":
            return
        if self.awaiting == "auction" and self.auction is not None:
            return
        self._drop_void_debts()
        if self.debts:
            self._enter_raise_funds()
            return
        steps, self._pending_jail_move = self._pending_jail_move, None
        if steps is not None and not self.current_player.bankrupt:
            self._step_forward(self.current_player, steps)
            self._resolve_landing(self.current_player)
            if self.awaiting != "buy_or_auction":
                self._continue_after_landing()
            return
        if self.current_player.bankrupt:
            # A player who bankrupted on this landing cannot keep their turn.
            self.awaiting = "post_roll"
            return
        if self._normal_double and self.doubles_count < 3:
            self.awaiting = "pre_roll"      # roll again
        else:
            self.awaiting = "post_roll"

    # ----------------------------------------------------------------------
    # Raising funds: a short human pays or concedes their queued debts
    # ----------------------------------------------------------------------
    def _enter_raise_funds(self) -> None:
        """Wait in "raise_funds" for the oldest debt, announcing it on the way in.

        Only the switch into the state queues an event: a second debt
        queued while the player is already raising funds adds no repeat.
        """
        if self.awaiting != "raise_funds":
            self._emit("raise_funds")
        self.awaiting = "raise_funds"

    def _drop_void_debts(self) -> None:
        """Forget debts owed by, or to, a player who has gone bankrupt."""
        self.debts = [debt for debt in self.debts
                      if not self.players[debt["payer"]].bankrupt
                      and (debt["payee"] is None or not self.players[debt["payee"]].bankrupt)]

    def pay_debts(self) -> bool:
        """Pay queued debts, oldest first, while each payer's cash covers theirs.

        Payment stops at the first debt its payer cannot yet cover. Because
        debts are paid in order across payers, an earlier payment can fund a
        creditor's own (interest) debt within the same call. Returns True
        once every debt is paid, and then resumes the turn.
        """
        if self.awaiting != "raise_funds":
            return not self.debts
        self._drop_void_debts()
        while self.debts:
            debt = self.debts[0]
            payer = self.players[debt["payer"]]
            if payer.cash < debt["amount"]:
                break
            # Money to the Bank simply leaves the game; money to a player
            # arrives there, and may be exactly what they need for the next
            # debt.
            payer.cash -= debt["amount"]
            payee = None if debt["payee"] is None else self.players[debt["payee"]]
            if payee is not None:
                payee.cash += debt["amount"]
            self.debts.pop(0)
            self._note(f"{payer.name} pays ${debt['amount']} to "
                       f"{'the Bank' if payee is None else payee.name}.")
            self._drop_void_debts()
        # Something is still unpaid: stay in raise_funds.
        if self.debts:
            return False
        self._continue_after_landing()
        return True

    def declare_bankruptcy(self) -> None:
        """The debtor concedes: bankrupt to the payee of their oldest debt.

        Always allowed while raising funds. The debtor's cash and the
        half-price value of their buildings go to that payee with their
        titles (unmortgaged titles stay unmortgaged; the creditor owes
        interest only on mortgaged ones). Owed to the Bank, the titles go
        to auction instead. The debtor's other queued debts are dropped.
        """
        if self.awaiting != "raise_funds" or not self.debts:
            return
        head = self.debts[0]
        payer = self.players[head["payer"]]
        payee = None if head["payee"] is None else self.players[head["payee"]]
        self.debts = [debt for debt in self.debts if debt["payer"] != payer.index]
        self._bankrupt(payer, payee)
        self._continue_after_landing()

    # ----------------------------------------------------------------------
    # Movement and landing
    # ----------------------------------------------------------------------
    def _step_forward(self, player: Player, steps: int) -> None:
        """Move a player `steps` spaces clockwise, paying $200 for passing GO."""
        # The 40 spaces form a ring, numbered 0 (GO) to 39.
        new_position = (player.position + steps) % 40
        # `% 40` wraps the position back to the start of the board, so a
        # smaller new position means the token went past GO (position 0).
        if new_position < player.position:
            self.gain(player, GO_SALARY)
            self._note(f"{player.name} passes GO and collects ${GO_SALARY}.")
            self._emit("go_salary")
        player.position = new_position

    def advance_to(self, player: Player, position: int,
                   rail_rent_multiplier: int = 1, utility_card_rent: bool = False) -> None:
        """Move a player forward to a specific space (used by Chance cards).

        `rail_rent_multiplier` and `utility_card_rent` carry the special rent
        of the "nearest Railroad" and "nearest Utility" cards through to the
        landing.
        """
        # Moving "forward" to a space at or behind the token means going the
        # long way round, past GO, so the salary is paid.
        if position != player.position and position <= player.position:
            self.gain(player, GO_SALARY)
            self._note(f"{player.name} passes GO and collects ${GO_SALARY}.")
            self._emit("go_salary")
        player.position = position
        self._resolve_landing(player, rail_rent_multiplier=rail_rent_multiplier,
                              utility_card_rent=utility_card_rent)

    def move_back(self, player: Player, steps: int) -> None:
        """Move a player backward `steps` spaces (no GO money for going back)."""
        player.position = (player.position - steps) % 40
        self._resolve_landing(player)

    def go_to_jail(self, player: Player) -> None:
        """Send a player directly to jail; this also ends their turn."""
        player.position = JAIL_POSITION
        player.in_jail = True
        player.jail_turns = 0
        self._normal_double = False
        self._note(f"{player.name} goes to Jail.")
        self._emit("go_to_jail")

    def _resolve_landing(self, player: Player, rail_rent_multiplier: int = 1,
                         utility_card_rent: bool = False) -> None:
        """Work out and apply whatever happens on the space a player landed on.

        Special spaces act at once: Go To Jail, a tax, or a Chance/Community
        Chest card. On a title, an unowned one opens the "buy_or_auction"
        decision, and one owned by another solvent player charges rent unless
        it is mortgaged. The two keyword flags pass a card's special rent
        rule on to `_rent_for`.
        """
        if self.phase == "game_over":
            return
        space = self.board[player.position]
        kind = space.kind

        if kind == "go_to_jail":
            self.go_to_jail(player)
            return
        if kind == "tax":
            # The board data marks which tax this is; the amount itself comes
            # from settings, so retuning a tax there takes effect here.
            amount = INCOME_TAX if space.tax >= INCOME_TAX else LUXURY_TAX
            self._note(f"{player.name} pays ${amount} {space.name}.")
            self._emit("tax")
            self.charge(player, amount)
            return
        if kind in ("chance", "chest"):
            self._draw_card(player, kind)
            return
        if kind in ("go", "jail", "free_parking"):
            return  # nothing happens on these spaces

        # The space is a street, railroad or utility.
        owner = self.owner_of(player.position)
        if owner is None:
            # Unowned: the player may buy it or send it to auction.
            self.pending_purchase = player.position
            self.awaiting = "buy_or_auction"
            return
        if owner is player or owner.bankrupt:
            return
        if player.position in self.mortgaged:
            self._note(f"{space.name} is mortgaged -- no rent is due.")
            return
        rent = self._rent_for(player.position, owner, sum(self.dice),
                              rail_rent_multiplier, utility_card_rent)
        if rent > 0:
            self._note(f"{player.name} pays ${rent} rent to {owner.name}.")
            self._emit("rent")
            self.transfer(player, owner, rent)

    def _rent_for(self, position: int, owner: Player, dice_total: int,
                  rail_rent_multiplier: int = 1, utility_card_rent: bool = False) -> int:
        """Compute the rent owed for landing on an owned space.

        Railroads charge by how many railroads the owner holds, multiplied
        by `rail_rent_multiplier` (2 for the "nearest Railroad" Chance
        cards). Utilities charge the dice total times 4, or times 10 when
        the owner holds both; the "nearest Utility" card instead always
        charges ten times a fresh throw (`utility_card_rent`). Streets
        charge their printed rent for the current building level, and an
        undeveloped street in a complete colour group charges double.
        """
        space = self.board[position]
        if space.kind == "railroad":
            base = RAILROAD_RENT.get(self.count_railroads(owner), 0)
            return base * rail_rent_multiplier
        if space.kind == "utility":
            if utility_card_rent:
                # The Chance card always charges ten times a fresh dice throw.
                dice_total = self.rng.randint(1, 6) + self.rng.randint(1, 6)
                return 10 * dice_total
            # Utility rent is the dice total times 4, or times 10 when the
            # owner holds both utilities.
            multiplier = 4 if self.count_utilities(owner) == 1 else 10
            return multiplier * dice_total
        # A street.
        level = self.houses.get(position, 0)
        if level == 0:
            base = space.rent[0]
            # An undeveloped lot in a complete colour group charges double.
            if self.has_monopoly(owner, space.group):
                return base * 2
            return base
        return space.rent[level]

    def _draw_card(self, player: Player, deck_name: str) -> None:
        """Draw and immediately apply a Chance or Community Chest card."""
        deck = self._deck(deck_name)
        card = deck.draw()
        self.last_card = card
        self._emit(f"card_{deck_name}")
        self._note(f"{player.name} draws: {cards_module.format_card_text(card, self.board)}")
        cards_module.apply_card(self, player, card)

    def _deck(self, deck_name: str):
        """Return the Deck object for "chance" or "chest"."""
        return self.chance if deck_name == "chance" else self.chest

    def grant_jail_card(self, player: Player, deck_name: str) -> None:
        """Give a player a Get Out of Jail Free card from the named deck."""
        player.jail_cards += 1
        player.jail_card_decks.append(deck_name)

    # ----------------------------------------------------------------------
    # Buying and auctions
    # ----------------------------------------------------------------------
    def buy_property(self) -> None:
        """Current player buys the space they just landed on, at list price.

        Without enough cash the title goes to auction instead, as if the player
        had declined it.
        """
        if self.awaiting != "buy_or_auction" or self.pending_purchase is None:
            return
        player = self.current_player
        space = self.board[self.pending_purchase]
        if player.cash < space.price:
            # Cannot afford it -- it must go to auction instead.
            self.decline_property()
            return
        player.cash -= space.price
        self.owners[self.pending_purchase] = player.index
        self._note(f"{player.name} buys {space.name} for ${space.price}.")
        self._emit("buy")
        self.pending_purchase = None
        self._continue_after_landing()

    def decline_property(self) -> None:
        """Current player declines the space; it goes to a public auction."""
        if self.awaiting != "buy_or_auction" or self.pending_purchase is None:
            return
        position = self.pending_purchase
        self.pending_purchase = None
        self._start_auction(position)

    def _start_auction(self, position: int, context: str = "landing") -> None:
        """Open an ascending-bid auction for a property among all players.

        The `auction` dict holds the board `position` for sale, the `active`
        seats still bidding, the `high_bid` and its `high_bidder` (None before
        the first bid), the seat whose bid it is (`current`), and the `context`:
        "landing" for a declined title, "bankruptcy" for one the Bank sells off.
        """
        bidders = [p.index for p in self.active_players()]
        self.auction = {
            "position": position,
            "active": bidders,
            "high_bid": 0,
            "high_bidder": None,
            "current": bidders[0],
            "context": context,
        }
        self.awaiting = "auction"
        self._emit("auction_start")
        if context == "bankruptcy":
            self._note(f"Bank bankruptcy auction: {self.board[position].name}.")
        else:
            self._note(f"{self.board[position].name} goes up for auction.")

    def _start_next_bankruptcy_auction(self) -> bool:
        """Start the next Bank auction caused by bankruptcy, if one remains.

        With no solvent player left to bid, the queued titles are dropped.
        """
        if not self.bankruptcy_auction_queue:
            return False
        if not self.active_players():
            self.bankruptcy_auction_queue.clear()
            return False
        self._start_auction(self.bankruptcy_auction_queue.pop(0), context="bankruptcy")
        return True

    def auction_context_message(self) -> str:
        """Explain why the active auction exists for prompts and dialogs."""
        if self.auction is not None and self.auction.get("context") == "bankruptcy":
            return "Bank bankruptcy auction: released title returns to bidders."
        return "Open auction for an unbought title."

    def auction_bid(self, amount: int) -> None:
        """The current bidder raises the bid to `amount`."""
        if self.awaiting != "auction" or self.auction is None:
            return
        auction = self.auction
        bidder = self.players[auction["current"]]
        if amount <= auction["high_bid"] or amount > self.spendable_cash(bidder):
            return  # an illegal bid (or one paid with owed cash) is simply ignored
        auction["high_bid"] = amount
        auction["high_bidder"] = auction["current"]
        self._emit("auction_bid")
        self._advance_auction()

    def auction_pass(self) -> None:
        """The current bidder drops out of the auction."""
        if self.awaiting != "auction" or self.auction is None:
            return
        auction = self.auction
        # Remember where the passer sat, because removing them shifts everyone
        # behind them one place forward.
        seat = auction["active"].index(auction["current"])
        auction["active"].pop(seat)
        if auction["active"]:
            # Give the turn to the bidder seated just before the passer, so
            # _advance_auction resumes at the passer's clockwise successor.
            auction["current"] = auction["active"][(seat - 1) % len(auction["active"])]
        self._advance_auction()

    def _advance_auction(self) -> None:
        """Move the auction to the next bidder, or finish it if it is settled."""
        auction = self.auction
        assert auction is not None, "only called while an auction is running"
        high_bidder = auction["high_bidder"]
        # Find the next active bidder who is not already the high bidder.
        contenders = [idx for idx in auction["active"] if idx != high_bidder]
        if not contenders:
            self._finish_auction()
            return
        # Advance clockwise from the bidder who just acted. A passer has
        # already handed `current` to the bidder seated just before them,
        # so `current` is always still in `order` here.
        order = auction["active"]
        start = order.index(auction["current"])
        for offset in range(1, len(order) + 1):
            candidate = order[(start + offset) % len(order)]
            if candidate != high_bidder:
                auction["current"] = candidate
                return
        self._finish_auction()

    def _finish_auction(self) -> None:
        """Award the auctioned property and return play to the current player.

        With no bids at all the title stays with the Bank. After a bankruptcy
        there may be more titles waiting: then the next auction starts at once,
        and the turn only goes on after the last of them.
        """
        auction = self.auction
        assert auction is not None, "only called while an auction is running"
        position = auction["position"]
        winner_index = auction["high_bidder"]
        if winner_index is not None and auction["high_bid"] > 0:
            winner = self.players[winner_index]
            winner.cash -= auction["high_bid"]
            self.owners[position] = winner_index
            self._emit("auction_won")
            self._note(f"{winner.name} wins {self.board[position].name} "
                       f"at auction for ${auction['high_bid']}.")
        else:
            self._note(f"{self.board[position].name} received no bids.")
        self.auction = None
        if self._start_next_bankruptcy_auction():
            return
        self._continue_after_landing()

    # ----------------------------------------------------------------------
    # Building, mortgaging
    # ----------------------------------------------------------------------
    def asset_actions_for(self, player: Player, position: int) -> dict[str, dict]:
        """Describe what `player` may do with one title, and why not where they may not.

        Returns one entry per action ("build", "sell", "mortgage" and
        "unmortgage"), each `{"allowed": bool, "reason": str}`. The asset
        manager greys out its buttons and explains itself from this, so the
        rules live here only.
        """
        return {
            "build": self._asset_action(
                self.can_build(player, position),
                self._build_blocker(player, position),
            ),
            "sell": self._asset_action(
                self.can_sell_building(player, position),
                self._sell_blocker(player, position),
            ),
            "mortgage": self._asset_action(
                self.can_mortgage(player, position),
                self._mortgage_blocker(player, position),
            ),
            "unmortgage": self._asset_action(
                self.can_unmortgage(player, position),
                self._unmortgage_blocker(player, position),
            ),
        }

    @staticmethod
    def _asset_action(allowed: bool, blocker: str | None) -> dict[str, object]:
        """Build the tiny action status payload consumed by UI code."""
        return {"allowed": allowed, "reason": "" if allowed else blocker or "Unavailable."}

    def _managed_asset_blocker(self, player: Player, position: int,
                               raising_funds: bool = False) -> str | None:
        """Reject title management outside a player's action window.

        That window is the current player's pre_roll/post_roll. Selling and
        mortgaging (`raising_funds=True`) are also open to the debtor while
        they raise funds; building and lifting mortgages are not.
        """
        if self.owners.get(position) != player.index:
            return "That title is not owned by this player."
        if self.awaiting == "raise_funds":
            if player.index != self.actor():
                return "Wait while another player raises funds."
            if raising_funds:
                return None
            return "Settle the debt before building or lifting mortgages."
        if player is not self.current_player or self.awaiting not in ("pre_roll", "post_roll"):
            return "Manage assets during that player's normal turn."
        return None

    def _build_blocker(self, player: Player, position: int) -> str | None:
        """Return why `player` may not build on `position` now, or None if they may.

        The checks follow the building rules in order: it must be the
        player's normal turn, the space must be a street, the player must own
        the whole colour group with no title in it mortgaged, the street must
        not already have a hotel, building must stay even (no street may get
        more than one building ahead of the rest of its group), the Bank must
        have a house (or a hotel, for the fifth building) left, and the
        player must have the cash.

        Beginner note:
        - A street goes up one level at a time: 1, 2, 3, 4 houses, then a
          hotel. The hotel replaces the four houses, which go back to the Bank.
        """
        blocker = self._managed_asset_blocker(player, position)
        if blocker:
            return blocker
        space = self.board[position]
        if space.kind != "street":
            return "Only streets can take buildings."
        if not self.has_monopoly(player, space.group):
            return "Own the complete color group before building."
        if any(pos in self.mortgaged for pos in board_data.COLOR_GROUPS[space.group]):
            return "Lift group mortgages before building."
        # Levels 0 to 4 count houses, and 5 means a hotel.
        level = self.houses.get(position, 0)
        if level >= 5:
            return "This street already has a hotel."
        # Even building: only the least developed streets of the group may go
        # up.
        group_levels = [self.houses.get(pos, 0)
                        for pos in board_data.COLOR_GROUPS[space.group]]
        if level != min(group_levels):
            return "Build evenly across the color group."
        if level == 4 and self.bank_hotels <= 0:
            return "The Bank has no hotels left."
        if level < 4 and self.bank_houses <= 0:
            return "The Bank has no houses left."
        if player.cash < space.house_cost:
            return f"Need ${space.house_cost} to build here."
        return None

    def _sell_blocker(self, player: Player, position: int) -> str | None:
        """Return why `player` may not sell a building from `position`, or None.

        Selling must also stay even, so only the group's most developed
        streets may sell. Breaking a hotel normally needs four houses from
        the Bank; that is waived for a debtor raising funds, because
        `sell_house` then handles the shortage itself.
        """
        blocker = self._managed_asset_blocker(player, position, raising_funds=True)
        if blocker:
            return blocker
        space = self.board[position]
        if space.kind != "street":
            return "Only streets can sell buildings."
        level = self.houses.get(position, 0)
        if level <= 0:
            return "No building is on this street."
        group_levels = [self.houses.get(pos, 0)
                        for pos in board_data.COLOR_GROUPS[space.group]]
        if level != max(group_levels):
            return "Sell evenly from the most developed street."
        if level == 5 and self.bank_houses < 4 and self.awaiting != "raise_funds":
            # A debtor raising funds may still break it: sell_house then
            # sells the houses the Bank cannot take back.
            return "The Bank needs four houses to break this hotel."
        return None

    def can_mortgage(self, player: Player, position: int) -> bool:
        """True if `player` may mortgage `position` right now."""
        return self._mortgage_blocker(player, position) is None

    def _mortgage_blocker(self, player: Player, position: int) -> str | None:
        """Return why `player` may not mortgage `position` now, or None if they may.

        A title cannot be mortgaged twice, and a street can only be mortgaged
        once every building in its colour group has been sold.
        """
        blocker = self._managed_asset_blocker(player, position, raising_funds=True)
        if blocker:
            return blocker
        if position in self.mortgaged:
            return "This title is already mortgaged."
        space = self.board[position]
        if space.kind == "street" and any(
                self.houses.get(pos, 0) > 0
                for pos in board_data.COLOR_GROUPS[space.group]):
            return "Sell buildings in this color group first."
        if self.houses.get(position, 0) > 0:
            return "Sell this property's buildings first."
        return None

    def can_unmortgage(self, player: Player, position: int) -> bool:
        """True if `player` may lift the mortgage on `position` right now."""
        return self._unmortgage_blocker(player, position) is None

    def _unmortgage_blocker(self, player: Player, position: int) -> str | None:
        """Return why `player` may not lift the mortgage on `position`, or None.

        Lifting is only open in the player's normal turn, and needs the cash
        for `unmortgage_cost` (the mortgage value plus 10% interest).
        """
        blocker = self._managed_asset_blocker(player, position)
        if blocker:
            return blocker
        if position not in self.mortgaged:
            return "This title is not mortgaged."
        cost = self.unmortgage_cost(position)
        if player.cash < cost:
            return f"Need ${cost} to lift this mortgage."
        return None

    def can_build(self, player: Player, position: int) -> bool:
        """True if `player` may legally build one more house/hotel on a space."""
        return self._build_blocker(player, position) is None

    def build_house(self, position: int) -> bool:
        """Build one house (or a hotel) on a street the current player owns.

        Returns True when it was built. `_build_blocker` holds the rules and can
        say why a building is refused.
        """
        player = self.current_player
        if self.awaiting not in ("pre_roll", "post_roll") or not self.can_build(player, position):
            return False
        space = self.board[position]
        level = self.houses.get(position, 0)
        player.cash -= space.house_cost
        if level == 4:
            # The fifth building is a hotel: four houses go back to the bank.
            self.bank_houses += 4
            self.bank_hotels -= 1
        else:
            self.bank_houses -= 1
        self.houses[position] = level + 1
        what = "a hotel" if level == 4 else "a house"
        self._note(f"{player.name} builds {what} on {space.name}.")
        self._emit("build_hotel" if level == 4 else "build_house")
        return True

    def can_sell_building(self, player: Player, position: int) -> bool:
        """True if `player` may sell one building from `position` now."""
        return self._sell_blocker(player, position) is None

    def sell_house(self, position: int, forced: bool = False) -> bool:
        """Sell one building back to the bank for half its build cost.

        Selling a house drops the street one level. Selling a hotel trades
        it back for four houses from the Bank. During a house shortage (the
        Bank has fewer than four houses) see `_break_hotels_in_shortage`:
        the whole colour group is sold down to an even level the Bank can
        supply, so the Bank's house supply never goes negative and the
        even-building rule still holds.
        """
        # A forced sale (automatic fund raising) acts for the title's owner;
        # a clicked sale acts for whoever must act now.
        player = self.players[self.actor()] if not forced else self.owner_of(position)
        if player is None or self.owners.get(position) != player.index:
            return False
        level = self.houses.get(position, 0)
        if level <= 0:
            return False
        if not forced and not self.can_sell_building(player, position):
            return False
        space = self.board[position]
        # Queued before the branch below so the hotel-break path, which
        # returns early, is heard as a sale too.
        self._emit("sell_building")
        if level == 5 and self.bank_houses < 4:
            self._break_hotels_in_shortage(player, space.group)
            return True
        if level == 5:
            # Breaking a hotel takes four houses from the Bank's supply.
            new_level = 4
            self.bank_hotels += 1
            self.bank_houses -= new_level
        else:
            new_level = level - 1
            self.bank_houses += 1
        self.houses[position] = new_level
        player.cash += (level - new_level) * (space.house_cost // 2)
        self._note(f"{player.name} sells a building on {space.name}.")
        return True

    def _break_hotels_in_shortage(self, player: Player, group: str) -> None:
        """Sell a colour group's hotels when the Bank cannot hand back four houses.

        Beginner note: a hotel stands for five buildings. Turning it back
        into four houses needs four houses from the Bank. In a shortage there
        are not enough, and breaking just one hotel would leave its group
        lopsided (say a hotel next to bare land), which the even-building
        rule forbids. So every hotel in the group goes back to the Bank at
        once, and the houses available (the Bank's spare ones plus any
        already standing in the group) are shared out as evenly as possible,
        at most four per street. Every building that does not fit is sold
        for half its build cost, exactly like an ordinary sale.
        """
        streets = board_data.COLOR_GROUPS[group]
        old_levels = {pos: self.houses.get(pos, 0) for pos in streets}
        hotels = sum(1 for level in old_levels.values() if level == 5)
        # Houses that could stand in the group afterwards: the Bank's spare
        # ones plus those already on the group's non-hotel streets.
        available = self.bank_houses + sum(level for level in old_levels.values() if level < 5)
        share, extra = divmod(min(available, 4 * len(streets)), len(streets))
        house_cost = self.board[streets[0]].house_cost
        sold = 0
        kept = 0
        for slot, pos in enumerate(streets):
            # The first `extra` streets (board order) take one more house.
            new_level = share + (1 if slot < extra else 0)
            self.houses[pos] = new_level
            sold += old_levels[pos] - new_level
            kept += new_level
        self.bank_hotels += hotels
        self.bank_houses = available - kept
        player.cash += sold * (house_cost // 2)
        self._note(f"{player.name} sells the hotels on the {group.replace('_', ' ')} group "
                   f"in a house shortage.")

    def mortgage(self, position: int, forced: bool = False) -> bool:
        """Mortgage a property: raise its mortgage value, collect no rent on it.

        A normal mortgage acts for `actor()` (the current player, or a debtor
        raising funds); a forced one acts for the title's owner.
        """
        player = self.players[self.actor()] if not forced else self.owner_of(position)
        if player is None or self.owners.get(position) != player.index:
            return False
        if not forced and not self.can_mortgage(player, position):
            return False
        if forced and (position in self.mortgaged or self.houses.get(position, 0) > 0):
            return False
        space = self.board[position]
        self.mortgaged.add(position)
        player.cash += space.mortgage
        self._note(f"{player.name} mortgages {space.name} for ${space.mortgage}.")
        self._emit("mortgage")
        return True

    def unmortgage(self, position: int) -> bool:
        """Lift a mortgage by repaying its value plus 10% interest."""
        player = self.current_player
        if not self.can_unmortgage(player, position):
            return False
        cost = self.unmortgage_cost(position)
        if player.cash < cost:
            return False
        player.cash -= cost
        self.mortgaged.discard(position)
        self._note(f"{player.name} lifts the mortgage on {self.board[position].name}.")
        self._emit("unmortgage")
        return True

    # ----------------------------------------------------------------------
    # Trading
    # ----------------------------------------------------------------------
    def trade_consequence_lines(self, offer: TradeOffer) -> list[str]:
        """Summarise immediate mortgage costs before a trade is accepted."""
        # Who receives what: the taker gets the `give` side and the proposer
        # the `get` side. A half-built offer may lack a field; then there is
        # nothing to say yet.
        try:
            incoming = (
                (self.players[offer["to"]], offer["give"]["props"]),
                (self.players[offer["from"]], offer["get"]["props"]),
            )
        except (IndexError, KeyError, TypeError):
            return []
        lines = []
        for recipient, positions in incoming:
            interest = self.mortgage_transfer_interest(positions)
            if interest:
                lines.append(
                    f"{recipient.name} owes ${interest} mortgage transfer interest.")
        return lines

    def trade_error(self, offer: TradeOffer) -> str | None:
        """Return a readable reason an offer is illegal, or None if legal.

        The checks, in order: the offer has every field; both players are
        solvent and different; each side really holds the cash, jail cards
        and titles it offers; no offered title's colour group has buildings;
        and each receiver can still afford the 10% interest due at once on
        any mortgaged title they receive. The UI shows the returned text, so
        a human learns why an offer was refused.
        """
        try:
            giver = self.players[offer["from"]]
            taker = self.players[offer["to"]]
            sides = ((offer["give"], giver), (offer["get"], taker))
        except (IndexError, KeyError, TypeError):
            return "That trade offer is incomplete."
        if giver.bankrupt or taker.bankrupt or giver is taker:
            return "Choose a solvent trade partner."
        for side, owner in sides:
            if side["cash"] < 0 or side["cash"] > owner.cash:
                return f"{owner.name} does not have that cash available."
            if side["jail"] < 0 or side["jail"] > owner.jail_cards:
                return f"{owner.name} does not hold that many jail cards."
            for pos in side["props"]:
                if self.owners.get(pos) != owner.index:
                    return f"{owner.name} does not own every selected title."
                # Land cannot be traded while its colour group has buildings.
                group = self.board[pos].group
                if group and any(self.houses.get(p, 0) > 0
                                 for p in board_data.COLOR_GROUPS[group]):
                    return "Sell buildings in that color group before trading it."
        # Each receiver pays 10% interest at once on mortgaged titles, so the
        # cash they hold after the swap must cover it.
        for owner, given, received in ((giver, offer["give"], offer["get"]),
                                       (taker, offer["get"], offer["give"])):
            interest = self.mortgage_transfer_interest(received["props"])
            if owner.cash - given["cash"] + received["cash"] < interest:
                return f"{owner.name} needs ${interest} cash for mortgage transfer interest."
        return None

    def trade_is_legal(self, offer: TradeOffer) -> bool:
        """Check a trade offer is valid before it is proposed or accepted.

        An `offer` is a `TradeOffer`: `from`, `to`, and the two sides'
        `props` (lists of positions), `cash` and `jail` (jail-card counts).
        """
        return self.trade_error(offer) is None

    def propose_trade(self, offer: TradeOffer) -> bool:
        """The current player offers a trade; the target must then respond.

        Returns False for an illegal offer or outside the player's own turn.
        Otherwise the turn pauses in "trade_response", and `respond_trade` puts
        it back to where it was.
        """
        if self.awaiting not in ("pre_roll", "post_roll"):
            return False
        if not self.trade_is_legal(offer):
            return False
        self._awaiting_before_trade = self.awaiting
        self.pending_trade = offer
        self.awaiting = "trade_response"
        self._trades_proposed += 1
        self._emit("trade_proposed")
        self._note(f"{self.players[offer['from']].name} offers "
                   f"{self.players[offer['to']].name} a trade.")
        return True

    def respond_trade(self, accept: bool) -> None:
        """The trade target accepts or rejects the pending trade offer.

        The offer is checked again on accepting, so one that is no longer legal
        counts as rejected. A rejection is remembered per wanted title, so the
        AI does not ask for the same thing again every turn.
        """
        if self.awaiting != "trade_response" or self.pending_trade is None:
            return
        offer = self.pending_trade
        if accept and self.trade_is_legal(offer):
            self._execute_trade(offer)
            self._note(f"{self.players[offer['to']].name} accepts the trade.")
            self._emit("trade_accepted")
        else:
            self._note(f"{self.players[offer['to']].name} rejects the trade.")
            self._emit("trade_rejected")
            for wanted in offer["get"]["props"]:
                self._rejected_offers[(offer["from"], offer["to"], wanted)] = self.turn_count
        self.pending_trade = None
        self.awaiting = self._awaiting_before_trade

    def _execute_trade(self, offer: TradeOffer) -> None:
        """Swap the cash, properties and jail cards described by an offer.

        The offer has already been checked by `trade_is_legal`. Mortgaged
        titles change hands still mortgaged, and each receiver pays the 10%
        transfer interest on them straight away. Each jail card moves with
        the name of the deck it came from, so it can be returned to the
        right deck when used.
        """
        giver = self.players[offer["from"]]
        taker = self.players[offer["to"]]
        give, get = offer["give"], offer["get"]
        # Cash.
        giver.cash += get["cash"] - give["cash"]
        taker.cash += give["cash"] - get["cash"]
        # Properties.
        for pos in give["props"]:
            self.owners[pos] = taker.index
        for pos in get["props"]:
            self.owners[pos] = giver.index
        self._charge_mortgage_transfer_interest(taker, give["props"])
        self._charge_mortgage_transfer_interest(giver, get["props"])
        # Jail cards (tracked as simple counts plus their deck of origin).
        for _ in range(give["jail"]):
            giver.jail_cards -= 1
            taker.jail_cards += 1
            taker.jail_card_decks.append(
                giver.jail_card_decks.pop() if giver.jail_card_decks else "chance")
        for _ in range(get["jail"]):
            taker.jail_cards -= 1
            giver.jail_cards += 1
            giver.jail_card_decks.append(
                taker.jail_card_decks.pop() if taker.jail_card_decks else "chance")

    # ----------------------------------------------------------------------
    # Save / load
    # ----------------------------------------------------------------------
    def to_dict(self) -> dict:
        """Snapshot the whole game as plain data for saving to JSON.

        Saving is only offered in pre_roll / post_roll, so no half-finished
        auction or trade ever needs to be stored (any other state is
        normalised to pre_roll). Those states can fall mid-turn, between
        two doubles, so `doubles_count` is kept for the three-doubles rule.
        """
        return {
            "save_version": SAVE_VERSION,
            "theme": self.theme,
            "ai_profile": self.ai_profile,
            "players": [p.to_dict() for p in self.players],
            "owners": {str(k): v for k, v in self.owners.items()},
            "houses": {str(k): v for k, v in self.houses.items()},
            "mortgaged": sorted(self.mortgaged),
            "bank_houses": self.bank_houses,
            "bank_hotels": self.bank_hotels,
            "chance": self.chance.state(),
            "chest": self.chest.state(),
            "current": self.current,
            "awaiting": self.awaiting if self.awaiting in ("pre_roll", "post_roll") else "pre_roll",
            "turn_count": self.turn_count,
            "doubles_count": self.doubles_count,
        }

    @classmethod
    def from_dict(cls, data: dict) -> MonopolyGame:
        """Rebuild a game from a `to_dict()` snapshot (used to resume a game).

        Stored numbers (including title, building and mortgage positions) are
        coerced to int, then the payload is validated: a save whose seats,
        turn state, titles, buildings, mortgages or decks could not be resumed
        raises ValueError, which the loader treats as a bad save.

        Beginner note:
        - Legitimate saves must still load: a bankrupt current player, titles
          pointing at a bankrupt seat, zero building entries, a deck missing
          the jail card a player holds, and first-release saves without the
          newer fields are all states a real game can be saved in.
        """
        save_version = int(data.get("save_version", 1))
        if save_version not in (1, SAVE_VERSION):
            raise ValueError(f"Unsupported Monopoly save version: {save_version}")
        specs = [(p["name"], p["is_human"]) for p in data["players"]]
        game = cls(specs, theme=data.get("theme", "classic"),
                   ai_profile=data.get("ai_profile", "standard"))
        game.players = [Player.from_dict(p) for p in data["players"]]
        game.owners = {int(k): int(v) for k, v in data["owners"].items()}
        game.houses = {int(k): int(v) for k, v in data["houses"].items()}
        game.mortgaged = {int(pos) for pos in data["mortgaged"]}
        game.bank_houses = int(data["bank_houses"])
        game.bank_hotels = int(data["bank_hotels"])
        game.chance = cards_module.Deck("chance", cards_module.CHANCE_CARDS,
                                        order=data["chance"])
        game.chest = cards_module.Deck("chest", cards_module.CHEST_CARDS,
                                       order=data["chest"])
        game.current = int(data["current"])
        game.awaiting = data["awaiting"]
        game.turn_count = int(data["turn_count"])
        game.doubles_count = int(data.get("doubles_count", 0))
        game.phase = "playing"

        seats = len(game.players)
        if not 2 <= seats <= len(TOKEN_COLORS) or any(p.index != seat for seat, p in enumerate(game.players)):
            raise ValueError("Saved players are inconsistent.")
        if not 0 <= game.current < seats or game.awaiting not in ("pre_roll", "post_roll"):
            raise ValueError("Saved turn state cannot be resumed.")
        if any(not 0 <= pos < len(game.board) or game.board[pos].kind not in ("street", "railroad", "utility")
               or not 0 <= owner < seats for pos, owner in game.owners.items()):
            raise ValueError("Saved title ownership is invalid.")
        if any(not 0 <= level <= 5 for level in game.houses.values()):
            raise ValueError("Saved building level is invalid.")
        # Buildings only stand on owned streets, and a mortgaged title may
        # carry none: anything else would charge rent that could never
        # happen in play. (A level of 0 is a harmless leftover entry.)
        if any(level > 0 and (pos not in game.owners or game.board[pos].kind != "street"
                              or pos in game.mortgaged)
               for pos, level in game.houses.items()):
            raise ValueError("Saved buildings are on a space that cannot hold them.")
        # Even a harmless level-0 entry must name a real board space, so a
        # damaged key can never reach code that indexes the board with it.
        if any(not 0 <= pos < len(game.board) for pos in game.houses):
            raise ValueError("Saved building entry is off the board.")
        # Only an owned title can be mortgaged; this also rejects positions
        # off the board or on unownable spaces, since owners already holds
        # only real titles.
        if any(pos not in game.owners for pos in game.mortgaged):
            raise ValueError("Saved mortgage is on a title nobody owns.")
        for deck in (game.chance, game.chest):
            if not deck.order or any(not 0 <= i < len(deck.master) for i in deck.order):
                raise ValueError("Saved card deck is invalid.")
        game._note("Resumed a saved game.")
        return game
