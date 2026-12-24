"""UI-free chess game state: turns, takebacks, resigning, draw offers, results and saves.

``ChessGame`` wraps a ``chess_rules.Position`` with everything a single game
needs beyond the rules: who the human plays, the bot's level, the moves in
notation, the captured pieces, takebacks, resignation, draw offers and save/load. It never
imports pygame, so the window, the tests and the calibration script all drive
the very same methods.

Beginner note: ``awaiting`` is a small state machine the window reads every
frame. ``"human_move"`` means the human may move, ``"bot_move"`` means the bot
should think, and ``"game_over"`` means nothing more can be played. The window
never decides whose turn it is on its own; it always asks the game.
"""

from __future__ import annotations

from chess_rules import (
    BLACK,
    EMPTY,
    FLAG_CASTLE,
    FLAG_EN_PASSANT,
    PAWN,
    START_FEN,
    WHITE,
    Outcome,
    Position,
    move_flag,
    move_from,
    move_promotion,
    move_to,
    move_to_uci,
)
from settings import BOT_DRAW_REST_MOVES, DRAW_REST_MOVES, FINAL_BOSS_LEVEL

# Saves carry this number so a future format change can upgrade old saves
# instead of rejecting them. ``from_dict`` refuses versions it does not know.
SAVE_VERSION = 1

# The event kinds ``ChessGame`` queues for the window's sounds (see
# ``drain_events``). Every move queues exactly one of the first four, then:
# - check: the move gives check (but not mate);
# - game_over: the game just ended (mate, a draw rule, a resignation or an
#   agreed draw).
# Offering a draw queues draw_offer.
EVENT_KINDS = ("move", "capture", "castle", "promote", "check", "game_over", "draw_offer")

# Results the players bring about themselves; the board alone cannot show them.
AGREED_REASONS = ("resignation", "agreement")

_COLOUR_TEXT = {WHITE: "w", BLACK: "b", None: None}


