"""Procedural drawing of the themed Ludo boards and tokens.

Everything on the board is drawn from shapes (rectangles, polygons, circles),
so there are no image files. The module has three layers:

- Geometry: ``DisplayLayout`` and the ``_square_display_layout`` /
  ``_radial_display_layout`` builders turn the engine's track *indices* into
  screen pixels. The 4-player board is the classic 15x15 cross; the 5- and
  6-player boards are radial "stars" with one arm per seat.
- Drawing: ``BoardRenderer`` paints the board, yards, track, home lanes,
  highlights and pawns for one frame.
- Hit-testing: ``BoardRenderer.token_pins`` and ``move_at_pos`` work out
  where each pawn is drawn and which pawn a click selects.

Beginner note: pygame's y axis points *down* the screen, so an angle that
increases turns clockwise on screen (the opposite of school maths).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pygame

import visual_theme as theme
from models import Move
from settings import (
    GOLD,
    HOME_LENGTH,
    PAIR_NEIGHBOUR_RANGE,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    STACK_PIN_RADIUS,
    STACK_SPACING,
    TOKEN_HIT_RADIUS,
    TOKEN_PIN_RADIUS,
    WHITE,
    seat_colors,
)

Point = tuple[float, float]
Color = tuple[int, int, int]
TokenKey = tuple[int, int]
# Geometry of the classic 15x15 square board: each grid cell is SQUARE_CELL
# pixels and the board's top-left corner sits at (SQUARE_LEFT, SQUARE_TOP).
# RADIAL_CENTER is the hub of the 5- and 6-player boards; it sits 40 px higher
# than settings.BOARD_CENTER so the bottom yard and banner clear the HUD.
GRID_CELLS = 15
SQUARE_CELL = 42
SQUARE_LEFT = 135
SQUARE_TOP = 105
SQUARE_SIZE = SQUARE_CELL * GRID_CELLS
RADIAL_CENTER = (450.0, 410.0)
# Player name banners: size, and how far a square-board banner sits beyond
# the outer edge of its yard (centre to yard edge).
BANNER_WIDTH = 150
BANNER_HEIGHT = 28
SQUARE_BANNER_GAP = 24
# Start squares are painted in their seat colour lifted by this much.
START_CELL_BRIGHTEN = 8
# Yard parking spots: a ring in the yard colour darkened by YARD_RING_DARKEN,
# around a white spot with a thin dark edge.
YARD_SLOT_RADIUS = 24
YARD_SLOT_INNER_RADIUS = 18
YARD_SLOT_EDGE_WIDTH = 2
YARD_RING_DARKEN = 38
# Move highlights: a white ring around each movable pawn and a gold ring on
# its landing cell. Each ring band gets a thin dark edge on both sides, because
# white (and pale gold) on the cream board would otherwise barely show.
MOVE_RING_RADIUS = 33
LANDING_RING_RADIUS = 36
HIGHLIGHT_RING_WIDTH = 4
HIGHLIGHT_EDGE_WIDTH = 2
# Radial banners keep at least this many pixels between themselves and their
# yard, and at least BANNER_SCREEN_MARGIN pixels from the window edge.
BANNER_GAP = 4
BANNER_SCREEN_MARGIN = 6


@dataclass(frozen=True)
class RadialSpec:
    """Tuning knobs for one compact radial board (five or six players).

    Every distance is measured in pixels from the board center. The values
    are chosen so neighbouring arms just meet at the hub ring, the tip
    diagonal stays within one comfortable token step, and the whole board
    plus name banners fits the fixed logical canvas.
    """

    inner_radius: float      # distance to the innermost track cells (hub ring)
    cell_step: float         # radial distance between neighbouring lane cells
    cell_size: float         # side length of one rotated square cell
    lane_offset: float       # sideways distance from the arm axis to each lane
    yard_apex_radius: float  # inward point of the yard triangle
    yard_base_radius: float  # outer edge of the yard triangle
    yard_half_angle: float   # angular half-width of the yard triangle base
    token_radius: float      # distance to the middle of the 2x2 token cluster
    token_spread: float      # half-spacing between yard token slots
    banner_radius: float     # least distance from the hub to a name banner's centre


RADIAL_SPECS: dict[int, RadialSpec] = {
    5: RadialSpec(
        inner_radius=92.0,
        cell_step=36.0,
        cell_size=33.0,
        lane_offset=37.0,
        yard_apex_radius=136.0,
        yard_base_radius=330.0,
        yard_half_angle=math.radians(22.0),
        token_radius=258.0,
        token_spread=24.0,
        # 350 rather than 362 so the bottom banner (and its shadow) clears the
        # HUD dice tray at y=790.
        banner_radius=350.0,
    ),
    6: RadialSpec(
        inner_radius=98.0,
        cell_step=33.0,
        cell_size=30.0,
        lane_offset=34.0,
        yard_apex_radius=138.0,
        yard_base_radius=318.0,
        yard_half_angle=math.radians(17.0),
        token_radius=250.0,
        token_spread=22.0,
        banner_radius=350.0,
    ),
}


@dataclass(frozen=True)
class DisplayCell:
    """One visible board cell with a center point and rotated corners.

    Radial-board cells are squares turned to follow their arm, so they are
    stored as four corner points (drawn as a polygon) rather than a
    ``pygame.Rect``, which can only be axis-aligned.
    """

    center: Point
    corners: tuple[Point, Point, Point, Point]


@dataclass(frozen=True)
class DisplayLayout:
    """Screen coordinates used by the renderer for one board shape.

    The rules engine keeps its compact step indexes. This display layout maps
    every index onto the screen: a traditional square cross for four players
    and compact radial boards for five and six players. ``track_positions``
    is index-aligned with the engine's track, so its ordering alone decides
    the on-screen movement direction (clockwise).

    Key attributes:
        track_positions: Centre pixel of every shared track cell, indexed
            exactly like the engine's track.
        home_lanes: Per seat, the centre pixels of its home-lane cells, from
            the entrance to the finish.
        yard_positions: Per seat, the four parking spots used by yard tokens.
        center, radius, cell_size: Overall board centre and size.

    The remaining fields are only filled in for the radial boards:
    ``track_cells``/``home_lane_cells`` (rotated cell outlines),
    ``yard_frames`` (yard triangles), ``silhouette`` (the outline of the
    cream board slab), ``hub_polygon`` (the centre finish area) and
    ``banner_anchors`` (where each name banner is centred). The square board
    leaves them empty and draws from grid rectangles instead.
    """

    total_players: int
    seat_colors: tuple[Color, ...]
    track_positions: tuple[Point, ...]
    home_lanes: tuple[tuple[Point, ...], ...]
    yard_positions: tuple[tuple[Point, ...], ...]
    center: Point
    radius: float
    cell_size: float
    track_cells: tuple[DisplayCell, ...] = ()
    home_lane_cells: tuple[tuple[DisplayCell, ...], ...] = ()
    yard_frames: tuple[tuple[Point, ...], ...] = ()
    silhouette: tuple[Point, ...] = ()
    hub_polygon: tuple[Point, ...] = ()
    banner_anchors: tuple[Point, ...] = ()


class BoardRenderer:
    """Draw the Ludo arena without changing the rules engine.

    ``BoardLayout`` owns the authoritative track *indices* (start squares,
    safe squares, and the lap). This renderer's ``DisplayLayout`` owns every
    on-screen coordinate: the classic square cross for four players and the
    radial boards for five and six, with token pins and click targets
    measured in those same coordinates. It dresses them in a bright
    board-game style: square or triangular yards, player tabs, safe stars,
    arrows, and glossy pawn pins.
    """

    def __init__(self, layout) -> None:
        """Store the engine layout and build the matching on-screen layout.

        ``layout`` is the engine's ``board.BoardLayout``. ``cell_radius`` is
        the half-size of the plain square cells drawn only when a display
        layout has no rotated cell outlines.
        """

        self.layout = layout
        self.display = _display_layout_for(layout)
        self.cell_radius = 15

    def draw(
        self,
        surface: pygame.Surface,
        game,
        fonts: dict[str, pygame.font.Font],
        legal_moves: list[Move] | None = None,
        animated_positions: dict[tuple[int, int], tuple[float, float]] | None = None,
    ) -> None:
        """Draw the complete board for the current animation frame.

        Args:
            surface: The pygame surface (usually the window) to paint on.
            game: The ``LudoGame`` whose tokens and names are shown.
            fonts: The shell's font table, used for banners and pawn numbers.
            legal_moves: Moves to highlight: a white ring on each movable pawn
                and a gold ring on its landing cell.
            animated_positions: In-flight pixels for pawns still hopping.

        Beginner note: pygame paints like layers of paper, so later calls
        cover earlier ones. The order below (table, yards, track, lanes,
        centre, highlights, pawns) keeps pawns on top of everything else.
        """

        legal_moves = legal_moves or []
        animated_positions = animated_positions or {}
        self._draw_table(surface)
        if self.layout.total_players == 4:
            self._draw_square_homes(surface, game, fonts)
        else:
            self._draw_radial_homes(surface, game, fonts)
        self._draw_track(surface)
        self._draw_home_lanes(surface)
        self._draw_center_home(surface, game)
        pins = self.token_pins(game, animated_positions)
        self._draw_move_highlights(surface, legal_moves, pins)
        self._draw_tokens(surface, game, fonts, pins)

    def token_pins(
        self,
        game,
        animated_positions: dict[TokenKey, Point] | None = None,
    ) -> dict[TokenKey, tuple[Point, int]]:
        """Return every pawn's drawn ``(centre, radius)``, in drawing order.

        This is the ONLY place that decides where a pawn appears on screen.
        Pawns whose logical cells round to the same point (any colours, on a
        safe square, a start square, a lane cell, or the finish) fan out
        around that point as smaller pins (``STACK_PIN_RADIUS``), so every
        number stays readable; a lone pawn sits exactly on its cell centre at
        full size.
        Drawing, move highlights, and click hit-testing all read these pins,
        so a click always measures against what the player actually sees.

        ``animated_positions`` holds the shell's in-flight pixel for a pawn
        that is still hopping; the fan offset is added on top of it.
        """

        animated_positions = animated_positions or {}
        cells: dict[tuple[int, int], list[TokenKey]] = {}
        bases: dict[TokenKey, Point] = {}
        for player_index, player in enumerate(game.players):
            for token_index, token in enumerate(player.tokens):
                key = (player_index, token_index)
                base = self.position_for(player_index, token.steps, token_index)
                bases[key] = base
                # Group pawns by their rounded cell centre, so pawns on the
                # same cell (whatever their step counts) share one fan.
                cells.setdefault((round(base[0]), round(base[1])), []).append(key)

        # A pair fans out side by side with its nearest occupied neighbour cell
        # (perpendicular to the line joining them), so two stacks on adjacent
        # cells sit a full cell apart even where the path bends. With no
        # neighbour in range, it fans out across its own path instead.
        across: dict[tuple[int, int], Point] = {}
        for cell, occupants in cells.items():
            if len(occupants) != 2:
                continue
            here = bases[occupants[0]]
            nearest = min(
                (
                    (math.dist(here, bases[others[0]]), bases[others[0]])
                    for other, others in cells.items()
                    if other != cell
                ),
                default=None,
            )
            if nearest is not None and nearest[0] <= PAIR_NEIGHBOUR_RANGE:
                toward = (nearest[1][0] - here[0], nearest[1][1] - here[1])
                across[cell] = _pair_axis(toward)
            else:
                player_index, token_index = occupants[0]
                steps = game.players[player_index].tokens[token_index].steps
                across[cell] = _pair_axis(self._path_direction(player_index, steps))

        pins: dict[TokenKey, tuple[Point, int]] = {}
        for player_index, player in enumerate(game.players):
            for token_index in range(len(player.tokens)):
                key = (player_index, token_index)
                base = bases[key]
                cell = (round(base[0]), round(base[1]))
                occupants = cells[cell]
                offset = _stack_offset(occupants.index(key), len(occupants), across.get(cell))
                drawn = animated_positions.get(key, base)
                radius = TOKEN_PIN_RADIUS if len(occupants) == 1 else STACK_PIN_RADIUS
                pins[key] = ((drawn[0] + offset[0], drawn[1] + offset[1]), radius)
        return pins

    def _path_direction(self, player_index: int, steps: int) -> Point:
        """Return the on-screen direction of a pawn's path through its cell at ``steps``.

        The direction runs from the pawn's previous cell to its next one, so
        on a corner it follows the bend's middle rather than either leg. At
        either end of the path the cell itself stands in for the missing
        neighbour.
        """

        behind = self.position_for(player_index, max(0, steps - 1))
        ahead = self.position_for(player_index, min(self.layout.finish_steps, steps + 1))
        return (ahead[0] - behind[0], ahead[1] - behind[1])

    def move_at_pos(self, pos: tuple[int, int], moves: list[Move], game) -> Move | None:
        """Return the legal move whose drawn pawn is nearest the click, if any.

        Every highlighted pawn within ``TOKEN_HIT_RADIUS`` of the click is a
        candidate and the closest one wins. Taking the first match instead
        would let a neighbouring pawn steal the click wherever two hit
        circles overlap, which happens on the tight 6P board.
        """

        pins = self.token_pins(game)
        px, py = pos
        candidates: list[tuple[float, Move]] = []
        for move in moves:
            center, _radius = pins[(move.player_index, move.token_index)]
            distance = math.hypot(px - center[0], py - center[1])
            if distance <= TOKEN_HIT_RADIUS:
                candidates.append((distance, move))
        if not candidates:
            return None
        # ``min`` keeps the first of equally near candidates, so ties are stable.
        return min(candidates, key=lambda candidate: candidate[0])[1]

    def position_for(self, player_index: int, steps: int, token_index: int = 0) -> Point:
        """Return the rendered coordinate for a token.

        This mirrors ``BoardLayout.position_for`` but reads from ``self.display``
        so square-mode tokens, highlights, and clicks all share the same visual
        coordinate system.
        """

        if steps < 0:
            slots = self.display.yard_positions[player_index]
            return slots[token_index % len(slots)]
        track_index = self.layout.track_index(player_index, steps)
        if track_index is not None:
            return self.display.track_positions[track_index]
        lane_index = self.layout.home_lane_index(steps)
        if lane_index is None:
            return self.display.center
        return self.display.home_lanes[player_index][lane_index]

    def _draw_table(self, surface: pygame.Surface) -> None:
        """Draw the raised board base that sits on the wallpaper."""

        if self.layout.total_players == 4:
            board = pygame.Rect(SQUARE_LEFT - 6, SQUARE_TOP - 6, SQUARE_SIZE + 12, SQUARE_SIZE + 12)
            theme.draw_shadowed_rect(surface, board, theme.CREAM, border=theme.BOARD_EDGE, radius=8)
            return

        # One convex cream slab behind the whole radial board, so the arms and
        # yard wedges read as a single physical game board.
        theme.draw_shadowed_polygon(
            surface,
            [_ipoint(point) for point in self.display.silhouette],
            theme.CREAM,
            border=theme.BOARD_EDGE,
            border_width=4,
        )

    def draw_static(self, surface: pygame.Surface) -> None:
        """Draw the empty board without tokens, banners, or highlights.

        The setup screen uses this to render true-to-life preview thumbnails
        of each board shape before a game exists.
        """

        self._draw_table(surface)
        if self.layout.total_players == 4:
            self._draw_square_yards(surface)
        else:
            self._draw_radial_yards(surface)
        self._draw_track(surface)
        self._draw_home_lanes(surface)
        self._draw_center_home(surface, None)

    def banner_rects(self) -> list[pygame.Rect]:
        """Return every seat's name-banner rectangle, in seat order.

        Square-board banners sit outside the board: above the two top yards
        and below the two bottom yards, never over track cells. Radial
        banners sit on each yard's outer edge at the layout's banner anchor.
        """

        rects: list[pygame.Rect] = []
        if self.layout.total_players == 4:
            for yard in _square_home_rects():
                above = yard.centery < self.display.center[1]
                label_y = yard.y - SQUARE_BANNER_GAP if above else yard.bottom + SQUARE_BANNER_GAP
                rect = pygame.Rect(0, 0, BANNER_WIDTH, BANNER_HEIGHT)
                rect.center = (yard.centerx, label_y)
                rects.append(rect)
            return rects
        for anchor in self.display.banner_anchors:
            rect = pygame.Rect(0, 0, BANNER_WIDTH, BANNER_HEIGHT)
            rect.center = _ipoint(anchor)
            rects.append(rect)
        return rects

    def _draw_banners(self, surface: pygame.Surface, game, fonts: dict[str, pygame.font.Font]) -> None:
        """Draw every player's name banner at its ``banner_rects`` slot."""

        for player_index, rect in enumerate(self.banner_rects()):
            color = self.display.seat_colors[player_index]
            theme.draw_player_banner(surface, rect, color, game.players[player_index].name, fonts)

    def _draw_square_homes(self, surface: pygame.Surface, game, fonts: dict[str, pygame.font.Font]) -> None:
        """Draw the four square yards plus each player's name banner."""

        self._draw_square_yards(surface)
        self._draw_banners(surface, game, fonts)

    def _draw_square_yards(self, surface: pygame.Surface) -> None:
        """Draw four large square home yards like a classic Ludo board."""

        for player_index, yard in enumerate(_square_home_rects()):
            positions = self.display.yard_positions[player_index]
            color = self.display.seat_colors[player_index]
            theme.draw_shadowed_rect(surface, yard, color, border=theme.BOARD_EDGE, radius=8)
            inner = yard.inflate(-92, -92)
            pygame.draw.rect(surface, WHITE, inner, border_radius=5)
            pygame.draw.rect(surface, theme.BOARD_EDGE, inner, 2, border_radius=5)
            self._draw_yard_slots(surface, positions, color)

    def _draw_radial_homes(self, surface: pygame.Surface, game, fonts: dict[str, pygame.font.Font]) -> None:
        """Draw the radial yard wedges plus each player's name banner."""

        self._draw_radial_yards(surface)
        self._draw_banners(surface, game, fonts)

    def _draw_radial_yards(self, surface: pygame.Surface) -> None:
        """Draw the triangular yard wedges between the radial board arms.

        Each seat's yard is drawn in three layers: the coloured triangle from
        ``DisplayLayout.yard_frames`` with a drop shadow and dark border, a
        smaller white triangle inside it, and finally the four round parking
        spots from ``yard_positions``.

        Beginner note: the white triangle is the coloured one scaled down
        toward its centroid (the average of its three corners). Moving every
        corner 62% of the way from the centroid gives a same-shaped triangle
        that is 62% as large and stays centred in the wedge.
        """

        for player_index, positions in enumerate(self.display.yard_positions):
            color = self.display.seat_colors[player_index]
            frame = self.display.yard_frames[player_index]
            theme.draw_shadowed_polygon(
                surface,
                [_ipoint(point) for point in frame],
                color,
                border=theme.BOARD_EDGE,
                border_width=4,
            )
            # A smaller white triangle inside the coloured wedge holds the
            # 2x2 token parking cluster, like the reference boards.
            centroid = _average_point(frame)
            inner = [
                _ipoint(
                    (
                        centroid[0] + (point[0] - centroid[0]) * 0.62,
                        centroid[1] + (point[1] - centroid[1]) * 0.62,
                    )
                )
                for point in frame
            ]
            pygame.draw.polygon(surface, WHITE, inner)
            pygame.draw.polygon(surface, theme.BOARD_EDGE, inner, 2)
            self._draw_yard_slots(surface, positions, color)

    def _draw_yard_slots(
        self,
        surface: pygame.Surface,
        positions: tuple[tuple[float, float], ...],
        color: tuple[int, int, int],
    ) -> None:
        """Paint the empty circular parking spots inside a player's home."""

        for point in positions:
            center = _ipoint(point)
            # Antialiased circles keep the round parking spots smooth-edged.
            pygame.draw.aacircle(surface, theme.darken(color, YARD_RING_DARKEN), center, YARD_SLOT_RADIUS)
            pygame.draw.aacircle(surface, WHITE, center, YARD_SLOT_INNER_RADIUS)
            pygame.draw.aacircle(surface, theme.BOARD_EDGE, center, YARD_SLOT_INNER_RADIUS, YARD_SLOT_EDGE_WIDTH)

    def _draw_track(self, surface: pygame.Surface) -> None:
        """Draw the shared track: white cells, coloured start squares, stars and arrows.

        A cell is a rotated polygon on the radial boards and a plain square on the
        four-player board. Start squares take their owner's colour and carry an arrow
        in the direction of travel; the other safe squares carry a star.
        """

        for index, point in enumerate(self.display.track_positions):
            owner = _owner_for_start(index, self.layout.start_indices)
            fill = WHITE
            border = theme.BOARD_EDGE
            if owner is not None:
                fill = theme.brighten(self.display.seat_colors[owner], START_CELL_BRIGHTEN)
            if self.display.track_cells:
                self._draw_display_cell(surface, self.display.track_cells[index], fill, border)
            else:
                rect = _cell_rect(point, self.cell_radius)
                pygame.draw.rect(surface, fill, rect, border_radius=2)
                pygame.draw.rect(surface, border, rect, 2, border_radius=2)
            if index in self.layout.safe_indices:
                theme.draw_star(surface, point, 13, theme.BOARD_EDGE, fill=WHITE)
            if owner is not None:
                self._draw_start_arrow(surface, owner, point, fill)

    def _draw_start_arrow(
        self,
        surface: pygame.Surface,
        player_index: int,
        point: tuple[float, float],
        cell_fill: tuple[int, int, int],
    ) -> None:
        """Draw an arrow on a start square showing the first movement direction.

        The square itself carries the seat colour, so the arrow uses whichever
        of white or dark ink stands out on it (``theme.readable_on``); an
        arrow in the seat's own colour would vanish into its square.
        """

        next_index = (self.layout.start_indices[player_index] + 1) % self.layout.track_length
        next_point = self.display.track_positions[next_index]
        angle = math.atan2(next_point[1] - point[1], next_point[0] - point[0])
        theme.draw_arrow(surface, point, angle, theme.readable_on(cell_fill), length=22)

    def _draw_home_lanes(self, surface: pygame.Surface) -> None:
        """Draw each player's private path into the centre, in a light tint of their colour.

        As on the track, radial boards have rotated cells and the four-player board
        plain squares.
        """

        for player_index, lane in enumerate(self.display.home_lanes):
            color = self.display.seat_colors[player_index]
            for lane_index, point in enumerate(lane):
                if self.display.home_lane_cells:
                    self._draw_display_cell(
                        surface,
                        self.display.home_lane_cells[player_index][lane_index],
                        theme.brighten(color, 22),
                        theme.BOARD_EDGE,
                    )
                else:
                    rect = _cell_rect(point, self.cell_radius)
                    pygame.draw.rect(surface, theme.brighten(color, 22), rect, border_radius=2)
                    pygame.draw.rect(surface, theme.BOARD_EDGE, rect, 2, border_radius=2)

    def _draw_display_cell(
        self,
        surface: pygame.Surface,
        cell: DisplayCell,
        fill: tuple[int, int, int],
        border: tuple[int, int, int],
    ) -> None:
        """Draw one rotated radial board cell."""

        points = [_ipoint(point) for point in cell.corners]
        pygame.draw.polygon(surface, fill, points)
        pygame.draw.polygon(surface, border, points, 2)

    def _draw_center_home(self, surface: pygame.Surface, game=None) -> None:
        """Draw the multicolor finish area in the board center.

        ``game`` may be ``None`` for static preview renders; the hub die then
        shows a blank face instead of the last roll.
        """

        if self.layout.total_players == 4:
            self._draw_square_center_home(surface)
            return

        # Radial hub: one coloured wedge per seat, each facing the arm whose
        # home column ends on that hub edge, with the live die on top.
        hub = self.display.hub_polygon
        center = _ipoint(self.display.center)
        shadow = [(x + 0, y + 6) for x, y in (_ipoint(point) for point in hub)]
        theme.draw_shadow_polygon(surface, shadow)
        for seat in range(self.layout.total_players):
            # Wedge ``seat`` spans hub corners ``seat - 1`` and ``seat``; for
            # seat 0, Python's ``hub[-1]`` wraps around to the last corner.
            wedge = [
                center,
                _ipoint(hub[seat - 1]),
                _ipoint(hub[seat]),
            ]
            pygame.draw.polygon(surface, self.display.seat_colors[seat], wedge)
        pygame.draw.polygon(surface, theme.BOARD_EDGE, [_ipoint(point) for point in hub], 3)
        die_size = 44
        die_rect = pygame.Rect(0, 0, die_size, die_size)
        die_rect.center = center
        theme.draw_die_face(surface, die_rect, game.last_roll if game is not None else None)

    def _draw_square_center_home(self, surface: pygame.Surface) -> None:
        """Draw the four colored triangles in the classic square board center."""

        center_rect = _square_center_rect()
        cx, cy = center_rect.center
        # Each finish wedge points at the seat that owns it: seat 0 arrives
        # from the bottom edge, then clockwise seats 1..3 arrive from the
        # left, top, and right edges.
        wedges = [
            [center_rect.bottomleft, center_rect.bottomright, (cx, cy)],
            [center_rect.topleft, center_rect.bottomleft, (cx, cy)],
            [center_rect.topleft, center_rect.topright, (cx, cy)],
            [center_rect.topright, center_rect.bottomright, (cx, cy)],
        ]
        for player_index, points in enumerate(wedges):
            pygame.draw.polygon(surface, self.display.seat_colors[player_index], points)
            pygame.draw.polygon(surface, theme.BOARD_EDGE, points, 2)
        pygame.draw.circle(surface, theme.HUD_DARK, (cx, cy), 24)
        pygame.draw.circle(surface, theme.WALLPAPER_BLUE, (cx, cy), 17)
        pygame.draw.circle(surface, WHITE, (cx, cy), 5)

    def _draw_move_highlights(
        self,
        surface: pygame.Surface,
        moves: list[Move],
        pins: dict[TokenKey, tuple[Point, int]],
    ) -> None:
        """Ring clickable pawns (where they are drawn) and their destinations."""

        for move in moves:
            start, _radius = pins[(move.player_index, move.token_index)]
            _draw_edged_ring(surface, start, MOVE_RING_RADIUS, WHITE)
            landing = self.position_for(move.player_index, move.to_steps, move.token_index)
            _draw_edged_ring(surface, landing, LANDING_RING_RADIUS, GOLD)

    def _draw_tokens(
        self,
        surface: pygame.Surface,
        game,
        fonts: dict[str, pygame.font.Font],
        pins: dict[TokenKey, tuple[Point, int]],
    ) -> None:
        """Draw all player pawns as glossy pin-shaped tokens at their pins."""

        for (player_index, token_index), (center, radius) in pins.items():
            color = game.players[player_index].color
            theme.draw_token_pin(surface, center, color, radius=radius, label=str(token_index + 1), fonts=fonts)


