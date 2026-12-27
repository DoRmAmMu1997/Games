"""Procedural art helpers for the Ludo desktop game.

The game intentionally avoids shipping a large pile of bitmap assets. Instead,
this module draws reusable pieces such as the blue board-game wallpaper, player
tabs, glossy token pins, and dice tray directly with pygame primitives.
"""

from __future__ import annotations

import math

import pygame

import ui
from canvas import Canvas, ScaledFont
from settings import LABEL_DARK, LABEL_LIGHT, WHITE

WALLPAPER_BLUE = (30, 123, 197)
WALLPAPER_DEEP = (12, 52, 93)
WALLPAPER_TEAL = (18, 126, 142)
CREAM = (250, 247, 232)
BOARD_EDGE = (15, 21, 28)
SHADOW = (0, 0, 0, 95)       # translucent black for card, board, and banner shadows
PAWN_SHADOW = (0, 0, 0, 85)  # slightly lighter oval under each pawn
HUD_DARK = (14, 22, 31)
HUD_EDGE = (255, 214, 56)
PILL_SHADE = 20  # a pill button's fill is its colour darkened by this much
BANNER_TEXT_PADDING = 8  # clear space between a banner's name and its ends
# The soft light pool behind the board: full strength in the middle, then it
# fades to nothing over its outer GLOW_FADE share, drawn as rings GLOW_STEP px
# apart (small steps keep the fade smooth, with no visible rim).
GLOW_COLOR = (64, 172, 245)
GLOW_MAX_ALPHA = 55
GLOW_FADE = 0.45
GLOW_STEP = 2

# Building the wallpaper is slow compared with copying (blitting) a finished
# one, and it is redrawn every frame, so it is built once per screen size and
# reused.
_WALLPAPER_CACHE: dict[tuple, pygame.Surface] = {}


def brighten(color: tuple[int, int, int], amount: int) -> tuple[int, int, int]:
    """Return ``color`` with every channel pushed toward white.

    Beginners often see RGB tuples as mysterious numbers. Each channel is just
    red, green, and blue brightness from 0 to 255, so this helper makes small
    highlight colors easier to read at call sites.
    """

    red, green, blue = color
    return (min(255, red + amount), min(255, green + amount), min(255, blue + amount))


def darken(color: tuple[int, int, int], amount: int) -> tuple[int, int, int]:
    """Return ``color`` with every channel pulled toward black."""

    red, green, blue = color
    return (max(0, red - amount), max(0, green - amount), max(0, blue - amount))