class ChessGame:
    """One game of chess between a human and the bot (or the bot against itself).

    ``human_colour`` is ``WHITE``, ``BLACK`` or ``None`` (both sides are the bot,
    as in the autotest). ``level`` is 1 to ``FINAL_BOSS_LEVEL``. ``start_fen``
    lets lessons, puzzles and tests start from any legal position.
    """

    def __init__(self, human_colour: int | None, level: int, start_fen: str = START_FEN) -> None:
        """Start a game, raising ValueError for an unknown level, colour or FEN."""

        if human_colour not in (WHITE, BLACK, None):
            raise ValueError("human_colour must be WHITE, BLACK or None")
        if isinstance(level, bool) or not isinstance(level, int) or not 1 <= level <= FINAL_BOSS_LEVEL:
            raise ValueError(f"level must be 1 to {FINAL_BOSS_LEVEL}")
        self.human_colour = human_colour
        self.level = level
        self.start_fen = start_fen
        self.position = Position.from_fen(start_fen)
        self.sans: list[str] = []
        # Captured pieces in capture order, as signed piece codes (a captured
        # black pawn is -PAWN). The window draws them in the side trays.
        self.captures: list[int] = []
        # Parallel to the moves: whether that move captured (so a takeback
        # knows whether to drop the last entry of ``captures``).
        self._captured_flags: list[bool] = []
        # What the bot thought of its position at each of its moves, for
        # ``bot.should_resign`` (None when it did not calculate). Never saved:
        # a resumed game simply starts collecting again.
        self.bot_scores: list[int | None] = []
        # The side whose draw offer is waiting for an answer, if any, and the
        # move count from which each side may offer again. Never saved either.
        self.draw_offer: int | None = None
        self._may_offer_from = {WHITE: 0, BLACK: 0}
        self.takebacks = 0
        self.outcome: Outcome | None = None
        self.awaiting = "human_move"
        # Sound-worthy moments since the window last looked (never saved).
        self.events: list[str] = []
        self._refresh_state()

    # ------------------------------------------------------------- reading
    @property
    def moves(self) -> list[int]:
        """Every move played so far, oldest first (a copy)."""

        return self.position.played_moves

    @property
    def last_move(self) -> int | None:
        """The most recent move, or None at the start (the window highlights it)."""

        return self.position.last_move

    def legal_moves(self) -> list[int]:
        """Return the legal moves for the side to move (empty once the game is over)."""

        return [] if self.outcome is not None else self.position.legal_moves()

    def moves_from(self, square: int) -> list[int]:
        """Return the legal moves that start on ``square`` (the piece the player picked up)."""

        return [move for move in self.legal_moves() if move_from(move) == square]

    def result_for_human(self) -> str | None:
        """Return ``"win"``, ``"loss"`` or ``"draw"`` for the human, or None if unfinished or bot-only."""

        if self.outcome is None or self.human_colour is None:
            return None
        if self.outcome.winner is None:
            return "draw"
        return "win" if self.outcome.winner == self.human_colour else "loss"

    def is_clean_win(self) -> bool:
        """Return True for a human win that used no takebacks (only those unlock the Final Boss)."""

        return self.result_for_human() == "win" and self.takebacks == 0

    def drain_events(self) -> list[str]:
        """Return and clear the queued sound events (see ``EVENT_KINDS``)."""

        events, self.events = self.events, []
        return events

    # ------------------------------------------------------------- playing
    def play(self, move: int, bot_score: int | None = None) -> None:
        """Play a legal move for the side to move, raising ValueError if it is not legal now.

        Both the human's clicks and the bot's choices come through here, so the
        game checks every move the same way. ``bot_score`` is the bot's opinion
        of the position it moved in, and is ignored for the human's moves.
        """

        if move not in self.legal_moves():
            raise ValueError("that move is not legal now")
        self.draw_offer = None  # playing on turns down (or withdraws) an offer
        board = self.position.board
        flag = move_flag(move)
        # Note what is captured *before* the move changes the board. In passing,
        # the target square is empty: the victim is the enemy pawn beside us.
        captured = board[move_to(move)]
        if flag == FLAG_EN_PASSANT:
            captured = -PAWN * self.position.side
        # SAN has to be written before the move is played (it describes the
        # move from the position it starts in).
        self.sans.append(self.position.san(move))
        if self.position.side != self.human_colour:
            self.bot_scores.append(bot_score)
        self.position.push(move)
        self._captured_flags.append(captured != EMPTY)
        if captured != EMPTY:
            self.captures.append(captured)
        # Exactly one "what kind of move" event, most special first, so the
        # window plays one matching sound.
        if move_promotion(move):
            self.events.append("promote")
        elif flag == FLAG_CASTLE:
            self.events.append("castle")
        elif captured != EMPTY:
            self.events.append("capture")
        else:
            self.events.append("move")
        self._refresh_state()
        if self.outcome is None and self.position.in_check():
            self.events.append("check")

    def resign(self, colour: int | None = None) -> None:
        """``colour`` (the human, unless given) gives up: the other side wins.

        Does nothing in a finished or bot-only game.
        """

        if self.outcome is not None or self.human_colour is None:
            return
        self.draw_offer = None
        winner = -(self.human_colour if colour is None else colour)
        self.outcome = Outcome("1-0" if winner == WHITE else "0-1", "resignation", winner)
        self.awaiting = "game_over"
        self.events.append("game_over")

    def can_offer_draw(self, colour: int) -> bool:
        """Return True when ``colour`` may offer a draw now.

        Both sides offer while it is the human's turn: the human instead of
        moving straight away, the bot together with the move it just played.
        After an offer a side has to play on for a while before the next one.
        """

        return (self.outcome is None and self.human_colour is not None and self.awaiting == "human_move"
                and self.draw_offer is None and self.position.move_count >= self._may_offer_from[colour])

    def offer_draw(self, colour: int) -> None:
        """``colour`` offers a draw (nothing happens when ``can_offer_draw`` says no)."""

        if not self.can_offer_draw(colour):
            return
        self.draw_offer = colour
        rest = DRAW_REST_MOVES if colour == self.human_colour else BOT_DRAW_REST_MOVES
        self._may_offer_from[colour] = self.position.move_count + 2 * rest  # two plies a move
        self.events.append("draw_offer")

    def accept_draw(self) -> None:
        """The other side agrees to the standing offer: the game is drawn."""

        if self.draw_offer is None:
            return
        self.draw_offer = None
        self.outcome = Outcome("1/2-1/2", "agreement", None)
        self.awaiting = "game_over"
        self.events.append("game_over")

    def decline_draw(self) -> None:
        """The other side turns the standing offer down, and the game goes on."""

        self.draw_offer = None

    def can_take_back(self) -> bool:
        """Return True when ``takeback`` would undo something (the Takeback button's state)."""

        return self.outcome is None and self.human_colour is not None and self.human_colour in self._movers()

    def takeback(self) -> bool:
        """Undo back to the human's previous turn; return False when there is nothing to undo.

        If the bot has already replied, its reply is undone too, so the human
        is to move again. The bot's moves before the human's first move cannot
        be taken back, and a finished game cannot be reopened.
        """

        if not self.can_take_back():
            return False
        # Who made each move, newest last, so ``pop`` walks backwards through
        # the game.
        movers = self._movers()
        # Undo moves newest-first until one of the human's own moves has been
        # undone: normally the bot's reply and then the human's move (two
        # plies), or just the human's move if the bot had not replied yet.
        while True:
            mover = movers.pop()
            self._undo_one()
            if mover == self.human_colour:
                break
        self.takebacks += 1
        self.draw_offer = None  # it was about a position that is gone
        self._refresh_state()
        return True

    # ----------------------------------------------------------- internals
    def _movers(self) -> list[int]:
        """Return the colour that made each move so far, oldest first."""

        count = self.position.move_count
        # The side to move now made the last move ``count`` plies ago when
        # ``count`` is even, so walk back from the current side.
        return [self.position.side * (1 if (count - index) % 2 == 0 else -1) for index in range(count)]

    def _undo_one(self) -> None:
        """Take back the last ply and its notation and captured piece."""

        self.position.pop()
        self.sans.pop()
        if self._captured_flags.pop():
            self.captures.pop()
        if self.position.side != self.human_colour:
            self.bot_scores.pop()

    def _refresh_state(self) -> None:
        """Recompute the outcome and ``awaiting`` after the position changed."""

        # A resignation or an agreed draw is not something the board shows, so
        # it is kept; every other result is re-read from the position.
        if self.outcome is None or self.outcome.reason not in AGREED_REASONS:
            self.outcome = self.position.outcome()
        if self.outcome is not None:
            if self.awaiting != "game_over":
                self.awaiting = "game_over"
                # No jingle for a game that was already over before any move
                # (a finished position typed in as a start FEN).
                if self.position.move_count:
                    self.events.append("game_over")
            return
        self.awaiting = "human_move" if self.position.side == self.human_colour else "bot_move"

    # --------------------------------------------------------------- saves
    def to_dict(self) -> dict:
        """Return the game as JSON-ready data: the start FEN plus every move in UCI text."""

        return {
            "save_version": SAVE_VERSION,
            "start_fen": self.start_fen,
            "moves": [move_to_uci(move) for move in self.moves],
            "level": self.level,
            "human_colour": _COLOUR_TEXT[self.human_colour],
            "takebacks": self.takebacks,
        }

    @classmethod
    def from_dict(cls, data: dict) -> ChessGame:
        """Rebuild a saved game by replaying its moves, raising ValueError for any damaged field.

        Replaying through ``play`` re-checks every move against the rules, so a
        save edited by hand can never smuggle in an impossible position.
        Loading queues no sound events.
        """

        # Beginner note: a save file is outside data. A crash, a disk error or
        # someone editing it by hand can leave anything in it, so every field
        # is checked for the right type before it is used, and any problem
        # becomes one ValueError that the window knows how to handle.
        if not isinstance(data, dict):
            raise ValueError("a save must be a JSON object")
        try:
            version, start_fen, moves = data["save_version"], data["start_fen"], data["moves"]
            level, colour_text, takebacks = data["level"], data["human_colour"], data["takebacks"]
        except KeyError as error:
            raise ValueError(f"the save is missing {error}") from error
        if version != SAVE_VERSION:
            raise ValueError(f"unknown save version {version!r}")
        colours = {text: colour for colour, text in _COLOUR_TEXT.items()}
        if colour_text not in colours:
            raise ValueError("the saved human colour must be w, b or null")
        if not isinstance(start_fen, str) or not isinstance(moves, list) or not all(isinstance(m, str) for m in moves):
            raise ValueError("the saved start position and moves must be text")
        if isinstance(takebacks, bool) or not isinstance(takebacks, int) or takebacks < 0:
            raise ValueError("the saved takeback count must be a whole number")
        # The constructor validates the level and the FEN; ``parse_uci`` and
        # ``play`` refuse any move that is not legal at that point.
        game = cls(colours[colour_text], level, start_fen)
        for text in moves:
            game.play(game.position.parse_uci(text))
        game.takebacks = takebacks
        game.drain_events()  # replaying should not fire a burst of sounds
        return game