def _display_layout_for(layout) -> DisplayLayout:
    """Return renderer coordinates while preserving the engine's indexes."""

    if layout.total_players == 4:
        return _square_display_layout(layout)
    return _radial_display_layout(layout)


# One quarter of the classic 15x15 cross, written for seat 0 (Player 1, blue,
# bottom-left yard). Cell 0 is the seat's colored start square, directly beside
# its yard, and the cells continue CLOCKWISE around the board: up the bottom
# arm's left column, west along the west arm's bottom row, then up the west
# tip. Rotating this template 90 degrees clockwise per seat builds the full
# 52-cell loop, which keeps every seat's start square, home column, and yard
# aligned by construction. A seat's own 51-cell lap stops one cell short of
# the loop: its last shared cell is the tip cell straight below its home
# column, e.g. (7, 14) for seat 0, and it never visits the corner (6, 14).
SQUARE_QUARTER_TRACK: tuple[tuple[int, int], ...] = (
    (6, 13), (6, 12), (6, 11), (6, 10), (6, 9),
    (5, 8), (4, 8), (3, 8), (2, 8), (1, 8), (0, 8),
    (0, 7), (0, 6),
)

# Seat 0's private home column: entered from the bottom edge, climbing the
# middle column toward the center. The final cell sits inside the 3x3 center
# square, underneath that seat's colored finish wedge.
SQUARE_HOME_LANE: tuple[tuple[int, int], ...] = (
    (7, 13), (7, 12), (7, 11), (7, 10), (7, 9), (7, 8),
)


