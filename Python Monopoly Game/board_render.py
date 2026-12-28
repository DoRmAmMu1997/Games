"""Procedural drawing of the Monopoly board, tokens and buildings.

Nothing here decides rules -- it only turns the engine's state into pixels.
The static parts of the board (tile faces, colour bands, names, prices) are
drawn once and kept as a picture; only the changing parts (ownership marks,
houses, tokens) are redrawn every frame.
"""

from __future__ import annotations

import pygame

from canvas import Canvas, ScaledFont
from settings import (
    BOARD_FACE,
    BOARD_MARGIN,
    BOARD_SIZE,
    CORNER_SIZE,
    GROUP_COLORS,
    HIGHLIGHT,
    HOTEL_COLOR,
    HOUSE_COLOR,
    INK,
    RAIL_COLOR,
    TAX_COLOR,
    TILE_FACE,
    TILE_LABEL_INSET,
    TOKEN_COLORS,
    TOKEN_GAP,
    TOKEN_RADIUS,
    UTILITY_COLOR,
    WHITE,
)

# Pre-computed board geometry (the board never moves or resizes).
_C = round(CORNER_SIZE)
_OX = BOARD_MARGIN
_OY = BOARD_MARGIN
_RIGHT = _OX + BOARD_SIZE
_BOTTOM = _OY + BOARD_SIZE
_BAND = 26                                  # colour-band thickness in pixels
_EDGE_SPAN = BOARD_SIZE - 2 * _C
_LABEL_BAND_GAP = 2                         # pixels between the band and the label
# Label fonts, largest first. A name whose words do not fit at one size
# drops to the next; only at the smallest is a word broken with a hyphen.
_LABEL_FONTS = ("tile", "tile_mid", "tile_min")
# Where each of the 9 edge tiles starts along a side. Rounding these running
# totals (instead of rounding one tile width and adding it up) makes the
# tiles fill the side exactly, with no gap or overlap at the far corner.
_OFFSETS = [round(_EDGE_SPAN * k / 9) for k in range(10)]   # 9 edge tiles


# The board's centre pixel: the diagonal MONOPOLY title is centred here.
BOARD_CENTER = _OX + BOARD_SIZE // 2


def inner_rect() -> pygame.Rect:
    """The empty middle of the board, inside the ring of tiles."""
    return pygame.Rect(_OX + _C, _OY + _C, BOARD_SIZE - 2 * _C, BOARD_SIZE - 2 * _C)


def space_rect(position: int) -> pygame.Rect:
    """Return the screen rectangle of one of the 40 board spaces.

    Positions count clockwise from GO in the bottom-right corner: along the
    bottom edge to Jail (10, bottom-left), up the left edge to Free Parking
    (20, top-left), along the top to Go To Jail (30, top-right), then down
    the right edge back towards GO. The four corners are big squares; each
    edge between them holds nine narrower tiles, whose depth (the side
    facing out of the board) equals the corner size.
    """
    if position == 0:
        return pygame.Rect(_RIGHT - _C, _BOTTOM - _C, _C, _C)
    if position == 10:
        return pygame.Rect(_OX, _BOTTOM - _C, _C, _C)
    if position == 20:
        return pygame.Rect(_OX, _OY, _C, _C)
    if position == 30:
        return pygame.Rect(_RIGHT - _C, _OY, _C, _C)
    if 1 <= position <= 9:                       # bottom edge, right to left
        j = 9 - position
        x0, x1 = _OX + _C + _OFFSETS[j], _OX + _C + _OFFSETS[j + 1]
        return pygame.Rect(x0, _BOTTOM - _C, x1 - x0, _C)
    if 11 <= position <= 19:                     # left edge, bottom to top
        j = 19 - position
        y0, y1 = _OY + _C + _OFFSETS[j], _OY + _C + _OFFSETS[j + 1]
        return pygame.Rect(_OX, y0, _C, y1 - y0)
    if 21 <= position <= 29:                     # top edge, left to right
        j = position - 21
        x0, x1 = _OX + _C + _OFFSETS[j], _OX + _C + _OFFSETS[j + 1]
        return pygame.Rect(x0, _OY, x1 - x0, _C)
    j = position - 31                            # right edge, top to bottom
    y0, y1 = _OY + _C + _OFFSETS[j], _OY + _C + _OFFSETS[j + 1]
    return pygame.Rect(_RIGHT - _C, y0, _C, y1 - y0)


def _edge_of(position: int) -> str:
    """Which side of the board a space sits on: bottom/left/top/right."""
    if position == 0 or 1 <= position <= 9:
        return "bottom"
    if position == 10 or 11 <= position <= 19:
        return "left"
    if position == 20 or 21 <= position <= 29:
        return "top"
    return "right"


