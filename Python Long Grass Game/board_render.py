"""The board: 28 spaces around the House, the tokens, the news and the long grass.

Where everything lies is decided by small functions such as ``space_rect``, so
the shell can test clicks against the very places that are drawn.
``BoardRenderer`` does the drawing. It never changes the game.

The empty board is drawn once and then copied, because it only changes with the
window's size. The seats and the grass are kept too, until somebody's seats or
files change.

All art is made of rectangles, circles, lines and polygons, so there are no
picture files to load. Everything goes through ``Canvas``, in page coordinates.

Beginner note: drawing works like painting in layers. What is drawn later
covers what was drawn before, so the order of the calls matters: first the
desk, then the board on it, and the tokens last.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Mapping, Sequence

import pygame

import hemicycle
from board_data import BLOCS, CORNERS, PARTIES, REGION_SEATS, SPACES, SPACES_PER_SIDE, TOTAL_SEATS, Space
from canvas import Canvas, ScaledFont
from game import LongGrassGame
from lettering import Color, Fonts, fit, text_on, wrap
from parliament import Holder
from settings import (
    BOARD_LEFT,
    BOARD_SIZE,
    BOARD_TOP,
    CELL_SIZE,
    CORNER_SIZE,
    DESK,
    DESK_GRAIN,
    EMPTY_SEAT,
    FOLDER,
    FOLDER_EDGE,
    GRASS,
    GRASS_DARK,
    GRASS_GROWTH,
    GRASS_HEIGHT,
    GRASS_LIGHT,
    HOUSE_BASE,
    HOUSE_INNER_RADIUS,
    HOUSE_OUTER_RADIUS,
    HOUSE_ROWS,
    INK,
    NEWS_HEIGHT,
    NEWS_TOP,
    NOTE_RULE,
    NOTE_SHEET,
    PAPER,
    PAPER_SHADE,
    SEAT_RADIUS,
    SHORT_GRASS,
    SOFT_INK,
    SPACE_COLORS,
    TAPE,
    VOTE_COLORS,
    WHITE,
)

# The whole board, the free area inside its ring of spaces, and the centre of the half-circle.
BOARD = pygame.Rect(BOARD_LEFT, BOARD_TOP, BOARD_SIZE, BOARD_SIZE)
MIDDLE = BOARD.inflate(-2 * CORNER_SIZE, -2 * CORNER_SIZE)
HOUSE_CENTRE = (MIDDLE.centerx, MIDDLE.top + HOUSE_BASE)
# The three lines in the middle of the House: the fonts to try, from large to
# small, and how far above the base of the half-circle each line stands.
HOUSE_TITLE: tuple[tuple[str, ...], int] = (("name", "label", "label_min", "tile_min"), 62)
HOUSE_TOTAL: tuple[tuple[str, ...], int] = (("number", "title"), 30)
HOUSE_CAPTION: tuple[tuple[str, ...], int] = (("label", "label_min"), 3)
# The dice stand beside the news.
DICE_SIZE = 52
DICE_RECTS = tuple(pygame.Rect(MIDDLE.right - 16 - DICE_SIZE, MIDDLE.top + NEWS_TOP + 6 + index * (DICE_SIZE + 6),
                               DICE_SIZE, DICE_SIZE) for index in (0, 1))
NEWS_RECT = pygame.Rect(MIDDLE.left + 16, MIDDLE.top + NEWS_TOP, MIDDLE.width - 32 - DICE_SIZE - 12, NEWS_HEIGHT)
GRASS_RECT = pygame.Rect(MIDDLE.left, MIDDLE.bottom - GRASS_HEIGHT, MIDDLE.width, GRASS_HEIGHT)
# The picture of the lawn reaches a little higher, for the files that stick out,
# but ends with the lawn.
LAWN_PICTURE = pygame.Rect(GRASS_RECT.left, GRASS_RECT.top - 30, GRASS_RECT.width, GRASS_RECT.height + 30)

# The grass on the pages without a board, including the files that stick out.
MEADOW_HEIGHT = 170

TOKEN_RADIUS = 11
# Tokens stand in a row along the bottom of a space, this far apart.
TOKEN_STEP = 23
TOKEN_STRIP = 28

# Pips of a die on a grid of three by three, by its value.
PIPS = {
    1: ((0, 0),),
    2: ((-1, -1), (1, 1)),
    3: ((-1, -1), (0, 0), (1, 1)),
    4: ((-1, -1), (1, -1), (-1, 1), (1, 1)),
    5: ((-1, -1), (1, -1), (0, 0), (-1, 1), (1, 1)),
    6: ((-1, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (1, 1)),
}


# --------------------------------------------------------------------------
# Where things are
# --------------------------------------------------------------------------
def space_rect(position: int) -> pygame.Rect:
    """Return the area of a space. Parliament is the top left corner and play runs clockwise.

    Beginner note: ``divmod(position, 7)`` gives the side of the board (0 is
    the top, 1 the right, 2 the bottom and 3 the left) and the step along that
    side. Step 0 is the corner, which is larger than the other spaces.
    """

    side, step = divmod(position, SPACES_PER_SIDE)
    length = CELL_SIZE if step else CORNER_SIZE
    # How far the space is from where its side begins. The bottom and the left
    # side run backwards, so for them the same distance is measured from the
    # other end.
    along = CORNER_SIZE + CELL_SIZE * (step - 1) if step else 0
    far = BOARD_SIZE - CORNER_SIZE
    back = BOARD_SIZE - along - length
    # The top left corner of the space, for each of the four sides. ``[side]`` picks one.
    corner = ((along, 0), (far, along), (back, far), (0, back))[side]
    size = (length, CORNER_SIZE) if side % 2 == 0 else (CORNER_SIZE, length)
    return pygame.Rect(corner, size).move(BOARD.topleft)


def space_at(pos: tuple[int, int]) -> int | None:
    """Return the space under a point of the page, or None if there is none."""

    return next((space.position for space in SPACES if space_rect(space.position).collidepoint(pos)), None)


def token_center(position: int, seat: int) -> tuple[float, float]:
    """Return where a player's token stands on a space, so that four fit side by side.

    ``seat - 1.5`` is -1.5, -0.5, 0.5 and 1.5 for the four seats, which spreads
    the row evenly around the middle of the space.
    """

    rect = space_rect(position)
    return rect.centerx + (seat - 1.5) * TOKEN_STEP, rect.bottom - TOKEN_STRIP / 2


def house_font(fonts: Fonts, keys: Sequence[str], text: str, above: float) -> ScaledFont:
    """Return the first of these fonts in which a line fits between the innermost seats, or else the last one.

    The middle of the line is ``above`` pixels above the base of the
    half-circle. The seats curve inwards, so the upper corners of the line are
    what touches them first.
    """

    def fits(font: ScaledFont) -> bool:
        """True if the upper corners keep clear of the seats."""

        width, height = font.size(text)
        return math.hypot(width / 2, above + height / 2) <= HOUSE_INNER_RADIUS - SEAT_RADIUS

    return next((fonts[key] for key in keys if fits(fonts[key])), fonts[keys[-1]])


def grass_height(severities: Sequence[int]) -> int:
    """Return how high the grass has grown over files of these severities, up to a limit."""

    return min(GRASS_HEIGHT, SHORT_GRASS + GRASS_GROWTH * sum(severities))


def file_rects(severities: Sequence[int]) -> list[pygame.Rect]:
    """Return where the buried files stick out of the grass. A worse file sticks out further.

    They are spread evenly over the lawn, except for its right end, where the
    sign stands.
    """

    ground = GRASS_RECT.bottom - grass_height(severities) + 24
    room = (GRASS_RECT.width - 190) / max(1, len(severities))
    tops = [ground - 6 * severity for severity in severities]
    return [pygame.Rect(round(GRASS_RECT.left + 30 + room * (index + 0.5) - 23), top, 46,
                        min(60, GRASS_RECT.bottom - top)) for index, top in enumerate(tops)]


def holder_color(game: LongGrassGame, holder: Holder) -> Color:
    """Return the colour of a player's party or of a bloc."""

    return BLOCS[holder].color if isinstance(holder, str) else PARTIES[game.players[holder].party].color