def _rotate_cell_cw(cell: tuple[int, int], quarter_turns: int) -> tuple[int, int]:
    """Rotate a 15x15 grid cell clockwise by 90-degree steps around the center.

    Beginner note: one clockwise quarter turn on a y-down grid maps
    ``(col, row)`` to ``(14 - row, col)``. For example the bottom-left area
    (small col, large row) moves to the top-left (small col, small row).
    """

    col, row = cell
    for _ in range(quarter_turns % 4):
        col, row = GRID_CELLS - 1 - row, col
    return col, row


def _square_display_layout(layout) -> DisplayLayout:
    """Build classic 15-by-15 Ludo coordinates for the four-player board.

    The 52-cell track is seat 0's 13-cell quarter (``SQUARE_QUARTER_TRACK``)
    followed by the same quarter rotated once, twice and three times, so
    track index ``13 * seat`` is each seat's start square, matching the
    engine's ``start_indices``. Home lanes are rotated the same way and the
    board centre is grid cell (7, 7).
    """

    # The loop is written once, for seat 0, and turned for the others. The
    # outer ``for`` is the seat, so the quarters follow each other clockwise.
    track_cells = [
        _rotate_cell_cw(cell, seat)
        for seat in range(layout.total_players)
        for cell in SQUARE_QUARTER_TRACK
    ]
    home_lanes = tuple(
        tuple(_grid_center(*_rotate_cell_cw(cell, seat)) for cell in SQUARE_HOME_LANE)
        for seat in range(layout.total_players)
    )
    yard_positions = tuple(_square_yard_slots(yard) for yard in _square_home_rects())
    return DisplayLayout(
        total_players=layout.total_players,
        seat_colors=seat_colors(layout.total_players),
        track_positions=tuple(_grid_center(col, row) for col, row in track_cells),
        home_lanes=home_lanes,
        yard_positions=yard_positions,
        center=_grid_center(7, 7),
        radius=SQUARE_SIZE / 2,
        cell_size=SQUARE_CELL,
    )


