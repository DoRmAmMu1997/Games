"""Draw in layout coordinates, at the screen's real resolution.

Every position in this game is written for a 1280x900 "page" (see the layout
constants in ``main.py``). ``Canvas`` places that page on the real screen: it
multiplies each coordinate by ``scale``, adds ``offset`` (which centres the
page in fullscreen), and draws straight onto the display.

Beginner note: the simpler way is to draw the page at 1280x900 and stretch
the finished picture to the window. Stretching has to invent or average
pixels, so text and thin lines turn soft. Scaling the *coordinates* instead
means a letter or a pawn is drawn once, at its final size, and stays
sharp on any window or screen.
"""

from __future__ import annotations

import contextlib
import math
from collections.abc import Iterator, Sequence

import pygame

Colour = tuple[int, int, int] | tuple[int, int, int, int]
Point = tuple[float, float]


class ScaledFont:
    """A font rendered at the real size but measured in page pixels.

    Layout code asks "how wide is this label?" and compares the answer with
    page coordinates, so the measuring methods divide the scale back out.
    ``render`` returns the real, full-size picture.
    """

    def __init__(self, name: str, size: int, *, bold: bool = False, scale: float = 1.0) -> None:
        """Load the system font ``name`` at ``size`` page pixels (after ``pygame.init()``)."""

        self._font = pygame.font.SysFont(name, max(1, round(size * scale)), bold=bold)
        self._scale = scale

    def size(self, text: str) -> tuple[int, int]:
        """Return the (width, height) of ``text`` in page pixels, as pygame's own ``Font.size`` measures it.

        Both are rounded up, so a fit is never overstated.
        """

        width, height = self._font.size(text)
        return math.ceil(width / self._scale), math.ceil(height / self._scale)

    def get_height(self) -> int:
        """Return the height of a line of text in page pixels."""

        return math.ceil(self._font.get_height() / self._scale)

    def render(self, text: str, colour: tuple[int, int, int]) -> pygame.Surface:
        """Return a smooth-edged picture of ``text`` at its real size."""

        return self._font.render(text, True, colour)


class Canvas:
    """A page to draw on, placed on a real surface at some scale and offset."""

    def __init__(self, surface: pygame.Surface, scale: float = 1.0, offset: tuple[int, int] = (0, 0)) -> None:
        """Draw on ``surface``: page point (0, 0) lands on real pixel ``offset``."""

        self.surface = surface
        self.scale = scale
        self.offset = offset

    # ------------------------------------------------------- page to pixels
    def real_point(self, point: Point) -> tuple[int, int]:
        """Return the real pixel of a page point."""

        return (self.offset[0] + round(point[0] * self.scale), self.offset[1] + round(point[1] * self.scale))

    def _length(self, length: float) -> int:
        """Return a page length in real pixels: 0 stays 0 ("filled"), anything else is at least 1."""

        return max(1, round(length * self.scale)) if length else 0

    def real_rect(self, rect: pygame.Rect) -> pygame.Rect:
        """Return the real rectangle of a page rectangle.

        Both corners are rounded, not one corner and the size: two squares
        that share an edge on the page then share it on the screen too, with
        no gap or overlap from rounding.
        """

        left, top = self.real_point(rect.topleft)
        right, bottom = self.real_point(rect.bottomright)
        return pygame.Rect(left, top, right - left, bottom - top)

    def visible_area(self) -> pygame.Rect:
        """Return everything the surface shows, in page coordinates: the page and the space beside it.

        It is rounded outwards, so a background drawn over it always reaches
        the edges of the screen.
        """

        left, top = math.floor(-self.offset[0] / self.scale), math.floor(-self.offset[1] / self.scale)
        width, height = self.surface.get_size()
        right = math.ceil((width - self.offset[0]) / self.scale)
        bottom = math.ceil((height - self.offset[1]) / self.scale)
        return pygame.Rect(left, top, right - left, bottom - top)

    # -------------------------------------------------------------- shapes
    def fill(self, colour: Colour) -> None:
        """Paint the whole surface, including the area beside the page."""

        self.surface.fill(colour)

    def rect(self, colour: Colour, rect: pygame.Rect, width: int = 0, border_radius: int = 0) -> None:
        """Draw a rectangle: filled, or an outline ``width`` thick."""

        pygame.draw.rect(self.surface, colour, self.real_rect(rect), self._length(width),
                         border_radius=self._length(border_radius))

    def circle(self, colour: Colour, centre: Point, radius: float, width: int = 0) -> None:
        """Draw a circle: filled, or a ring ``width`` thick."""

        pygame.draw.circle(self.surface, colour, self.real_point(centre), self._length(radius), self._length(width))

    def smooth_circle(self, colour: Colour, centre: Point, radius: float, width: int = 0) -> None:
        """Draw a circle like ``circle`` does, but with a soft (antialiased) edge."""

        pygame.draw.aacircle(self.surface, colour, self.real_point(centre), self._length(radius), self._length(width))

    def ellipse(self, colour: Colour, rect: pygame.Rect) -> None:
        """Draw a filled oval that touches the four sides of ``rect``."""

        pygame.draw.ellipse(self.surface, colour, self.real_rect(rect))

    def line(self, colour: Colour, start: Point, end: Point, width: int) -> None:
        """Draw a straight line."""

        pygame.draw.line(self.surface, colour, self.real_point(start), self.real_point(end), self._length(width))

    def polygon(self, colour: Colour, points: Sequence[Point], width: int = 0) -> None:
        """Draw a polygon: filled, or an outline ``width`` thick."""

        pygame.draw.polygon(self.surface, colour, [self.real_point(point) for point in points], self._length(width))

    @contextlib.contextmanager
    def layer(self, rect: pygame.Rect) -> Iterator[Canvas]:
        """Yield a clear canvas over ``rect``; what is drawn on it is laid over this one at the end.

        Beginner note: drawing a see-through colour directly would simply
        overwrite the pixels. A separate layer with its own transparency
        (``SRCALPHA``) is blended with what lies beneath when it is copied
        across. The layer uses the same page coordinates as its parent.
        """

        # The layer is only as big as ``rect``. Shifting its offset by the same
        # amount makes page coordinates land in the right place on the small
        # surface.
        area = self.real_rect(rect)
        overlay = pygame.Surface(area.size, pygame.SRCALPHA)
        yield Canvas(overlay, self.scale, (self.offset[0] - area.x, self.offset[1] - area.y))
        self.surface.blit(overlay, area)

    # --------------------------------------------------- pictures and text
    def picture(self, image: pygame.Surface, topleft: Point) -> None:
        """Copy a ready-made picture with its top-left corner at ``topleft``.

        The picture is not resized: it must already have its real size.
        """

        self.surface.blit(image, self.real_point(topleft))

    def text(self, font: ScaledFont, text: str, pos: Point, colour: tuple[int, int, int], *,
             center: bool = False) -> None:
        """Draw one line of text with its top-left corner, or its centre, at ``pos``."""

        # The picture is already full size, so only its position is scaled.
        image = font.render(text, colour)
        where = self.real_point(pos)
        self.surface.blit(image, image.get_rect(center=where) if center else image.get_rect(topleft=where))
