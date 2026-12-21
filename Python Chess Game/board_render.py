"""Draw the chess board: squares, coordinates, highlights and pieces.

``BoardView`` owns every on-screen coordinate of the board. It turns a mailbox
square (see ``chess_rules``) into a screen rectangle and back, honouring the
"flipped" view used when the human plays black (black's pieces at the
bottom). The window asks it where a click landed and tells it what to draw;
it never changes the game.
"""

from __future__ import annotations

import pygame

from chess_rules import EMPTY, FILES, Position, file_of, rank_of, square
from pieces import piece_surface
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

    def draw(
        self,
        surface: pygame.Surface,
        position: Position,
        font: pygame.font.Font,
        *,
        selected: int | None = None,
        targets: dict[int, bool] | None = None,
        last_move: tuple[int, int] | None = None,
        check_square: int | None = None,
        hidden: frozenset[int] = frozenset(),
        marks: frozenset[int] = frozenset(),
        arrows: tuple[tuple[int, int], ...] = (),
    ) -> None:
        """Draw the board and its pieces.

        ``targets`` maps each square the selected piece can reach to True when
        the move captures (drawn as a ring) or False (a dot). ``last_move`` is
        (from, to), tinted so the player sees what just happened.
        ``check_square`` glows red under a king in check. Pieces on ``hidden``
        squares are left out (the window is animating them). Lesson diagrams
        add ``marks`` (squares ringed in gold) and ``arrows`` (from, to).
        """

        # Beginner note: drawing is done in layers, back to front, because each
        # layer paints over the one before: border, squares (with their tints),
        # coordinates, pieces, lesson rings and arrows, then the move hints on
        # top so they stay visible even over a piece that can be captured.
        size = self.square_size
        pygame.draw.rect(surface, BOARD_BORDER, self.rect.inflate(12, 12), border_radius=6)
        highlights = set(last_move or ())
        for rank in range(8):
            for file in range(8):
                index = square(file, rank)
                rect = self.square_rect(index)
                # a1 (file 0, rank 0) is dark, and colours alternate from there.
                light = (file + rank) % 2 == 1
                pygame.draw.rect(surface, LIGHT_SQUARE if light else DARK_SQUARE, rect)
                if index in highlights:
                    _tint(surface, rect, LAST_MOVE_TINT)
                if index == selected:
                    _tint(surface, rect, SELECTED_TINT)
                if index == check_square:
                    _glow(surface, rect, CHECK_GLOW)
        self._draw_coordinates(surface, font)
        for index in self._all_squares():
            piece = position.piece_at(index)
            if piece != EMPTY and index not in hidden:
                surface.blit(piece_surface(piece, size), self.square_rect(index))
        for index in marks:
            rect = self.square_rect(index)
            # SRCALPHA gives the overlay its own transparency, so the ring can
            # be see-through and the square under it still shows.
            overlay = pygame.Surface(rect.size, pygame.SRCALPHA)
            pygame.draw.circle(overlay, MARK_RING, (size // 2, size // 2), size // 2 - 3, max(3, size // 16))
            surface.blit(overlay, rect)
        if arrows:
            self._draw_arrows(surface, arrows)
        for index, capture in (targets or {}).items():
            rect = self.square_rect(index)
            overlay = pygame.Surface(rect.size, pygame.SRCALPHA)
            centre = (size // 2, size // 2)
            if capture:
                pygame.draw.circle(overlay, LEGAL_CAPTURE_RING, centre, size // 2 - 2, max(3, size // 14))
            else:
                pygame.draw.circle(overlay, LEGAL_DOT, centre, max(4, round(size * LEGAL_DOT_FRACTION)))
            surface.blit(overlay, rect)

    def _draw_arrows(self, surface: pygame.Surface, arrows: tuple[tuple[int, int], ...]) -> None:
        """Draw see-through arrows from square centre to square centre, with a triangular head.

        Beginner note: the arrow is built from its direction vector. The head's
        two back corners sit ``head`` pixels back from the tip, pushed out
        sideways along the perpendicular (``-dy, dx``) of that direction.
        """

        size = self.square_size
        overlay = pygame.Surface(self.rect.size, pygame.SRCALPHA)
        offset = pygame.Vector2(self.rect.topleft)
        width, head = max(4, size // 7), size * 0.38
        for origin, target in arrows:
            start = pygame.Vector2(self.square_rect(origin).center) - offset
            end = pygame.Vector2(self.square_rect(target).center) - offset
            direction = end - start
            if direction.length() == 0:
                continue
            direction = direction.normalize()
            side = pygame.Vector2(-direction.y, direction.x)
            shaft_end = end - direction * head
            pygame.draw.line(overlay, ARROW_COLOUR, start, shaft_end, width)
            pygame.draw.polygon(overlay, ARROW_COLOUR,
                                [end, shaft_end + side * head * 0.55, shaft_end - side * head * 0.55])
        surface.blit(overlay, self.rect)

    def _all_squares(self) -> list[int]:
        """Return the 64 mailbox squares."""

        return [square(file, rank) for rank in range(8) for file in range(8)]

    def _draw_coordinates(self, surface: pygame.Surface, font: pygame.font.Font) -> None:
        """Write file letters along the bottom row and rank numbers down the left column."""

        for column in range(8):
            file = 7 - column if self.flipped else column
            rect = self.square_rect(square(file, 0 if not self.flipped else 7))
            light = (file + (0 if not self.flipped else 7)) % 2 == 1
            text = font.render(FILES[file], True, BOARD_COORD_DARK if light else BOARD_COORD_LIGHT)
            surface.blit(text, (rect.right - text.get_width() - 4, rect.bottom - text.get_height() - 2))
        for row in range(8):
            rank = row if self.flipped else 7 - row
            file = 7 if self.flipped else 0
            rect = self.square_rect(square(file, rank))
            light = (file + rank) % 2 == 1
            text = font.render(str(rank + 1), True, BOARD_COORD_DARK if light else BOARD_COORD_LIGHT)
            surface.blit(text, (rect.x + 4, rect.y + 2))


def _tint(surface: pygame.Surface, rect: pygame.Rect, colour: tuple[int, int, int, int]) -> None:
    """Lay a see-through colour over one square."""

    overlay = pygame.Surface(rect.size, pygame.SRCALPHA)
    overlay.fill(colour)
    surface.blit(overlay, rect)


def _glow(surface: pygame.Surface, rect: pygame.Rect, colour: tuple[int, int, int, int]) -> None:
    """Draw a soft radial glow in one square (under a king in check)."""

    overlay = pygame.Surface(rect.size, pygame.SRCALPHA)
    centre = (rect.width // 2, rect.height // 2)
    for step in range(6, 0, -1):
        radius = rect.width * step // 12
        alpha = colour[3] * (7 - step) // 6
        pygame.draw.circle(overlay, (*colour[:3], alpha), centre, radius)
    surface.blit(overlay, rect)
