"""Checks for the procedural piece art and the board's square geometry."""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import pygame

import pieces
import settings
from board_render import BoardView
from canvas import Canvas, ScaledFont
from chess_rules import KING, PAWN, SQUARES, Position, parse_square, square_name


class PieceArtTests(unittest.TestCase):
    """Every piece draws, in both colours, and is cached."""

    @classmethod
    def setUpClass(cls) -> None:
        """Start pygame once so surfaces can be created."""

        pygame.init()
        pygame.display.set_mode((1, 1))

    @classmethod
    def tearDownClass(cls) -> None:
        """Shut pygame down after the class."""

        pygame.quit()

    def test_every_piece_draws_a_visible_picture_of_the_right_size(self) -> None:
        """Each of the 12 pieces has opaque pixels and the asked-for size."""

        for piece in (*range(1, 7), *range(-6, 0)):
            image = pieces.piece_surface(piece, 64)
            with self.subTest(piece=piece):
                self.assertEqual(image.get_size(), (64, 64))
                self.assertGreater(image.get_bounding_rect(min_alpha=200).width, 20)

    def test_white_and_black_pieces_differ_and_images_are_cached(self) -> None:
        """A white piece is lighter than its black twin; the same request returns the same image."""

        white, black = pieces.piece_surface(KING, 48), pieces.piece_surface(-KING, 48)
        self.assertGreater(sum(white.get_at((24, 30))[:3]), sum(black.get_at((24, 30))[:3]))
        self.assertIs(pieces.piece_surface(PAWN, 48), pieces.piece_surface(PAWN, 48))

    def test_unknown_pieces_and_sizes_are_refused(self) -> None:
        """There is no picture for "no piece" or for a zero-sized square."""

        for piece, size in ((0, 48), (7, 48), (PAWN, 0)):
            with self.subTest(piece=piece, size=size), self.assertRaises(ValueError):
                pieces.piece_surface(piece, size)


def contrast(first: tuple[int, ...], second: tuple[int, ...]) -> float:
    """Return the WCAG contrast ratio of two colours (1 = the same, 21 = black on white)."""

    def luminance(colour: tuple[int, ...]) -> float:
        """Return how bright a colour looks, from 0 to 1."""

        parts = [value / 255 for value in colour[:3]]
        red, green, blue = (v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in parts)
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    light, dark = sorted((luminance(first), luminance(second)), reverse=True)
    # The 0.05 stands for the light a screen reflects even where it is black.
    return (light + 0.05) / (dark + 0.05)


class TrayColourTests(unittest.TestCase):
    """Captured pieces of both colours can be told from the tray they lie in."""

    def test_both_colours_stand_out(self) -> None:
        """Black pieces used to vanish on the dark panel; 3 to 1 is the usual minimum for graphics."""

        for name, colour in (("black pieces", settings.PIECE_BLACK_FILL), ("white pieces", settings.PIECE_WHITE_FILL),
                             ("the material count", settings.WHITE)):
            with self.subTest(name):
                self.assertGreaterEqual(contrast(settings.TRAY_BG, colour), 3)


class MoveListColourTests(unittest.TestCase):
    """A reviewed move can be read whether or not it is the current one."""

    def test_every_mark_is_readable(self) -> None:
        """4.5 to 1 is the usual minimum for text of this size."""

        for name, colour in (("a fine move", settings.WHITE), ("an inaccuracy", settings.GOLD),
                             ("a mistake", settings.MISTAKE), ("a blunder", settings.BLUNDER)):
            for place, background in (("in the list", settings.PANEL_CARD), ("lit", settings.SELECTED_ROW)):
                with self.subTest(name, place=place):
                    self.assertGreaterEqual(contrast(background, colour), 4.5)


