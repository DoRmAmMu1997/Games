"""Checks for ``canvas``: layout pixels go in, sharp real pixels come out.

The app lays everything out on a 1280x900 page. These tests draw small pages
at several scales and offsets and look at the real pixels that result.
"""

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

from canvas import Canvas, ScaledFont

RED = (255, 0, 0)
BLUE = (0, 0, 255)
BLACK = (0, 0, 0)


class CanvasTestCase(unittest.TestCase):
    """Shared set-up: pygame running, and a helper that makes a black canvas."""

    def setUp(self) -> None:
        """Start pygame for each test and stop it afterwards."""

        pygame.init()
        self.addCleanup(pygame.quit)

    def canvas(self, scale: float = 1.0, offset: tuple[int, int] = (0, 0), size: int = 300) -> Canvas:
        """Return a canvas on a fresh black surface."""

        surface = pygame.Surface((size, size))
        surface.fill(BLACK)
        return Canvas(surface, scale, offset)

    def colour(self, canvas: Canvas, x: int, y: int) -> tuple[int, int, int]:
        """Return the real pixel at (x, y)."""

        red, green, blue, _alpha = canvas.surface.get_at((x, y))
        return red, green, blue


class ShapeTests(CanvasTestCase):
    """Shapes land at the scaled and shifted place."""

    def test_a_rectangle_is_scaled_and_shifted(self) -> None:
        """At scale 2 and offset (30, 10), a 10x10 box at (20, 20) fills real pixels 70-89 by 50-69."""

        canvas = self.canvas(scale=2, offset=(30, 10))
        canvas.rect(RED, pygame.Rect(20, 20, 10, 10))
        self.assertEqual(self.colour(canvas, 70, 50), RED)
        self.assertEqual(self.colour(canvas, 89, 69), RED)
        self.assertEqual(self.colour(canvas, 69, 50), BLACK)
        self.assertEqual(self.colour(canvas, 90, 69), BLACK)

    def test_neighbouring_boxes_never_leave_a_gap(self) -> None:
        """Eight touching squares stay touching at an awkward scale (no background seams on the board)."""

        for scale in (0.77, 0.8, 1.13, 1.333, 2.41):
            canvas = self.canvas(scale=scale, size=700)
            for column in range(8):
                canvas.rect(RED, pygame.Rect(5 + column * 30, 5, 30, 30))
            # Walk along one row of real pixels, from the first box to the
            # last. Any other colour would be a gap between two boxes.
            row = round(20 * scale)
            painted = [self.colour(canvas, x, row) for x in range(round(5 * scale), round(245 * scale))]
            with self.subTest(scale=scale):
                self.assertEqual(set(painted), {RED})

    def test_thin_outlines_never_vanish(self) -> None:
        """A 1-pixel outline is still drawn on a very small window."""

        canvas = self.canvas(scale=0.3)
        canvas.rect(RED, pygame.Rect(20, 20, 200, 200), 1)
        self.assertEqual(self.colour(canvas, round(20 * 0.3), 30), RED)

    def test_circles_lines_and_polygons_are_scaled(self) -> None:
        """Each shape covers its scaled centre and not the unscaled one."""

        for name, draw in (
            ("circle", lambda c: c.circle(RED, (60, 60), 8)),
            ("line", lambda c: c.line(RED, (50, 60), (70, 60), 6)),
            ("polygon", lambda c: c.polygon(RED, [(50, 50), (70, 50), (70, 70), (50, 70)])),
            ("smooth circle", lambda c: c.smooth_circle(RED, (60, 60), 8)),
            ("ellipse", lambda c: c.ellipse(RED, pygame.Rect(50, 55, 20, 10))),
        ):
            canvas = self.canvas(scale=2)
            draw(canvas)
            with self.subTest(shape=name):
                self.assertEqual(self.colour(canvas, 120, 120), RED)
                self.assertEqual(self.colour(canvas, 60, 60), BLACK)

    def test_a_polygon_outline_keeps_its_middle_clear(self) -> None:
        """With a width, only the edge of a polygon is drawn."""

        canvas = self.canvas(scale=2)
        canvas.polygon(RED, [(20, 20), (100, 20), (100, 100), (20, 100)], 4)
        self.assertEqual(self.colour(canvas, 120, 40), RED)
        self.assertEqual(self.colour(canvas, 120, 120), BLACK)

    def test_the_page_area_reaches_every_edge_of_the_screen(self) -> None:
        """The visible area is the page plus the space beside it, in page coordinates."""

        # The surface is 300 wide. At scale 0.5 that is 600 page pixels, and
        # the page starts 100 real pixels, or 200 page pixels, from the left.
        canvas = self.canvas(scale=0.5, offset=(100, 0))
        self.assertEqual(canvas.visible_area(), pygame.Rect(-200, 0, 600, 600))

    def test_fill_covers_the_whole_screen_not_just_the_page(self) -> None:
        """The background reaches the sides beyond the page, so fullscreen shows no black bars."""

        canvas = self.canvas(scale=0.5, offset=(100, 100))
        canvas.fill(BLUE)
        self.assertEqual(self.colour(canvas, 0, 0), BLUE)
        self.assertEqual(self.colour(canvas, 299, 299), BLUE)

    def test_a_layer_is_see_through_and_keeps_page_coordinates(self) -> None:
        """Half-transparent paint in a layer blends with what is under it, at the same coordinates."""

        canvas = self.canvas(scale=1.5, offset=(12, 0))
        canvas.rect(BLUE, pygame.Rect(0, 0, 100, 100))
        with canvas.layer(pygame.Rect(40, 40, 20, 20)) as layer:
            layer.rect((255, 0, 0, 128), pygame.Rect(40, 40, 20, 20))
        # Page point (50, 50), in the middle of the layer, is real pixel (12 +
        # 50 x 1.5, 75). Alpha 128 is half of 255, so red and blue meet in the
        # middle.
        red, _green, blue = self.colour(canvas, 12 + 75, 75)
        self.assertTrue(100 < red < 155 and 100 < blue < 155, (red, blue))
        self.assertEqual(self.colour(canvas, 12 + 45, 45), BLUE)


