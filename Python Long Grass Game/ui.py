"""Everything beside the board: the party cards, the log, the action bar and the full-page screens.

This module only draws, and says where things are. ``main.py`` builds the
buttons from the game's state every frame, uses the same list for drawing and
for clicks, and is the only one that calls the engine.

The functions come in groups: buttons, the panel on the right, the tips under
the mouse, the setup screen, the help page, and the last page of a game. Those
called ``..._rect`` or ``..._row`` only work out a place; those called
``draw_...`` paint something there.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass

import pygame

import parliament
import wording
from board_data import PARTIES, REGIONS
from board_render import draw_sign, space_at
from canvas import Canvas
from game import LongGrassGame
from lettering import Color, Fonts, fit, shorten, text_on, wrap
from lobbies import LOBBIES
from models import PartyState
from parliament import Holder
from settings import (
    APPROVED,
    DIM_LEVEL,
    FOLDER,
    FOLDER_EDGE,
    GRASS_LIGHT,
    INK,
    MAX_ECONOMY,
    MAX_SUPPORT,
    NOTE_RULE,
    NOTE_SHEET,
    PANEL_LEFT,
    PANEL_WIDTH,
    PAPER,
    PAPER_SHADE,
    PUBLIC_ASSETS,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    SOFT_INK,
    SPACE_COLORS,
    STAMP,
    TAPE,
    TOTAL_PLAYERS,
    TOTAL_YEARS,
    WHITE,
)

# Light ink for text that lies directly on the desk.
CHALK = (236, 224, 202)
SOFT_CHALK = (190, 170, 140)

# The panel, from top to bottom.
HEADER_RECT = pygame.Rect(PANEL_LEFT, 18, PANEL_WIDTH, 54)
CARD_TOP, CARD_HEIGHT, CARD_GAP = 78, 118, 6
LOG_RECT = pygame.Rect(PANEL_LEFT, CARD_TOP + TOTAL_PLAYERS * (CARD_HEIGHT + CARD_GAP), PANEL_WIDTH, 112)
PROMPT_RECT = pygame.Rect(PANEL_LEFT, LOG_RECT.bottom + 4, PANEL_WIDTH, 26)
BAR_RECT = pygame.Rect(PANEL_LEFT, PROMPT_RECT.bottom + 2, PANEL_WIDTH, 146)
BAR_COLUMNS, BAR_ROWS, BAR_GAP = 2, 4, 6

# The seven bars of a card's support chart, and their labels.
CHART_LEFT, CHART_STEP, CHART_HEIGHT = 22, 28, 28
REGION_CODES = {"heartland": "HL", "south": "S", "west": "W", "north": "N", "east": "E", "central": "C",
                "northeast": "NE"}


class Button:
    """A clickable label.

    Buttons are cheap throwaway objects: the shell builds the whole list anew
    every frame, so a button can never show an old state of the game.

    Attributes:

    - rect: where it is, in page coordinates.
    - label: what stands on it.
    - key: what a click does. The shell looks at it in ``_press``; a button
      knows nothing about it.
    - enabled: a button that is not enabled ignores clicks but still shows its
      hint.
    - color: its ground. The colour of the text follows from it.
    - hint: an explanation, shown while the mouse is over the button.
    """

    def __init__(self, rect: pygame.Rect | tuple[int, int, int, int], label: str, key: object, *,
                 enabled: bool = True, color: Color = PAPER, hint: str = "") -> None:
        """Describe a button; nothing is drawn yet."""

        self.rect = pygame.Rect(rect)
        self.label = label
        self.key = key
        self.enabled = enabled
        self.color = color
        self.hint = hint

    def hit(self, pos: tuple[int, int]) -> bool:
        """True if a click at ``pos`` would press the button."""

        return self.enabled and self.rect.collidepoint(pos)

    def draw(self, canvas: Canvas, fonts: Fonts, mouse: tuple[int, int]) -> None:
        """Draw the button, a little lighter while the mouse is over it."""

        ground = self.color if self.enabled else PAPER_SHADE
        if self.hit(mouse):
            red, green, blue = ground
            ground = (min(255, red + 24), min(255, green + 24), min(255, blue + 24))
        canvas.rect(ground, self.rect, border_radius=5)
        canvas.rect(INK if self.enabled else SOFT_INK, self.rect, 1, border_radius=5)
        # A long label gets a smaller font, and is cut off only if that is not enough.
        font = fit(fonts, ("label", "label_min", "tile_min"), self.label, self.rect.width - 12)
        ink = text_on(ground) if self.enabled else SOFT_INK
        canvas.text(font, shorten(font, self.label, self.rect.width - 8), self.rect.center, ink, center=True)


def dim(canvas: Canvas) -> None:
    """Darken everything drawn so far, so that a page laid over it stands out.

    Beginner note: multiplying each colour keeps the board recognisable, and
    on a large screen it is much faster than laying a see-through sheet over it.
    """

    canvas.surface.fill((DIM_LEVEL, DIM_LEVEL, DIM_LEVEL), special_flags=pygame.BLEND_RGB_MULT)


def draw_paragraph(canvas: Canvas, fonts: Fonts, key: str, text: str, rect: pygame.Rect, color: Color = INK) -> int:
    """Draw wrapped text from the top of ``rect`` and return the y just below it.

    ``key`` names the font. Returning the end lets the caller go on right
    below.
    """

    font = fonts[key]
    y = rect.top
    for line in wrap(font, text, rect.width):
        canvas.text(font, line, (rect.left, y), color)
        y += font.get_height()
    return y


# --------------------------------------------------------------------------
# The panel beside the board
# --------------------------------------------------------------------------
def card_rect(seat: int) -> pygame.Rect:
    """Return the area of a player's card. The four stand below each other in seat order."""

    return pygame.Rect(PANEL_LEFT, CARD_TOP + seat * (CARD_HEIGHT + CARD_GAP), PANEL_WIDTH, CARD_HEIGHT)


