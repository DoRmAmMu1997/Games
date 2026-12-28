"""Screens, panels, buttons and dialogs -- everything drawn outside the board.

This module is pure presentation plus a small `Button` helper and layout
helpers. It never changes game state; `main.py` reads clicks and calls the
engine. Keeping it that way means the same engine drives both the UI and the
headless AI tests.
"""

from __future__ import annotations

import pygame

import board_data
import board_render
from canvas import Canvas, ScaledFont
from cards import format_card_text
from settings import (
    BG,
    BUTTON_FILL,
    CHANCE_CARD_COLOR,
    CHEST_CARD_COLOR,
    DANGER,
    DANGER_TEXT,
    DIM_LEVEL,
    GOLD,
    GROUP_COLORS,
    HIGHLIGHT,
    INK,
    PANEL_BG,
    PANEL_CARD,
    PANEL_CARD_CURRENT,
    PANEL_WIDTH,
    PANEL_X,
    PIP_RADIUS,
    PLAYER_DISC_RADIUS,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    SOFT,
    SUCCESS,
    WHITE,
)


# --------------------------------------------------------------------------
# Fonts and buttons
# --------------------------------------------------------------------------
def make_fonts(scale: float = 1.0) -> dict:
    """Create every font the game uses, rendered for a page drawn at `scale`.

    Called after pygame.init, and again whenever the page's size on the
    screen changes (in and out of fullscreen).
    """
    return {
        "tile": ScaledFont("arial", 12, scale=scale),
        # Smaller steps for board labels whose words do not fit at 12 px.
        "tile_mid": ScaledFont("arial", 11, scale=scale),
        "tile_min": ScaledFont("arial", 10, scale=scale),
        "tiny": ScaledFont("arial", 14, scale=scale),
        "small": ScaledFont("arial", 17, scale=scale),
        "med": ScaledFont("arial", 21, bold=True, scale=scale),
        "big": ScaledFont("arial", 30, bold=True, scale=scale),
        "huge": ScaledFont("arial", 52, bold=True, scale=scale),
        "title": ScaledFont("arial", 60, bold=True, scale=scale),
    }


# Clear space kept between a button's label and each side border, in pixels.
BUTTON_LABEL_MARGIN = 8


class Button:
    """A clickable rectangle with a label and a string `key` identifying it.

    Buttons are cheap throwaway objects: `main.py` rebuilds the whole list
    from the engine's state every frame, then uses the same list both to
    draw and to test clicks. A click is matched by `hit`, and the button's
    `key` (for example "roll" or "buy") names the action to run.

    Attributes: `rect` (screen area), `label` (the text shown), `key`,
    `enabled` (a disabled button is drawn greyed out and ignores clicks)
    and `color` (the fill colour).
    """

    def __init__(
        self,
        rect: pygame.Rect | tuple[int, int, int, int],
        label: str,
        key: str,
        enabled: bool = True,
        color: tuple[int, int, int] | None = None,
    ) -> None:
        """Create a button; `rect` may be a pygame.Rect or an (x, y, w, h) tuple.

        `color` defaults to the ordinary BUTTON_FILL from settings.
        """
        self.rect = pygame.Rect(rect)
        self.label = label
        self.key = key            # e.g. "roll", "buy", "end_turn"
        self.enabled = enabled
        self.color = color or BUTTON_FILL

    def draw(self, canvas: Canvas, fonts: dict, mouse: tuple[int, int]) -> None:
        """Draw the button, brightening it slightly while hovered."""
        hovered = self.enabled and self.rect.collidepoint(mouse)
        fill = self.color if self.enabled else (44, 52, 48)
        if hovered:
            # Lighten each channel, capped at 255 (the brightest value).
            fill = (min(255, fill[0] + 28), min(255, fill[1] + 28), min(255, fill[2] + 28))
        canvas.rect(fill, self.rect, border_radius=8)
        canvas.rect(INK, self.rect, 2, border_radius=8)
        ink = WHITE if self.enabled else SOFT
        text, font = self.fitted_label(fonts)
        canvas.text(font, text, self.rect.center, ink, center=True)

    def fitted_label(self, fonts: dict) -> tuple[str, ScaledFont]:
        """Return the label text and the font it is drawn in.

        The label keeps BUTTON_LABEL_MARGIN clear on both sides by measured
        width: the normal button font if it fits, else the smaller one, and
        as a last resort a shortened label.

        Beginner note:
        - Never assume a label's width. "arial" is a different typeface on
          each platform (some are 15% wider), so text that fits on one
          machine can cross the button border on another.
        """
        return _fit_line(fonts, ("small", "tiny"), self.label,
                         self.rect.width - 2 * BUTTON_LABEL_MARGIN)

    def hit(self, pos: tuple[int, int]) -> bool:
        """True if `pos` is inside an enabled button."""
        return self.enabled and self.rect.collidepoint(pos)


def _text(canvas, fonts, key, text, pos, color=WHITE, center=False):
    """Small helper: draw one line of text and return the page rect it fills."""
    canvas.text(fonts[key], text, pos, color, center=center)
    rect = pygame.Rect((0, 0), fonts[key].size(text))
    if center:
        rect.center = pos
    else:
        rect.topleft = pos
    return rect


# --------------------------------------------------------------------------
# Setup screen
# --------------------------------------------------------------------------
# The setup screen's left column, from its left steppers to its right ones.
_SETUP_LEFT, _SETUP_RIGHT = 90, 424
# Clear space between a value (theme or AI name) and the steppers beside it.
SETUP_VALUE_MARGIN = 8


def setup_sound_rect() -> pygame.Rect:
    """Screen rect of the setup screen's Sound toggle: just under Quit, the same size."""
    return pygame.Rect(SCREEN_WIDTH - 160, 80, 130, 40)


def setup_fullscreen_rect() -> pygame.Rect:
    """Screen rect of the setup screen's Fullscreen toggle: under Sound, right-aligned with it."""
    return pygame.Rect(SCREEN_WIDTH - 200, 130, 170, 40)


def sound_label(sound_on: bool) -> str:
    """The Sound toggle's label, saying whether sound is on now."""
    return f"Sound: {'On' if sound_on else 'Off'}"


def fullscreen_label(fullscreen: bool) -> str:
    """The Fullscreen toggle's label, saying whether the game covers the screen now."""
    return f"Fullscreen: {'On' if fullscreen else 'Off'}"


def setup_buttons(has_save: bool, sound_on: bool = True, fullscreen: bool = False) -> list:
    """Build the clickable buttons for the setup screen.

    `sound_on` and `fullscreen` set the labels of the two toggles under Quit.
    """
    buttons = [
        # The left column runs from the "-"/"<" steppers to the "+"/">"
        # ones; the values between them are fitted by `setup_value_line`.
        Button((_SETUP_LEFT, 250, 44, 44), "-", "humans_down"),
        Button((_SETUP_RIGHT - 44, 250, 44, 44), "+", "humans_up"),
        Button((_SETUP_LEFT, 380, 44, 44), "<", "theme_prev"),
        Button((_SETUP_RIGHT - 44, 380, 44, 44), ">", "theme_next"),
        Button((_SETUP_LEFT, 500, 44, 44), "<", "ai_profile_prev"),
        Button((_SETUP_RIGHT - 44, 500, 44, 44), ">", "ai_profile_next"),
        # Start and Resume span the same column, so their edges line up
        # with the steppers above them.
        Button((_SETUP_LEFT, 590, _SETUP_RIGHT - _SETUP_LEFT, 56), "Start Game", "start",
               color=(46, 116, 78)),
        # A way out of the setup screen without closing the window.
        Button((SCREEN_WIDTH - 160, 30, 130, 40), "Quit", "quit",
               color=(120, 60, 60)),
        Button(setup_sound_rect(), sound_label(sound_on), "toggle_sound"),
        Button(setup_fullscreen_rect(), fullscreen_label(fullscreen), "toggle_fullscreen"),
    ]
    if has_save:
        buttons.append(Button((_SETUP_LEFT, 660, _SETUP_RIGHT - _SETUP_LEFT, 50),
                              "Resume Saved Game", "resume", color=(58, 92, 140)))
    return buttons


