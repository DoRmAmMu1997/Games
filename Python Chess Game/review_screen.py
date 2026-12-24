"""The Review screens: the list of finished games, and one game replayed on the board.

``ReviewScreen`` draws both and turns their buttons, clicks and keys into
steps through a ``review.Review``. While a game is open, a background
``AnalysisWorker`` looks at its positions; the bar beside the board, the marks
in the move list and the comment fill in as it goes. ``main.ChessApp`` decides
which screen is open and loads and saves the games.
"""

from __future__ import annotations

from datetime import date

import pygame

import openings
import ui
from board_render import BoardView
from bot import StockfishSession
from canvas import Canvas, ScaledFont
from chess_rules import BLACK, KING, SQUARES, WHITE, move_from, move_to
from engine import MATE, MATE_THRESHOLD
from review import AnalysisWorker, GameRecord, Review, win_chance
from settings import (
    BAR_BLACK,
    BAR_WHITE,
    BLUNDER,
    BOARD_ORIGIN,
    DANGER,
    GOLD,
    MISTAKE,
    PANEL_CARD,
    PANEL_EDGE,
    PANEL_WIDTH,
    PANEL_X,
    SELECTED_ROW,
    SOFT,
    SQUARE_SIZE,
    SUCCESS,
)
from settings import WHITE as WHITE_TEXT
from wording import level_title, outcome_text

# The list: a title, then one tall row per game.
LIST_TITLE_Y = 64
LIST_TOP = 120
LIST_ROW_HEIGHT = 112
LIST_STEP = 124
LIST_HINT = pygame.Rect(PANEL_X, 140, PANEL_WIDTH, 120)
LIST_BACK = pygame.Rect(PANEL_X, 790, PANEL_WIDTH, 46)
NOTHING_YET = "No games yet. Finish a game against any level and it appears here, ready to replay."
# One game: what it was, its moves, a comment on the move shown, then the buttons.
CARD = pygame.Rect(PANEL_X, 36, PANEL_WIDTH, 92)
# The analysis: the score of the position shown, then each side's slips.
SCORE_Y = 138
TALLY_ROWS = (172, 200)
TALLY_COLUMNS = (170, 240, 310)
MOVES = pygame.Rect(PANEL_X, 236, PANEL_WIDTH, 360)
MOVE_ROW = 28
MOVE_COLUMNS = (70, 220)  # where white's and black's moves start inside MOVES
MOVE_WIDTH = 146
COMMENT = pygame.Rect(PANEL_X, 606, PANEL_WIDTH, 92)
BUTTON_ROWS = (708, 766, 824)
BUTTON_HEIGHT = 48
# The evaluation bar, in the margin left of the board.
BAR = pygame.Rect(24, BOARD_ORIGIN[1], 20, SQUARE_SIZE * 8)
# How each slip is written after a move (as chess books do), its colour, and in words.
SLIP_MARKS = {"inaccuracy": ("?!", GOLD), "mistake": ("?", MISTAKE), "blunder": ("??", BLUNDER)}
SLIP_WORDS = {"inaccuracy": "an inaccuracy", "mistake": "a mistake", "blunder": "a blunder"}
RESULT_TEXT = {"win": ("You won", SUCCESS), "loss": ("You lost", DANGER), "draw": ("Draw", GOLD)}