def token_center(position: int, slot: int) -> tuple[int, int]:
    """Return where to draw player token `slot` (0-3) on a space.

    Up to four tokens share a space. Each has its own place in a 2x2 grid
    around the tile's centre, one token width plus TOKEN_GAP apart, so
    tokens on the same tile never overlap -- even on the narrow edge tiles.
    """
    rect = space_rect(position)
    col, row = slot % 2, slot // 2
    half_step = TOKEN_RADIUS + TOKEN_GAP // 2
    return (rect.centerx + (2 * col - 1) * half_step,
            rect.centery + (2 * row - 1) * half_step)


class BoardRenderer:
    """Draws the board. Builds the static layer once, then reuses it.

    Drawing 40 tiles with their wrapped, rotated labels every frame would be
    slow, and those never change during a game. So `draw_base` draws them once
    and keeps the picture in `_base`. Each frame `draw` copies that picture to
    the screen, then adds what does change: ownership borders, mortgage
    shading, highlight rings, buildings and tokens.

    Beginner note:
    - A pygame `Surface` is an image in memory. Drawing something once,
      keeping it, and then "blitting" (copying) it to the window is a
      standard way to avoid redoing expensive drawing.
    """

    def __init__(self, board: list):
        """Remember the themed `board` (40 spaces); the picture is drawn later.

        The cached picture needs the fonts and the size of the screen, so
        `draw` makes it the first time it is called.
        """
        self.board = board
        self._base: pygame.Surface | None = None
        # The screen size and page position that `_base` was drawn for.
        self._base_place: tuple | None = None

    # ------------------------------------------------------------------
    # Static layer
    # ------------------------------------------------------------------
    def draw_base(self, canvas: Canvas, fonts: dict) -> None:
        """Draw the unchanging board: its face, the 40 tiles and the title.

        The drawing is slow, so the finished picture is kept, and later calls
        only copy it. It is drawn again when the canvas has changed, which
        happens when the player switches fullscreen on or off.
        """
        area = canvas.real_rect(pygame.Rect(_OX, _OY, BOARD_SIZE, BOARD_SIZE))
        place = (canvas.surface.get_size(), canvas.scale, canvas.offset)
        if self._base is None or self._base_place != place:
            self._draw_empty_board(canvas, fonts)
            self._base = canvas.surface.subsurface(area).copy()
            self._base_place = place
        canvas.surface.blit(self._base, area)

    def _draw_empty_board(self, canvas: Canvas, fonts: dict) -> None:
        """Draw the board's face, every tile with its label, and the title."""
        canvas.rect(BOARD_FACE, pygame.Rect(_OX, _OY, BOARD_SIZE, BOARD_SIZE))
        for position, space in enumerate(self.board):
            self._draw_space(canvas, position, space, fonts)

        # A diagonal title across the centre of the board. The turned picture
        # already has its real size, so half of it is divided by the scale to
        # find its top-left corner on the page.
        title = pygame.transform.rotate(fonts["title"].render("MONOPOLY", INK), 45)
        canvas.picture(title, (BOARD_SIZE // 2 - title.get_width() // 2 / canvas.scale,
                               BOARD_SIZE // 2 - title.get_height() // 2 / canvas.scale))

    def _draw_space(self, canvas: Canvas, position: int, space,
                    fonts: dict) -> None:
        """Draw one empty board space: tile, coloured band and label."""
        rect = space_rect(position)
        canvas.rect(TILE_FACE, rect)
        canvas.rect(INK, rect, 2)

        edge = _edge_of(position)
        if space.kind == "street":
            self._draw_band(canvas, rect, edge, GROUP_COLORS[space.group])
        elif space.kind == "railroad":
            self._draw_band(canvas, rect, edge, RAIL_COLOR)
        elif space.kind == "utility":
            self._draw_band(canvas, rect, edge, UTILITY_COLOR)
        elif space.kind in ("tax", "chance", "chest"):
            self._draw_band(canvas, rect, edge, TAX_COLOR)

        # The space label (and price), rotated to suit the board side.
        self._draw_label(canvas, rect, edge, space, fonts)

    def _draw_band(self, canvas, rect, edge, color) -> None:
        """Draw the coloured strip along a tile's inner edge."""
        if edge == "bottom":
            band = pygame.Rect(rect.x, rect.y, rect.width, _BAND)
        elif edge == "top":
            band = pygame.Rect(rect.x, rect.bottom - _BAND, rect.width, _BAND)
        elif edge == "left":
            band = pygame.Rect(rect.right - _BAND, rect.y, _BAND, rect.height)
        else:  # right
            band = pygame.Rect(rect.x, rect.y, _BAND, rect.height)
        canvas.rect(color, band)
        canvas.rect(INK, band, 1)

    def _draw_label(self, canvas, rect, edge, space, fonts) -> None:
        """Draw a tile's text, rotated so it reads correctly for its side.

        The lines come from `tile_label`, already fitted to the tile, and
        are drawn into a block exactly as big as the text needs.
        """
        font, lines = tile_label(fonts, space)
        width, _depth = label_room(space.position)
        pitch = label_pitch(font)
        # `box` is the block on the page. `text` is the same block in real
        # pixels: it is drawn upright on a see-through layer of its own, and
        # then turned as a whole.
        box = pygame.Rect(0, 0, width, len(lines) * pitch)
        text = Canvas(pygame.Surface(canvas.real_rect(box).size, pygame.SRCALPHA), canvas.scale)
        for i, line in enumerate(lines):
            glyph = font.render(line, INK)
            text.surface.blit(glyph, glyph.get_rect(midtop=text.real_point((width // 2, i * pitch))))
        # pygame rotates anticlockwise for positive angles: -90 turns the
        # left edge's text clockwise, +90 turns the right edge's the other way.
        image = text.surface
        if edge in ("left", "right"):
            image = pygame.transform.rotate(image, -90 if edge == "left" else 90)
            box.size = box.height, box.width
        # Place the text beside the coloured band (or the edge, on a corner).
        gap = _label_offset(space.position)
        if edge == "bottom":
            box.midtop = (rect.centerx, rect.y + gap)
        elif edge == "top":
            box.midbottom = (rect.centerx, rect.bottom - gap)
        elif edge == "left":
            box.midright = (rect.right - gap, rect.centery)
        else:
            box.midleft = (rect.x + gap, rect.centery)
        canvas.picture(image, box.topleft)

    # ------------------------------------------------------------------
    # Dynamic layer -- drawn fresh every frame
    # ------------------------------------------------------------------
    def draw(self, canvas: Canvas, game, fonts: dict,
             token_pixels: dict | None = None,
             highlight_positions=()) -> None:
        """Copy the cached board, then draw the live ownership, houses and tokens.

        `token_pixels` lets the caller animate token movement: if given, each
        player's token is drawn at that exact pixel instead of snapping to the
        centre of their space.  `highlight_positions` adds a bright ring over
        each listed space -- used while the human is choosing somewhere to
        build a house or to mortgage.
        """
        self.draw_base(canvas, fonts)

        # Ownership: a thin border in the owner's colour, plus mortgage shading.
        for position, owner_index in game.owners.items():
            rect = space_rect(position)
            canvas.rect(TOKEN_COLORS[owner_index], rect, 4)
            if position in game.mortgaged:
                # A dark, semi-transparent sheet over the tile: alpha 120 of
                # 255 lets about half of the tile show through.
                with canvas.layer(rect) as veil:
                    veil.fill((20, 20, 20, 120))

        # Spaces the player can act on right now: a bright ring drawn on top.
        for position in highlight_positions:
            ring = space_rect(position).inflate(-2, -2)
            canvas.rect(HIGHLIGHT, ring, 4, border_radius=4)

        self._draw_buildings(canvas, game)
        self._draw_tokens(canvas, game, fonts, pixel_overrides=token_pixels)

    def _draw_buildings(self, canvas, game) -> None:
        """Draw houses (green squares) and hotels (a wider red block) on developed streets.

        They stand on the coloured band, spread evenly along it.
        """
        for position, level in game.houses.items():
            if level <= 0:
                continue
            rect = space_rect(position)
            edge = _edge_of(position)
            if level == 5:
                # A single hotel.
                size = 16
                spot = self._building_slots(rect, edge, 1)[0]
                hotel = pygame.Rect(spot[0] - size // 2, spot[1] - 7, size, 14)
                canvas.rect(HOTEL_COLOR, hotel)
                canvas.rect(INK, hotel, 1)
            else:
                for spot in self._building_slots(rect, edge, level):
                    house = pygame.Rect(spot[0] - 5, spot[1] - 5, 10, 10)
                    canvas.rect(HOUSE_COLOR, house)
                    canvas.rect(INK, house, 1)

    def _building_slots(self, rect, edge, count) -> list:
        """Return `count` evenly spaced points along a tile's coloured band.

        The band runs along the tile's inner edge, so on the left and right
        sides of the board the points run downwards instead of across.
        """
        slots = []
        for i in range(count):
            # Spread like fence posts: one house stands at 1/2, two at 1/3 and
            # 2/3.
            frac = (i + 1) / (count + 1)
            if edge == "bottom":
                slots.append((rect.x + int(rect.width * frac), rect.y + _BAND // 2))
            elif edge == "top":
                slots.append((rect.x + int(rect.width * frac), rect.bottom - _BAND // 2))
            elif edge == "left":
                slots.append((rect.right - _BAND // 2, rect.y + int(rect.height * frac)))
            else:
                slots.append((rect.x + _BAND // 2, rect.y + int(rect.height * frac)))
        return slots

    def _draw_tokens(self, canvas, game, fonts, pixel_overrides=None) -> None:
        """Draw each non-bankrupt player's token.

        Each player always uses their own slot in the 2x2 grid on a space, so
        two tokens never swap positions when they meet.  When `pixel_overrides`
        is provided, a token is drawn at that exact pixel instead -- which is
        how the caller smoothly animates movement across spaces.
        """
        for player in game.players:
            if player.bankrupt:
                continue
            if pixel_overrides is not None and player.index in pixel_overrides:
                cx, cy = pixel_overrides[player.index]
                cx, cy = int(cx), int(cy)
            else:
                cx, cy = token_center(player.position, player.index)
            # Antialiased discs: a white rim, the player's colour, a dark edge.
            canvas.smooth_circle(WHITE, (cx, cy), TOKEN_RADIUS)
            canvas.smooth_circle(player.token_color, (cx, cy), TOKEN_RADIUS - 2)
            canvas.smooth_circle(INK, (cx, cy), TOKEN_RADIUS, 2)
            canvas.text(fonts["tile"], str(player.index + 1), (cx, cy), WHITE, center=True)


def label_room(position: int) -> tuple[int, int]:
    """Return the (width, depth) in pixels that a tile's label may occupy.

    Width runs along the tile's short side; depth runs from the colour band
    toward the board's outer edge. Both stop TILE_LABEL_INSET short of the
    tile's edges, so the label stays clear of the ownership border.
    """
    rect = space_rect(position)
    width = min(rect.size) - 2 * TILE_LABEL_INSET
    depth = max(rect.size) - _label_offset(position) - TILE_LABEL_INSET
    return width, depth


def _label_offset(position: int) -> int:
    """Pixels from a tile's inner edge to where its label starts.

    Edge tiles start just past their colour band. The four corner squares
    have no band, so their label hugs the edge -- which also keeps it clear
    of the tokens standing in the middle of the square.
    """
    return TILE_LABEL_INSET if position % 10 == 0 else _BAND + _LABEL_BAND_GAP


def label_pitch(font: ScaledFont) -> int:
    """Pixels from one label line to the next: the font's height plus 2 px of air."""
    return font.get_height() + 2


def _split_word(font: ScaledFont, word: str, width: int) -> list[str]:
    """Break a word wider than `width` into hyphenated pieces that each fit.

    Each piece takes as many letters as fit with its hyphen, but leaves at
    least three for the next line where it can ("Mediter-", "ranean" rather
    than "Mediterrane-", "an").
    """
    pieces = []
    while font.size(word)[0] > width and len(word) > 1:
        cut = len(word) - 1
        while cut > 1 and font.size(word[:cut] + "-")[0] > width:
            cut -= 1
        cut = max(1, min(cut, len(word) - 3))
        pieces.append(word[:cut] + "-")
        word = word[cut:]
    pieces.append(word)
    return pieces


def _wrap_label(font: ScaledFont, text: str, width: int) -> tuple[list[str], bool]:
    """Wrap `text` into lines no wider than `width` pixels, by measurement.

    Returns the lines and whether any word had to be hyphenated to fit.
    """
    lines: list[str] = []
    current = ""
    hyphenated = False
    for word in text.split():
        pieces = _split_word(font, word, width)
        hyphenated = hyphenated or len(pieces) > 1
        for piece in pieces:
            trial = f"{current} {piece}".strip()
            # A line ending in a hyphen is a broken word: nothing may follow it.
            if current and (current.endswith("-") or font.size(trial)[0] > width):
                lines.append(current)
                current = piece
            else:
                current = trial
    if current:
        lines.append(current)
    return lines, hyphenated


def tile_label(fonts: dict, space) -> tuple[ScaledFont, list[str]]:
    """Choose the font and the wrapped lines for one tile's name and price.

    The largest label font that needs no hyphenation and fits the tile's
    depth wins. A name with a word too wide even for the smallest font is
    hyphenated in that font, the way a printed board breaks "Mediter-ranean".

    Beginner note:
    - Wrapping measures real pixel widths. Counting characters cannot work:
      "Illinois" and "Wwwwwwww" are both eight letters but very different
      widths, and the typeface itself differs between platforms.
    """
    width, depth = label_room(space.position)
    price = [f"${space.price}"] if space.is_ownable else []
    for key in _LABEL_FONTS:
        font = fonts[key]
        lines, hyphenated = _wrap_label(font, space.name, width)
        lines += price
        if not hyphenated and len(lines) * label_pitch(font) <= depth:
            break
    return font, lines