def chart_rect(seat: int, region: int) -> pygame.Rect:
    """Return the area of one region's bar on a player's card, with its label."""

    card = card_rect(seat)
    return pygame.Rect(card.left + CHART_LEFT + region * CHART_STEP, card.bottom - CHART_HEIGHT - 20,
                       CHART_STEP - 4, CHART_HEIGHT + 16)


def badge_rect(seat: int, index: int) -> pygame.Rect:
    """Return the area of a lobby's badge on a player's card. There are three places, filled from the bottom."""

    card = card_rect(seat)
    return pygame.Rect(card.right - 162, card.bottom - 24 - (2 - index) * 21, 152, 18)


def bar_slot(slot: int, columns: int = 1) -> pygame.Rect:
    """Return a place in the action bar: slots run left to right, top to bottom.

    ``columns`` makes a wider place out of several neighbours, as for the
    button that rolls the dice.
    """

    width = (BAR_RECT.width - (BAR_COLUMNS - 1) * BAR_GAP) // BAR_COLUMNS
    height = (BAR_RECT.height - (BAR_ROWS - 1) * BAR_GAP) // BAR_ROWS
    row, column = divmod(slot, BAR_COLUMNS)
    return pygame.Rect(BAR_RECT.left + column * (width + BAR_GAP), BAR_RECT.top + row * (height + BAR_GAP),
                       width * columns + BAR_GAP * (columns - 1), height)


def draw_panel(canvas: Canvas, fonts: Fonts, game: LongGrassGame, prompt: str, seats: Mapping[Holder, int]) -> None:
    """Draw the calendar, the four party cards, the log and the prompt.

    ``prompt`` says who has to do what. ``seats`` may be fewer than the engine
    knows, while votes are counted.
    """

    _draw_header(canvas, fonts, game)
    for player in game.players:
        _draw_card(canvas, fonts, game, player, seats[player.index])
    _draw_log(canvas, fonts, game)
    # The prompt stands in chalk on the desk, right above the action bar.
    font = fit(fonts, ("name", "label", "label_min"), prompt, PROMPT_RECT.width)
    canvas.text(font, shorten(font, prompt, PROMPT_RECT.width),
                (PROMPT_RECT.left, PROMPT_RECT.centery - font.get_height() / 2), CHALK)