def contrast_ratio(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    """Return the WCAG contrast ratio between two colours, from 1 (same) to 21.

    Beginner note: our eyes judge brightness unevenly (green looks much
    brighter than blue at the same RGB value), so the ratio compares each
    colour's *relative luminance* rather than raw RGB numbers.
    """

    light, dark = sorted((_relative_luminance(a), _relative_luminance(b)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def readable_on(fill: tuple[int, int, int]) -> tuple[int, int, int]:
    """Return the label colour for text or markings drawn on ``fill``.

    Whichever of ``LABEL_LIGHT`` (white) or ``LABEL_DARK`` (black) contrasts
    more with ``fill`` wins, so dark seats such as blue get white labels and
    light seats such as yellow, orange and green get black ones. Comparing
    the two, instead of keeping white until it barely passes a bar, leaves
    every seat colour comfortably above ``LABEL_CONTRAST_TARGET``.
    """

    light = contrast_ratio(LABEL_LIGHT, fill)
    dark = contrast_ratio(LABEL_DARK, fill)
    return LABEL_LIGHT if light >= dark else LABEL_DARK


def draw_ludo_wallpaper(canvas: Canvas) -> None:
    """Fill the whole surface behind ``canvas`` with a blue patterned Ludo-game background.

    That includes the space beside the page in fullscreen. The wallpaper is
    built once per screen size and then simply copied onto the surface each
    frame.
    """

    key = (canvas.surface.get_size(), canvas.scale, canvas.offset)
    cached = _WALLPAPER_CACHE.get(key)
    if cached is None:
        cached = _build_wallpaper(canvas)
        _WALLPAPER_CACHE[key] = cached
    canvas.surface.blit(cached, (0, 0))


def draw_shadowed_rect(
    canvas: Canvas,
    rect: pygame.Rect,
    fill: tuple[int, int, int],
    *,
    border: tuple[int, int, int] | None = None,
    radius: int = 10,
    shadow_offset: tuple[int, int] = (0, 5),
) -> None:
    """Draw a rounded rectangle with a soft offset shadow."""

    draw_shadow_rect(canvas, rect.move(*shadow_offset), radius)
    canvas.rect(fill, rect, border_radius=radius)
    if border is not None:
        canvas.rect(border, rect, 2, border_radius=radius)


def draw_shadowed_polygon(
    canvas: Canvas,
    points: list[tuple[int, int]],
    fill: tuple[int, int, int],
    *,
    border: tuple[int, int, int] = BOARD_EDGE,
    shadow_offset: tuple[int, int] = (0, 6),
    border_width: int = 4,
) -> None:
    """Draw a polygon that looks lifted from the wallpaper."""

    shadow_points = [(x + shadow_offset[0], y + shadow_offset[1]) for x, y in points]
    draw_shadow_polygon(canvas, shadow_points)
    canvas.polygon(fill, points)
    canvas.polygon(border, points, border_width)


def draw_shadow_rect(
    canvas: Canvas,
    rect: pygame.Rect,
    radius: int,
    color: tuple[int, int, int, int] = SHADOW,
) -> None:
    """Blend a translucent rounded-rectangle shadow onto ``canvas``.

    Beginner note: ``pygame.draw`` ignores the alpha part of a colour when it
    draws straight onto an opaque surface such as the game window, so a
    "95/255 black" shadow would come out solid black. Drawing the shape on a
    small transparent layer first and laying that over the canvas blends it
    instead (see ``Canvas.layer``).
    """

    draw_translucent_rect(canvas, rect, radius, color)


def draw_translucent_rect(
    canvas: Canvas,
    rect: pygame.Rect,
    radius: int,
    color: tuple[int, int, int, int],
) -> None:
    """Blend a rounded rectangle of an RGBA ``color`` onto ``canvas``.

    Used for shadows and for see-through plates behind text on the wallpaper;
    see ``draw_shadow_rect`` for why the shape goes through a layer.
    """

    with canvas.layer(rect) as layer:
        layer.rect(color, rect, border_radius=radius)


def draw_shadow_polygon(
    canvas: Canvas,
    points: list[tuple[int, int]],
    color: tuple[int, int, int, int] = SHADOW,
) -> None:
    """Blend a translucent polygon shadow onto ``canvas`` (see ``draw_shadow_rect``)."""

    # The layer covers the polygon's bounding box. A polygon also paints the
    # pixels of its last column and row, hence the + 1.
    left, top = min(x for x, _ in points), min(y for _, y in points)
    right, bottom = max(x for x, _ in points), max(y for _, y in points)
    with canvas.layer(pygame.Rect(left, top, right - left + 1, bottom - top + 1)) as layer:
        layer.polygon(color, points)


def draw_shadow_ellipse(
    canvas: Canvas,
    rect: pygame.Rect,
    color: tuple[int, int, int, int] = PAWN_SHADOW,
) -> None:
    """Blend a translucent oval shadow (under a pawn) onto ``canvas``."""

    with canvas.layer(rect) as layer:
        layer.ellipse(color, rect)


def draw_star(
    canvas: Canvas,
    center: tuple[float, float],
    radius: int,
    color: tuple[int, int, int] = BOARD_EDGE,
    *,
    fill: tuple[int, int, int] = WHITE,
) -> None:
    """Draw a safe-square star with a white fill and dark outline.

    The five-pointed star is a 10-corner polygon that alternates between the
    full ``radius`` (the points) and 45% of it (the inner notches), stepping
    36 degrees (``pi / 5``) per corner and starting straight up.
    """

    points: list[tuple[int, int]] = []
    cx, cy = center
    for index in range(10):
        active_radius = radius if index % 2 == 0 else radius * 0.45
        angle = -math.pi / 2 + index * math.pi / 5
        points.append((int(cx + math.cos(angle) * active_radius), int(cy + math.sin(angle) * active_radius)))
    canvas.polygon(fill, points)
    canvas.polygon(color, points, 2)


def draw_arrow(
    canvas: Canvas,
    center: tuple[float, float],
    angle: float,
    color: tuple[int, int, int],
    *,
    length: int = 24,
) -> None:
    """Draw a small direction arrow on a start lane.

    ``angle`` is the direction to point in, in radians on the y-down screen.
    The shaft runs through ``center``; the two barbs sit 9 px back from the
    tip and 7 px to either side (``angle +/- pi / 2`` is sideways).
    """

    cx, cy = center
    tip = (cx + math.cos(angle) * length / 2, cy + math.sin(angle) * length / 2)
    tail = (cx - math.cos(angle) * length / 2, cy - math.sin(angle) * length / 2)
    left = (
        tip[0] - math.cos(angle) * 9 + math.cos(angle + math.pi / 2) * 7,
        tip[1] - math.sin(angle) * 9 + math.sin(angle + math.pi / 2) * 7,
    )
    right = (
        tip[0] - math.cos(angle) * 9 + math.cos(angle - math.pi / 2) * 7,
        tip[1] - math.sin(angle) * 9 + math.sin(angle - math.pi / 2) * 7,
    )
    canvas.line(color, _ipoint(tail), _ipoint(tip), 3)
    canvas.polygon(color, [_ipoint(tip), _ipoint(left), _ipoint(right)])


def draw_player_banner(
    canvas: Canvas,
    rect: pygame.Rect,
    color: tuple[int, int, int],
    text: str,
    fonts: dict[str, ScaledFont],
) -> None:
    """Draw the colored player tab used around the board and in the HUD.

    A name too wide for the tab is shortened with "..." by its rendered
    width, keeping ``BANNER_TEXT_PADDING`` clear at each end.
    """

    draw_shadowed_rect(canvas, rect, color, border=BOARD_EDGE, radius=8, shadow_offset=(0, 4))
    text = ui.ellipsize(fonts["small"], text, rect.width - 2 * BANNER_TEXT_PADDING)
    canvas.text(fonts["small"], text, rect.center, readable_on(color), center=True)


def draw_token_pin(
    canvas: Canvas,
    center: tuple[float, float],
    color: tuple[int, int, int],
    *,
    radius: int = 18,
    label: str | None = None,
    fonts: dict[str, ScaledFont] | None = None,
) -> None:
    """Draw one glossy pawn shaped like a map pin.

    Layers, back to front: an oval shadow, a darker downward pointer, a white
    rim, a darker ring, the main coloured head (raised 2 px), a small pale
    highlight toward the top-left that gives the gloss, a dark outline, and
    finally the optional ``label`` (the pawn number) in whichever of black
    or white reads best on ``color``.
    """

    cx, cy = int(center[0]), int(center[1])
    draw_shadow_ellipse(canvas, pygame.Rect(cx - radius, cy + radius // 2, radius * 2, radius))
    pointer = [(cx, cy + radius + 13), (cx - radius + 5, cy + 6), (cx + radius - 5, cy + 6)]
    canvas.polygon(darken(color, 35), pointer)
    # Antialiased circles give the pawn's round head a smooth outline.
    canvas.smooth_circle(WHITE, (cx, cy), radius + 4)
    canvas.smooth_circle(darken(color, 20), (cx, cy), radius)
    canvas.smooth_circle(color, (cx, cy - 2), radius - 4)
    canvas.smooth_circle(brighten(color, 95), (cx - radius // 3, cy - radius // 3), max(4, radius // 4))
    canvas.smooth_circle(BOARD_EDGE, (cx, cy), radius + 4, 2)
    if label and fonts is not None:
        canvas.text(fonts["tiny"], label, (cx, cy), readable_on(color), center=True)


def draw_die_face(
    canvas: Canvas,
    rect: pygame.Rect,
    value: int | None,
    fonts: dict[str, ScaledFont] | None = None,
) -> None:
    """Draw one rounded white die face showing ``value`` pips.

    ``None`` means no roll has happened yet: the face shows a dash when fonts
    are available and stays blank otherwise. This is the single die renderer
    shared by the HUD tray and the radial board hub.
    """

    canvas.rect(WHITE, rect, border_radius=10)
    canvas.rect(BOARD_EDGE, rect, 3, border_radius=10)
    if value is None:
        if fonts is not None:
            canvas.text(fonts["header"], "-", rect.center, BOARD_EDGE, center=True)
        return
    _draw_pips(canvas, rect, value)


def draw_dice_tray(
    canvas: Canvas,
    rect: pygame.Rect,
    value: int | None,
    fonts: dict[str, ScaledFont],
    *,
    accent: tuple[int, int, int] = HUD_EDGE,
) -> None:
    """Draw the current die in a bright tray like a board-game control."""

    draw_shadowed_rect(canvas, rect, HUD_DARK, border=accent, radius=14, shadow_offset=(0, 5))
    # The die fills the tray's height, less a 9-pixel margin above and below,
    # but never more than a third of its width.
    die_size = min(rect.height - 18, rect.width // 3)
    die_rect = pygame.Rect(rect.x + 14, rect.centery - die_size // 2, die_size, die_size)
    draw_die_face(canvas, die_rect, value, fonts)


def draw_round_icon_button(
    canvas: Canvas,
    rect: pygame.Rect,
    color: tuple[int, int, int],
    text: str,
    fonts: dict[str, ScaledFont],
) -> None:
    """Draw a compact pill button: Save, New and Sound on the play screen.

    The label takes ``readable_on`` of the actual fill, so a light pill (the
    gold Save button, or a yellow seat's New button) gets dark lettering.
    """

    fill = darken(color, PILL_SHADE)
    draw_shadowed_rect(canvas, rect, fill, border=HUD_EDGE, radius=rect.height // 2)
    canvas.text(fonts["button"], text, rect.center, readable_on(fill), center=True)


def _build_wallpaper(canvas: Canvas) -> pygame.Surface:
    """Return a new wallpaper as large as the surface behind ``canvas``.

    The wallpaper is built in three layers: a vertical blue gradient, a
    checkerboard of faint mini-board stamps, and a soft glow on top. It is
    expensive to draw, so ``draw_ludo_wallpaper`` keeps the result for each
    screen size and copies it from then on.
    """

    size = width, height = canvas.surface.get_size()
    wallpaper = pygame.Surface(size)
    # Vertical gradient: one horizontal line per pixel row, blended from the
    # light blue at the top toward the deep blue at the bottom.
    for y in range(height):
        amount = y / max(1, height - 1)
        color = _blend(WALLPAPER_BLUE, WALLPAPER_DEEP, amount * 0.88)
        pygame.draw.line(wallpaper, color, (0, y), (width, y))

    # Faint mini-boards tiled in a checkerboard of two tints. They are placed
    # in page coordinates, so they grow with the page, and they carry on
    # beside it in fullscreen. Each range starts one whole tile before the
    # visible area, so partial stamps also fill the edges.
    overlay = Canvas(pygame.Surface(size, pygame.SRCALPHA), canvas.scale, canvas.offset)
    area = canvas.visible_area()
    for x in range(area.left // 240 * 240 - 180, area.right, 240):
        for y in range(area.top // 190 * 190 - 130, area.bottom, 190):
            tint = WALLPAPER_TEAL if (x // 240 + y // 190) % 2 else (42, 85, 165)
            _draw_faint_board_stamp(overlay, (x, y), tint)
    wallpaper.blit(overlay.surface, (0, 0))
    # The glow gets its own layer, blitted on top, so it tints the stamps
    # beneath it instead of replacing them (pygame.draw on an alpha surface
    # overwrites pixels rather than blending).
    wallpaper.blit(_build_glow(size), (0, 0))
    return wallpaper


def _build_glow(size: tuple[int, int]) -> pygame.Surface:
    """Return a transparent layer holding the soft round glow behind the board.

    Rings are painted from the outside in, each a touch more opaque, so the
    glow is strongest in the middle and fades smoothly to nothing at its edge.
    """

    width, height = size
    layer = pygame.Surface(size, pygame.SRCALPHA)
    radius = min(width, height) // 3
    fade = max(1.0, radius * GLOW_FADE)
    for ring in range(radius, 0, -GLOW_STEP):
        amount = min(1.0, (radius - ring) / fade)
        eased = amount * amount * (3 - 2 * amount)  # smoothstep: no kink at either end
        pygame.draw.circle(layer, (*GLOW_COLOR, round(GLOW_MAX_ALPHA * eased)), (width // 2, height // 2), ring)
    return layer


def _draw_faint_board_stamp(canvas: Canvas, pos: tuple[int, int], color: tuple[int, int, int]) -> None:
    """Draw a translucent mini Ludo board used as wallpaper texture."""

    x, y = pos
    board = pygame.Rect(x, y, 132, 132)
    canvas.rect((*darken(color, 30), 56), board, border_radius=10)
    canvas.rect((*brighten(color, 32), 34), board.inflate(-34, -34), border_radius=6)
    for dx, dy in ((28, 28), (74, 28), (28, 74), (74, 74)):
        canvas.circle((*darken(color, 65), 58), (x + dx, y + dy), 14)
    canvas.rect((255, 255, 255, 30), pygame.Rect(x + 42, y + 108, 48, 10), border_radius=3)


def _draw_pips(canvas: Canvas, rect: pygame.Rect, value: int) -> None:
    """Draw standard die pips inside ``rect``.

    Each pip is listed as a (column, row) offset from the centre in quarter
    widths, so -1, 0 and 1 are the three pip positions across the face.
    Out-of-range values are clamped to 1..6 rather than crashing.
    """

    offsets = {
        1: [(0, 0)],
        2: [(-1, -1), (1, 1)],
        3: [(-1, -1), (0, 0), (1, 1)],
        4: [(-1, -1), (1, -1), (-1, 1), (1, 1)],
        5: [(-1, -1), (1, -1), (0, 0), (-1, 1), (1, 1)],
        6: [(-1, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (1, 1)],
    }
    pip_radius = max(3, rect.width // 11)
    for ox, oy in offsets[max(1, min(6, value))]:
        point = (rect.centerx + ox * rect.width // 4, rect.centery + oy * rect.height // 4)
        canvas.circle(BOARD_EDGE, point, pip_radius)


def _blend(a: tuple[int, int, int], b: tuple[int, int, int], amount: float) -> tuple[int, int, int]:
    """Mix two colors by ``amount`` where 0 is all ``a`` and 1 is all ``b``."""

    return (
        int(a[0] + (b[0] - a[0]) * amount),
        int(a[1] + (b[1] - a[1]) * amount),
        int(a[2] + (b[2] - a[2]) * amount),
    )


def _relative_luminance(color: tuple[int, int, int]) -> float:
    """Return the WCAG relative luminance of an sRGB colour, from 0 to 1."""

    channels = []
    for value in color[:3]:
        level = value / 255
        # sRGB stores brightness on a curve; undo it before weighting.
        channels.append(level / 12.92 if level <= 0.04045 else ((level + 0.055) / 1.055) ** 2.4)
    red, green, blue = channels
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _ipoint(point: tuple[float, float]) -> tuple[int, int]:
    """Convert a floating-point coordinate to integer pixels."""

    return int(point[0]), int(point[1])
