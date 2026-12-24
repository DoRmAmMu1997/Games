"""UI-free Ludo rules engine.

This module holds every rule of the game: rolling, legal moves, captures,
bonus turns, the three-sixes penalty, optional blockades, winning, and
save/load. It never imports Pygame, so the window (``main.py``), the computer
players (``ai.py``), the tests, and the batch simulator all drive the very
same ``LudoGame`` methods.

Beginner note: positions are stored as *steps* relative to each player's own
start square, not as screen coordinates. ``-1`` means "in the yard", ``0`` is
the start square, and ``layout.finish_steps`` is the final home cell.
``board.BoardLayout`` converts steps into shared track indices when two
players' tokens need to be compared (for captures and blockades).
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import asdict, dataclass

from board import BoardLayout
from models import Move, MoveResult, PlayerState
from settings import TOKENS_PER_PLAYER, seat_colors

# Saves without this field were written before the classic 51-cell lap, when a
# token also walked the cell just behind its start (so every home-lane and
# finish step was one higher). Version 2 is the 51-cell lap; ``from_dict``
# shifts version-1 steps down and refuses versions it does not know.
LAP_VERSION = 2

# The event kinds ``LudoGame`` queues for the window's sounds (see
# ``drain_events``), one per sound-worthy moment:
# - roll: any die roll, even one equal to the previous roll;
# - rolled_six: the roll was a 6 (queued right after its roll);
# - three_sixes: a third 6 in a row forfeited the roll;
# - leave_yard / move: a token entered the board / moved along it;
# - capture: the move sent opponent tokens back to their yard;
# - home: the move brought a token home;
# - bonus_turn: the same player rolls again;
# - no_move: the roll had no legal move;
# - turn_change: the turn passed to the next player;
# - game_won: the game ended.
# One action can queue several kinds, in order: a 6 that captures queues
# roll, rolled_six, then (on the move) move, capture and bonus_turn.
#
# Why a queue instead of playing sounds here: the engine must stay free of
# pygame, so it only *reports* what happened and the window decides what to
# play. Because humans, the AI, tests and simulations all drive the game
# through the same methods, an AI turn queues exactly the events a human turn
# would, and so is heard the same way. The queue is presentation data, not
# game state, so it is never saved: a resumed game should not replay old sounds.
EVENT_KINDS = (
    "roll",
    "rolled_six",
    "three_sixes",
    "leave_yard",
    "move",
    "capture",
    "home",
    "bonus_turn",
    "no_move",
    "turn_change",
    "game_won",
)


@dataclass(frozen=True)
class LudoRules:
    """Configurable rules for one game.

    Attributes:
        total_players: How many seats the board has (4, 5 or 6).
        blockades: When True, two tokens of one player on the same shared
            square form a wall that opponents cannot pass or land on.
        bonus_on_capture: When True, capturing an opponent earns another roll.
        bonus_on_home: When True, bringing a token home earns another roll.
        three_sixes_penalty: When True, a third 6 in a row forfeits that roll
            and passes the turn.

    These values are captured in save files so a resumed game keeps the same
    house-rule choices it started with. The defaults match the classic
    competitive rule set used by the setup screen.
    """

    total_players: int
    blockades: bool = False
    bonus_on_capture: bool = True
    bonus_on_home: bool = True
    three_sixes_penalty: bool = True

    def __post_init__(self) -> None:
        """Validate the player count as soon as rules are created."""

        if self.total_players not in (4, 5, 6):
            raise ValueError("total_players must be 4, 5, or 6")


class LudoGame:
    """Turn-based state machine for classic competitive Ludo.

    This class intentionally imports no Pygame. Humans, AI, tests, and future
    interfaces all use the same methods, which keeps the official rules in one
    place instead of duplicating them across UI click handlers.

    A turn always follows the same pattern: while ``awaiting`` is
    ``"pre_roll"`` the caller rolls (``roll_die`` or ``record_roll``); that
    switches ``awaiting`` to ``"choose_move"``; the caller then either applies
    one of ``legal_moves`` with ``apply_move`` or, when the list is empty,
    calls ``note_no_move``. Once someone wins, ``phase`` and ``awaiting`` both
    become ``"game_over"``.

    Key attributes:
        rules: The ``LudoRules`` chosen for this game.
        layout: The ``BoardLayout`` (track indices, safe squares, lap length).
        players: One ``PlayerState`` per seat, in turn order.
        current: Index of the player whose turn it is.
        last_roll: The die value of the current turn, or ``None`` before a roll.
        consecutive_sixes: Sixes rolled in a row this turn (for the penalty).
        ranking: Final standings, filled in when the game ends.
        event_log: The last few human-readable messages for the HUD.
        events: Sound-worthy moments since the shell last called
            ``drain_events``, as short kind strings in the order they
            happened (see ``EVENT_KINDS``). Never saved.
    """

    def __init__(
        self,
        players: Sequence[tuple[str, bool] | PlayerState],
        rules: LudoRules,
        seed: int | None = None,
        ai_profile: str = "tactical",
    ) -> None:
        """Create a game from player names or already restored player states.

        Args:
            players: One entry per seat. A ``(name, is_human)`` tuple starts a
                fresh player with all tokens in the yard; a ``PlayerState``
                (from ``from_dict``) is kept as-is so a resumed game keeps its
                token positions and counters.
            rules: The rule set; its ``total_players`` must equal
                ``len(players)``.
            seed: Seed for the game's private ``random.Random``. The same seed
                and the same choices replay the same dice, which keeps tests
                and simulations reproducible. ``None`` means unpredictable.
            ai_profile: Key into ``ai.AI_PROFILES`` used for computer seats.

        Raises:
            ValueError: If the number of players does not match the rules.

        The new game starts with player 0 waiting to roll.
        """

        if len(players) != rules.total_players:
            raise ValueError("players length must match rules.total_players")
        self.rules = rules
        self.layout = BoardLayout.for_player_count(rules.total_players)
        self.rng = random.Random(seed)
        self.seed = seed
        self.ai_profile = ai_profile

        colors = seat_colors(rules.total_players)
        self.players: list[PlayerState] = []
        for index, player in enumerate(players):
            if isinstance(player, PlayerState):
                # Restored games already have token positions and counters, so
                # keep those objects instead of creating new ones.
                self.players.append(player)
            else:
                name, is_human = player
                self.players.append(
                    PlayerState(
                        name=name,
                        is_human=is_human,
                        color=colors[index],
                    )
                )
        for index, player_state in enumerate(self.players):
            # Seat colours are authoritative: they always match the painted
            # board, even for saves written before a palette change.
            player_state.color = colors[index]

        self.current = 0
        # ``awaiting`` is the small state machine the UI and AI both follow:
        # pre_roll -> choose_move -> either pre_roll again for a bonus or the
        # next player's pre_roll.
        self.phase = "playing"
        self.awaiting = "pre_roll"
        self.last_roll: int | None = None
        self.consecutive_sixes = 0
        self.turns_taken = 0
        self.total_rolls = 0
        self.winner: int | None = None
        self.ranking: list[int] = []
        self.event_log: list[str] = ["Choose players and start rolling."]
        # Not part of the game state: ``to_dict`` leaves it out, so a loaded
        # game always starts with an empty queue.
        self.events: list[str] = []
        self._mark_finished_tokens()

    @property
    def current_player(self) -> PlayerState:
        """Convenience accessor for the player whose turn is active."""

        return self.players[self.current]

    def roll_die(self) -> int:
        """Roll the single Ludo die and record turn-state side effects."""

        die = self.rng.randint(1, 6)
        self.record_roll(die)
        return die

    def record_roll(self, die: int) -> bool:
        """Record a die roll.

        Returns ``True`` when a three-sixes penalty immediately forfeits this
        roll and advances to the next player.
        """

        if self.phase == "game_over":
            return False
        # ``record_roll`` is public so tests and replays can inject a chosen
        # die; validate it because it did not come from our own RNG.
        if not 1 <= die <= 6:
            raise ValueError("die must be between 1 and 6")

        self.last_roll = die
        self.total_rolls += 1
        self._emit("roll")
        if die == 6:
            self.current_player.sixes_rolled += 1
            self.consecutive_sixes += 1
            self._emit("rolled_six")
        else:
            self.consecutive_sixes = 0

        if (
            die == 6
            and self.rules.three_sixes_penalty
            and self.consecutive_sixes >= 3
        ):
            self._note(f"{self.current_player.name} rolled a third 6 and loses the roll.")
            self._emit("three_sixes")
            self.consecutive_sixes = 0
            self._advance_turn()
            return True

        self.awaiting = "choose_move"
        return False

    def legal_moves(self, die: int, player_index: int | None = None) -> list[Move]:
        """Return every legal move for ``die``.

        The returned list is the contract between the rules engine and all
        callers. If a move is not present here, the UI cannot offer it and the
        AI cannot choose it.
        """

        if self.phase == "game_over":
            return []
        index = self.current if player_index is None else player_index
        moves: list[Move] = []
        for token_index, token in enumerate(self.players[index].tokens):
            if token.steps == self.layout.finish_steps:
                continue
            if token.steps < 0:
                # Yard tokens need a 6 before they can enter the start square.
                if die != 6:
                    continue
                to_steps = 0
                enters = True
            else:
                to_steps = token.steps + die
                enters = False
            if to_steps > self.layout.finish_steps:
                # Ludo requires an exact roll to finish.
                continue
            # None when the move ends in the private home lane.
            landing_index = self.layout.track_index(index, to_steps)
            if self._blocked_by_blockade(index, token.steps, to_steps):
                continue
            moves.append(
                Move(
                    player_index=index,
                    token_index=token_index,
                    die=die,
                    from_steps=token.steps,
                    to_steps=to_steps,
                    landing_index=landing_index,
                    enters_board=enters,
                    reaches_home=to_steps == self.layout.finish_steps,
                )
            )
        return moves

    def forced_move(self, die: int) -> Move | None:
        """Return the move to play for the player when ``die`` leaves no real choice.

        That is the case when every legal move starts and ends on the same
        steps, so whichever token moves, the board ends up the same: a single
        playable token, a 6 with several tokens still in the yard, or two
        tokens sharing a square. Returns ``None`` when there is no legal move
        or when the moves genuinely differ.
        """

        moves = self.legal_moves(die)
        if moves and len({(move.from_steps, move.to_steps) for move in moves}) == 1:
            return moves[0]
        return None

    def apply_move(self, move: Move) -> MoveResult:
        """Apply a legal move and advance turn state.

        The method validates the move against the current legal-move list
        before mutating anything. That keeps tests and UI clicks honest: they
        must pass a move the engine itself already approved, for the die that
        was actually rolled this turn.
        """

        if self.phase == "game_over":
            raise ValueError("game is already over")
        if self.awaiting != "choose_move" or move.die != self.last_roll:
            raise ValueError("move does not match the die rolled this turn")
        if move.player_index != self.current:
            raise ValueError("move does not belong to the current player")
        legal = self.legal_moves(move.die, move.player_index)
        if move not in legal:
            raise ValueError("move is not legal for the current state")

        player = self.players[move.player_index]
        token = player.tokens[move.token_index]
        token.steps = move.to_steps
        self._emit("leave_yard" if move.enters_board else "move")

        # Order matters: the mover's token is placed first, then anything else
        # on the landing square is captured (``_capture_at`` skips the mover's
        # own tokens, so they are never sent home by their own move).
        captured = self._capture_at(move)
        if captured:
            player.captures += len(captured)
            self._emit("capture")

        home = move.reaches_home
        if home:
            self._emit("home")
            self._note(f"{player.name} brought token {move.token_index + 1} home.")
        elif captured:
            targets = ", ".join(self.players[p].name for p, _ in captured)
            self._note(f"{player.name} captured {targets}.")
        else:
            self._note(f"{player.name} moved token {move.token_index + 1}.")

        self._mark_finished_tokens()
        if player.finished_count(self.layout.finish_steps) == TOKENS_PER_PLAYER:
            self._finish_game(move.player_index)
            return MoveResult(
                move=move,
                capture=bool(captured),
                captured=captured,
                home=home,
                extra_turn=False,
                message=f"{player.name} wins!",
            )

        # Three ways to earn another roll: any 6, a capture, or a token reaching
        # home (the last two can be switched off in ``LudoRules``).
        extra_turn = (
            move.die == 6
            or (captured and self.rules.bonus_on_capture)
            or (home and self.rules.bonus_on_home)
        )
        result = MoveResult(
            move=move,
            capture=bool(captured),
            captured=captured,
            home=home,
            extra_turn=extra_turn,
            message=self.event_log[-1],
        )
        if extra_turn:
            # Same player rolls again; ``consecutive_sixes`` is kept so a run
            # of three sixes can still trigger the penalty.
            self.awaiting = "pre_roll"
            self._emit("bonus_turn")
        else:
            self.consecutive_sixes = 0
            self._advance_turn()
        return result

    def note_no_move(self, die: int) -> None:
        """Handle a roll with no legal moves."""

        self._note(f"{self.current_player.name} rolled {die} and has no legal move.")
        self._emit("no_move")
        if die == 6:
            # A 6 always earns another roll, exactly as in apply_move; the
            # three-sixes penalty (when enabled) is enforced earlier in record_roll.
            self.awaiting = "pre_roll"
        else:
            self.consecutive_sixes = 0
            self._advance_turn()

    def end_turn(self) -> None:
        """Manually advance to the next player."""

        if self.phase != "game_over":
            self.consecutive_sixes = 0
            self._advance_turn()

    def token_track_index(self, player_index: int, token_index: int) -> int | None:
        """Return where a token sits on the shared track, if anywhere."""

        steps = self.players[player_index].tokens[token_index].steps
        return self.layout.track_index(player_index, steps)

    def tokens_at_track(self, absolute_track_index: int) -> list[tuple[int, int]]:
        """Return ``(player_index, token_index)`` pairs on a track cell."""

        matches: list[tuple[int, int]] = []
        for player_index, player in enumerate(self.players):
            for token_index, token in enumerate(player.tokens):
                if self.layout.track_index(player_index, token.steps) == absolute_track_index:
                    matches.append((player_index, token_index))
        return matches

    def to_dict(self) -> dict:
        """Serialize the current game to plain JSON-compatible data.

        The result contains only dicts, lists, strings, numbers, booleans and
        ``None``, so ``json.dump`` can write it directly. ``lap_version`` is
        stamped in so ``from_dict`` can migrate older saves. Only the last 12
        event-log lines are kept, matching what the HUD can show.
        """

        return {
            "lap_version": LAP_VERSION,
            "rules": asdict(self.rules),
            "players": [player.to_dict() for player in self.players],
            "current": self.current,
            "phase": self.phase,
            "awaiting": self.awaiting,
            "last_roll": self.last_roll,
            "consecutive_sixes": self.consecutive_sixes,
            "turns_taken": self.turns_taken,
            "total_rolls": self.total_rolls,
            "winner": self.winner,
            "ranking": list(self.ranking),
            "event_log": self.event_log[-12:],
            "seed": self.seed,
            "ai_profile": self.ai_profile,
        }

    @classmethod
    def from_dict(cls, data: dict) -> LudoGame:
        """Rebuild a game from save-file data.

        Saves written before the classic 51-cell lap (``lap_version`` 1, or no
        key at all) counted one extra shared cell, the corner just behind each
        token's start. Loading one moves every step at or beyond the new lap
        length down by one:

        - Tokens in the home column or at home keep their cell and their
          distance (old lane step 52 is new lane step 51, the same cell).
        - A token on the old corner steps back one cell to its column
          entrance and keeps its distance to home.
        - Tokens on the shared track keep their cell and end up one cell
          closer to home, because the lap is one cell shorter.

        Raises ``ValueError`` for a ``lap_version`` this code does not know,
        and for damaged data that would crash or wedge a resumed game: a top
        level that is not a JSON object, an out-of-range current player, a
        turn state that cannot be resumed, a missing die roll, or token
        counts and steps outside the board.
        """

        if not isinstance(data, dict):
            raise ValueError("Save data must be a JSON object.")
        lap_version = int(data.get("lap_version", 1))
        if lap_version not in (1, LAP_VERSION):
            raise ValueError(f"Unsupported Ludo lap version: {lap_version}")
        rules = LudoRules(**data["rules"])
        players = [PlayerState.from_dict(item) for item in data["players"]]
        game = cls(players, rules, seed=data.get("seed"), ai_profile=data.get("ai_profile", "tactical"))
        # Migrate version-1 saves (see the docstring) before validating, so
        # the range checks below run against the current board size.
        if lap_version == 1:
            lap_length = game.layout.lap_length
            for player in game.players:
                for token in player.tokens:
                    if token.steps >= lap_length:
                        token.steps -= 1
        game.current = int(data.get("current", 0))
        game.phase = str(data.get("phase", "playing"))
        game.awaiting = str(data.get("awaiting", "pre_roll"))
        game.last_roll = None if data.get("last_roll") is None else int(data["last_roll"])
        game.consecutive_sixes = int(data.get("consecutive_sixes", 0))
        game.turns_taken = int(data.get("turns_taken", 0))
        game.total_rolls = int(data.get("total_rolls", 0))
        game.winner = data.get("winner")
        game.ranking = [int(item) for item in data.get("ranking", [])]
        game.event_log = [str(item) for item in data.get("event_log", [])] or ["Game resumed."]
        if not 0 <= game.current < len(game.players):
            raise ValueError("Saved current player is out of range.")
        if game.phase != "playing" or game.awaiting not in ("pre_roll", "choose_move"):
            raise ValueError("Saved turn state cannot be resumed.")
        if game.awaiting == "choose_move" and not (game.last_roll is not None and 1 <= game.last_roll <= 6):
            raise ValueError("Saved die roll is invalid.")
        for player in game.players:
            if len(player.tokens) != TOKENS_PER_PLAYER or any(
                    not -1 <= token.steps <= game.layout.finish_steps for token in player.tokens):
                raise ValueError("Saved token data is invalid.")
        game._mark_finished_tokens()
        if game.awaiting == "choose_move" and game.last_roll is not None and not game.legal_moves(game.last_roll):
            # A save can be waiting for a move that nobody can make. Left as
            # is, a human would get no Roll button and nothing to click, so
            # the turn is resolved exactly as live play does: a 6 rolls
            # again, anything else passes the turn.
            game.note_no_move(game.last_roll)
            # Loading must not replay sounds, so drop the event just queued.
            game.drain_events()
        return game

    def _capture_at(self, move: Move) -> list[tuple[int, int]]:
        """Send opponent tokens on the landing cell back to their yards.

        Nothing is captured on a home-lane move (``landing_index`` is
        ``None``) or on a safe square (start squares and stars), where tokens
        of different colours may share a cell. Every opponent token on the
        cell is captured, so landing on an opponent pair sends both home.

        Returns:
            The ``(player_index, token_index)`` of each captured token.
        """

        if move.landing_index is None or self.layout.is_safe_index(move.landing_index):
            return []
        captured: list[tuple[int, int]] = []
        for player_index, token_index in self.tokens_at_track(move.landing_index):
            if player_index == move.player_index:
                continue
            self.players[player_index].tokens[token_index].steps = -1
            captured.append((player_index, token_index))
        return captured

    def _blocked_by_blockade(self, player_index: int, from_steps: int, to_steps: int) -> bool:
        """Return True if optional blockade rules stop this path.

        A yard entry (``from_steps`` -1 to 0) checks just the start square,
        so an opponent pair sitting there keeps the yard shut.
        """

        if not self.rules.blockades:
            return False
        blocked_indices = self._opponent_blockades(player_index)
        if not blocked_indices:
            return False
        # Check every cell the token would pass over *and* the landing cell
        # (``from_steps + 1`` up to ``to_steps``). Steps past the last shared
        # cell are in the private home lane, where no opponent can stand, so
        # the range is capped at ``lap_length - 1``.
        for step in range(from_steps + 1, min(to_steps, self.layout.lap_length - 1) + 1):
            if self.layout.track_index(player_index, step) in blocked_indices:
                return True
        return False

    def _opponent_blockades(self, player_index: int) -> set[int]:
        """Find every opponent square occupied by at least two same-player tokens."""

        blockades: set[int] = set()
        for index in range(len(self.players)):
            if index == player_index:
                continue
            # How many of this opponent's tokens stand on each shared square.
            counts: dict[int, int] = {}
            for token in self.players[index].tokens:
                track_index = self.layout.track_index(index, token.steps)
                if track_index is not None:
                    counts[track_index] = counts.get(track_index, 0) + 1
            blockades.update(track for track, count in counts.items() if count >= 2)
        return blockades

    def _advance_turn(self) -> None:
        """Move turn control to the next player who has not finished.

        Seats are tried in turn order, wrapping around with ``%``. Players with
        all four tokens home are skipped. If nobody is left to play, the game
        ends with the current player recorded as the winner.
        """

        self.turns_taken += 1
        for offset in range(1, len(self.players) + 1):
            candidate = (self.current + offset) % len(self.players)
            if self.players[candidate].finished_count(self.layout.finish_steps) < TOKENS_PER_PLAYER:
                self.current = candidate
                self.awaiting = "pre_roll"
                self._emit("turn_change")
                return
        self._finish_game(self.current)

    def _finish_game(self, winner_index: int) -> None:
        """Mark the game over and compute a final ranking.

        Everyone is ranked by tokens home, then total progress, then captures
        (all descending). Because the game ends as soon as one player brings
        all four tokens home, the winner is the only player with four tokens
        home and therefore always ranks first.
        """

        self.phase = "game_over"
        self.awaiting = "game_over"
        self.winner = winner_index
        self._emit("game_won")
        if winner_index not in self.ranking:
            self.ranking.append(winner_index)
        ordered = sorted(
            range(len(self.players)),
            key=lambda index: (
                self.players[index].finished_count(self.layout.finish_steps),
                self.players[index].progress_score(self.layout.finish_steps),
                self.players[index].captures,
            ),
            reverse=True,
        )
        self.ranking = []
        for index in ordered:
            if index not in self.ranking:
                self.ranking.append(index)
        self._note(f"{self.players[winner_index].name} wins the game!")

    def _mark_finished_tokens(self) -> None:
        """Teach token helper properties what this layout's finish step is.

        ``TokenState.finished`` needs the finish step, which depends on the
        player count, so it is stamped onto every token here. This runs after
        construction, after every move, and after loading a save.
        """

        for player_state in self.players:
            for token in player_state.tokens:
                token._finished_steps = self.layout.finish_steps

    def drain_events(self) -> list[str]:
        """Return every queued event, oldest first, and empty the queue.

        The window calls this once per frame and turns each kind into a
        sound. Humans, the AI, tests and simulations all change the game
        through the same methods, so their actions queue the same events.
        """

        events, self.events = self.events, []
        return events

    def _emit(self, kind: str) -> None:
        """Queue one event kind (one of ``EVENT_KINDS``) for ``drain_events``."""

        self.events.append(kind)

    def _note(self, message: str) -> None:
        """Append a short message to the on-screen event log."""

        self.event_log.append(message)
        # Keep only the newest 12 messages so the log cannot grow forever.
        del self.event_log[:-12]