def _square_yard_slots(yard: pygame.Rect) -> tuple[Point, ...]:
    """Return four token parking spots centered inside one corner yard."""

    spread = 36
    return (
        (yard.centerx - spread, yard.centery - spread),
        (yard.centerx + spread, yard.centery - spread),
        (yard.centerx - spread, yard.centery + spread),
        (yard.centerx + spread, yard.centery + spread),
    )


def _radial_display_layout(layout) -> DisplayLayout:
    """Build a compact convex radial board for five or six players.

    Layout rules, mirroring the classic square board:

    - Seat 0's yard triangle points at the bottom of the screen and seats
      continue clockwise, one yard wedge between every pair of arms.
    - Each arm carries two white lanes plus a coloured home column. A token
      arrives near the hub, runs OUT along the lane away from its owner's
      yard, crosses the tip cell, and runs back IN along the lane beside the
      owner's yard, so the overall loop is clockwise.
    - The start cell is the inbound lane's second cell, right beside the
      seat's own yard, exactly like the square board's start square. The
      inbound lane's outermost cell is the corner a seat's own lap skips.
    - A lap ends on the arm tip, directly above the home column's first
      cell, so the token hops straight in; the column then marches inward
      and finishes at the hub.
    """

    total = layout.total_players
    spec = RADIAL_SPECS[total]
    center = RADIAL_CENTER
    home_length = HOME_LENGTH

    path_cells: list[DisplayCell] = []
    home_lane_cells: list[tuple[DisplayCell, ...]] = []
    yard_positions: list[tuple[Point, ...]] = []
    yard_frames: list[tuple[Point, ...]] = []
    banner_anchors: list[Point] = []

    for seat in range(total):
        # Two unit vectors describe the arm: ``outward`` points along it, away
        # from the hub, and ``tangent`` points sideways across it. Every cell
        # is then just a distance out and a distance to the side.
        arm_angle = _seat_arm_angle(seat, total)
        outward = _unit(arm_angle)
        tangent = (-outward[1], outward[0])

        # Outbound lane (away from the hub), tip, then inbound lane back to
        # the hub. The +tangent side faces this seat's own yard wedge.
        arm: list[DisplayCell] = []
        for step in range(home_length):
            distance = spec.inner_radius + step * spec.cell_step
            arm.append(_radial_cell(center, outward, tangent, distance, -spec.lane_offset, spec.cell_size))
        tip_distance = spec.inner_radius + home_length * spec.cell_step
        arm.append(_radial_cell(center, outward, tangent, tip_distance, 0.0, spec.cell_size))
        for step in range(home_length):
            arm.append(
                _radial_cell(
                    center,
                    outward,
                    tangent,
                    spec.inner_radius + (home_length - 1 - step) * spec.cell_step,
                    spec.lane_offset,
                    spec.cell_size,
                )
            )
        path_cells.extend(arm)

        home_lane_cells.append(
            tuple(
                _radial_cell(
                    center,
                    outward,
                    tangent,
                    spec.inner_radius + (home_length - 1 - step) * spec.cell_step,
                    0.0,
                    spec.cell_size,
                )
                for step in range(home_length)
            )
        )

        yard_angle = _seat_yard_angle(seat, total)
        yard_frames.append(_radial_yard_frame(center, yard_angle, spec))
        yard_positions.append(_radial_yard_slots(center, yard_angle, spec))
        banner_anchors.append(_radial_banner_anchor(center, yard_angle, spec))

    # Rotate the concatenated arm path so index 0 is seat 0's start cell: the
    # inbound lane's second cell (past the outbound lane and the tip, plus
    # the skipped corner). The lap's last cell is then the arm tip above
    # lane[0]. Engine start indices are 13 * seat, and the same rotation
    # aligns every other seat by symmetry.
    entry_offset = home_length + 2
    track_cells = path_cells[entry_offset:] + path_cells[:entry_offset]

    # The hub's corners point at the yards, so each of its edges faces an arm.
    # It stops just short of the innermost cells.
    hub_polygon = tuple(
        _polar(center, _seat_yard_angle(seat, total), spec.inner_radius - 0.55 * spec.cell_step)
        for seat in range(total)
    )
    # The cream slab is the tightest outline around every cell and yard, pushed
    # out a little so nothing touches its edge.
    hull_points: list[Point] = []
    for cell in track_cells:
        hull_points.extend(cell.corners)
    for frame in yard_frames:
        hull_points.extend(frame)
    silhouette = tuple(_inflate_from(center, _convex_hull(hull_points), 14.0))

    return DisplayLayout(
        total_players=total,
        seat_colors=seat_colors(total),
        track_positions=tuple(cell.center for cell in track_cells),
        home_lanes=tuple(tuple(cell.center for cell in lane) for lane in home_lane_cells),
        yard_positions=tuple(yard_positions),
        center=center,
        radius=spec.yard_base_radius,
        cell_size=spec.cell_size,
        track_cells=tuple(track_cells),
        home_lane_cells=tuple(home_lane_cells),
        yard_frames=tuple(yard_frames),
        silhouette=silhouette,
        hub_polygon=hub_polygon,
        banner_anchors=tuple(banner_anchors),
    )


