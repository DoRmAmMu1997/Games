"""Procedural chess-piece art: every piece is drawn from shapes, no image files.

Each piece is a silhouette described in "unit" coordinates: (0, 0) is the
top-left of its square and (1, 1) the bottom-right, so one description scales
to any square size. ``piece_surface`` draws a piece four times larger than
needed and then smooth-scales it down, which gives soft, antialiased edges
(pygame's polygon drawing has none of its own). Results are cached per piece
and size, so each image is drawn only once.

Beginner note: drawing big and shrinking is called "supersampling". Every
final pixel becomes the average of a 4x4 block of drawn pixels, so a pixel
half inside an edge comes out half-coloured instead of jagged.
"""

from __future__ import annotations

import functools
from collections.abc import Sequence

import pygame

from chess_rules import BISHOP, KING, KNIGHT, PAWN, QUEEN, ROOK
from settings import (
    PIECE_BLACK_DETAIL,
    PIECE_BLACK_FILL,
    PIECE_BLACK_OUTLINE,
    PIECE_OUTLINE_FRACTION,
    PIECE_SHADOW_ALPHA,
    PIECE_SUPERSAMPLE,
    PIECE_WHITE_DETAIL,
    PIECE_WHITE_FILL,
    PIECE_WHITE_OUTLINE,
)

Point = tuple[float, float]

# The plinth every piece stands on: a wide foot and a narrower collar.
_FOOT = ((0.20, 0.92), (0.20, 0.86), (0.25, 0.82), (0.75, 0.82), (0.80, 0.86), (0.80, 0.92))
_COLLAR = ((0.28, 0.82), (0.30, 0.76), (0.70, 0.76), (0.72, 0.82))

# Silhouettes (filled, outlined polygons) for each piece, drawn in order.
_POLYGONS: dict[int, tuple[Sequence[Point], ...]] = {
    PAWN: (
        ((0.34, 0.77), (0.40, 0.62), (0.43, 0.52), (0.57, 0.52), (0.60, 0.62), (0.66, 0.77)),
        ((0.33, 0.55), (0.36, 0.49), (0.64, 0.49), (0.67, 0.55)),
    ),
    ROOK: (
        ((0.33, 0.77), (0.35, 0.42), (0.65, 0.42), (0.67, 0.77)),
        ((0.27, 0.44), (0.27, 0.18), (0.37, 0.18), (0.37, 0.27), (0.45, 0.27), (0.45, 0.18), (0.55, 0.18),
         (0.55, 0.27), (0.63, 0.27), (0.63, 0.18), (0.73, 0.18), (0.73, 0.44)),
    ),
    KNIGHT: (
        ((0.30, 0.78), (0.35, 0.62), (0.30, 0.59), (0.22, 0.59), (0.15, 0.55), (0.13, 0.48), (0.19, 0.41),
         (0.32, 0.30), (0.36, 0.20), (0.42, 0.12), (0.47, 0.21), (0.58, 0.21), (0.69, 0.30), (0.76, 0.44),
         (0.78, 0.60), (0.75, 0.78)),
    ),
    BISHOP: (
        ((0.36, 0.77), (0.40, 0.64), (0.60, 0.64), (0.64, 0.77)),
        ((0.40, 0.64), (0.33, 0.52), (0.33, 0.42), (0.38, 0.32), (0.45, 0.25), (0.50, 0.21), (0.55, 0.25),
         (0.62, 0.32), (0.67, 0.42), (0.67, 0.52), (0.60, 0.64)),
    ),
    QUEEN: (
        ((0.32, 0.77), (0.37, 0.56), (0.24, 0.27), (0.32, 0.39), (0.37, 0.21), (0.44, 0.37), (0.50, 0.17),
         (0.56, 0.37), (0.63, 0.21), (0.68, 0.39), (0.76, 0.27), (0.63, 0.56), (0.68, 0.77)),
    ),
    KING: (
        ((0.33, 0.77), (0.37, 0.48), (0.63, 0.48), (0.67, 0.77)),
        ((0.30, 0.49), (0.27, 0.38), (0.35, 0.30), (0.50, 0.34), (0.65, 0.30), (0.73, 0.38), (0.70, 0.49)),
        ((0.47, 0.33), (0.47, 0.22), (0.40, 0.22), (0.40, 0.16), (0.47, 0.16), (0.47, 0.08), (0.53, 0.08),
         (0.53, 0.16), (0.60, 0.16), (0.60, 0.22), (0.53, 0.22), (0.53, 0.33)),
    ),
}