# --------------------------------------------------------------------------
# Icons: one small drawing for each kind of space, about 24 units wide
# --------------------------------------------------------------------------
# Each icon is drawn on a little grid of its own, with (0, 0) in the middle and
# about 12 units to each side. The pen turns those units into page pixels, so
# an icon can have any size.
class _Pen:
    """Draws an icon around a centre; one unit is a 24th of the icon's size."""

    def __init__(self, canvas: Canvas, centre: tuple[float, float], size: float, ground: Color) -> None:
        """Remember where to draw. ``ground`` is the colour behind the white icon."""

        self.canvas = canvas
        self.centre = centre
        self.unit = size / 24
        self.ground = ground

    def _at(self, x: float, y: float) -> tuple[float, float]:
        """Turn icon units into a point of the page."""

        return self.centre[0] + x * self.unit, self.centre[1] + y * self.unit

    def shape(self, *points: tuple[float, float], color: Color = WHITE) -> None:
        """Fill a polygon."""

        self.canvas.polygon(color, [self._at(*point) for point in points])

    def box(self, x: float, y: float, width: float, height: float, color: Color = WHITE) -> None:
        """Fill a rectangle."""

        self.shape((x, y), (x + width, y), (x + width, y + height), (x, y + height), color=color)

    def stroke(self, start: tuple[float, float], end: tuple[float, float], width: float = 2) -> None:
        """Draw a line."""

        self.canvas.line(WHITE, self._at(*start), self._at(*end), max(1, round(width * self.unit)))

    def disc(self, x: float, y: float, radius: float, ring: float = 0, color: Color = WHITE) -> None:
        """Draw a disc, or a ring of some thickness."""

        self.canvas.smooth_circle(color, self._at(x, y), radius * self.unit, round(ring * self.unit) if ring else 0)