class BoardGeometryTests(unittest.TestCase):
    """Squares map to screen rectangles and back, the right way up or flipped."""

    def test_round_trip_both_orientations(self) -> None:
        """Every square's centre maps back to that square."""

        for flipped in (False, True):
            view = BoardView((10, 20), 50, flipped)
            for index in SQUARES:
                with self.subTest(flipped=flipped, square=square_name(index)):
                    self.assertEqual(view.square_at(view.square_rect(index).center), index)

    def test_white_at_the_bottom_unless_flipped(self) -> None:
        """a1 is bottom-left normally and top-right when flipped."""

        view = BoardView((0, 0), 10)
        self.assertEqual(view.square_rect(parse_square("a1")).topleft, (0, 70))
        view.flipped = True
        self.assertEqual(view.square_rect(parse_square("a1")).topleft, (70, 0))

    def test_points_off_the_board_are_no_square(self) -> None:
        """Clicks outside the 8x8 area land on nothing."""

        view = BoardView((10, 10), 10)
        self.assertIsNone(view.square_at((5, 5)))
        self.assertIsNone(view.square_at((95, 50)))

    def test_drawing_with_every_highlight(self) -> None:
        """A board with a selection, targets, last move, check glow and a hidden piece draws."""

        pygame.init()
        surface = pygame.Surface((420, 420))
        font = ScaledFont("arial", 12)
        view = BoardView((10, 10), 50)
        view.draw(Canvas(surface), Position.start(), font, selected=parse_square("e2"),
                  targets={parse_square("e3"): False, parse_square("e4"): True},
                  last_move=(parse_square("d7"), parse_square("d5")), check_square=parse_square("e1"),
                  hidden=frozenset({parse_square("g1")}))
        # The knight on g1 was hidden, so the middle of its square has the same
        # colour as its bare edge.
        g1 = view.square_rect(parse_square("g1"))
        self.assertEqual(surface.get_at(g1.center)[:3], surface.get_at((g1.x + 2, g1.centery))[:3])
        pygame.quit()


class DiagramTests(unittest.TestCase):
    """Lesson diagrams draw arrows and marked squares on top of the board."""

    def setUp(self) -> None:
        """Start pygame for each test and stop it afterwards."""

        pygame.init()
        self.addCleanup(pygame.quit)

    def drawn(self, **extras: object) -> pygame.Surface:
        """Return an empty-board drawing with the given extras."""

        surface = pygame.Surface((420, 420))
        view = BoardView((10, 10), 50)
        view.draw(Canvas(surface), Position.from_fen("4k3/8/8/8/8/8/8/4K3 w - - 0 1"), ScaledFont("arial", 12),
                  **extras)  # type: ignore[arg-type]
        return surface

    def test_an_arrow_colours_the_squares_it_crosses(self) -> None:
        """A d2-d6 arrow changes the colour at d4, on its path, and not at a4."""

        plain = self.drawn()
        arrow = self.drawn(arrows=((parse_square("d2"), parse_square("d6")),))
        view = BoardView((10, 10), 50)
        d4, a4 = view.square_rect(parse_square("d4")).center, view.square_rect(parse_square("a4")).center
        self.assertNotEqual(plain.get_at(d4), arrow.get_at(d4))
        self.assertEqual(plain.get_at(a4), arrow.get_at(a4))
        dot = self.drawn(arrows=((parse_square("d4"), parse_square("d4")),))  # zero length: nothing drawn
        self.assertEqual(plain.get_at(d4), dot.get_at(d4))

    def test_marks_ring_their_squares(self) -> None:
        """A marked square gets a ring near its edge; its centre is left alone."""

        plain = self.drawn()
        marked = self.drawn(marks=frozenset({parse_square("c3")}))
        rect = BoardView((10, 10), 50).square_rect(parse_square("c3"))
        self.assertNotEqual(plain.get_at((rect.x + 4, rect.centery)), marked.get_at((rect.x + 4, rect.centery)))
        self.assertEqual(plain.get_at(rect.center), marked.get_at(rect.center))


if __name__ == "__main__":
    unittest.main()