def _draw_header(canvas: Canvas, fonts: Fonts, game: LongGrassGame) -> None:
    """Draw the year, the state of the economy and what is left to sell."""

    year, until = wording.calendar(game)
    canvas.text(fonts["head"], year, HEADER_RECT.topleft, CHALK)
    canvas.text(fonts["label_min"], until, (HEADER_RECT.left, HEADER_RECT.top + 28), SOFT_CHALK)
    left = HEADER_RECT.left + 176
    for row, (label, value, most) in enumerate((("Economy", game.economy, MAX_ECONOMY),
                                                ("Public assets", game.assets, PUBLIC_ASSETS))):
        y = HEADER_RECT.top + 2 + row * 24
        canvas.text(fonts["label"], label, (left, y), CHALK)
        # A row of small blocks, 110 pixels wide in all, however many there
        # are. Those that count are lit.
        width = (110 - (most - 1) * 2) / most
        for step in range(most):
            block = pygame.Rect(round(left + 112 + step * (width + 2)), y + 2, round(width), 13)
            canvas.rect(GRASS_LIGHT if step < value else SOFT_INK, block)


def _draw_card(canvas: Canvas, fonts: Fonts, game: LongGrassGame, player: PartyState, seats: int) -> None:
    """Draw one party: who leads it, its place in the House, its money, support and lobbies."""

    rect = card_rect(player.index)
    party = PARTIES[player.party]
    # The card of whoever has to decide is lighter and has a red edge.
    to_move = game.phase == "playing" and game.actor() == player.index
    canvas.rect(PAPER if to_move else PAPER_SHADE, rect, border_radius=4)
    canvas.rect(party.color, pygame.Rect(rect.left, rect.top, 12, rect.height), border_radius=4)
    canvas.rect(TAPE if to_move else FOLDER_EDGE, rect, 3 if to_move else 1, border_radius=4)

    # On the left: the party, who leads it, its seats and money, and what it is now.
    left = rect.left + CHART_LEFT
    canvas.text(fonts["head"], party.short, (left, rect.top + 7), INK)
    after = left + fonts["head"].size(party.short)[0] + 10
    who = f"{player.name}" if player.is_human else f"{player.name}, computer"
    font = fonts["label_min"]
    canvas.text(font, shorten(font, who, rect.right - 100 - after), (after, rect.top + 14), SOFT_INK)
    line = f"{wording.count(seats, 'seat')}, {wording.crores(player.funds)}"
    canvas.text(fonts["label"], line, (left, rect.top + 33), INK)
    role = wording.role(game, player.index)
    ink = STAMP if game.in_office(player.index) else SOFT_INK
    canvas.text(font, role, (left, rect.top + 52), ink)

    # Top right: the score, in large figures.
    months = str(player.months)
    size = fonts["title"].size(months)
    canvas.text(fonts["title"], months, (rect.right - 12 - size[0], rect.top + 4), INK)
    canvas.text(font, "months", (rect.right - 12 - font.size("months")[0], rect.top + 34), SOFT_INK)

    # Bottom left: a small bar chart of the party's support in the seven regions.
    for index, region in enumerate(REGIONS):
        area = chart_rect(player.index, index)
        room = pygame.Rect(area.left, area.top, area.width, CHART_HEIGHT)
        canvas.rect(NOTE_RULE, room)
        height = round(CHART_HEIGHT * player.support[region.key] / MAX_SUPPORT)
        canvas.rect(party.color, pygame.Rect(room.left, room.bottom - height, room.width, height))
        canvas.text(fonts["tile_min"], REGION_CODES[region.key], (room.centerx, room.bottom + 8), SOFT_INK, center=True)

    # Bottom right: a badge for every lobby, pale while the lobby is upset.
    for index, deal in enumerate(player.lobbies):
        badge = badge_rect(player.index, index + 3 - len(player.lobbies))
        upset = deal.upset_until >= game.year
        canvas.rect(NOTE_RULE if upset else SPACE_COLORS["lobby"], badge, border_radius=9)
        label = LOBBIES[deal.key].short + (", upset" if upset else "")
        canvas.text(fit(fonts, ("label_min", "tile_min"), label, badge.width - 14), label, badge.center,
                    SOFT_INK if upset else WHITE, center=True)