# Filled, outlined circles: (centre x, centre y, radius).
_CIRCLES: dict[int, tuple[tuple[float, float, float], ...]] = {
    PAWN: ((0.50, 0.36, 0.135),),
    BISHOP: ((0.50, 0.16, 0.05),),
    QUEEN: ((0.24, 0.26, 0.04), (0.37, 0.20, 0.04), (0.50, 0.15, 0.04), (0.63, 0.20, 0.04), (0.76, 0.26, 0.04)),
}

# Detail strokes in the contrast colour: (start, end) line segments.
_DETAILS: dict[int, tuple[tuple[Point, Point], ...]] = {
    ROOK: (((0.35, 0.47), (0.65, 0.47)),),
    KNIGHT: (((0.60, 0.26), (0.71, 0.45)), ((0.65, 0.40), (0.72, 0.58)), ((0.22, 0.58), (0.27, 0.53))),
    BISHOP: (((0.55, 0.34), (0.46, 0.46)), ((0.38, 0.63), (0.62, 0.63))),
    QUEEN: (((0.38, 0.55), (0.62, 0.55)),),
    KING: (((0.38, 0.50), (0.62, 0.50)), ((0.34, 0.41), (0.66, 0.41))),
}

# Small filled dots in the contrast colour (the knight's eye).
_DOTS: dict[int, tuple[tuple[float, float, float], ...]] = {
    KNIGHT: ((0.33, 0.34, 0.025), (0.18, 0.48, 0.015)),
}


def _scaled(points: Sequence[Point], size: int) -> list[tuple[int, int]]:
    """Convert unit points to pixel points on a ``size``-pixel canvas."""

    return [(round(x * size), round(y * size)) for x, y in points]


@functools.lru_cache(maxsize=64)
def piece_surface(piece: int, size: int) -> pygame.Surface:
    """Return a transparent ``size`` x ``size`` image of ``piece`` (positive white, negative black).

    Call it only after ``pygame.init()`` (it creates surfaces). Images are
    cached, so treat the returned surface as read-only.
    """

    kind = abs(piece)
    if kind not in _POLYGONS or size < 1:
        raise ValueError(f"no picture for piece {piece!r} at size {size!r}")
    white = piece > 0
    fill = PIECE_WHITE_FILL if white else PIECE_BLACK_FILL
    outline = PIECE_WHITE_OUTLINE if white else PIECE_BLACK_OUTLINE
    detail = PIECE_WHITE_DETAIL if white else PIECE_BLACK_DETAIL
    # Beginner note: pygame draws polygons with hard, jagged edges. Drawing the
    # piece several times larger and then shrinking it with ``smoothscale``
    # averages neighbouring pixels, which smooths the edges ("supersampling").
    big = size * PIECE_SUPERSAMPLE
    line = max(1, round(big * PIECE_OUTLINE_FRACTION))
    canvas = pygame.Surface((big, big), pygame.SRCALPHA)
    # A soft shadow under the foot grounds the piece on its square.
    shadow = pygame.Rect(0, 0, round(big * 0.66), round(big * 0.10))
    shadow.center = (big // 2, round(big * 0.92))
    pygame.draw.ellipse(canvas, (0, 0, 0, PIECE_SHADOW_ALPHA), shadow)
    # Every piece shares the same foot and collar; its own outline comes on
    # top, then round parts (heads, balls), then the detail strokes and dots.
    # Each shape is filled first and outlined second, so outlines stay crisp.
    for polygon in (_FOOT, _COLLAR, *_POLYGONS[kind]):
        points = _scaled(polygon, big)
        pygame.draw.polygon(canvas, fill, points)
        pygame.draw.polygon(canvas, outline, points, line)
    for x, y, radius in _CIRCLES.get(kind, ()):
        centre, pixels = (round(x * big), round(y * big)), round(radius * big)
        pygame.draw.circle(canvas, fill, centre, pixels)
        pygame.draw.circle(canvas, outline, centre, pixels, line)
    for start, end in _DETAILS.get(kind, ()):
        head, tail = _scaled((start, end), big)
        pygame.draw.line(canvas, detail, head, tail, line)
    for x, y, radius in _DOTS.get(kind, ()):
        pygame.draw.circle(canvas, detail, (round(x * big), round(y * big)), max(1, round(radius * big)))
    return pygame.transform.smoothscale(canvas, (size, size))