def _icon_parliament(pen: _Pen) -> None:
    """A round building behind its columns."""

    pen.shape((-5, -7), (0, -11), (5, -7))
    pen.box(-11, -7, 22, 3)
    for x in (-10, -5.5, -1, 3.5, 8):
        pen.box(x, -4, 2, 10)
    pen.box(-11, 6, 22, 3)


def _icon_rally(pen: _Pen) -> None:
    """A megaphone."""

    pen.shape((-10, -3), (-4, -4), (5, -9), (5, 7), (-4, 2), (-10, 1))
    pen.shape((-7, 3), (-4, 3), (-2, 9), (-5, 9))
    pen.stroke((8, -5), (11, -7))
    pen.stroke((8, -1), (12, -1))
    pen.stroke((8, 3), (11, 5))


def _icon_headline(pen: _Pen) -> None:
    """A front page."""

    pen.box(-9, -10, 18, 20)
    pen.box(-6, -7, 12, 4, pen.ground)
    pen.box(-6, 0, 5, 7, pen.ground)
    for y in (0, 3, 6):
        pen.box(1, y, 5, 1.4, pen.ground)


def _icon_lobby(pen: _Pen) -> None:
    """A briefcase."""

    pen.box(-4, -9, 8, 5)
    pen.box(-2, -7, 4, 3, pen.ground)
    pen.box(-11, -5, 22, 14)
    pen.box(-11, 1, 22, 1.5, pen.ground)
    pen.box(-2, 0, 4, 4)


def _icon_scandal(pen: _Pen) -> None:
    """A file tied with tape."""

    pen.box(-10, -8, 9, 4)
    pen.box(-10, -5, 20, 14)
    pen.box(-1.2, -5, 2.4, 14, pen.ground)
    pen.box(-10, 1, 20, 2, pen.ground)


def _icon_debate(pen: _Pen) -> None:
    """A microphone."""

    pen.box(-3.5, -8, 7, 9)
    pen.disc(0, -8, 3.5)
    pen.disc(0, 1, 3.5)
    pen.stroke((-7, -1), (-7, 2))
    pen.stroke((7, -1), (7, 2))
    pen.stroke((-7, 2), (0, 7))
    pen.stroke((7, 2), (0, 7))
    pen.stroke((0, 6), (0, 10))
    pen.stroke((-5, 10), (5, 10))