def log_lines(fonts: Fonts, game: LongGrassGame) -> list[str]:
    """Return the newest lines of the log that fit into its area, oldest first."""

    font = fonts["text_min"]
    lines: list[str] = []
    # From the newest entry backwards, until the next one would not fit any more.
    for entry in reversed(game.log):
        wrapped = wrap(font, entry, LOG_RECT.width - 20)
        if (len(lines) + len(wrapped)) * font.get_height() > LOG_RECT.height - 10:
            break
        lines = wrapped + lines
    return lines


def _draw_log(canvas: Canvas, fonts: Fonts, game: LongGrassGame) -> None:
    """Draw what happened lately on a green note sheet."""

    canvas.rect(NOTE_SHEET, LOG_RECT, border_radius=3)
    y = LOG_RECT.top + 5
    for line in log_lines(fonts, game):
        canvas.text(fonts["text_min"], line, (LOG_RECT.left + 10, y), INK)
        y += fonts["text_min"].get_height()


# --------------------------------------------------------------------------
# Explanations under the mouse
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Tip:
    """A small note that explains what the mouse points at."""

    title: str
    text: str


def tip_at(game: LongGrassGame, pos: tuple[int, int]) -> Tip | None:
    """Return the explanation for whatever lies under the mouse: a space, a region's bar or a lobby.

    It goes through the same places that the drawing functions use. The answer
    is None if there is nothing to explain.
    """

    # On the board?
    position = space_at(pos)
    if position is not None:
        space = wording.space_of(position)
        return Tip(space.name, wording.space_help(space))
    # On a party's card? Then perhaps on one of its seven bars, or on a badge.
    for player in game.players:
        if not card_rect(player.index).collidepoint(pos):
            continue
        for index, region in enumerate(REGIONS):
            if chart_rect(player.index, index).collidepoint(pos):
                return Tip(region.name, f"{game.label(player.index)} has {player.support[region.key]} of {MAX_SUPPORT} "
                                        f"support here. An election today would win it about "
                                        f"{poll(game, region.key)[player.index]:.0f} of the {region.seats} seats. "
                                        f"{region.states}.")
        for index, deal in enumerate(player.lobbies):
            if badge_rect(player.index, index + 3 - len(player.lobbies)).collidepoint(pos):
                lobby = LOBBIES[deal.key]
                return Tip(lobby.name, f"{lobby.perk} {lobby.string} "
                                       f"{wording.lobby_mood(game, player.index, deal.key)}")
    return None


def poll(game: LongGrassGame, region: str, office: Collection[int] | None = None) -> dict[Holder, float]:
    """Return how a region's seats would be shared if everybody voted today, without any luck.

    ``office`` lists the players judged by the economy; usually those in the
    government. For a recount it has to be those who governed before the
    election. The seats come back as {holder: seats} and may hold fractions.
    """

    if office is None:
        office = [player.index for player in game.players if game.in_office(player.index)]
    weights = parliament.region_weights(region, [player.support for player in game.players], office, game.economy)
    seats = next(entry.seats for entry in REGIONS if entry.key == region)
    total = sum(weights.values())
    # Everybody's share of all the weight in the region, turned into seats.
    return {holder: seats * weight / total for holder, weight in weights.items()}


def draw_tip(canvas: Canvas, fonts: Fonts, tip: Tip, mouse: tuple[int, int]) -> None:
    """Draw an explanation next to the mouse, moved so that it stays on the page and clear of the action bar."""

    font = fonts["text"]
    lines = wrap(font, tip.text, 300)
    width = max([fonts["name"].size(tip.title)[0], *(font.size(line)[0] for line in lines)]) + 24
    rect = pygame.Rect(mouse[0] + 16, mouse[1] + 18, width,
                       18 + fonts["name"].get_height() + len(lines) * font.get_height())
    # Push the note back onto the page if it would hang over an edge.
    rect.clamp_ip(pygame.Rect(6, 6, SCREEN_WIDTH - 12, SCREEN_HEIGHT - 12))
    # A tip must not cover what it explains. For the action bar it goes above
    # the bar, and elsewhere it moves above the mouse if it would lie under it.
    if BAR_RECT.collidepoint(mouse):
        rect.bottomright = (BAR_RECT.right, PROMPT_RECT.top - 4)
    elif rect.collidepoint(mouse):
        rect.bottom = max(rect.height + 6, mouse[1] - 8)
    canvas.rect(FOLDER, rect, border_radius=4)
    canvas.rect(INK, rect, 1, border_radius=4)
    canvas.text(fonts["name"], tip.title, (rect.left + 12, rect.top + 7), INK)
    y = rect.top + 9 + fonts["name"].get_height()
    for line in lines:
        canvas.text(font, line, (rect.left + 12, y), INK)
        y += font.get_height()