class PictureAndTextTests(CanvasTestCase):
    """Text is rendered at the real size rather than stretched, and pictures are placed on the page."""

    def test_a_picture_is_placed_but_not_resized(self) -> None:
        """A ready-made picture lands at the scaled point with its own pixels unchanged."""

        canvas = self.canvas(scale=2, offset=(10, 0))
        picture = pygame.Surface((20, 20))
        picture.fill(RED)
        canvas.picture(picture, (50, 50))
        self.assertEqual(self.colour(canvas, 110, 100), RED)
        self.assertEqual(self.colour(canvas, 129, 119), RED)
        self.assertEqual(self.colour(canvas, 130, 119), BLACK)

    def test_font_measures_stay_in_page_pixels(self) -> None:
        """Text measures about the same on the page at any scale, so layouts hold when the window grows."""

        plain = ScaledFont("dejavusans", 20)
        for scale in (0.8, 1.2, 2.4):
            font = ScaledFont("dejavusans", 20, scale=scale)
            with self.subTest(scale=scale):
                self.assertAlmostEqual(font.size("Resume Saved Game")[0], plain.size("Resume Saved Game")[0], delta=8)
                self.assertAlmostEqual(font.get_height(), plain.get_height(), delta=3)

    def test_text_is_really_rendered_larger(self) -> None:
        """At scale 2 the picture of a word is about twice as wide, not the small one stretched."""

        small = ScaledFont("dejavusans", 20).render("Ludo", RED)
        large = ScaledFont("dejavusans", 20, scale=2).render("Ludo", RED)
        self.assertAlmostEqual(large.get_width() / small.get_width(), 2, delta=0.15)

    def test_centred_text_is_centred_on_the_scaled_point(self) -> None:
        """The word's box sits evenly around the scaled centre."""

        canvas = self.canvas(scale=2)
        canvas.text(ScaledFont("dejavusans", 20, scale=2), "HHH", (75, 75), RED, center=True)
        # A mask of everything that is not black, so its outline is the text's.
        box = pygame.mask.from_threshold(canvas.surface, BLACK, (1, 1, 1))
        box.invert()
        inked = box.get_bounding_rects()
        left, right = min(r.left for r in inked), max(r.right for r in inked)
        self.assertAlmostEqual((left + right) / 2, 150, delta=3)


if __name__ == "__main__":
    unittest.main()