def _icon_session(pen: _Pen) -> None:
    """The bell that calls members to a vote."""

    pen.disc(0, -8, 2.5)
    pen.shape((-9, 6), (-6, 1), (-5, -5), (-2, -8), (2, -8), (5, -5), (6, 1), (9, 6))
    pen.disc(0, 8, 2.5)


def _icon_inquiry(pen: _Pen) -> None:
    """A magnifying glass."""

    pen.disc(-2, -2, 8, ring=3)
    pen.stroke((4, 4), (10, 10), 4)


def _icon_long_grass(pen: _Pen) -> None:
    """A tuft."""

    for base, tip, height in ((-9, -11, 9), (-6, -7, 15), (-3, -1, 20), (0, 3, 14), (3, 8, 18), (6, 11, 11)):
        pen.shape((base, 10), (base + 3.4, 10), (tip + 1, 10 - height))


def _icon_resort(pen: _Pen) -> None:
    """A palm tree by the water."""

    pen.shape((-1, 7), (2, 7), (1, -4), (-1, -4))
    for tip in ((-11, -3), (-8, -9), (0, -12), (8, -9), (11, -3)):
        pen.shape((-1, -5), (tip[0], tip[1]), (1.5, -2.5))
    pen.box(-10, 7, 20, 2.4)


def _icon_commission(pen: _Pen) -> None:
    """A voter's finger with its mark of ink."""

    pen.disc(0, -6, 4.5)
    pen.box(-4.5, -6, 9, 16)
    pen.disc(0, -6, 2.6, color=pen.ground)
    pen.box(-1.2, -4, 2.4, 6, pen.ground)


# Which function draws the icon of which kind of space.
ICONS: dict[str, Callable[[_Pen], None]] = {
    "parliament": _icon_parliament,
    "rally": _icon_rally,
    "headline": _icon_headline,
    "lobby": _icon_lobby,
    "scandal": _icon_scandal,
    "debate": _icon_debate,
    "session": _icon_session,
    "inquiry": _icon_inquiry,
    "long_grass": _icon_long_grass,
    "resort": _icon_resort,
    "commission": _icon_commission,
}


def draw_icon(canvas: Canvas, kind: str, centre: tuple[float, float], size: int) -> None:
    """Draw the icon of a kind of space, white on its own colour."""

    ground = SPACE_COLORS[kind]
    square = pygame.Rect(0, 0, size, size)
    square.center = (round(centre[0]), round(centre[1]))
    canvas.rect(ground, square, border_radius=6)
    # Leave a margin around the drawing: it fills three quarters of its square.
    ICONS[kind](_Pen(canvas, square.center, size * 0.76, ground))


def draw_die(canvas: Canvas, rect: pygame.Rect, value: int) -> None:
    """Draw one die. ``PIPS`` says which of the nine places have a dot for each value."""

    canvas.rect(PAPER, rect, border_radius=9)
    canvas.rect(INK, rect, 2, border_radius=9)
    step = rect.width * 0.27
    for x, y in PIPS.get(value, ()):
        canvas.smooth_circle(INK, (rect.centerx + x * step, rect.centery + y * step), rect.width * 0.095)


def draw_blades(canvas: Canvas, area: pygame.Rect, blades: random.Random, height: float,
                shades: Sequence[Color]) -> None:
    """Draw one layer of grass along the bottom of ``area``.

    ``blades`` is a random generator that decides how each blade leans. Whoever
    calls this gives it a fixed seed, so the same lawn looks the same every
    time it is drawn.
    """

    x = area.left - 2.0
    while x < area.right:
        tall = height * blades.uniform(0.6, 1.0)
        # The tip leans to one side, but never out of the area.
        tip = min(area.right - 1.0, max(area.left + 1.0, x + blades.uniform(-0.16, 0.16) * tall))
        # A blade is a thin triangle: two points on the ground and one in the air.
        canvas.polygon(blades.choice(shades), ((x, area.bottom), (x + 5, area.bottom), (tip + 1, area.bottom - tall)))
        x += blades.uniform(1.6, 3.4)


