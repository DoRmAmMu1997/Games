"""Fonts, and the art of making text fit.

Two typefaces do all the work: a plain newspaper sans for names, numbers and
buttons, and a serif for everything that is read as a sentence.

Never assume how wide a text is. The same font name is a different typeface on
each system, so every line is measured with the font it is drawn in. The
helpers below give three answers to a text that is too wide: ``wrap`` breaks it
into lines, ``fit`` picks a smaller font, and ``shorten`` cuts it off.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from canvas import ScaledFont
from settings import INK, WHITE

# Names for two types used below: a colour, and the loaded fonts by their role.
Color = tuple[int, int, int]
Fonts = Mapping[str, ScaledFont]

# The first of these names that the system knows is used.
HEADLINE_FACE = "franklingothicmedium,arial"
READING_FACE = "georgia,dejavuserif,arial"
# Every font of the game by its role, as (typeface, size in page pixels). A
# name that ends in "_min" or "_mid" is a smaller version for text that would
# not fit.
FONT_SIZES = {
    "cover": (HEADLINE_FACE, 68),
    "number": (HEADLINE_FACE, 40),
    "title": (HEADLINE_FACE, 28),
    "head": (HEADLINE_FACE, 22),
    "name": (HEADLINE_FACE, 19),
    "label": (HEADLINE_FACE, 15),
    "tile": (HEADLINE_FACE, 14),
    "label_min": (HEADLINE_FACE, 13),
    "tile_mid": (HEADLINE_FACE, 13),
    "tile_min": (HEADLINE_FACE, 11),
    "token": (HEADLINE_FACE, 11),
    "quote": (READING_FACE, 18),
    "text": (READING_FACE, 15),
    "text_min": (READING_FACE, 13),
}


def make_fonts(scale: float = 1.0) -> dict[str, ScaledFont]:
    """Load every font at its real size, as {role: font}.

    ``scale`` is how many real pixels one page pixel has. Letters that are
    drawn at their final size stay sharp, so this is called again whenever the
    window's scale changes.
    """

    return {key: ScaledFont(face, size, scale=scale) for key, (face, size) in FONT_SIZES.items()}


def wrap(font: ScaledFont, text: str, width: float) -> list[str]:
    """Break text into lines no wider than ``width``. A single longer word gets a line to itself.

    It adds one word after the other to the last line, and starts a new line
    with the first word that no longer fits.
    """

    lines: list[str] = []
    for word in text.split():
        longer = f"{lines[-1]} {word}" if lines else word
        if lines and font.size(longer)[0] <= width:
            lines[-1] = longer
        else:
            lines.append(word)
    return lines


def fit(fonts: Fonts, keys: Sequence[str], text: str, width: float) -> ScaledFont:
    """Return the first font in which the text is no wider than ``width``, or else the last one.

    ``keys`` names the fonts to try, from the one that looks best to the
    smallest that is still readable.
    """

    return next((fonts[key] for key in keys if fonts[key].size(text)[0] <= width), fonts[keys[-1]])


def shorten(font: ScaledFont, text: str, width: float) -> str:
    """Return the text, cut off with "..." if it is wider than ``width``."""

    if font.size(text)[0] <= width:
        return text
    # Take away one letter at a time until the rest fits together with the dots.
    while text and font.size(text + "...")[0] > width:
        text = text[:-1]
    return text.rstrip() + "..."


def text_on(ground: Color) -> Color:
    """Return dark or white ink, whichever is easier to read on this colour.

    Beginner note: our eyes find green much brighter than blue, so a plain
    average of red, green and blue would misjudge a colour. The three weights
    imitate the eye; they add up to 1, so the result runs from 0 to 255 too.
    """

    red, green, blue = ground
    return INK if 0.30 * red + 0.59 * green + 0.11 * blue > 150 else WHITE