# --------------------------------------------------------------------------
# The setup screen
# --------------------------------------------------------------------------
SETUP_SHEET = pygame.Rect(60, 172, 760, 392)
SETUP_SIDE = pygame.Rect(860, 172, 360, 392)
SEAT_ROW_HEIGHT = 92


@dataclass
class SeatSetup:
    """What the setup screen knows about one seat: its party, whether a human sits there, and their name."""

    party: str
    is_human: bool
    name: str


def seat_row(seat: int) -> pygame.Rect:
    """Return a seat's row on the setup screen."""

    return pygame.Rect(SETUP_SHEET.left, SETUP_SHEET.top + 12 + seat * SEAT_ROW_HEIGHT, SETUP_SHEET.width,
                       SEAT_ROW_HEIGHT)


def name_box(seat: int) -> pygame.Rect:
    """Return the box in which a human types a name."""

    row = seat_row(seat)
    return pygame.Rect(row.right - 232, row.centery - 18, 212, 36)


@dataclass(frozen=True)
class SetupChoices:
    """The settings on the right of the setup screen, as they are shown.

    ``level`` and ``clock`` are display names. ``has_save`` adds the button
    that resumes a game, and ``sure`` is True after a first click on the start
    button that would replace it.
    """

    level: str
    clock: str
    sound: bool
    fullscreen: bool
    has_save: bool
    sure: bool = False