def _seat_arm_angle(seat: int, total_players: int) -> float:
    """Return the direction of one seat's arm, in radians.

    Seat 0's yard points straight down (pi/2 in y-down screen coordinates),
    and its arm sits one half-sector anti-clockwise of the yard. Increasing
    the angle moves clockwise on screen.
    """

    return math.pi / 2 - math.pi / total_players + math.tau * seat / total_players


def _seat_yard_angle(seat: int, total_players: int) -> float:
    """Return the direction of one seat's yard wedge, between two arms."""

    return math.pi / 2 + math.tau * seat / total_players


def _unit(angle: float) -> Point:
    """Return the unit vector for ``angle`` in y-down screen coordinates."""

    return math.cos(angle), math.sin(angle)


def _polar(center: Point, angle: float, radius: float) -> Point:
    """Return the point ``radius`` pixels from ``center`` along ``angle``."""

    return center[0] + math.cos(angle) * radius, center[1] + math.sin(angle) * radius


def _radial_yard_frame(center: Point, yard_angle: float, spec: RadialSpec) -> tuple[Point, ...]:
    """Return the colored yard triangle: apex toward the hub, base outward."""

    return (
        _polar(center, yard_angle, spec.yard_apex_radius),
        _polar(center, yard_angle - spec.yard_half_angle, spec.yard_base_radius),
        _polar(center, yard_angle + spec.yard_half_angle, spec.yard_base_radius),
    )


