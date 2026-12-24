"""Pygame UI helpers for buttons and text labels.

These helpers know nothing about chess. ``main.py`` builds ``Button`` objects
each frame from the game state and uses the text helpers to draw labels that
always fit their space.
"""

from __future__ import annotations

from dataclasses import dataclass

import pygame

from canvas import Canvas, ScaledFont
from settings import (
    DISABLED,
    DISABLED_FILL,
    GOLD,
    INK,
    PANEL_CARD,
    PANEL_EDGE,
    STEPPER_SYMBOL_HALF,
    STEPPER_SYMBOL_THICKNESS,
    WHITE,
)


@dataclass
class Button:
    """Simple rectangular button used by setup and play screens.

    The ``key`` is the value the app receives when the button is clicked. That
    lets drawing code stay generic while ``main.py`` decides what each button
    actually does.

    Attributes:
        rect: Where the button sits, in layout pixels.
        text: The label; those in ``STEPPER_SYMBOLS`` are drawn as shapes instead.
        key: The action name ``main.py`` receives on a click.
        enabled: Disabled buttons are drawn muted and ignore clicks.
        accent: Fill colour while the mouse hovers over the button.
    """

    rect: pygame.Rect
    text: str
    key: str
    enabled: bool = True
    accent: tuple[int, int, int] = GOLD

    def contains(self, pos: tuple[int, int]) -> bool:
        """Return True when ``pos`` clicks this enabled button."""

        return self.enabled and self.rect.collidepoint(pos)

    def draw(self, canvas: Canvas, fonts: dict[str, ScaledFont], mouse: tuple[int, int]) -> None:
        """Render the button, including disabled and hover states.

        A disabled button is drawn darker than an idle one, with a muted
        border and label, so it reads as switched off rather than lit up.
        """

        hovered = self.contains(mouse)
        if not self.enabled:
            fill, border, color = DISABLED_FILL, DISABLED, DISABLED
        elif hovered:
            fill, border, color = self.accent, PANEL_EDGE, INK
        else:
            fill, border, color = PANEL_CARD, PANEL_EDGE, WHITE
        canvas.rect(fill, self.rect, border_radius=8)
        canvas.rect(border, self.rect, 2, border_radius=8)
        if self.text in STEPPER_SYMBOLS:
            draw_stepper_symbol(canvas, self.text, self.rect.center, color)
        else:
            draw_text(canvas, fonts["button"], self.text, self.rect.center, color, center=True)


# Button labels drawn as shapes by draw_stepper_symbol instead of as text.
STEPPER_SYMBOLS = frozenset({"-", "+", "<", ">", "|<", ">|"})


def button_row(x: int, y: int, widths: tuple[int, ...], height: int) -> list[pygame.Rect]:
    """Return a row of button rectangles with the given widths, starting at ``x``, 10 pixels apart."""

    rects = []
    for width in widths:
        rects.append(pygame.Rect(x, y, width, height))
        x += width + 10
    return rects


def draw_stepper_symbol(
    canvas: Canvas,
    symbol: str,
    center: tuple[int, int],
    color: tuple[int, int, int],
) -> None:
    """Draw a stepper's -, +, <, >, |< (to the start) or >| (to the end) as a shape centred on ``center``.

    Beginner note: a font glyph such as "+" sits wherever the font designer
    put it inside its line box, so centring the text box does not centre the
    symbol. Plain bars and triangles have no such offset, and their size
    does not depend on the installed font.
    """

    cx, cy = center
    half = STEPPER_SYMBOL_HALF
    thick = STEPPER_SYMBOL_THICKNESS
    if symbol in ("-", "+"):
        canvas.rect(color, pygame.Rect(cx - half, cy - thick // 2, 2 * half, thick))
    if symbol == "+":
        canvas.rect(color, pygame.Rect(cx - thick // 2, cy - half, thick, 2 * half))
    if symbol in ("|<", ">|"):
        # The bar at the end of the line; the triangle moves over to make room.
        side = 1 if symbol == ">|" else -1
        canvas.rect(color, pygame.Rect(cx + side * half - thick // 2, cy - half, thick, 2 * half))
        cx, symbol = cx - side * thick // 2, symbol.strip("|")
    if symbol in ("<", ">"):
        # A play-style triangle three quarters as wide as it is tall.
        reach = half * 3 // 4
        back, tip = (cx - reach, cx + reach - 1) if symbol == ">" else (cx + reach - 1, cx - reach)
        canvas.polygon(color, [(back, cy - half), (tip, cy), (back, cy + half - 1)])


def make_fonts(scale: float = 1.0) -> dict[str, ScaledFont]:
    """Create the small set of fonts used by the whole app, for a page drawn at ``scale``.

    Must be called after ``pygame.init()``. ``SysFont`` asks the operating
    system for Arial and silently falls back to another font when it is
    missing, which is why layout tests leave margin rather than assume exact
    text widths.
    """

    return {
        "huge": ScaledFont("arial", 58, bold=True, scale=scale),
        "title": ScaledFont("arial", 44, bold=True, scale=scale),
        "header": ScaledFont("arial", 28, bold=True, scale=scale),
        "body": ScaledFont("arial", 22, scale=scale),
        "small": ScaledFont("arial", 18, scale=scale),
        "tiny": ScaledFont("arial", 15, scale=scale),
        "button": ScaledFont("arial", 19, bold=True, scale=scale),
    }


def draw_text(
    canvas: Canvas,
    font: ScaledFont,
    text: str,
    pos: tuple[int, int] | tuple[float, float],
    color: tuple[int, int, int] = WHITE,
    *,
    center: bool = False,
) -> None:
    """Draw a single line of text: its top-left corner, or with ``center=True`` its centre, at ``pos``."""

    canvas.text(font, text, pos, color, center=center)


def draw_wrapped(
    canvas: Canvas,
    font: ScaledFont,
    text: str,
    rect: pygame.Rect,
    color: tuple[int, int, int] = WHITE,
    line_gap: int = 4,
) -> None:
    """Draw text inside ``rect`` using simple word wrapping.

    This helper is intentionally small and predictable. It is good enough for
    short UI prompts and avoids pulling in a larger text layout dependency.
    Lines that would spill below ``rect`` are not drawn.
    """

    y = rect.y
    for line in wrap_lines(font, text, rect.width):
        if y + font.get_height() > rect.bottom:
            break
        draw_text(canvas, font, line, (rect.x, y), color)
        y += font.get_height() + line_gap


def wrap_lines(font: ScaledFont, text: str, width: int) -> list[str]:
    """Split ``text`` into word-wrapped lines no wider than ``width`` pixels.

    A single word wider than ``width`` still gets its own line, because there
    is nowhere better to break it.
    """

    lines: list[str] = []
    current = ""
    for word in text.split():
        candidate = word if not current else f"{current} {word}"
        if font.size(candidate)[0] <= width:
            current = candidate
        else:
            # Once adding the next word would overflow, commit the line we
            # already know fits and start a fresh line with the new word.
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def ellipsize(font: ScaledFont, text: str, max_width: int) -> str:
    """Return ``text``, shortened with "..." if needed, so it renders within ``max_width``.

    Beginner note: characters have different widths ("W" is much wider than
    "i"), so cutting a string to a fixed number of characters cannot promise
    it fits. Measuring with ``font.size`` can.
    """

    if font.size(text)[0] <= max_width:
        return text
    ellipsis = "..."
    # Drop one character at a time until the shortened text plus "..." fits.
    while text and font.size(text + ellipsis)[0] > max_width:
        text = text[:-1]
    return text.rstrip() + ellipsis