class ReviewScreen:
    """The player's finished games, and the one being looked at (if any)."""

    def __init__(self) -> None:
        """Start with no games; ``main`` fills ``records`` from the history file."""

        self.records: list[GameRecord] = []
        self.review: Review | None = None
        self.view = BoardView(BOARD_ORIGIN, SQUARE_SIZE)
        self.worker: AnalysisWorker | None = None
        self._taken = 0  # how many of the worker's looks are in the record already

    def open(self, index: int, stockfish: StockfishSession | None = None, *, threaded: bool = True) -> None:
        """Open the game in row ``index`` at its start, the way up the player saw it, and analyse it if needed."""

        record = self.records[index]
        self.review = Review(record)
        self.view.flipped = record.game.human_colour == BLACK
        if not record.analysed:
            self.worker = AnalysisWorker(record, stockfish, threaded=threaded)
            self._taken = 0
            self.worker.start()

    # ---------------------------------------------------------- analysis
    def update(self) -> AnalysisWorker | None:
        """Copy new results into the record; when the analysis has just ended, return its worker."""

        worker = self.worker
        if worker is None:
            return None
        done = worker.done  # read first: looks added after this are taken next time
        self._collect(worker)
        if not done:
            return None
        self.worker = None
        return worker

    def close(self) -> bool:
        """Stop the analysis when the game is left; return True if it had got anywhere worth saving."""

        if self.worker is None:
            return False
        self.worker.stop()
        self._collect(self.worker)
        self.worker = None
        return self._taken > 0

    def _collect(self, worker: AnalysisWorker) -> None:
        """Move the looks the worker has finished into the record."""

        assert self.review is not None
        new = worker.looks[self._taken:]
        self.review.record.looks.extend(new)
        self._taken += len(new)

    # ------------------------------------------------------------- input
    def list_buttons(self) -> list[ui.Button]:
        """One button per game, then Back."""

        rows = [ui.Button(pygame.Rect(PANEL_X, LIST_TOP + row * LIST_STEP, PANEL_WIDTH, LIST_ROW_HEIGHT), "",
                          f"record_{row}") for row in range(len(self.records))]
        return [*rows, ui.Button(LIST_BACK, "Back", "back")]

    def review_buttons(self) -> list[ui.Button]:
        """Start, back, forward and end, then Next Mistake, Flip and the way back to the list."""

        review = self.review
        assert review is not None
        top, middle, bottom = BUTTON_ROWS
        start, back, forward, end = ui.button_row(PANEL_X, top, (87, 88, 88, 87), BUTTON_HEIGHT)
        flip, games = ui.button_row(PANEL_X, bottom, (185, 185), BUTTON_HEIGHT)
        # The forward buttons need a move ahead, the backward ones a move
        # behind.
        more, some = review.ply < len(review.moves), review.ply > 0
        return [
            ui.Button(start, "|<", "review_start", enabled=some),
            ui.Button(back, "<", "review_back", enabled=some),
            ui.Button(forward, ">", "review_next", enabled=more),
            ui.Button(end, ">|", "review_end", enabled=more),
            ui.Button(pygame.Rect(PANEL_X, middle, PANEL_WIDTH, BUTTON_HEIGHT), "Next Mistake", "review_slip",
                      enabled=self._next_slip() is not None),
            ui.Button(flip, "Flip", "review_flip"),
            ui.Button(games, "Games", "history"),
        ]

    def press(self, key: str) -> None:
        """Do what the review button (or its keyboard shortcut) ``key`` asks."""

        review = self.review
        assert review is not None
        if key == "review_flip":
            self.view.flipped = not self.view.flipped
            return
        if key == "review_slip":
            slip = self._next_slip()
            review.go(review.ply if slip is None else slip)
            return
        # Each stepping button is just a different ply to go to; ``go`` stops
        # at both ends by itself.
        review.go({"review_start": 0, "review_back": review.ply - 1, "review_next": review.ply + 1,
                   "review_end": len(review.moves)}[key])

    def _next_slip(self) -> int | None:
        """Return the player's own next mistake or blunder, if the analysis has found one."""

        review = self.review
        assert review is not None and review.record.game.human_colour is not None
        return review.next_slip(review.record.game.human_colour)

    def click(self, pos: tuple[int, int]) -> None:
        """Jump to the move under ``pos`` in the move list, if there is one."""

        assert self.review is not None
        for ply, rect in self.move_rects():
            if rect.collidepoint(pos):
                self.review.go(ply)
                return

    def move_rects(self) -> list[tuple[int, pygame.Rect]]:
        """Return (ply, rectangle) for every move the list shows, scrolled so the current one is in view.

        ``ply`` is the number to give ``Review.go`` to stand just after that move.
        """

        review = self.review
        assert review is not None
        # When black moved first, white's half of the first row stays empty.
        shift = 1 if review.record.game.start_fen.split()[1] == "b" else 0
        # How many rows fit, how many there are, and which one holds the
        # current move. The list scrolls to keep that row near the middle, but
        # never past either end.
        visible = (MOVES.height - 24) // MOVE_ROW
        rows = (len(review.moves) + shift + 1) // 2
        current = (max(review.ply, 1) - 1 + shift) // 2
        first = max(0, min(current - visible // 2, rows - visible))
        cells = []
        for ply in range(1, len(review.moves) + 1):
            row, column = divmod(ply - 1 + shift, 2)
            if first <= row < first + visible:
                y = MOVES.y + 12 + (row - first) * MOVE_ROW
                cells.append((ply, pygame.Rect(MOVES.x + MOVE_COLUMNS[column], y, MOVE_WIDTH, MOVE_ROW)))
        return cells

    # -------------------------------------------------------------- draw
    def draw_list(self, canvas: Canvas, fonts: dict[str, ScaledFont], mouse: tuple[int, int]) -> None:
        """Draw the list of games: result, how it ended, when, and the opening."""

        centre = PANEL_X + PANEL_WIDTH // 2
        ui.draw_text(canvas, fonts["title"], "Your Games", (centre, LIST_TITLE_Y), GOLD, center=True)
        if not self.records:
            ui.draw_wrapped(canvas, fonts["body"], NOTHING_YET, LIST_HINT, SOFT, line_gap=8)
        for button in self.list_buttons():
            if not button.key.startswith("record_"):
                button.draw(canvas, fonts, mouse)
                continue
            # A game's button has no label. Its row is drawn here: three lines
            # on a card.
            record, rect = self.records[int(button.key.removeprefix("record_"))], button.rect
            canvas.rect(PANEL_CARD, rect, border_radius=12)
            canvas.rect(GOLD if button.contains(mouse) else PANEL_EDGE, rect, 2, border_radius=12)
            headline, colour = RESULT_TEXT[record.game.result_for_human() or "draw"]
            ui.draw_text(canvas, fonts["body"], f"{headline} - {level_title(record.game.level)}",
                         (rect.x + 16, rect.y + 12), colour)
            small, width = fonts["small"], rect.width - 32
            ui.draw_text(canvas, small, ui.ellipsize(small, f"{outcome_text(record.game)} - {_day(record)}", width),
                         (rect.x + 16, rect.y + 46), WHITE_TEXT)
            opening = openings.opening_name(record.game.position) or "No named opening"
            ui.draw_text(canvas, small, ui.ellipsize(small, opening, width), (rect.x + 16, rect.y + 76), SOFT)

    def draw_review(self, canvas: Canvas, fonts: dict[str, ScaledFont], mouse: tuple[int, int]) -> None:
        """Draw the position reached, the analysis, the moves and the controls.

        If the move shown was a slip, a green arrow points out the better move. It is
        drawn on the position after the slip, because that is what is on the board.
        """

        review = self.review
        assert review is not None
        position, last = review.position, review.last_move
        # Ring the king that is in check, as during a game.
        check = None
        if position.in_check():
            check = next(index for index in SQUARES if position.piece_at(index) == KING * position.side)
        better = review.better(review.ply) if review.ply else None
        self.view.draw(canvas, position, fonts["tiny"], check_square=check,
                       last_move=None if last is None else (move_from(last), move_to(last)),
                       arrows=() if better is None else ((move_from(better[0]), move_to(better[0])),))
        self._draw_bar(canvas, review)
        self._draw_card(canvas, fonts, review.record)
        self._draw_analysis(canvas, fonts, review)
        self._draw_moves(canvas, fonts["small"], review)
        ui.draw_wrapped(canvas, fonts["body"], self.comment(), COMMENT, WHITE_TEXT)
        for button in self.review_buttons():
            button.draw(canvas, fonts, mouse)

    def _draw_card(self, canvas: Canvas, fonts: dict[str, ScaledFont], record: GameRecord) -> None:
        """Draw which game this is: the result, the opponent, how it ended and when."""

        canvas.rect(PANEL_CARD, CARD, border_radius=12)
        game, width = record.game, CARD.width - 32
        headline, colour = RESULT_TEXT[game.result_for_human() or "draw"]
        title = ui.ellipsize(fonts["header"], f"{headline} - {level_title(game.level)}", width)
        ui.draw_text(canvas, fonts["header"], title, (CARD.x + 16, CARD.y + 12), colour)
        played = "White" if game.human_colour == WHITE else "Black"
        detail = ui.ellipsize(fonts["tiny"], f"you played {played} - {outcome_text(game)} - {_day(record)}", width)
        ui.draw_text(canvas, fonts["tiny"], detail, (CARD.x + 16, CARD.y + 58), SOFT)

    def _draw_bar(self, canvas: Canvas, review: Review) -> None:
        """Draw the evaluation bar: white's share of it is white's chance of winning.

        White's part grows from white's side of the board, so the bar matches
        the board whichever way up it is. Before the analysis gets here, the
        bar stays empty.
        """

        look = review.look(review.ply)
        canvas.rect(BAR_BLACK if look else PANEL_CARD, BAR, border_radius=4)
        if look is not None:
            share = pygame.Rect(BAR.x, BAR.y, BAR.width, round(BAR.height * win_chance(look.score)))
            if not self.view.flipped:
                share.bottom = BAR.bottom
            canvas.rect(BAR_WHITE, share, border_radius=4)
        canvas.rect(PANEL_EDGE, BAR, 1, border_radius=4)

    def _draw_analysis(self, canvas: Canvas, fonts: dict[str, ScaledFont], review: Review) -> None:
        """Draw the score of the position shown, the progress, and each side's slips.

        The progress only shows while the analysis is running. Counts of zero are
        greyed out, so the real slips stand out.
        """

        look, small = review.look(review.ply), fonts["small"]
        ui.draw_text(canvas, fonts["body"], score_text(look.score) if look else "Analysing...", (PANEL_X, SCORE_Y),
                     GOLD if look else SOFT)
        if self.worker is not None:
            progress = f"{100 * len(review.record.looks) // (len(review.moves) + 1)}% analysed"
            # Right-aligned: measure the text, then start that far from the
            # edge.
            left = PANEL_X + PANEL_WIDTH - small.size(progress)[0]
            ui.draw_text(canvas, small, progress, (left, SCORE_Y + 3), SOFT)
        human = review.record.game.human_colour
        assert human is not None
        for y, name, colour in ((TALLY_ROWS[0], "You", human),
                                (TALLY_ROWS[1], level_title(review.record.game.level), -human)):
            ui.draw_text(canvas, small, name, (PANEL_X, y), WHITE_TEXT)
            for (kind, count), column in zip(review.counts(colour).items(), TALLY_COLUMNS, strict=True):
                mark, tint = SLIP_MARKS[kind]
                ui.draw_text(canvas, small, f"{count} {mark}", (PANEL_X + column, y), tint if count else SOFT)

    def _draw_moves(self, canvas: Canvas, font: ScaledFont, review: Review) -> None:
        """Draw the move list with the current move lit and slips marked; each move can be clicked."""

        canvas.rect(PANEL_CARD, MOVES, border_radius=12)
        fields = review.record.game.start_fen.split()
        # Number the moves as the scoresheet would. ``shift`` leaves white's
        # half of the first row empty when black moved first.
        first_number = int(fields[5]) if len(fields) == 6 else 1
        shift = 1 if fields[1] == "b" else 0
        for ply, rect in self.move_rects():
            row, column = divmod(ply - 1 + shift, 2)
            if column == 0 or ply == 1:
                ui.draw_text(canvas, font, f"{first_number + row}.", (MOVES.x + 14, rect.y), SOFT)
            if ply == review.ply:
                canvas.rect(SELECTED_ROW, rect.move(-8, -3), border_radius=6)
                canvas.rect(GOLD, rect.move(-8, -3), 1, border_radius=6)
            mark, tint = SLIP_MARKS.get(review.verdict(ply) or "", ("", WHITE_TEXT))
            ui.draw_text(canvas, font, review.record.game.sans[ply - 1] + mark, rect.topleft, tint)

    def comment(self) -> str:
        """Return the line about the move shown: what was wrong with it, or where in the game it is."""

        review = self.review
        assert review is not None
        ply = review.ply
        if ply == 0:
            return "The start. Step forward with > or the right arrow key."
        slip = review.verdict(ply)
        if slip is not None:
            text = f"{review.record.game.sans[ply - 1]} was {SLIP_WORDS[slip]}."
            better = review.better(ply)
            return f"{text} Better: {better[1]}" if better else text
        place = f"Move {(ply + 1) // 2} of {(len(review.moves) + 1) // 2}."
        opening = "The best move." if review.is_best(ply) else openings.opening_name(review.position)
        return f"{place} {opening}" if opening else place


def score_text(score: int) -> str:
    """Return a score (white's view) in words: ``White +3.2``, ``Level``, ``Black mates in 4``."""

    side = "White" if score > 0 else "Black"
    size = abs(score)
    if size == MATE:
        return f"{side} has won"
    if size >= MATE_THRESHOLD:
        return f"{side} mates in {(MATE - size + 1) // 2}"  # stored in single moves; people count pairs
    pawns = f"{size / 100:.1f}"
    return "Level" if pawns == "0.0" else f"{side} +{pawns}"


def _day(record: GameRecord) -> str:
    """Return the day a game finished as ``24 Dec 2026``."""

    day = date.fromisoformat(record.finished)
    return f"{day.day} {day:%b %Y}"