def setup_buttons(seats: Sequence[SeatSetup], choices: SetupChoices) -> list[Button]:
    """Return every button of the setup screen."""

    buttons = []
    # Each seat: two arrows for its party, and who plays it.
    for number, seat in enumerate(seats):
        row = seat_row(number)
        buttons += [
            Button((row.left + 330, row.centery - 18, 34, 36), "<", ("party", number, -1)),
            Button((row.left + 370, row.centery - 18, 34, 36), ">", ("party", number, 1)),
            Button((row.left + 416, row.centery - 18, 102, 36), "Human" if seat.is_human else "Computer",
                   ("human", number), color=STAMP if seat.is_human else PAPER),
        ]
    side = SETUP_SIDE
    # Two arrows each for the level of the computer players and the debate clock.
    for index, key in enumerate(("level", "clock")):
        top = side.top + 34 + index * 78
        buttons += [Button((side.left, top, 40, 36), "<", (key, -1)),
                    Button((side.right - 40, top, 40, 36), ">", (key, 1))]
    half = (side.width - 10) // 2
    # The start button asks again before it replaces a saved game.
    start = "Yes, replace the saved game" if choices.has_save and choices.sure else "Start a new game"
    buttons.append(Button((side.left, side.top + 168, side.width, 52), start, "start", color=TAPE))
    if choices.has_save:
        buttons.append(Button((side.left, side.top + 230, side.width, 40), "Carry on with the saved game", "resume",
                              color=STAMP))
    # The small buttons at the bottom, two in a row.
    small = (("Shuffle the parties", "shuffle"), ("How to play", "help"),
             (f"Sound: {'on' if choices.sound else 'off'}", "toggle_sound"),
             (f"Full screen: {'on' if choices.fullscreen else 'off'}", "toggle_fullscreen"))
    for index, (label, name) in enumerate(small):
        buttons.append(Button((side.left + index % 2 * (half + 10), side.top + 284 + index // 2 * 38, half, 32),
                              label, name))
    buttons.append(Button((side.left + half + 10, side.top + 360, half, 32), "Quit", "quit"))
    return buttons


def draw_setup(canvas: Canvas, fonts: Fonts, seats: Sequence[SeatSetup], choices: SetupChoices,
               stats: dict[str, int], typing: int | None) -> None:
    """Draw the setup screen. ``typing`` is the seat whose name box has the cursor."""

    canvas.text(fonts["cover"], "The Long Grass", (SETUP_SHEET.left - 4, 44), CHALK)
    canvas.text(fonts["quote"], wording.TAGLINE, (SETUP_SHEET.left, 126), SOFT_CHALK)

    # The list of seats, on a sheet of paper.
    canvas.rect(FOLDER_EDGE, SETUP_SHEET.inflate(8, 8), border_radius=6)
    canvas.rect(PAPER, SETUP_SHEET, border_radius=3)
    for number, seat in enumerate(seats):
        row = seat_row(number)
        party = PARTIES[seat.party]
        if number:
            canvas.line(NOTE_RULE, (row.left + 20, row.top), (row.right - 20, row.top), 1)
        canvas.rect(party.color, pygame.Rect(row.left + 20, row.top + 16, 14, row.height - 32), border_radius=3)
        canvas.rect(party.accent, pygame.Rect(row.left + 36, row.top + 16, 4, row.height - 32))
        canvas.text(fonts["title"], party.short, (row.left + 54, row.top + 17), INK)
        full = fit(fonts, ("text_min",), party.name, 260)
        canvas.text(full, shorten(full, party.name, 266), (row.left + 54, row.top + 52), SOFT_INK)
        # Only humans can change their name, so only they get a box around it.
        box = name_box(number)
        if seat.is_human:
            canvas.rect(WHITE, box, border_radius=4)
            canvas.rect(STAMP if typing == number else SOFT_INK, box, 2 if typing == number else 1, border_radius=4)
        ink = INK if seat.is_human else SOFT_INK
        name = seat.name + ("|" if typing == number else "")
        canvas.text(fonts["name"], name, (box.left + 10, box.centery - fonts["name"].get_height() / 2), ink)

    # The settings beside it, the player's record, and the fine print.
    for index, (title, value) in enumerate((("Computer players", choices.level), ("Debate clock", choices.clock))):
        top = SETUP_SIDE.top + index * 78
        canvas.text(fonts["label"], title, (SETUP_SIDE.left, top + 8), SOFT_CHALK)
        canvas.text(fonts["head"], value, (SETUP_SIDE.centerx, top + 52), CHALK, center=True)
    played = stats["games"]
    record = f"{wording.count(played, 'game')} played, {stats['wins']} won" if played else "No games played yet"
    canvas.text(fonts["label"], record, (SETUP_SIDE.left, SETUP_SIDE.top + 367), SOFT_CHALK)

    draw_sign(canvas, fonts, (SETUP_SIDE.right - 70, canvas.visible_area().bottom - 34), ("Keep off", "the grass"))
    draw_paragraph(canvas, fonts, "text", wording.DISCLAIMER, pygame.Rect(SETUP_SHEET.left, 588, SETUP_SHEET.width, 80),
                   CHALK)


# --------------------------------------------------------------------------
# The help page and the end of the game
# --------------------------------------------------------------------------
HELP_RECT = pygame.Rect(70, 40, SCREEN_WIDTH - 140, SCREEN_HEIGHT - 80)


HELP_TOP = HELP_RECT.top + 72
HELP_BOTTOM = HELP_RECT.bottom - 60


def help_plan(fonts: Fonts) -> list[tuple[str, str, tuple[int, int]]]:
    """Return every line of the help page as (font, text, position), in two columns.

    It tries three fonts from large to small and takes the first in which
    everything fits on the page. The tests check that the smallest always does.
    """

    for key in ("quote", "text", "text_min"):
        plan = _help_columns(fonts, key)
        if max(position[1] for _font, _line, position in plan) + fonts[key].get_height() <= HELP_BOTTOM:
            break
    return plan


def _help_columns(fonts: Fonts, key: str) -> list[tuple[str, str, tuple[int, int]]]:
    """Break the help page into two columns of about the same height, set in the font ``key``."""

    width = (HELP_RECT.width - 120) // 2
    head, line_height = fonts["name"].get_height() + 2, fonts[key].get_height()
    sections = [(title, wrap(fonts[key], text, width)) for title, text in wording.HELP]
    heights = [head + len(lines) * line_height + 14 for _title, lines in sections]
    # Try every place to start the second column, and take the one whose longer column is shortest.
    split = min(range(1, len(heights)), key=lambda count: max(sum(heights[:count]), sum(heights[count:])))
    plan = []
    for x, column in ((HELP_RECT.left + 40, sections[:split]), (HELP_RECT.left + 80 + width, sections[split:])):
        y = HELP_TOP
        for title, lines in column:
            plan.append(("name", title, (x, y)))
            y += head
            for line in lines:
                plan.append((key, line, (x, y)))
                y += line_height
            y += 14
    return plan


def help_buttons() -> list[Button]:
    """Return the way out of the help page."""

    return [Button((HELP_RECT.right - 190, HELP_RECT.bottom - 52, 150, 36), "Close", "back", color=TAPE)]


def draw_help(canvas: Canvas, fonts: Fonts) -> None:
    """Draw the rules on one page."""

    dim(canvas)
    canvas.rect(FOLDER_EDGE, HELP_RECT.inflate(8, 8), border_radius=6)
    canvas.rect(PAPER, HELP_RECT, border_radius=3)
    canvas.text(fonts["title"], "How to stay in power", (HELP_RECT.left + 40, HELP_RECT.top + 28), INK)
    for key, text, position in help_plan(fonts):
        canvas.text(fonts[key], text, position, STAMP if key == "name" else INK)


OVER_RECT = pygame.Rect(150, 60, SCREEN_WIDTH - 300, 640)


def over_buttons() -> list[Button]:
    """Return the buttons of the last page."""

    return [Button((OVER_RECT.left + 40, OVER_RECT.bottom - 58, 220, 40), "Back to the start", "to_setup", color=TAPE),
            Button((OVER_RECT.left + 272, OVER_RECT.bottom - 58, 120, 40), "Quit", "quit")]


def draw_over(canvas: Canvas, fonts: Fonts, game: LongGrassGame) -> None:
    """Draw the final table: who spent how long in power, and what became of them."""

    canvas.rect(FOLDER_EDGE, OVER_RECT.inflate(8, 8), border_radius=6)
    canvas.rect(PAPER, OVER_RECT, border_radius=3)
    ranking = game.standings()
    winner = ranking[0]
    left = OVER_RECT.left + 40
    canvas.text(fonts["number"], f"{game.label(winner.index)} stays in power longest", (left, OVER_RECT.top + 24), INK)
    canvas.text(fonts["quote"], f"{winner.name} governed, in one way or another, for {winner.months} of "
                                f"{TOTAL_YEARS * 12} months.", (left, OVER_RECT.top + 76), SOFT_INK)
    # The winner's bar has the full length, and the others are drawn in proportion.
    longest = max(1, winner.months)
    for place, player in enumerate(ranking):
        top = OVER_RECT.top + 122 + place * 92
        party = PARTIES[player.party]
        canvas.text(fonts["head"], party.short, (left, top), INK)
        canvas.text(fonts["label"], player.name, (left, top + 27), SOFT_INK)
        bar = pygame.Rect(left + 150, top + 4, round(560 * player.months / longest), 24)
        canvas.rect(party.color, bar)
        canvas.text(fonts["head"], str(player.months), (bar.right + 12, top + 2), INK)
        canvas.text(fonts["text"], wording.EPILOGUES[place], (left + 150, top + 36), INK)
    # What nobody ever found.
    buried = [f"{wording.scandal_title(file.card)} ({game.label(file.owner)})" for file in game.long_grass]
    found = (f"Still in the long grass: {wording.listing(buried)}." if buried
             else "The long grass is empty. Somebody must have been careless.")
    draw_paragraph(canvas, fonts, "text", found, pygame.Rect(left, OVER_RECT.top + 500, OVER_RECT.width - 80, 60),
                   APPROVED)
