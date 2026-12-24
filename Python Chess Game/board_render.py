"""Draw the chess board: squares, coordinates, highlights and pieces.

``BoardView`` owns every on-screen coordinate of the board. It turns a mailbox
square (see ``chess_rules``) into a screen rectangle and back, honouring the
"flipped" view used when the human plays black (black's pieces at the
bottom). The window asks it where a click landed and tells it what to draw;
it never changes the game.
"""

from __future__ import annotations

import pygame

from canvas import Canvas, ScaledFont
from chess_rules import EMPTY, FILES, Position, file_of, rank_of, square
from settings import (
    ARROW_COLOUR,
    BOARD_BORDER,
    BOARD_COORD_DARK,
    BOARD_COORD_LIGHT,
    CHECK_GLOW,
    DARK_SQUARE,
    LAST_MOVE_TINT,
    LEGAL_CAPTURE_RING,
    LEGAL_DOT,
    LEGAL_DOT_FRACTION,
    LIGHT_SQUARE,
    MARK_RING,
    SELECTED_TINT,
)


class BoardView:
    """Where the board sits on screen, and how to draw a position on it.

    ``origin`` is the top-left pixel of square a8 (or h1 when ``flipped``)
    and ``square_size`` the side of one square, both in logical pixels.
    """

    def __init__(self, origin: tuple[int, int], square_size: int, flipped: bool = False) -> None:
        """Remember where the board goes and which way up it is."""

        self.origin = origin
        self.square_size = square_size
        self.flipped = flipped

    @property
    def rect(self) -> pygame.Rect:
        """The whole board's rectangle."""

        return pygame.Rect(self.origin, (self.square_size * 8, self.square_size * 8))

    def square_rect(self, index: int) -> pygame.Rect:
        """Return the screen rectangle of a mailbox square."""

        file, rank = file_of(index), rank_of(index)
        column, row = (7 - file, rank) if self.flipped else (file, 7 - rank)
        size = self.square_size
        return pygame.Rect(self.origin[0] + column * size, self.origin[1] + row * size, size, size)

    def square_at(self, pos: tuple[int, int]) -> int | None:
        """Return the mailbox square under a screen point, or None off the board."""

        if not self.rect.collidepoint(pos):
            return None
        column = (pos[0] - self.origin[0]) // self.square_size
        row = (pos[1] - self.origin[1]) // self.square_size
        file, rank = (7 - column, row) if self.flipped else (column, 7 - row)
        return square(file, rank)

    def draw_squares(self, canvas: Canvas) -> None:
        """Draw the empty board: its border and 64 plain squares (the same either way up)."""

        canvas.rect(BOARD_BORDER, self.rect.inflate(12, 12), border_radius=6)
        for index in self._all_squares():
            # a1 (file 0, rank 0) is dark, and colours alternate from there.
            light = (file_of(index) + rank_of(index)) % 2 == 1
            canvas.rect(LIGHT_SQUARE if light else DARK_SQUARE, self.square_rect(index))

    def draw(
        self,
        canvas: Canvas,
        position: Position,
        font: ScaledFont,
        *,
        selected: int | None = None,
        targets: dict[int, bool] | None = None,
        last_move: tuple[int, int] | None = None,
        check_square: int | None = None,
        hidden: frozenset[int] = frozenset(),
        marks: frozenset[int] = frozenset(),
        arrows: tuple[tuple[int, int], ...] = (),
    ) -> None:
        """Draw everything that changes, over the empty board from ``draw_squares``.

        ``targets`` maps each square the selected piece can reach to True when
        the move captures (drawn as a ring) or False (a dot). ``last_move`` is
        (from, to), tinted so the player sees what just happened.
        ``check_square`` glows red under a king in check. Pieces on ``hidden``
        squares are left out (the window is animating them). Lesson diagrams
        add ``marks`` (squares ringed in gold) and ``arrows`` (from, to).
        """

        # Beginner note: drawing is done in layers, back to front, because each
        # layer paints over the one before: the squares (``draw_squares``), their
        # tints, coordinates, pieces, lesson rings and arrows, then the move hints
        # on top so they stay visible even over a piece that can be captured.
        size = self.square_size
        for index in last_move or ():
            _tint(canvas, self.square_rect(index), LAST_MOVE_TINT)
        if selected is not None:
            _tint(canvas, self.square_rect(selected), SELECTED_TINT)
        if check_square is not None:
            _glow(canvas, self.square_rect(check_square), CHECK_GLOW)
        self._draw_coordinates(canvas, font)
        for index in self._all_squares():
            piece = position.piece_at(index)
            if piece != EMPTY and index not in hidden:
                canvas.piece(piece, self.square_rect(index).topleft, size)
        for index in marks:
            rect = self.square_rect(index)
            with canvas.layer(rect) as layer:
                layer.circle(MARK_RING, rect.center, size // 2 - 3, max(3, size // 16))
        if arrows:
            self._draw_arrows(canvas, arrows)
        for index, capture in (targets or {}).items():
            rect = self.square_rect(index)
            with canvas.layer(rect) as layer:
                if capture:
                    layer.circle(LEGAL_CAPTURE_RING, rect.center, size // 2 - 2, max(3, size // 14))
                else:
                    layer.circle(LEGAL_DOT, rect.center, max(4, round(size * LEGAL_DOT_FRACTION)))

    def _draw_arrows(self, canvas: Canvas, arrows: tuple[tuple[int, int], ...]) -> None:
        """Draw see-through arrows from square centre to square centre, with a triangular head.

        Beginner note: the arrow is built from its direction vector. The head's
        two back corners sit ``head`` pixels back from the tip, pushed out
        sideways along the perpendicular (``-dy, dx``) of that direction.
        """

        size = self.square_size
        width, head = max(4, size // 7), size * 0.38
        with canvas.layer(self.rect) as layer:
            for origin, target in arrows:
                start = pygame.Vector2(self.square_rect(origin).center)
                end = pygame.Vector2(self.square_rect(target).center)
                direction = end - start
                if direction.length() == 0:
                    continue
                direction = direction.normalize()
                side = pygame.Vector2(-direction.y, direction.x)
                shaft_end = end - direction * head
                layer.line(ARROW_COLOUR, (start.x, start.y), (shaft_end.x, shaft_end.y), width)
                corners = (end, shaft_end + side * head * 0.55, shaft_end - side * head * 0.55)
                layer.polygon(ARROW_COLOUR, [(corner.x, corner.y) for corner in corners])

    def _all_squares(self) -> list[int]:
        """Return the 64 mailbox squares."""

        return [square(file, rank) for rank in range(8) for file in range(8)]

    def _draw_coordinates(self, canvas: Canvas, font: ScaledFont) -> None:
        """Write the file letters along the bottom row and the rank numbers down the left column.

        They follow the board when it is flipped, so the bottom row then reads h to
        a. Each is written in the colour of the *other* kind of square, which keeps
        it readable: dark text on light squares, light text on dark ones.
        """

        # ``column`` counts from the left edge of the screen; which file that
        # is depends on which way up the board is.
        for column in range(8):
            file = 7 - column if self.flipped else column
            rect = self.square_rect(square(file, 0 if not self.flipped else 7))
            light = (file + (0 if not self.flipped else 7)) % 2 == 1
            width, height = font.size(FILES[file])
            canvas.text(font, FILES[file], (rect.right - width - 4, rect.bottom - height - 2),
                        BOARD_COORD_DARK if light else BOARD_COORD_LIGHT)
        for row in range(8):
            rank = row if self.flipped else 7 - row
            file = 7 if self.flipped else 0
            rect = self.square_rect(square(file, rank))
            light = (file + rank) % 2 == 1
            canvas.text(font, str(rank + 1), (rect.x + 4, rect.y + 2),
                        BOARD_COORD_DARK if light else BOARD_COORD_LIGHT)


def _tint(canvas: Canvas, rect: pygame.Rect, colour: tuple[int, int, int, int]) -> None:
    """Lay a see-through colour over one square."""

    with canvas.layer(rect) as layer:
        layer.fill(colour)


def _glow(canvas: Canvas, rect: pygame.Rect, colour: tuple[int, int, int, int]) -> None:
    """Draw a soft radial glow in one square (under a king in check)."""

    with canvas.layer(rect) as layer:
        # Six circles, largest and faintest first. Each smaller one replaces
        # the middle of the last with a stronger colour, so the glow is
        # brightest at the centre.
        for step in range(6, 0, -1):
            radius = rect.width * step // 12
            alpha = colour[3] * (7 - step) // 6
            layer.circle((*colour[:3], alpha), rect.center, radius)