def _radial_yard_slots(center: Point, yard_angle: float, spec: RadialSpec) -> tuple[Point, ...]:
    """Return four token parking spots in a 2x2 grid inside one yard.

    The grid is turned to follow the yard: "sideways" runs along ``tangent`` and
    "deeper" along ``outward``, away from the hub.
    """

    base = _polar(center, yard_angle, spec.token_radius)
    outward = _unit(yard_angle)
    tangent = (-outward[1], outward[0])
    spread = spec.token_spread
    offsets = ((-spread, -spread), (spread, -spread), (-spread, spread), (spread, spread))
    return tuple(
        (
            base[0] + tangent[0] * side + outward[0] * depth,
            base[1] + tangent[1] * side + outward[1] * depth,
        )
        for side, depth in offsets
    )


def _radial_banner_anchor(center: Point, yard_angle: float, spec: RadialSpec) -> Point:
    """Return the name-banner centre just beyond the outer edge of one yard.

    The yard triangle's flat outer edge lies ``yard_base_radius * cos(half
    angle)`` from the hub along the yard's direction. The banner centre is
    pushed past that edge by the banner's own reach along the same direction
    (half-width times |cos| plus half-height times |sin|) plus ``BANNER_GAP``.

    Beginner note: a wide, short banner reaches much further sideways than
    up or down, so a banner beside a side yard must sit further out than one
    below the bottom yard. Measuring the reach along the yard direction
    handles every angle with one formula. ``banner_radius`` is a floor that
    keeps short reaches from hugging the yard. Finally the whole banner is
    clamped onto the canvas.
    """

    direction = _unit(yard_angle)
    half_width = BANNER_WIDTH / 2
    half_height = BANNER_HEIGHT / 2
    reach = half_width * abs(direction[0]) + half_height * abs(direction[1])
    outer_edge = spec.yard_base_radius * math.cos(spec.yard_half_angle)
    distance = max(spec.banner_radius, outer_edge + reach + BANNER_GAP)
    x, y = _polar(center, yard_angle, distance)
    min_x = half_width + BANNER_SCREEN_MARGIN
    min_y = half_height + BANNER_SCREEN_MARGIN
    return (
        max(min_x, min(SCREEN_WIDTH - min_x, x)),
        max(min_y, min(SCREEN_HEIGHT - min_y, y)),
    )