def setup_value_line(fonts: dict, text: str) -> tuple[str, ScaledFont]:
    """Return a setup value's text and the font that fits it between its steppers.

    The big font is used when it fits by measured width, else the medium one.
    """
    room = (_SETUP_RIGHT - 44) - (_SETUP_LEFT + 44) - 2 * SETUP_VALUE_MARGIN
    return _fit_line(fonts, ("big", "med"), text, room)


def setup_name_field_rect(i: int) -> pygame.Rect:
    """Screen rect of the i-th human-player name box on the setup screen."""
    return pygame.Rect(620, 393 + i * 50, 330, 38)


def draw_setup(canvas, fonts, human_count, theme_key, buttons, mouse,
               stats, name_fields, active_field, ai_profile_key) -> None:
    """Draw the new-game setup screen.

    The left column holds the three steppers (number of humans, board
    theme, AI difficulty); the right-hand panel shows lifetime stats and a
    name box per human. `buttons` comes from `setup_buttons`, `mouse` is the
    cursor position for hover effects, `name_fields` holds the typed names,
    and `active_field` is the index of the focused name box (or None).
    """
    canvas.fill(BG)
    _text(canvas, fonts, "title", "MONOPOLY", (SCREEN_WIDTH // 2, 110),
          GOLD, center=True)
    _text(canvas, fonts, "small",
          "Four players. Choose how many are human -- the rest are AI.",
          (SCREEN_WIDTH // 2, 165), SOFT, center=True)

    _text(canvas, fonts, "med", "Human players", (90, 215))
    # Centre the digit and theme name between their stepper buttons so they
    # never overlap the arrows, however long the theme name is.
    _text(canvas, fonts, "huge", str(human_count), ((_SETUP_LEFT + _SETUP_RIGHT) // 2, 272),
          WHITE, center=True)

    _text(canvas, fonts, "med", "Board", (90, 345))
    _draw_setup_value(canvas, fonts, str(board_data.THEMES[theme_key]["name"]), 402)

    _text(canvas, fonts, "med", "AI Difficulty", (90, 465))
    _draw_setup_value(canvas, fonts, ai_profile_key.replace("_", " ").title(), 522)

    _draw_setup_info_panel(canvas, fonts, stats, human_count,
                           name_fields, active_field)

    for button in buttons:
        button.draw(canvas, fonts, mouse)


def _draw_setup_value(canvas, fonts, value: str, y: int) -> None:
    """Draw a stepper's value centred between its two buttons, fitted to fit."""
    text, font = setup_value_line(fonts, value)
    canvas.text(font, text, ((_SETUP_LEFT + _SETUP_RIGHT) // 2, y), GOLD, center=True)


def _draw_setup_info_panel(canvas, fonts, stats, human_count,
                           name_fields, active_field) -> None:
    """Draw the right-hand panel: lifetime stats on top, name boxes below.

    Only the first `human_count` name boxes are drawn. The focused box
    (`active_field`) gets a gold border and a text cursor after its last
    letter; the typing itself is handled by `main.py`.
    """
    panel = pygame.Rect(470, 205, 720, 410)
    canvas.rect(PANEL_CARD, panel, border_radius=10)
    canvas.rect(INK, panel, 1, border_radius=10)

    # Lifetime stats, loaded from stats.json by main.py.
    _text(canvas, fonts, "med", "Lifetime Stats",
          (panel.x + 26, panel.y + 16), GOLD)
    games = stats.get("games", 0)
    wins = stats.get("human_wins", 0)
    rate = f"{round(100 * wins / games)}%" if games else "0%"
    for row, label in enumerate((f"Games played:  {games}",
                                 f"Human wins:  {wins}",
                                 f"Win rate:  {rate}")):
        _text(canvas, fonts, "small", label,
              (panel.x + 26, panel.y + 52 + row * 26), WHITE)

    # One name box per human player; AI players are auto-named.
    _text(canvas, fonts, "med", "Player Names",
          (panel.x + 26, panel.y + 146), GOLD)
    for i in range(human_count):
        box = setup_name_field_rect(i)
        _text(canvas, fonts, "small", f"Human {i + 1}",
              (panel.x + 26, box.y + 10), SOFT)
        focused = active_field == i
        canvas.rect(PANEL_BG, box, border_radius=6)
        canvas.rect(GOLD if focused else INK, box,
                         2, border_radius=6)
        text = name_fields[i]
        _text(canvas, fonts, "small", text, (box.x + 10, box.y + 10), WHITE)
        if focused:
            caret_x = box.x + 12 + fonts["small"].size(text)[0]
            canvas.line(WHITE, (caret_x, box.y + 9),
                             (caret_x, box.y + 29), 2)


# --------------------------------------------------------------------------
# In-game side panel
# --------------------------------------------------------------------------
# The side panel stacks four player cards, then the game log, then the
# prompt strip and action bar, with the same small gap between cards.
_PLAYER_CARDS_TOP = 10
_PLAYER_CARD_H = 118
_PLAYER_CARD_GAP = 6


def draw_panel(canvas, fonts, game, mouse) -> None:
    """Draw the right-hand information panel: player cards and the event log."""
    # The panel's background carries on to the screen's edges in fullscreen.
    area = canvas.visible_area()
    panel = pygame.Rect(PANEL_X, area.top, area.right - PANEL_X, area.height)
    canvas.rect(PANEL_BG, panel)

    for i, player in enumerate(game.players):
        rect = pygame.Rect(PANEL_X + 6, _PLAYER_CARDS_TOP + i * (_PLAYER_CARD_H + _PLAYER_CARD_GAP),
                           PANEL_WIDTH + 8, _PLAYER_CARD_H)
        _draw_player_card(canvas, fonts, game, player, rect, i == game.current)
    _draw_log(canvas, fonts, game)


def player_disc_center(rect: pygame.Rect) -> tuple[int, int]:
    """Centre of the token-colour disc on a player card drawn in `rect`."""
    return rect.x + 24, rect.y + 26


def _draw_player_card(canvas, fonts, game, player, rect, is_current) -> None:
    """Draw one player's summary card in the side panel.

    The card shows the token colour, name, cash, an "AI"/"You" tag, a jail
    marker, one small swatch per title owned (struck through when it is
    mortgaged) and a count of complete colour groups. The current player's
    card is lighter with a highlighted border. A bankrupt player's card
    shows only the name and "BANKRUPT".
    """
    bg = PANEL_CARD if not is_current else PANEL_CARD_CURRENT
    canvas.rect(bg, rect, border_radius=8)
    border = HIGHLIGHT if is_current else INK
    canvas.rect(border, rect, 3 if is_current else 1, border_radius=8)

    # Token swatch (an antialiased disc with a dark edge) and name.
    disc = player_disc_center(rect)
    canvas.smooth_circle(player.token_color, disc, PLAYER_DISC_RADIUS)
    canvas.smooth_circle(INK, disc, PLAYER_DISC_RADIUS, 2)
    name_color = SOFT if player.bankrupt else WHITE
    _text(canvas, fonts, "med", player.name, (rect.x + 48, rect.y + 12), name_color)

    if player.bankrupt:
        _text(canvas, fonts, "small", "BANKRUPT", (rect.x + 48, rect.y + 40), DANGER_TEXT)
        return

    _text(canvas, fonts, "med", f"${player.cash}", (rect.x + 48, rect.y + 38), SUCCESS)
    tag = "AI" if not player.is_human else "You"
    _text(canvas, fonts, "tiny", tag, (rect.right - 44, rect.y + 14), SOFT)
    if player.in_jail:
        _text(canvas, fonts, "tiny", "IN JAIL", (rect.right - 70, rect.y + 36), DANGER_TEXT)

    # A row of small swatches, one per property, grouped by colour.
    owned = sorted(game.properties_of(player))
    swatch_x = rect.x + 12
    swatch_y = rect.y + 70
    # The swatches run left to right and start a second row when the first one
    # is full. The owned list is sorted by board position, which also groups
    # the colours.
    for pos in owned:
        space = game.board[pos]
        if space.kind == "street":
            color = GROUP_COLORS[space.group]
        elif space.kind == "railroad":
            color = (60, 62, 66)
        else:
            color = (150, 165, 172)
        swatch = pygame.Rect(swatch_x, swatch_y, 14, 20)
        canvas.rect(color, swatch)
        canvas.rect(INK, swatch, 1)
        if pos in game.mortgaged:
            canvas.line(DANGER, (swatch_x, swatch_y),
                             (swatch_x + 14, swatch_y + 20), 2)
        swatch_x += 17
        if swatch_x > rect.right - 20:
            swatch_x = rect.x + 12
            swatch_y += 24

    monopolies = sum(1 for g in board_data.COLOR_GROUPS
                     if game.has_monopoly(player, g))
    if monopolies:
        _text(canvas, fonts, "tiny", f"Monopolies: {monopolies}",
              (rect.right - 116, rect.bottom - 22), GOLD)


# Clear space between the game-log text and each side of its card.
LOG_MARGIN = 10
_LOG_FIRST_LINE = 30          # first log line's offset below the card top (under the header)
_LOG_MIN_PITCH = 17           # pixels from one log line to the next, at least


def log_rect() -> pygame.Rect:
    """The game-log card: from one gap below the player cards to the prompt strip."""
    top = _PLAYER_CARDS_TOP + 4 * (_PLAYER_CARD_H + _PLAYER_CARD_GAP)
    bottom = action_bar_layout()["prompt"].top - 2
    return pygame.Rect(PANEL_X + 6, top, PANEL_WIDTH + 8, bottom - top)


def log_lines(fonts: dict, game) -> list[tuple[str, tuple[int, int]]]:
    """Return the visible log lines with the position each one is drawn at.

    As many of the newest events as fit under the header are shown, newest
    last. Each line is shortened by MEASURED width so it stays LOG_MARGIN
    clear of the card's sides -- a fixed character count cuts narrow lines
    that would fit and lets wide ones run off the card.
    """
    rect = log_rect()
    font = fonts["tiny"]
    pitch = max(_LOG_MIN_PITCH, font.get_height() + 1)
    count = max(1, (rect.height - _LOG_FIRST_LINE - 4) // pitch)
    width = rect.width - 2 * LOG_MARGIN
    return [(_fit_text(font, line, width),
             (rect.x + LOG_MARGIN, rect.y + _LOG_FIRST_LINE + i * pitch))
            for i, line in enumerate(game.log[-count:])]


def _draw_log(canvas, fonts, game) -> None:
    """Draw the most recent game events."""
    rect = log_rect()
    canvas.rect(PANEL_CARD, rect, border_radius=8)
    canvas.rect(INK, rect, 1, border_radius=8)
    _text(canvas, fonts, "small", "Game Log", (rect.x + LOG_MARGIN, rect.y + 6), GOLD)
    for text, position in log_lines(fonts, game):
        canvas.text(fonts["tiny"], text, position, SOFT)


# --------------------------------------------------------------------------
# Board-centre widgets: dice and the current card
# --------------------------------------------------------------------------
# The diagonal MONOPOLY title runs from the board middle's lower-left to
# its upper-right corner. The drawn card sits in the free upper-left
# triangle and the dice in the lower-right one, so neither covers it.
_DIE_SIZE, _DIE_GAP = 52, 16
_CARD_W = 320
_CARD_INSET = 16              # card distance from the board middle's corner
_DICE_OFFSET = (120, 60)      # dice centre, right of and below the board centre


def dice_rect() -> pygame.Rect:
    """Where the two dice are drawn: in the board middle's lower-right triangle."""
    rect = pygame.Rect(0, 0, _DIE_SIZE * 2 + _DIE_GAP, _DIE_SIZE)
    rect.center = (board_render.BOARD_CENTER + _DICE_OFFSET[0],
                   board_render.BOARD_CENTER + _DICE_OFFSET[1])
    return rect


def draw_dice(canvas, fonts, dice) -> None:
    """Draw the two dice with their pip patterns, at `dice_rect()`."""
    size = _DIE_SIZE
    gap = _DIE_GAP
    x0, y0 = dice_rect().topleft
    for d, value in enumerate(dice):
        rect = pygame.Rect(x0 + d * (size + gap), y0, size, size)
        canvas.rect(WHITE, rect, border_radius=10)
        canvas.rect(INK, rect, 2, border_radius=10)
        _draw_pips(canvas, rect, value)


def _draw_pips(canvas, rect, value) -> None:
    """Draw the 1-6 pip pattern of one die face.

    Each pip is a (column, row) step from the middle of the die: -1, 0 or 1
    quarter widths. Any other value draws no pips at all.
    """
    cx, cy = rect.center
    ox, oy = rect.width // 4, rect.height // 4
    spots = {
        1: [(0, 0)],
        2: [(-1, -1), (1, 1)],
        3: [(-1, -1), (0, 0), (1, 1)],
        4: [(-1, -1), (1, -1), (-1, 1), (1, 1)],
        5: [(-1, -1), (1, -1), (0, 0), (-1, 1), (1, 1)],
        6: [(-1, -1), (1, -1), (-1, 0), (1, 0), (-1, 1), (1, 1)],
    }.get(value, [])
    for sx, sy in spots:
        canvas.smooth_circle(INK, (cx + sx * ox, cy + sy * oy), PIP_RADIUS)


def card_colors(deck: str) -> tuple[tuple[int, int, int], tuple[int, int, int]]:
    """Return the (face fill, text ink) colours of a Chance or Chest card."""
    return (CHANCE_CARD_COLOR if deck == "chance" else CHEST_CARD_COLOR), WHITE


def center_card_layout(fonts, game) -> dict:
    """Place the last drawn card in the board middle's upper-left corner.

    The card is as tall as its wrapped text needs: a header, then the body
    lines a few pixels below it. Returns the panel and header rects, the
    body lines, and where the body starts and ends.
    """
    middle = board_render.inner_rect()
    deck = game.last_card["deck"]
    header_font, body_font = fonts["med"], fonts["tiny"]
    title = "CHANCE" if deck == "chance" else "COMMUNITY CHEST"
    left, top = middle.x + _CARD_INSET, middle.y + _CARD_INSET
    header = pygame.Rect((left + 12, top + 8), header_font.size(title))
    lines = _wrap_lines(body_font, format_card_text(game.last_card, game.board), _CARD_W - 24)
    pitch = body_font.get_height() + 2
    body_top = header.bottom + 4
    body_bottom = body_top + len(lines) * pitch
    panel = pygame.Rect(left, top, _CARD_W, body_bottom + 10 - top)
    return {"panel": panel, "header": header, "title": title, "lines": lines,
            "pitch": pitch, "body_top": body_top, "body_bottom": body_bottom}


def draw_center_card(canvas, fonts, game) -> None:
    """Draw the most recently drawn Chance / Community Chest card."""
    if game.last_card is None:
        return
    layout = center_card_layout(fonts, game)
    fill, ink = card_colors(game.last_card["deck"])
    panel = layout["panel"]
    canvas.rect(fill, panel, border_radius=10)
    canvas.rect(INK, panel, 2, border_radius=10)
    canvas.text(fonts["med"], layout["title"], layout["header"].topleft, ink)
    for i, line in enumerate(layout["lines"]):
        canvas.text(fonts["tiny"], line,
                    (layout["header"].x, layout["body_top"] + i * layout["pitch"]), ink)


def property_detail_lines(game, position: int) -> list[str]:
    """Return compact deed-style detail lines for one board position.

    The first line is always the space's name. A non-ownable space adds
    only its kind (for example "Free Parking"). A title adds its owner,
    mortgage state and rent table: for a street the rent at each building
    level, whether its group is complete, and the house cost; for a railroad
    or utility how many the owner holds and how rent grows with them. The
    hover card and the asset manager both draw these lines.
    """
    space = game.board[position]
    lines = [space.name]
    owner = game.owner_of(position)

    if not space.is_ownable:
        lines.append(space.kind.replace("_", " ").title())
        return lines

    lines.append(f"Owner: {owner.name}" if owner is not None else "Unowned")
    if position in game.mortgaged:
        lines.append("Mortgaged")
    else:
        lines.append(f"Mortgage: ${space.mortgage}")

    # `rent` holds six numbers: the bare street, one to four houses, then a
    # hotel.
    if space.kind == "street":
        lines.append(f"Rent: ${space.rent[0]} | 1H ${space.rent[1]} | 2H ${space.rent[2]}")
        lines.append(f"3H ${space.rent[3]} | 4H ${space.rent[4]} | Hotel ${space.rent[5]}")
        if owner is not None:
            complete = "Complete group" if game.has_monopoly(owner, space.group) \
                else "Group incomplete"
            lines.append(complete)
        lines.append(f"House cost: ${space.house_cost}")
    elif space.kind == "railroad":
        count = 0 if owner is None else game.count_railroads(owner)
        lines.append(f"Railroads owned: {count}")
        lines.append("Rent: $25 / $50 / $100 / $200")
    elif space.kind == "utility":
        count = 0 if owner is None else game.count_utilities(owner)
        lines.append(f"Utilities owned: {count}")
        lines.append("Rent: 4x dice with one utility, 10x with both")
    return lines


def draw_property_detail(canvas, fonts, game, position: int) -> None:
    """Draw a deed-style hover card in the lower board centre."""
    lines = property_detail_lines(game, position)
    # Centred horizontally on the board and 190 px below its centre, so the
    # card sits in the lower half of the board's empty middle.
    panel = pygame.Rect(0, 0, 380, 176)
    panel.center = (20 + (SCREEN_HEIGHT - 40) // 2,
                    20 + (SCREEN_HEIGHT - 40) // 2 + 190)
    canvas.rect(PANEL_BG, panel, border_radius=10)
    canvas.rect(GOLD, panel, 2, border_radius=10)
    _blit_wrapped(canvas, fonts["med"], lines[0],
                  pygame.Rect(panel.x + 18, panel.y + 14, panel.width - 36, 28),
                  GOLD)
    y = panel.y + 50
    for line in lines[1:]:
        _blit_wrapped(canvas, fonts["tiny"], line,
                      pygame.Rect(panel.x + 18, y, panel.width - 36, 18), WHITE)
        y += 19
        if y > panel.bottom - 18:
            break


ASSET_ROWS_PER_COL = 14


def asset_layout(game, player) -> dict:
    """Compute the asset-manager panel and clickable owned-title rows.

    Returns the `panel` rect, the `title_rows` as (rect, board position)
    pairs, and the `detail` box beside them. The titles fill a column of
    ASSET_ROWS_PER_COL rows, then start the next.
    """
    panel = pygame.Rect(0, 0, 840, 620)
    # Centred on the board, not on the window. The board is a square as tall as
    # the window, so half the window's height is the middle of it both across
    # and down.
    panel.center = (SCREEN_HEIGHT // 2, SCREEN_HEIGHT // 2)
    rows = []
    owned = sorted(game.properties_of(player))
    for i, position in enumerate(owned):
        col = i // ASSET_ROWS_PER_COL
        row = i % ASSET_ROWS_PER_COL
        rect = pygame.Rect(panel.x + 28 + col * 220,
                           panel.y + 110 + row * 31, 204, 26)
        rows.append((rect, position))
    return {
        "panel": panel,
        "title_rows": rows,
        "detail": pygame.Rect(panel.x + 482, panel.y + 92, 328, 344),
    }


def assets_header_plan(fonts: dict, game, player) -> list:
    """Stack the asset manager's title, instruction and list heading."""
    panel = asset_layout(game, player)["panel"]
    title = _stack(fonts, [("big", "ASSET MANAGER", GOLD)], panel.centerx, panel.y + 14,
                   panel.width - 260, center=True)
    return [*title, *_stack(fonts, [("small", f"{player.name}: select a title to manage.", WHITE),
                                    ("small", "Owned titles", SUCCESS)],
                            panel.x + 28, title[0][3].bottom + 6, 440)]


def asset_detail_plan(fonts: dict, game, player, position: int) -> list:
    """Stack the selected title's deed lines, then its action status lines.

    Every line is wrapped to the detail box, and lines that would run past
    the box's bottom are left out rather than drawn over its border.
    """
    detail = asset_layout(game, player)["detail"]
    width = detail.width - 36
    lines = property_detail_lines(game, position)
    items: list = [("med", lines[0], GOLD)]
    items += [("tiny", part, WHITE, 6 if i == 0 and j == 0 else 0)
              for i, line in enumerate(lines[1:])
              for j, part in enumerate(_wrap_lines(fonts["tiny"], line, width))]
    items.append(("small", "Action status", SUCCESS, 10))
    names = {"build": "Build", "sell": "Sell", "mortgage": "Mortgage", "unmortgage": "Lift"}
    for key, status in game.asset_actions_for(player, position).items():
        text = f"{names[key]}: ready" if status["allowed"] else f"{names[key]}: {status['reason']}"
        color = SUCCESS if status["allowed"] else SOFT
        items += [("tiny", part, color, 4 if j == 0 else 0)
                  for j, part in enumerate(_wrap_lines(fonts["tiny"], text, width))]
    plan = _stack(fonts, items, detail.x + 18, detail.y + 14, width)
    return [item for item in plan if item[3].bottom <= detail.bottom - 6]


def draw_assets(canvas, fonts, game, selected_position, buttons, mouse) -> None:
    """Draw the owned-title manager and engine-authored action reasons.

    It manages the acting player's titles: the current player, or a debtor
    raising funds who may not be the current player.
    """
    _dim(canvas)
    player = game.players[game.actor()]
    layout = asset_layout(game, player)
    panel = layout["panel"]
    detail = layout["detail"]
    canvas.rect(PANEL_BG, panel, border_radius=12)
    canvas.rect(GOLD, panel, 3, border_radius=12)
    _blit_plan(canvas, fonts, assets_header_plan(fonts, game, player))

    # Frame the selected row first, so its button is drawn on top of the frame.
    for row, position in layout["title_rows"]:
        if selected_position == position:
            canvas.rect((60, 84, 62), row.inflate(4, 4), border_radius=6)
            canvas.rect(GOLD, row.inflate(4, 4), 1, border_radius=6)

    canvas.rect(PANEL_CARD, detail, border_radius=8)
    canvas.rect(INK, detail, 1, border_radius=8)
    if selected_position is None:
        _text(canvas, fonts, "small", "No title selected.",
              (detail.x + 18, detail.y + 18), SOFT)
    else:
        _blit_plan(canvas, fonts, asset_detail_plan(fonts, game, player, selected_position))

    _text(canvas, fonts, "tiny",
          "M = mortgaged. Street markers show building level; H means hotel.",
          (panel.x + 28, panel.bottom - 38), SOFT)
    for button in buttons:
        button.draw(canvas, fonts, mouse)
    # Last of all, the small markers at the right end of the rows, over the
    # buttons.
    for row, position in layout["title_rows"]:
        if position in game.mortgaged:
            _text(canvas, fonts, "tiny", "M", (row.right - 16, row.y + 5), DANGER_TEXT)
        elif game.houses.get(position, 0):
            level = game.houses[position]
            marker = "H" if level == 5 else str(level)
            _text(canvas, fonts, "tiny", marker, (row.right - 16, row.y + 5), GOLD)


# Pixels of clear space between two stacked lines of dialog text.
DIALOG_LINE_GAP = 4


def _stack(fonts: dict, items: list, x: int, top: int, width: int,
           center: bool = False, gap: int = DIALOG_LINE_GAP) -> list:
    """Lay text out top to bottom with measured gaps; return the placed lines.

    `items` are (font key, text, colour) or (font key, text, colour, extra
    gap above). Each text is shortened to `width` if needed and placed
    `gap` pixels below the previous line's real height, left-aligned at `x`
    or centred on it. Returns (font key, text, colour, rect) items.

    Beginner note:
    - Stacking by each font's MEASURED height is what keeps lines from
      touching: a fixed y per line breaks as soon as a platform's font is
      a few pixels taller.
    """
    placed = []
    y = top
    for item in items:
        key, text, color = item[:3]
        y += item[3] if len(item) > 3 else 0
        text = _fit_text(fonts[key], text, width)
        rect = pygame.Rect((0, y), fonts[key].size(text))
        if center:
            rect.centerx = x
        else:
            rect.x = x
        placed.append((key, text, color, rect))
        y = rect.bottom + gap
    return placed


def _blit_plan(canvas, fonts: dict, plan: list) -> None:
    """Draw (font key, text, colour, rect) items from a layout plan."""
    for key, text, color, rect in plan:
        canvas.text(fonts[key], text, rect.topleft, color)


def _wrap_lines(font, text: str, width: int) -> list[str]:
    """Greedily word-wrap `text` into lines no wider than `width` pixels."""
    lines, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if font.size(trial)[0] <= width:
            current = trial
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _fit_line(fonts: dict, keys: tuple[str, ...], text: str, width: int,
              height: int | None = None) -> tuple[str, ScaledFont]:
    """Pick the first font in `keys` in which `text` fits; return (text, font).

    `keys` lists font names from largest to smallest. A font fits when the
    measured text is no wider than `width` (and the font no taller than
    `height`, if given). If none fits, the text is shortened with "..." in
    the last, smallest font.

    Beginner note:
    - Sizes are MEASURED with the fonts actually loaded, never guessed from
      character counts: "arial" is a different typeface on every platform.
    """
    for key in keys:
        font = fonts[key]
        if font.size(text)[0] <= width and (height is None or font.get_height() <= height):
            return text, font
    font = fonts[keys[-1]]
    return _fit_text(font, text, width), font


def _fit_text(font, text: str, width: int) -> str:
    """Return `text`, shortened with "..." if needed to fit `width` pixels."""
    if font.size(text)[0] <= width:
        return text
    while text and font.size(text + "...")[0] > width:
        text = text[:-1]
    return text.rstrip() + "..."


def _blit_wrapped(canvas, font, text, rect, color) -> None:
    """Word-wrap `text` inside `rect` and draw it."""
    lines = _wrap_lines(font, text, rect.width)
    for i, line in enumerate(lines):
        canvas.text(font, line, (rect.x, rect.y + i * 18), color)


# --------------------------------------------------------------------------
# Action bar
# --------------------------------------------------------------------------
# Action-bar button slots: two columns by four rows inside the bottom bar.
# The prompt text sits in its own strip ABOVE the bar, so the first row of
# buttons can start at the very top of the bar without ever covering it.
# Every gap is the same in each direction -- at the sides and between the
# columns, and above, between and below the rows -- so the slots sit evenly
# inside the bar. The bar is as wide as the other panel cards and exactly
# as tall as four rows and their gaps (rows at 700, 744, 788 and 832).
_BAR_WIDTH = PANEL_WIDTH + 8
_BAR_GAP_X, _BAR_GAP_Y = 8, 4
_BTN_W, _BTN_H = (_BAR_WIDTH - 3 * _BAR_GAP_X) // 2, 40


def action_bar_layout() -> dict:
    """Return the action bar's prompt strip and button bar rectangles."""
    return {
        "prompt": pygame.Rect(PANEL_X + 6, SCREEN_HEIGHT - 214, _BAR_WIDTH, 26),
        "bar": pygame.Rect(PANEL_X + 6, SCREEN_HEIGHT - 184, _BAR_WIDTH,
                           4 * _BTN_H + 5 * _BAR_GAP_Y),
    }


# Clear space kept between the prompt text and each end of its strip.
PROMPT_MARGIN = 12


def prompt_line(fonts: dict, prompt: str) -> tuple[str, ScaledFont]:
    """Return the prompt text and font drawn in the prompt strip.

    The prompt is always ONE line inside the strip: the largest of three
    fonts that fits by measured width (and leaves 2 px above and below),
    or a shortened text in the smallest if even that is too wide.
    """
    strip = action_bar_layout()["prompt"]
    return _fit_line(fonts, ("small", "tiny", "tile"), prompt,
                     strip.width - 2 * PROMPT_MARGIN, strip.height - 4)


def bar_slot_rect(slot: int) -> pygame.Rect:
    """Return the rectangle for action-bar button number `slot` (0-7).

    Slots run left to right, then top to bottom, each one gap away from
    its neighbours and from the bar's edges.
    """
    bar = action_bar_layout()["bar"]
    col, row = slot % 2, slot // 2
    return pygame.Rect(bar.x + _BAR_GAP_X + col * (_BTN_W + _BAR_GAP_X),
                       bar.y + _BAR_GAP_Y + row * (_BTN_H + _BAR_GAP_Y), _BTN_W, _BTN_H)


def draw_action_bar(canvas, fonts, buttons, prompt, mouse) -> None:
    """Draw the bottom action bar: a prompt strip and the button bar.

    The prompt and the buttons sit in two SEPARATE rects so a button can
    never cover the prompt text: a slim prompt strip lives between the game
    log and the buttons, and the bar below it holds all eight button slots
    (see `bar_slot_rect`) inside the window.
    """
    # Slim prompt strip, just above the bar: one line, fitted by measured
    # width (see prompt_line) and centred vertically in the strip.
    layout = action_bar_layout()
    prompt_strip = layout["prompt"]
    canvas.rect(PANEL_CARD, prompt_strip, border_radius=8)
    canvas.rect(INK, prompt_strip, 1, border_radius=8)
    text, font = prompt_line(fonts, prompt)
    middle = prompt_strip.x + PROMPT_MARGIN + font.size(text)[0] // 2
    canvas.text(font, text, (middle, prompt_strip.centery), WHITE, center=True)

    bar = layout["bar"]
    canvas.rect(PANEL_CARD, bar, border_radius=8)
    canvas.rect(INK, bar, 1, border_radius=8)
    for button in buttons:
        button.draw(canvas, fonts, mouse)


# --------------------------------------------------------------------------
# Auction overlay
# --------------------------------------------------------------------------
def auction_layout() -> dict:
    """Compute the auction dialog's panel and its Bid / Pass button rects.

    Both the drawing code and main.py's button builder use this, so the
    drawn dialog and the clickable buttons always agree.
    """
    panel = pygame.Rect(0, 0, 460, 280)
    # Centred on the square board (see `asset_layout`), not on the window.
    panel.center = (SCREEN_HEIGHT // 2, SCREEN_HEIGHT // 2)
    return {
        "panel": panel,
        "bid": pygame.Rect(panel.centerx - 200, panel.bottom - 52, 190, 40),
        "pass": pygame.Rect(panel.centerx + 10, panel.bottom - 52, 190, 40),
    }


def auction_plan(fonts: dict, game) -> list:
    """Stack the auction dialog's lines, centred, from the title down.

    They name the title and its list price, the highest bid and who made it,
    and whose bid it is now. A Bank auction after a bankruptcy also says why
    the title is for sale.
    """
    panel = auction_layout()["panel"]
    auction = game.auction
    space = game.board[auction["position"]]
    bank = auction.get("context") == "bankruptcy"
    bidder = auction["high_bidder"]
    items: list = [("big", "BANK AUCTION" if bank else "AUCTION", GOLD),
             ("med", space.name, WHITE),
             ("small", f"List price ${space.price}", SOFT)]
    if bank:
        items.append(("tiny", game.auction_context_message(), SOFT))
    items += [("med", f"High bid ${auction['high_bid']} by {game.players[bidder].name}"
               if bidder is not None else "No bids yet", SUCCESS, 6),
              ("small", f"{game.players[auction['current']].name} to bid", WHITE)]
    return _stack(fonts, items, panel.centerx, panel.y + 14, panel.width - 40, center=True)


def draw_auction(canvas, fonts, game, buttons, mouse) -> None:
    """Draw the auction dialog over the board."""
    _dim(canvas)
    panel = auction_layout()["panel"]
    canvas.rect(PANEL_BG, panel, border_radius=12)
    canvas.rect(GOLD, panel, 3, border_radius=12)
    _blit_plan(canvas, fonts, auction_plan(fonts, game))
    for button in buttons:
        button.draw(canvas, fonts, mouse)


# --------------------------------------------------------------------------
# Trade overlay
# --------------------------------------------------------------------------
#: How many property rows are visible per side at once before the user has
#: to scroll. Below the last row sit the consequence notes, then one stepper
#: row for cash and one for Get Out of Jail Free cards, then Propose/Cancel.
TRADE_VISIBLE_ROWS = 12
_TRADE_HALF_W = 340           # width of each side's column in the trade dialog
_TRADE_STEPPER_W = 64         # width of one -/+ stepper button


def trade_layout(game, trade) -> dict:
    """Compute the clickable rectangles of the trade dialog.

    `trade` is the in-progress offer being built by a human. Returning the
    rectangles here lets both the drawing code and the click handler agree on
    the layout. The two side lists honour the per-side scroll offsets
    (`give_scroll` / `get_scroll`) so the rendered rows match the clickable
    rows even when the player owns more properties than fit on screen.

    Each side also gets two stepper rows -- cash, then Get Out of Jail Free
    cards -- as `steppers` (button key -> rect) with a `labels` position
    beside each, and `notes` is the box for consequence and error text.
    """
    panel = pygame.Rect(0, 0, 800, 700)
    # Centred on the square board (see `asset_layout`), not on the window.
    panel.center = (SCREEN_HEIGHT // 2, SCREEN_HEIGHT // 2)
    human = game.players[trade["from"]]
    partner = game.players[trade["to"]]
    cash_y, jail_y = panel.bottom - 136, panel.bottom - 100
    notes_top = panel.y + 150 + TRADE_VISIBLE_ROWS * 26 + 20
    layout: dict = {
        "panel": panel,
        "give_rows": [],
        "get_rows": [],
        "give_more_above": False,
        "give_more_below": False,
        "get_more_above": False,
        "get_more_below": False,
        "steppers": {},
        "labels": {},
        "notes": pygame.Rect(panel.x + 30, notes_top, panel.width - 60, cash_y - 8 - notes_top),
    }
    for side, key, owner, x in (("give", "give_rows", human, panel.x + 30),
                                ("get", "get_rows", partner, panel.x + 420)):
        for what, y in (("cash", cash_y), ("jail", jail_y)):
            up_x = x + _TRADE_HALF_W - _TRADE_STEPPER_W
            layout["steppers"][f"{side}_{what}_down"] = pygame.Rect(
                up_x - _TRADE_STEPPER_W - 8, y, _TRADE_STEPPER_W, 30)
            layout["steppers"][f"{side}_{what}_up"] = pygame.Rect(up_x, y, _TRADE_STEPPER_W, 30)
            layout["labels"][f"{side}_{what}"] = (x, y + 5)
        props = sorted(game.properties_of(owner))
        # Clamp the stored scroll: properties might have shrunk since the
        # last scroll (e.g. a partner cycle), and an out-of-bounds offset
        # would silently hide rows the player still owns.
        max_scroll = max(0, len(props) - TRADE_VISIBLE_ROWS)
        scroll = max(0, min(trade.get(f"{side}_scroll", 0), max_scroll))
        layout[f"{side}_more_above"] = scroll > 0
        layout[f"{side}_more_below"] = scroll + TRADE_VISIBLE_ROWS < len(props)
        visible_props = props[scroll : scroll + TRADE_VISIBLE_ROWS]
        for i, pos in enumerate(visible_props):
            row = pygame.Rect(x, panel.y + 150 + i * 26, _TRADE_HALF_W, 24)
            layout[key].append((row, pos))
    return layout


def trade_header_plan(fonts: dict, game, trade) -> list:
    """Stack the trade dialog's title, partner and cash lines, then the column heads."""
    panel = trade_layout(game, trade)["panel"]
    partner = game.players[trade["to"]]
    # The centred lines leave room for the < > partner arrows either side.
    centred = _stack(fonts, [("big", "PROPOSE A TRADE", GOLD),
                             ("med", f"With:  {partner.name}", WHITE, 2),
                             # The partner's cash helps size up a fair offer.
                             ("small", f"They hold ${partner.cash}", SOFT)],
                     panel.centerx, panel.y + 10, 330, center=True)
    heads_top = centred[-1][3].bottom + 8
    return [
        *centred,
        *_stack(fonts, [("small", "You give", SUCCESS)], panel.x + 30, heads_top, _TRADE_HALF_W),
        *_stack(fonts, [("small", "You receive", SUCCESS)], panel.x + 420, heads_top, _TRADE_HALF_W),
    ]


def draw_trade(canvas, fonts, game, trade, buttons, mouse) -> None:
    """Draw the trade-building dialog.

    Every rectangle comes from `trade_layout`, the same source `main.py`
    uses for clicks. The dialog shows the header, two tick-box lists of
    titles ("You give" on the left, "You receive" on the right), scroll
    arrows where a list is longer than the dialog, the cash and jail-card
    steppers with their labels, and a notes box. The notes list the
    mortgage interest the trade would cost, then (in red) the engine's
    reason if the offer is not legal yet.
    """
    _dim(canvas)
    layout = trade_layout(game, trade)
    panel = layout["panel"]
    canvas.rect(PANEL_BG, panel, border_radius=12)
    canvas.rect(GOLD, panel, 3, border_radius=12)
    partner = game.players[trade["to"]]
    _blit_plan(canvas, fonts, trade_header_plan(fonts, game, trade))

    # Each row is a checkbox + property name. Unselected rows draw NO fill so
    # they sit invisibly on the panel background -- that, plus an empty box,
    # makes it clear nothing is selected until the player ticks something.
    for key, chosen in (("give_rows", trade["give"]["props"]),
                        ("get_rows", trade["get"]["props"])):
        for row, pos in layout[key]:
            picked = pos in chosen
            if picked:
                canvas.rect((58, 92, 70), row, border_radius=4)
                canvas.rect(GOLD, row, 1, border_radius=4)
            # A small checkbox at the left makes selection state unambiguous.
            box = pygame.Rect(row.x + 6, row.y + 5, 14, 14)
            canvas.rect(PANEL_BG, box)
            canvas.rect(GOLD if picked else SOFT, box, 2)
            if picked:
                canvas.rect(GOLD, box.inflate(-6, -6))
            _text(canvas, fonts, "tiny", game.board[pos].name[:30],
                  (row.x + 28, row.y + 4), WHITE)

    # Scroll indicators -- small gold triangles drawn above/below a column
    # when more rows are hidden in that direction. Mouse wheel scrolls the
    # side under the cursor; the glyph is the only hint the user gets that
    # there is anything off-screen.
    _draw_trade_scroll_glyphs(canvas, layout, "give", panel.x + 30 + 170)
    _draw_trade_scroll_glyphs(canvas, layout, "get", panel.x + 420 + 170)

    # One label beside each stepper pair: the cash, then the Get Out of Jail
    # Free cards, that side puts in (and how many cards that player holds).
    for side, holder in (("give", game.players[trade["from"]]), ("get", partner)):
        _text(canvas, fonts, "small", f"Cash: ${trade[side]['cash']}",
              layout["labels"][f"{side}_cash"], WHITE)
        _text(canvas, fonts, "small",
              f"Jail cards: {trade[side]['jail']} of {holder.jail_cards}",
              layout["labels"][f"{side}_jail"], WHITE if holder.jail_cards else SOFT)

    # Consequence notes (gold), then why the offer is illegal (red), kept
    # inside the notes box between the lists and the steppers.
    notes = layout["notes"]
    lines = [(line, GOLD) for note in game.trade_consequence_lines(trade)
             for line in _wrap_lines(fonts["tiny"], note, notes.width)]
    error = game.trade_error(trade)
    if error:
        lines += [(line, DANGER_TEXT) for line in _wrap_lines(fonts["tiny"], error, notes.width)]
    for i, (line, color) in enumerate(lines[:notes.height // 18]):
        _text(canvas, fonts, "tiny", line, (notes.x, notes.y + i * 18), color)
    for button in buttons:
        button.draw(canvas, fonts, mouse)


def _draw_trade_scroll_glyphs(canvas, layout, side: str, cx: int) -> None:
    """Draw small upward/downward triangles when a trade column is scrolled.

    The triangles sit just above the first row and just below the last
    visible row, on the column centred at `cx`. Drawn in `GOLD` so they read
    as 'there is more here' without competing with the row text.
    """
    panel = layout["panel"]
    if layout.get(f"{side}_more_above"):
        top_y = panel.y + 150 - 8
        canvas.polygon(GOLD,
            [(cx, top_y - 4), (cx - 6, top_y + 4), (cx + 6, top_y + 4)])
    if layout.get(f"{side}_more_below"):
        last_row_bottom = panel.y + 150 + TRADE_VISIBLE_ROWS * 26
        bot_y = last_row_bottom + 4
        canvas.polygon(GOLD,
            [(cx, bot_y + 4), (cx - 6, bot_y - 4), (cx + 6, bot_y - 4)])


# --------------------------------------------------------------------------
# Trade response + game over
# --------------------------------------------------------------------------
#: Lines shown per side of an incoming offer; a longer side shows one fewer
#: and ends with a "+N more" line, so both columns stay a fixed height.
TRADE_RESPONSE_ROWS = 6
_RESPONSE_PITCH = 18          # pixels between list lines


def trade_response_layout() -> dict:
    """Compute the trade-response dialog: panel, two columns and Accept/Reject.

    main.py builds the buttons from this and `draw_trade_response` draws
    from it, so the dialog and its clickable buttons always agree. Text
    must stay above `limit`, clear of the button row.
    """
    panel = pygame.Rect(0, 0, 600, 400)
    # Centred on the square board (see `asset_layout`), not on the window.
    panel.center = (SCREEN_HEIGHT // 2, SCREEN_HEIGHT // 2)
    column_w = (panel.width - 80) // 2
    column_h = 26 + TRADE_RESPONSE_ROWS * _RESPONSE_PITCH
    return {
        "panel": panel,
        "receive": pygame.Rect(panel.x + 30, panel.y + 96, column_w, column_h),
        "give": pygame.Rect(panel.right - 30 - column_w, panel.y + 96, column_w, column_h),
        "accept": pygame.Rect(panel.centerx - 210, panel.bottom - 56, 190, 40),
        "reject": pygame.Rect(panel.centerx + 20, panel.bottom - 56, 190, 40),
        "limit": panel.bottom - 64,
    }


def offer_side_lines(game, side) -> list[str]:
    """Readable lines for one side of a trade offer (or "Nothing").

    Cash and Get Out of Jail Free cards come first, so a long list of
    titles ending in "+N more" can never hide them.
    """
    lines = []
    if side["cash"]:
        lines.append(f"${side['cash']} cash")
    if side["jail"]:
        lines.append(f"{side['jail']} Get Out of Jail Free card{'s' if side['jail'] > 1 else ''}")
    lines += [game.board[pos].name for pos in side["props"]]
    return lines or ["Nothing"]


def _capped(lines: list[str], cap: int) -> list[str]:
    """Keep at most `cap` lines, ending with "+N more" when some are hidden."""
    if len(lines) <= cap:
        return lines
    return [*lines[:cap - 1], f"+{len(lines) - cap + 1} more"]


def trade_response_plan(game, offer, fonts) -> list:
    """Place every line of an incoming offer: two capped columns, then notes.

    Returns (font key, text, colour, rect) items for `draw_trade_response`.
    Each line is shortened to its column's measured width; the mortgage
    consequence notes follow below the longer column and stop before the
    layout's `limit`, so nothing reaches the Accept/Reject row.
    """
    layout = trade_response_layout()
    items = []

    def place(key: str, text: str, color, x: int, y: int, width: int) -> int:
        """Fit one line at (x, y), record it, and return its height."""
        font = fonts[key]
        text = _fit_text(font, text, width)
        rect = pygame.Rect((x, y), font.size(text))
        items.append((key, text, color, rect))
        return rect.height

    bottom = layout["receive"].y
    # What the proposer gives is what the human receives, and vice versa.
    for column, side, header, color in (("receive", offer["give"], "You receive", SUCCESS),
                                        ("give", offer["get"], "You give", DANGER_TEXT)):
        box = layout[column]
        place("small", header, color, box.x, box.y, box.width)
        y = box.y + 26
        for line in _capped(offer_side_lines(game, side), TRADE_RESPONSE_ROWS):
            place("tiny", line, WHITE, box.x + 10, y, box.width - 10)
            y += _RESPONSE_PITCH
        bottom = max(bottom, y)

    panel = layout["panel"]
    y = bottom + 10
    for note in game.trade_consequence_lines(offer):
        for line in _wrap_lines(fonts["tiny"], note, panel.width - 60):
            if y + max(_RESPONSE_PITCH, fonts["tiny"].get_height()) > layout["limit"]:
                return items
            place("tiny", line, GOLD, panel.x + 30, y, panel.width - 60)
            y += _RESPONSE_PITCH
    return items


def draw_trade_response(canvas, fonts, game, buttons, mouse) -> None:
    """Draw the dialog asking a human to accept or reject an offer.

    `trade_response_plan` decides every line and its place; this only paints
    the panel, the heading, those lines and the two buttons.
    """
    _dim(canvas)
    panel = trade_response_layout()["panel"]
    canvas.rect(PANEL_BG, panel, border_radius=12)
    canvas.rect(GOLD, panel, 3, border_radius=12)
    offer = game.pending_trade
    proposer = game.players[offer["from"]]
    _text(canvas, fonts, "big", "TRADE OFFER", (panel.centerx, panel.y + 26),
          GOLD, center=True)
    _text(canvas, fonts, "small", f"{proposer.name} offers you:",
          (panel.x + 30, panel.y + 62), WHITE)
    for key, text, color, rect in trade_response_plan(game, offer, fonts):
        canvas.text(fonts[key], text, rect.topleft, color)
    for button in buttons:
        button.draw(canvas, fonts, mouse)


def winner_colors(player) -> tuple:
    """Return the (text ink, swatch) colours of the game-over winner line.

    Token colours are too dark to read as text on the dark background
    (as low as 2.5:1), so the name is white and the token colour is shown
    as a disc beside it instead.
    """
    return WHITE, player.token_color


def draw_game_over(canvas, fonts, game, buttons, mouse) -> None:
    """Draw the end screen: the winner, then every player by net worth.

    Bankrupt players are listed too, greyed out.
    """
    canvas.fill(BG)
    _text(canvas, fonts, "huge", "GAME OVER", (SCREEN_WIDTH // 2, 150),
          GOLD, center=True)
    if game.winner is not None:
        champ = game.players[game.winner]
        ink, swatch = winner_colors(champ)
        line = _text(canvas, fonts, "big", f"{champ.name} wins!",
                     (SCREEN_WIDTH // 2, 240), ink, center=True)
        disc = (line.left - PLAYER_DISC_RADIUS - 12, line.centery)
        canvas.smooth_circle(swatch, disc, PLAYER_DISC_RADIUS)
        canvas.smooth_circle(INK, disc, PLAYER_DISC_RADIUS, 2)
    # Final standings by net worth.
    ranked = sorted(game.players, key=game.net_worth, reverse=True)
    for i, player in enumerate(ranked):
        line = f"{i + 1}.  {player.name}    net worth ${game.net_worth(player)}"
        color = SOFT if player.bankrupt else WHITE
        _text(canvas, fonts, "med", line, (SCREEN_WIDTH // 2, 320 + i * 40),
              color, center=True)
    for button in buttons:
        button.draw(canvas, fonts, mouse)


def _dim(canvas) -> None:
    """Darken the whole screen behind a modal dialog.

    Beginner note:
    - `BLEND_RGB_MULT` multiplies every pixel's colour by DIM_LEVEL / 255
      instead of painting over it. At 105 the board keeps about 40% of its
      brightness, so it still shows through and the dialog stands out.
      Laying a see-through black sheet over the board looks the same, but
      takes four times as long on a large screen.
    """
    canvas.surface.fill((DIM_LEVEL, DIM_LEVEL, DIM_LEVEL), special_flags=pygame.BLEND_RGB_MULT)


# --------------------------------------------------------------------------
# Confirmation modal (used by the setup screen's overwrite-save guard)
# --------------------------------------------------------------------------
def confirm_panel_rect() -> pygame.Rect:
    """The centred rect of the yes/no confirmation modal."""
    panel = pygame.Rect(0, 0, 520, 220)
    panel.center = (SCREEN_WIDTH // 2, SCREEN_HEIGHT // 2)
    return panel


def confirm_buttons() -> list:
    """The Yes / Cancel buttons for the confirmation modal."""
    panel = confirm_panel_rect()
    y = panel.bottom - 62
    return [
        Button((panel.centerx - 170, y, 160, 46), "Yes, start",
               "confirm_new_yes", color=(46, 116, 78)),
        Button((panel.centerx + 10, y, 160, 46), "Cancel",
               "confirm_new_no", color=(120, 60, 60)),
    ]


def draw_confirm(canvas, fonts, lines, buttons, mouse) -> None:
    """Draw a centred yes/no confirmation modal over the current screen."""
    _dim(canvas)
    panel = confirm_panel_rect()
    canvas.rect(PANEL_BG, panel, border_radius=12)
    canvas.rect(GOLD, panel, 3, border_radius=12)
    for i, line in enumerate(lines):
        _text(canvas, fonts, "med", line,
              (panel.centerx, panel.y + 48 + i * 32), WHITE, center=True)
    for button in buttons:
        button.draw(canvas, fonts, mouse)