def draw_file(canvas: Canvas, rect: pygame.Rect, color: Color, tilt: float) -> None:
    """Draw a file tied with red tape, leaning a little. The tab has its owner's colour.

    ``tilt`` pushes the top corners sideways, and lifts one side a little.
    """

    corners = (rect.topleft, rect.topright, rect.bottomright, rect.bottomleft)
    leaning = [(x + (tilt if y == rect.top else 0), y + (tilt / 3 if x == rect.left else -tilt / 3))
               for x, y in corners]
    left, top = leaning[0]
    tab = ((left + 3, top - 7), (left + 22, top - 7), (left + 24, top + 2), (left + 1, top + 2))
    for shape, paint in ((tab, color), (leaning, FOLDER)):
        canvas.polygon(paint, shape)
        canvas.polygon(INK, shape, 1)
    canvas.line(TAPE, (rect.centerx + tilt * 0.8, rect.top + 1), (rect.centerx, rect.bottom), 3)


def draw_sign(canvas: Canvas, fonts: Fonts, foot: tuple[int, int], lines: Sequence[str]) -> None:
    """Put a little sign on a lawn, with its post standing at ``foot``."""

    board = pygame.Rect(foot[0] - 54, foot[1] - 84, 108, 42)
    canvas.rect(SOFT_INK, pygame.Rect(foot[0] - 3, board.top, 6, 84))
    canvas.rect(PAPER, board, border_radius=3)
    canvas.rect(INK, board, 1, border_radius=3)
    for index, line in enumerate(lines):
        canvas.text(fit(fonts, ("label_min", "tile_min"), line, board.width - 6), line,
                    (board.centerx, board.top + 12 + index * 17), INK, center=True)


# --------------------------------------------------------------------------
# Text on spaces
# --------------------------------------------------------------------------
def icon_rect(space: Space) -> pygame.Rect:
    """Return the square for a space's icon, near the top of the space. Corners have a larger one."""

    rect = space_rect(space.position)
    size = 40 if space.position in CORNERS else 30
    square = pygame.Rect(0, rect.top + (8 if rect.height > CELL_SIZE else 5), size, size)
    square.centerx = rect.centerx
    return square


def space_label(fonts: Fonts, space: Space) -> list[tuple[ScaledFont, str, Color]]:
    """Return the lines of text on a space as (font, text, colour).

    That is its name and, on a rally, how many seats the region has, if there
    is room. The largest font in which the name takes at most two lines is
    used.
    """

    rect = space_rect(space.position)
    width = rect.width - 8
    for key in ("tile", "tile_mid", "tile_min"):
        font = fonts[key]
        lines = wrap(font, space.name, width)
        if len(lines) <= 2 and all(font.size(line)[0] <= width for line in lines):
            break
    label = [(font, line, INK) for line in lines]
    small = fonts["tile_min"]
    # What is left between the icon and the strip where the tokens stand.
    room = rect.bottom - TOKEN_STRIP - icon_rect(space).bottom
    if space.region is not None and font.get_height() * len(lines) + small.get_height() <= room:
        label.append((small, f"{REGION_SEATS[space.region]} seats", SOFT_INK))
    return label