def _convex_hull(points: list[Point]) -> list[Point]:
    """Return the convex hull of ``points`` using the monotone chain scan.

    Beginner note: the convex hull is the outline a rubber band would make
    if stretched around every point. Andrew's monotone chain sorts the points
    left to right, then builds the lower edge and the upper edge, dropping
    any point that would make the outline bend inward. The radial boards use
    it to outline the cream slab behind all the cells and yards.
    """
    unique = sorted(set(points))
    if len(unique) <= 2:
        return unique

    def cross(o: Point, a: Point, b: Point) -> float:
        """Return the 2-D cross product of ``o->a`` and ``o->b``.

        It is positive when ``o, a, b`` turn counter-clockwise (in maths
        orientation), negative for a clockwise turn, and zero when the three
        points are in a line. The hull scan pops points that do not make a
        positive turn.
        """
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    # Walk left to right along the bottom. Whenever the newest point makes the
    # outline bend inwards (or run straight), the point before it was not a
    # corner after all, so drop it.
    lower: list[Point] = []
    for point in unique:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], point) <= 0:
            lower.pop()
        lower.append(point)
    # The same walk back, right to left, gives the other edge.
    upper: list[Point] = []
    for point in reversed(unique):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], point) <= 0:
            upper.pop()
        upper.append(point)
    # Each edge ends where the other begins; leave those two shared points out
    # once.
    return lower[:-1] + upper[:-1]


def _inflate_from(center: Point, points: list[Point], padding: float) -> list[Point]:
    """Push hull points radially away from ``center`` by ``padding`` pixels."""

    inflated: list[Point] = []
    for x, y in points:
        dx = x - center[0]
        dy = y - center[1]
        length = math.hypot(dx, dy) or 1.0
        scale = (length + padding) / length
        inflated.append((center[0] + dx * scale, center[1] + dy * scale))
    return inflated


def _grid_center(col: int, row: int) -> Point:
    """Convert a 15-by-15 Ludo grid cell into a screen coordinate."""

    return (
        SQUARE_LEFT + col * SQUARE_CELL + SQUARE_CELL / 2,
        SQUARE_TOP + row * SQUARE_CELL + SQUARE_CELL / 2,
    )


