"""The Review screens: the list of finished games, and one game replayed on the board.

``ReviewScreen`` draws both and turns their buttons, clicks and keys into
steps through a ``review.Review``. ``main.ChessApp`` decides which screen is
open and loads and saves the games.
"""

from __future__ import annotations

from datetime import date

import pygame

import openings
import ui
from board_render import BoardView
from canvas import Canvas, ScaledFont
from chess_rules import BLACK, KING, SQUARES, WHITE, move_from, move_to
from review import GameRecord, Review
from settings import (
    BOARD_ORIGIN,
    DANGER,
    GOLD,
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
MOVES = pygame.Rect(PANEL_X, 236, PANEL_WIDTH, 360)
MOVE_ROW = 28
MOVE_COLUMNS = (70, 220)  # where white's and black's moves start inside MOVES
MOVE_WIDTH = 146
COMMENT = pygame.Rect(PANEL_X, 606, PANEL_WIDTH, 92)
BUTTON_ROWS = (708, 766, 824)
BUTTON_HEIGHT = 48
RESULT_TEXT = {"win": ("You won", SUCCESS), "loss": ("You lost", DANGER), "draw": ("Draw", GOLD)}


class ReviewScreen:
    """The player's finished games, and the one being looked at (if any)."""

    def __init__(self) -> None:
        """Start with no games; ``main`` fills ``records`` from the history file."""

        self.records: list[GameRecord] = []
        self.review: Review | None = None
        self.view = BoardView(BOARD_ORIGIN, SQUARE_SIZE)

    def open(self, index: int) -> None:
        """Open the game in row ``index`` at its start, the way up the player saw it."""

        self.review = Review(self.records[index])
        self.view.flipped = self.review.record.game.human_colour == BLACK

    # ------------------------------------------------------------- input
    def list_buttons(self) -> list[ui.Button]:
        """One button per game, then Back."""

        rows = [ui.Button(pygame.Rect(PANEL_X, LIST_TOP + row * LIST_STEP, PANEL_WIDTH, LIST_ROW_HEIGHT), "",
                          f"record_{row}") for row in range(len(self.records))]
        return [*rows, ui.Button(LIST_BACK, "Back", "back")]

    def review_buttons(self) -> list[ui.Button]:
        """Start, back, forward and end, then Flip and the way back to the list."""

        review = self.review
        assert review is not None
        top, _middle, bottom = BUTTON_ROWS
        start, back, forward, end = ui.button_row(PANEL_X, top, (87, 88, 88, 87), BUTTON_HEIGHT)
        flip, games = ui.button_row(PANEL_X, bottom, (185, 185), BUTTON_HEIGHT)
        more, some = review.ply < len(review.moves), review.ply > 0
        return [
            ui.Button(start, "|<", "review_start", enabled=some),
            ui.Button(back, "<", "review_back", enabled=some),
            ui.Button(forward, ">", "review_next", enabled=more),
            ui.Button(end, ">|", "review_end", enabled=more),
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
        review.go({"review_start": 0, "review_back": review.ply - 1, "review_next": review.ply + 1,
                   "review_end": len(review.moves)}[key])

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
        """Draw the position reached, the game's card, its moves and the controls."""

        review = self.review
        assert review is not None
        position, last = review.position, review.last_move
        check = None
        if position.in_check():
            check = next(index for index in SQUARES if position.piece_at(index) == KING * position.side)
        self.view.draw(canvas, position, fonts["tiny"], check_square=check,
                       last_move=None if last is None else (move_from(last), move_to(last)))
        self._draw_card(canvas, fonts, review.record)
        self._draw_moves(canvas, fonts["small"], review)
        ui.draw_wrapped(canvas, fonts["body"], self._comment(), COMMENT, WHITE_TEXT)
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

    def _draw_moves(self, canvas: Canvas, font: ScaledFont, review: Review) -> None:
        """Draw the move list with the current move lit; each move can be clicked."""

        canvas.rect(PANEL_CARD, MOVES, border_radius=12)
        fields = review.record.game.start_fen.split()
        first_number = int(fields[5]) if len(fields) == 6 else 1
        shift = 1 if fields[1] == "b" else 0
        for ply, rect in self.move_rects():
            row, column = divmod(ply - 1 + shift, 2)
            if column == 0 or ply == 1:
                ui.draw_text(canvas, font, f"{first_number + row}.", (MOVES.x + 14, rect.y), SOFT)
            if ply == review.ply:
                canvas.rect(SELECTED_ROW, rect.move(-8, -3), border_radius=6)
            ui.draw_text(canvas, font, review.record.game.sans[ply - 1], rect.topleft, WHITE_TEXT)

    def _comment(self) -> str:
        """Return the line about the move shown: where in the game it is, and the opening's name."""

        review = self.review
        assert review is not None
        if review.ply == 0:
            return "The start. Step forward with > or the right arrow key."
        place = f"Move {(review.ply + 1) // 2} of {(len(review.moves) + 1) // 2}."
        opening = openings.opening_name(review.position)
        return f"{place} {opening}" if opening else place


def _day(record: GameRecord) -> str:
    """Return the day a game finished as ``24 Dec 2026``."""

    day = date.fromisoformat(record.finished)
    return f"{day.day} {day:%b %Y}"