class BoardRenderer:
    """Draws everything inside the board for one window size.

    ``desk`` is the empty desk, for the screens without a board, and ``base``
    the desk with the empty board on it. The shell makes a new renderer
    whenever the window's size changes, so what is kept here always has the
    right scale.

    Three more pictures are kept as pairs: what they show, and the picture
    itself. They are drawn again only when what they should show has changed.

    Beginner note: keeping a result to use it again is called *caching*. The
    House is made of 1086 circles. Drawing them once and copying the picture 60
    times a second is far cheaper than drawing them 60 times.
    """

    def __init__(self, canvas: Canvas, fonts: Fonts) -> None:
        """Draw the empty board once, on a picture of the whole window."""

        self.fonts = fonts
        self.desk = pygame.Surface(canvas.surface.get_size())
        self._draw_desk(Canvas(self.desk, canvas.scale, canvas.offset))
        self.base = self.desk.copy()
        self._draw_ring(Canvas(self.base, canvas.scale, canvas.offset))
        # Where the 543 seats are on the page.
        self.seats = [(HOUSE_CENTRE[0] + x, HOUSE_CENTRE[1] + y) for x, y in hemicycle.seat_plan(
            TOTAL_SEATS, HOUSE_INNER_RADIUS, HOUSE_OUTER_RADIUS, HOUSE_ROWS)]
        self._house: tuple[object, pygame.Surface] | None = None
        self._lawn: tuple[object, pygame.Surface] | None = None
        self._meadow: tuple[object, pygame.Surface] | None = None

    # ------------------------------------------------------------------
    # The empty board
    # ------------------------------------------------------------------
    def _draw_desk(self, canvas: Canvas) -> None:
        """Draw the teak desk, right to the edges of the screen."""

        canvas.fill(DESK)
        area = canvas.visible_area()
        # Many faint lines make the grain of the wood. The seed keeps them in place.
        grain = random.Random(3)
        for _ in range(area.height // 7):
            y = grain.uniform(area.top, area.bottom)
            left = grain.uniform(area.left - 200, area.right)
            canvas.line(DESK_GRAIN, (left, y), (left + grain.uniform(120, 700), y + grain.uniform(-3, 3)), 1)

    def _draw_ring(self, canvas: Canvas) -> None:
        """Draw the folder the board lies on, the spaces and the note sheet in the middle."""

        canvas.rect(FOLDER_EDGE, BOARD.inflate(12, 12), border_radius=10)
        canvas.rect(NOTE_SHEET, MIDDLE)
        # The faint rules of a government note sheet.
        for y in range(MIDDLE.top + 26, MIDDLE.bottom, 26):
            canvas.line(NOTE_RULE, (MIDDLE.left, y), (MIDDLE.right, y), 1)
        for space in SPACES:
            self._draw_space(canvas, space)

    def _draw_space(self, canvas: Canvas, space: Space) -> None:
        """Draw one space: paper, icon and name, with room for the tokens below."""

        rect = space_rect(space.position)
        canvas.rect(FOLDER if space.position in CORNERS else PAPER, rect)
        canvas.rect(FOLDER_EDGE, rect, 1)
        icon = icon_rect(space)
        draw_icon(canvas, space.kind, icon.center, icon.width)
        label = space_label(self.fonts, space)
        height = sum(font.get_height() for font, _line, _color in label)
        # Centre the lines of text between the icon and the tokens.
        y = icon.bottom + (rect.bottom - TOKEN_STRIP - icon.bottom - height) / 2
        for font, line, color in label:
            canvas.text(font, line, (rect.centerx, y + font.get_height() / 2), color, center=True)
            y += font.get_height()

    # ------------------------------------------------------------------
    # The House
    # ------------------------------------------------------------------
    def draw_house(self, canvas: Canvas, colors: Sequence[Color | None], title: str, total: str, caption: str) -> None:
        """Draw 543 seats in these colours (None is an empty seat), with a few words in the middle.

        ``title``, ``total`` and ``caption`` stand below each other inside the
        half-circle, for example "BJP governs", "290" and "272 needed".
        """

        key = tuple(colors)
        # Only draw the seats again if a colour has changed.
        if self._house is None or self._house[0] != key:
            area = pygame.Rect(0, 0, 2 * HOUSE_OUTER_RADIUS + 20, HOUSE_OUTER_RADIUS + 20)
            area.midbottom = (HOUSE_CENTRE[0], HOUSE_CENTRE[1] + 10)
            real = canvas.real_rect(area)
            # Beginner note: ``SRCALPHA`` makes a picture that starts out fully
            # transparent, so the note sheet shows between the seats. The
            # second canvas draws on that picture with the same page
            # coordinates as always.
            picture = pygame.Surface(real.size, pygame.SRCALPHA)
            page = Canvas(picture, canvas.scale, (canvas.offset[0] - real.x, canvas.offset[1] - real.y))
            for seat, color in zip(self.seats, colors, strict=True):
                # A dark circle with a slightly smaller coloured one on top makes a rim.
                page.smooth_circle(INK if color else SOFT_INK, seat, SEAT_RADIUS + 0.6)
                page.smooth_circle(color or EMPTY_SEAT, seat, SEAT_RADIUS - 0.5)
            self._house = (key, picture)
        corner = (HOUSE_CENTRE[0] - HOUSE_OUTER_RADIUS - 10, HOUSE_CENTRE[1] - HOUSE_OUTER_RADIUS - 10)
        canvas.picture(self._house[1], corner)
        # The middle seat is the 272nd: whoever fills the left half governs.
        x, top = HOUSE_CENTRE[0], HOUSE_CENTRE[1] - HOUSE_OUTER_RADIUS
        canvas.polygon(TAPE, ((x - 6, top - 14), (x + 6, top - 14), (x, top - 7)))

        for text, (keys, above), color in ((title, HOUSE_TITLE, INK), (total, HOUSE_TOTAL, INK),
                                           (caption, HOUSE_CAPTION, SOFT_INK)):
            canvas.text(house_font(self.fonts, keys, text, above), text, (x, HOUSE_CENTRE[1] - above), color,
                        center=True)

    # ------------------------------------------------------------------
    # The long grass
    # ------------------------------------------------------------------
    def draw_grass(self, canvas: Canvas, files: Sequence[tuple[Color, int]]) -> None:
        """Draw the lawn at the bottom. ``files`` are the buried ones: their owner's colour and severity.

        The picture is a little taller than the lawn, because files stick out
        of it.
        """

        key = tuple(files)
        if self._lawn is None or self._lawn[0] != key:
            real = canvas.real_rect(LAWN_PICTURE)
            picture = pygame.Surface(real.size, pygame.SRCALPHA)
            page = Canvas(picture, canvas.scale, (canvas.offset[0] - real.x, canvas.offset[1] - real.y))
            self._grow_lawn(page, files)
            self._lawn = (key, picture)
        canvas.picture(self._lawn[1], LAWN_PICTURE.topleft)

    def _grow_lawn(self, canvas: Canvas, files: Sequence[tuple[Color, int]]) -> None:
        """Draw blades behind the files, the files, and more blades in front of them."""

        severities = [severity for _color, severity in files]
        height = grass_height(severities)
        blades = random.Random(8)
        draw_blades(canvas, GRASS_RECT, blades, height, (GRASS_DARK, GRASS_DARK, GRASS))
        for (color, _severity), rect in zip(files, file_rects(severities), strict=True):
            draw_file(canvas, rect, color, blades.uniform(-5, 5))
        draw_blades(canvas, GRASS_RECT, blades, height * 0.82, (GRASS, GRASS_LIGHT, GRASS, GRASS_DARK))

    def draw_meadow(self, canvas: Canvas, colors: Sequence[Color]) -> None:
        """Draw grass along the whole bottom of the screen, with a file in it for each of these colours.

        This is the lawn of the pages without a board. It reaches both edges of
        a wide screen, beyond the page itself.
        """

        # A strip along the bottom of whatever the window shows, which may be wider than the page.
        area = canvas.visible_area()
        area = pygame.Rect(area.left, area.bottom - MEADOW_HEIGHT, area.width, MEADOW_HEIGHT)
        key = tuple(colors)
        if self._meadow is None or self._meadow[0] != key:
            real = canvas.real_rect(area)
            picture = pygame.Surface(real.size, pygame.SRCALPHA)
            page = Canvas(picture, canvas.scale, (canvas.offset[0] - real.x, canvas.offset[1] - real.y))
            blades = random.Random(5)
            draw_blades(page, area, blades, 150, (GRASS_DARK, GRASS_DARK, GRASS))
            # Spread the files over the page, each at one of three heights.
            step = 928 / max(4, len(colors))
            for number, color in enumerate(colors):
                rect = pygame.Rect(round(150 + number * step), area.bottom - 148 + number % 3 * 16, 62, 84)
                draw_file(page, rect, color, blades.uniform(-6, 6))
            draw_blades(page, area, blades, 122, (GRASS, GRASS_LIGHT, GRASS, GRASS_DARK))
            self._meadow = (key, picture)
        canvas.picture(self._meadow[1], area.topleft)

    def draw_sign(self, canvas: Canvas, buried: int) -> None:
        """Say what is hidden in the grass, as openly as a government would."""

        lines = ("Keep off", "the grass") if not buried else ("Nothing here.", f"{buried} file{'s' * (buried > 1)}")
        draw_sign(canvas, self.fonts, (GRASS_RECT.right - 72, GRASS_RECT.bottom), lines)

    # ------------------------------------------------------------------
    # Tokens, dice and highlights
    # ------------------------------------------------------------------
    def draw_tokens(self, canvas: Canvas, game: LongGrassGame, places: Mapping[int, tuple[float, float]]) -> None:
        """Draw the four tokens at ``places``, as {seat: centre}. The PM's wears a garland."""

        # The token of whoever is moving is drawn last, so it lies on top.
        for player in sorted(game.players, key=lambda player: player.index == game.current):
            party = PARTIES[player.party]
            centre = places[player.index]
            if game.government is not None and game.government.pm == player.index:
                # Twelve marigolds in a circle. ``tau`` is a full turn, so each
                # stands a twelfth of a turn further on.
                for petal in range(12):
                    angle = petal * math.tau / 12
                    canvas.smooth_circle((236, 158, 24), (centre[0] + math.cos(angle) * (TOKEN_RADIUS + 1),
                                                          centre[1] + math.sin(angle) * (TOKEN_RADIUS + 1)), 3)
            canvas.smooth_circle(INK, centre, TOKEN_RADIUS + 0.6)
            canvas.smooth_circle(party.color, centre, TOKEN_RADIUS - 0.6)
            canvas.smooth_circle(party.accent, centre, TOKEN_RADIUS - 0.6, 2)
            canvas.text(self.fonts["token"], party.short[:2].upper(), centre, text_on(party.color), center=True)

    def draw_landing(self, canvas: Canvas, position: int, die: int) -> None:
        """Mark a space the player could move to, with the die that leads there."""

        rect = space_rect(position)
        canvas.rect(TAPE, rect, 4)
        badge = (rect.right - 13, rect.top + 13)
        canvas.smooth_circle(TAPE, badge, 11)
        canvas.text(self.fonts["label"], str(die), badge, WHITE, center=True)

    def draw_news(self, canvas: Canvas, kind: str, title: str, lines: Sequence[str]) -> None:
        """Draw the latest headline on a slip of paper beside the dice.

        ``kind`` picks the icon, and ``lines`` is the text, already broken into
        lines.
        """

        canvas.rect(PAPER_SHADE, NEWS_RECT.move(3, 3))
        canvas.rect(PAPER, NEWS_RECT)
        canvas.rect(FOLDER_EDGE, NEWS_RECT, 1)
        draw_icon(canvas, kind, (NEWS_RECT.left + 32, NEWS_RECT.top + 32), 40)
        font = self.fonts["head"]
        top = NEWS_RECT.top + 12
        for line in wrap(font, title, NEWS_RECT.width - 78)[:2]:
            canvas.text(font, line, (NEWS_RECT.left + 64, top), INK)
            top += font.get_height()
        for line in lines:
            canvas.text(self.fonts["text"], line, (NEWS_RECT.left + 64, top + 4), SOFT_INK)
            top += self.fonts["text"].get_height()


def vote_colors(votes: Mapping[Holder, str], order: Sequence[Holder],
                house: Mapping[Holder, int]) -> list[Color | None]:
    """Return every seat's colour in a vote, in the order in which the holders sit.

    Those who have not voted yet have empty seats.
    """

    return [VOTE_COLORS[votes[holder]] if holder in votes else None for holder in order for _ in range(house[holder])]