def _square_home_rects() -> tuple[pygame.Rect, ...]:
    """Return the four large corner yards, in clockwise seat order.

    Seat 0 (Player 1) owns the bottom-left corner, then seats continue
    clockwise: top-left, top-right, bottom-right.
    """

    # The 15 columns are 6 for a yard, 3 for the arm between, and 6 for the
    # next yard, so the second yard starts at column 9. Rows work the same way.
    cell = SQUARE_CELL
    return (
        pygame.Rect(SQUARE_LEFT, SQUARE_TOP + cell * 9, cell * 6, cell * 6),
        pygame.Rect(SQUARE_LEFT, SQUARE_TOP, cell * 6, cell * 6),
        pygame.Rect(SQUARE_LEFT + cell * 9, SQUARE_TOP, cell * 6, cell * 6),
        pygame.Rect(SQUARE_LEFT + cell * 9, SQUARE_TOP + cell * 9, cell * 6, cell * 6),
    )


def _square_center_rect() -> pygame.Rect:
    """Return the middle 3-by-3 area where home lanes meet."""

    return pygame.Rect(SQUARE_LEFT + SQUARE_CELL * 6, SQUARE_TOP + SQUARE_CELL * 6, SQUARE_CELL * 3, SQUARE_CELL * 3)


def _radial_cell(
    center: Point,
    outward: Point,
    tangent: Point,
    distance: float,
    lane_offset: float,
    size: float,
) -> DisplayCell:
    """Build one square cell of a radial board, turned to follow its arm.

    ``distance`` is how far its centre lies from the hub, and ``lane_offset`` how
    far to the side of the arm's middle line (0 for the home column, plus or
    minus for the two track lanes). ``size`` is the side of the square.
    """

    cell_center = (
        center[0] + outward[0] * distance + tangent[0] * lane_offset,
        center[1] + outward[1] * distance + tangent[1] * lane_offset,
    )
    half = size / 2
    corners = (
        _offset_point(cell_center, outward, tangent, -half, -half),
        _offset_point(cell_center, outward, tangent, half, -half),
        _offset_point(cell_center, outward, tangent, half, half),
        _offset_point(cell_center, outward, tangent, -half, half),
    )
    return DisplayCell(center=cell_center, corners=corners)


def _offset_point(base: Point, outward: Point, tangent: Point, along: float, across: float) -> Point:
    """Offset a point along the radial and tangent axes."""

    return (
        base[0] + outward[0] * along + tangent[0] * across,
        base[1] + outward[1] * along + tangent[1] * across,
    )


def _draw_edged_ring(surface: pygame.Surface, center: Point, radius: int, color: Color) -> None:
    """Draw a highlight ring band of ``color`` with a dark edge on both sides.

    Beginner note: ``pygame.draw.circle`` with a width paints a band inward
    from ``radius``. Painting a wider dark band first and the coloured band on
    top leaves ``HIGHLIGHT_EDGE_WIDTH`` pixels of dark edge outside and inside.
    """

    point = _ipoint(center)
    edge_width = HIGHLIGHT_RING_WIDTH + 2 * HIGHLIGHT_EDGE_WIDTH
    pygame.draw.circle(surface, theme.BOARD_EDGE, point, radius + HIGHLIGHT_EDGE_WIDTH, edge_width)
    pygame.draw.circle(surface, color, point, radius, HIGHLIGHT_RING_WIDTH)


def _stack_offset(slot: int, count: int, across: Point | None = None) -> Point:
    """Return pawn ``slot``'s offset from the centre of a cell shared by ``count`` pawns.

    The pawns sit on the corners of a regular ``count``-sided polygon whose
    sides are ``STACK_SPACING`` long, so neighbours are always the same
    distance apart. Beginner note: a regular polygon with side ``s`` and
    ``k`` corners has corner radius ``s / (2 * sin(pi / k))``. The first
    corner is turned so the polygon's top edge is flat, which reads like a
    neat row of pawns. A lone pawn gets no offset at all.

    A pair given an ``across`` axis (a unit vector across its path) sits on
    that axis instead, the second pawn on its positive side.
    """

    if count <= 1:
        return (0.0, 0.0)
    if count == 2 and across is not None:
        distance = (slot - 0.5) * STACK_SPACING
        return (across[0] * distance, across[1] * distance)
    radius = STACK_SPACING / (2 * math.sin(math.pi / count))
    angle = -math.pi / 2 - math.pi / count + math.tau * slot / count
    return (math.cos(angle) * radius, math.sin(angle) * radius)


def _pair_axis(direction: Point) -> Point:
    """Return the unit vector across ``direction``, pointing down (or right).

    Pawns are drawn in order, so the pair's second pawn lands on top. Putting
    it below (or, on a vertical path, to the right of) the first one keeps
    the first pawn's number clear of the second pawn's downward pointer.
    """

    length = math.hypot(*direction) or 1.0
    ax, ay = -direction[1] / length, direction[0] / length
    if ay < -1e-9 or (abs(ay) <= 1e-9 and ax < 0):
        ax, ay = -ax, -ay
    return (ax, ay)


def _owner_for_start(index: int, start_indices: tuple[int, ...]) -> int | None:
    """Return which player owns a start square, or ``None``."""

    for owner, start in enumerate(start_indices):
        if index == start:
            return owner
    return None


def _cell_rect(point: tuple[float, float], radius: int) -> pygame.Rect:
    """Build a square pygame rect centered on a board coordinate."""

    return pygame.Rect(int(point[0] - radius), int(point[1] - radius), radius * 2, radius * 2)


def _average_point(points: tuple[tuple[float, float], ...]) -> tuple[float, float]:
    """Return the center point of a small cluster of coordinates."""

    return (
        sum(point[0] for point in points) / len(points),
        sum(point[1] for point in points) / len(points),
    )


def _ipoint(point: tuple[float, float]) -> tuple[int, int]:
    """Convert floating layout coordinates to integer pixels."""

    return int(point[0]), int(point[1])
