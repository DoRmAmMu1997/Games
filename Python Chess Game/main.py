"""Program entry point, pygame window, persistence, input and bot pacing.

This is the "shell" around the rules. ``ChessApp`` opens the window, turns
mouse clicks and key presses into calls on ``ChessGame``, runs the bot on a
background thread (``bot.BotWorker``), animates moves, and saves the game and
lifetime stats under ``%APPDATA%\\Chess``. It never decides a rule itself.

The app has nine screens, held in ``ChessApp.screen``: ``"menu"``,
``"setup"`` (choose a colour and a level), ``"playing"``, ``"over"`` (the
result, drawn over the final position), ``"learn"`` (the lesson list),
``"lesson"`` (one lesson's pages and diagrams), ``"puzzle"``, ``"history"``
(the last finished games) and ``"review"`` (one of them, replayed); the last
two are drawn by ``review_screen.ReviewScreen``.

Beginner note: everything is laid out on a fixed 1280x900 "logical" page.
``canvas.Canvas`` draws that page at the window's (or, in fullscreen, the
screen's) real size, so it stays sharp. Layout constants below are therefore
in logical pixels, and mouse positions are converted back into logical pixels
before they are compared with buttons or squares.

Sound: ``audio.py`` synthesises every effect and the music; this shell plays
them for the game's events (``event_sounds``) and for buttons. Ctrl+M, or a
Sound button, switches all sound off and on; the choice is saved as
``"sound"`` in the stats file.

Run ``python main.py`` to play. With the environment variable
``CHESS_AUTOTEST=1`` set, it instead plays a short hidden bot-against-bot game
and exits, which is used as a smoke test.
"""

from __future__ import annotations

import contextlib
import ctypes
import json
import os
import random
import sys
import time
from ctypes import wintypes
from pathlib import Path
from typing import Any

import pygame

import audio
import openings
import ui
from board_render import BoardView
from bot import BotWorker, StockfishSession, accepts_draw, level_settings, should_offer_draw, should_resign
from canvas import Canvas, ScaledFont
from chess_rules import (
    BISHOP,
    BLACK,
    EMPTY,
    FLAG_EN_PASSANT,
    KING,
    KNIGHT,
    PAWN,
    QUEEN,
    ROOK,
    SQUARES,
    WHITE,
    Position,
    move_flag,
    move_from,
    move_promotion,
    move_to,
    parse_square,
)
from game import ChessGame
from lessons import LESSONS, TIERS, Lesson, lessons_in
from pieces import piece_surface
from puzzles import PUZZLES, PuzzleRun
from review import GameRecord, load_records, remember
from review_screen import ReviewScreen
from settings import (
    AUTOTEST_FRAMES,
    AUTOTEST_LEVEL,
    AUTOTEST_SEED,
    BACKGROUND,
    BACKGROUND_GLOW,
    BOARD_ORIGIN,
    BOSS_PURPLE,
    BOT_MAX_THINK_MS,
    BOT_MIN_DELAY_MS,
    DANGER,
    DISABLED,
    FINAL_BOSS_LEVEL,
    FINAL_BOSS_NAME,
    FPS,
    GOLD,
    HISTORY_PATH,
    ICON_FILE,
    INK,
    LEVEL_COUNT,
    MOVE_ANIM_MS,
    MUSIC_FADE_IN_MS,
    MUSIC_GAME_OVER_FADE_MS,
    MUSIC_LOOP_SECONDS,
    MUSIC_VOLUME,
    PANEL_BG,
    PANEL_CARD,
    PANEL_EDGE,
    PANEL_WIDTH,
    PANEL_X,
    PUZZLE_REPLY_DELAY_MS,
    RESIGN_CP,
    SAVE_DIR,
    SAVEGAME_PATH,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    SFX_COOLDOWNS,
    SFX_RECIPES,
    SOFT,
    SQUARE_SIZE,
    STATS_PATH,
    STOCKFISH_RESIGN_CP,
    SUCCESS,
    TRAY_BG,
    WINDOW_FIT_PADDING,
    WINDOW_TITLE,
    music_notes,
)
from settings import WHITE as WHITE_TEXT
from stockfish import find_stockfish
from wording import level_blurb, level_title, outcome_text

# ---------------------------------------------------------------------------
# Screen layout, in logical pixels.
# ---------------------------------------------------------------------------
# Beginner note: every number below is a position on the 1280x900 page, with
# (0, 0) at the top left and y growing downwards. A ``pygame.Rect`` is
# (left, top, width, height). The names say which screen a value belongs to,
# so one screen can be moved around without touching the others.
PANEL_RECT = pygame.Rect(PANEL_X - 12, 20, PANEL_WIDTH + 24, SCREEN_HEIGHT - 40)
# Menu: the title, a tagline, then a column of buttons.
MENU_TITLE_Y = 118
MENU_TAGLINE_Y = 176
MENU_BUTTON_TOP = 244
MENU_BUTTON_STEP = 66
MENU_BUTTON_HEIGHT = 52
MENU_RECORD_Y = 742
# Setup: colour choice, the level notches, the level card, Start and Back.
SETUP_HEADER_Y = 64
SETUP_COLOUR_LABEL_Y = 128
SETUP_COLOUR_Y = 160
SETUP_COLOUR_HEIGHT = 44
SETUP_LEVEL_LABEL_Y = 236
SETUP_NOTCH_Y = 270
SETUP_NOTCH_SIZE = 28
SETUP_NOTCH_GAP = 4
SETUP_STEPPER_Y = 318
SETUP_STEPPER_SIZE = 44
SETUP_CARD_RECT = pygame.Rect(PANEL_X, 384, PANEL_WIDTH, 300)
SETUP_START_RECT = pygame.Rect(PANEL_X, 718, PANEL_WIDTH, 56)
SETUP_BACK_RECT = pygame.Rect(PANEL_X, 790, PANEL_WIDTH, 46)
# Playing: the opponent card, captured trays, opening, move list, status, buttons.
PLAY_OPPONENT_RECT = pygame.Rect(PANEL_X, 36, PANEL_WIDTH, 92)
PLAY_TRAY_Y = (146, 180)
PLAY_TRAY_ICON = 28
PLAY_TRAY_RECT = pygame.Rect(PANEL_X, 142, PANEL_WIDTH, 70)
PLAY_OPENING_Y = 222
PLAY_MOVES_RECT = pygame.Rect(PANEL_X, 252, PANEL_WIDTH, 372)
PLAY_MOVE_ROW = 28
PLAY_STATUS_RECT = pygame.Rect(PANEL_X, 636, PANEL_WIDTH, 60)
PLAY_BUTTON_ROWS = (708, 766)
PLAY_BUTTON_HEIGHT = 48
# Button widths, chosen so each label fits under any system font (10 px apart).
PLAY_TOP_WIDTHS = (132, 118, 110)     # Offer Draw, Takeback, Resign
PLAY_BOTTOM_WIDTHS = (92, 150, 118)   # Flip, Sound, Menu
PLAY_HINT_RECT = pygame.Rect(PANEL_X, 832, PANEL_WIDTH, 44)
PLAY_HINT = "Esc menu - Ctrl+Z takeback - F flip - Ctrl+M sound - F11 fullscreen"
# Learn: tier tabs, then the tier's lessons as a column of buttons.
LEARN_TAB_Y = 112
LEARN_LIST_TOP = 178
LEARN_LIST_STEP = 54
LEARN_LIST_HEIGHT = 46
LEARN_TEXT_RECT = pygame.Rect(PANEL_X, 190, PANEL_WIDTH, 480)
# Puzzles: the status text sits under the title; three rows of buttons below.
PUZZLE_TEXT_RECT = pygame.Rect(PANEL_X, 220, PANEL_WIDTH, 200)
PUZZLE_BUTTON_ROWS = (708, 766, 824)
# The promotion picker and the game-over plaque sit over the board.
PROMOTION_PIECES = (QUEEN, ROOK, BISHOP, KNIGHT)
PROMOTION_TILE = 112
OVER_PLAQUE_SIZE = (560, 330)
# A first click on Resign arms it for this long; a second click confirms.
RESIGN_CONFIRM_MS = 3000

COLOUR_CHOICES = ("white", "random", "black")
# What the status line says about a draw offer, after the bot's name.
DRAW_OFFERED = "offers a draw. Accept, or play on."
DRAW_CONSIDERED = "is considering your offer..."
DRAW_DECLINED = "declines the draw."


def event_sounds(kinds: list[str]) -> list[str]:
    """Return the effects to play for the game's events.

    Most event names are also the names of their effects, so this only has to
    filter. ``game_over`` is left out on purpose: ``_finish`` plays a different
    jingle for a win, a loss and a draw.
    """

    known = {"move", "capture", "castle", "promote", "check", "draw_offer"}
    return [kind for kind in kinds if kind in known]


def _fit_window_size(
    available_size: tuple[int, int],
    chrome_size: tuple[int, int] = (0, 0),
) -> tuple[int, int]:
    """Return the largest client size, in the canvas's proportions, that fits the desktop.

    The game keeps drawing to a fixed ``SCREEN_WIDTH`` by ``SCREEN_HEIGHT``
    canvas. This helper only decides how large the real OS window should be.
    ``chrome_size`` accounts for the title bar and borders that live outside
    Pygame's client area.
    """

    available_width, available_height = available_size
    chrome_width, chrome_height = chrome_size
    client_width = max(1, available_width - max(0, chrome_width))
    client_height = max(1, available_height - max(0, chrome_height))
    # The tighter of the two directions decides, so the whole canvas fits. The
    # 1.0 means a big desktop never enlarges the window past its natural size.
    scale = min(client_width / SCREEN_WIDTH, client_height / SCREEN_HEIGHT, 1.0)
    return (
        max(1, min(SCREEN_WIDTH, int(SCREEN_WIDTH * scale))),
        max(1, min(SCREEN_HEIGHT, int(SCREEN_HEIGHT * scale))),
    )


def _logical_to_window_point(pos: tuple[int, int], window_size: tuple[int, int]) -> tuple[int, int]:
    """Map a logical 1280x900 point into the scaled OS window.

    This is the inverse of ``_window_to_logical_point``; tests use it to
    click a logical position on a scaled window.
    """

    width, height = max(1, window_size[0]), max(1, window_size[1])
    return (
        int(pos[0] * width / SCREEN_WIDTH),
        int(pos[1] * height / SCREEN_HEIGHT),
    )


def _window_to_logical_point(pos: tuple[int, int], window_size: tuple[int, int]) -> tuple[int, int]:
    """Map a scaled OS-window point back into logical game coordinates.

    For example, on a window drawn at half size a click at (100, 50) becomes
    logical (200, 100). The result is clamped onto the canvas, so a click on
    the very edge of the window can never land outside it.
    """

    width, height = max(1, window_size[0]), max(1, window_size[1])
    logical_x = int(pos[0] * SCREEN_WIDTH / width)
    logical_y = int(pos[1] * SCREEN_HEIGHT / height)
    return (
        max(0, min(SCREEN_WIDTH - 1, logical_x)),
        max(0, min(SCREEN_HEIGHT - 1, logical_y)),
    )


def _desktop_work_area_size() -> tuple[int, int]:
    """Return usable desktop size, preferring Windows' taskbar-aware value.

    On Windows, ``SystemParametersInfoW(SPI_GETWORKAREA = 0x0030)`` reports the
    desktop minus the taskbar. Everywhere else, or if that call fails, the
    full screen size from pygame is used.
    """

    if sys.platform == "win32":
        try:
            rect = wintypes.RECT()
            ok = ctypes.windll.user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(rect), 0)
            if ok:
                width = int(rect.right - rect.left)
                height = int(rect.bottom - rect.top)
                if width > 0 and height > 0:
                    return width, height
        except (AttributeError, OSError):
            pass
    info = pygame.display.Info()
    return max(1, int(info.current_w or SCREEN_WIDTH)), max(1, int(info.current_h or SCREEN_HEIGHT))


def _window_chrome_size() -> tuple[int, int]:
    """Estimate non-client window chrome so the outer window stays visible.

    Beginner note: "chrome" is the title bar and borders the operating
    system adds around the area pygame draws in. On Windows the sizes come
    from ``GetSystemMetrics``: 32/33 are the resizable frame width/height,
    92 is the extra padded border, and 4 is the caption (title bar) height.
    Other platforms report no chrome.
    """

    if sys.platform == "win32":
        try:
            user32 = ctypes.windll.user32
            frame_x = int(user32.GetSystemMetrics(32))
            frame_y = int(user32.GetSystemMetrics(33))
            padded = int(user32.GetSystemMetrics(92))
            caption = int(user32.GetSystemMetrics(4))
            return (
                max(0, 2 * (frame_x + padded) + WINDOW_FIT_PADDING),
                max(0, caption + 2 * (frame_y + padded) + WINDOW_FIT_PADDING),
            )
        except (AttributeError, OSError):
            pass
    return 0, 0


def _display_scale() -> float:
    """Return how much Windows enlarges this display (1.5 for "150%"), or 1.0 elsewhere.

    Beginner note: on a high-resolution screen Windows shows everything
    larger. A program that does not say it can cope is drawn small and then
    blown up, which blurs it. ``main`` asks SDL to declare this game
    "DPI aware", so it gets the real pixels and must do the enlarging itself.
    96 dots per inch is what Windows calls 100%.
    """

    if sys.platform == "win32":
        try:
            return max(1.0, ctypes.windll.user32.GetDpiForSystem() / 96)
        except (AttributeError, OSError):
            pass  # older than Windows 10: carry on unscaled
    return 1.0


def _window_size(
    available_size: tuple[int, int],
    chrome_size: tuple[int, int],
    display_scale: float,
) -> tuple[int, int]:
    """Return the window size in real pixels: what ``_fit_window_size`` picks, times the display's scale.

    The fit is worked out in Windows' enlarged units, so the window covers the
    same part of the screen at any display scale and only gains detail.
    """

    def enlarged_units(size: tuple[int, int]) -> tuple[int, int]:
        """Convert real pixels into the display's enlarged units."""

        return int(size[0] / display_scale), int(size[1] / display_scale)

    width, height = _fit_window_size(enlarged_units(available_size), enlarged_units(chrome_size))
    return round(width * display_scale), round(height * display_scale)


def _page_rect(surface_size: tuple[int, int]) -> pygame.Rect:
    """Return where the page goes on a surface: as large as fits in its proportions, and centred."""

    width, height = surface_size
    scale = min(width / SCREEN_WIDTH, height / SCREEN_HEIGHT)
    page = pygame.Rect(0, 0, round(SCREEN_WIDTH * scale), round(SCREEN_HEIGHT * scale))
    page.center = (width // 2, height // 2)
    return page


def _log_error(error: Exception) -> None:
    """Write save/load failures to a small per-user error log.

    Save errors should not crash the game window. If the log itself cannot be
    written, the final ``except`` keeps that secondary failure invisible too.
    """

    try:
        SAVE_DIR.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y-%m-%d %H:%M:%S")
        with (SAVE_DIR / "error.log").open("a", encoding="utf-8") as handle:
            handle.write(f"[{stamp}] {error}\n")
    except OSError:
        pass


def _atomic_write(path: Path, payload: dict) -> None:
    """Write JSON through a temp file, then replace the real file.

    This pattern avoids half-written save files. If Windows or the app closes
    mid-write, the old file is still intact until ``os.replace`` succeeds.
    """

    try:
        SAVE_DIR.mkdir(parents=True, exist_ok=True)
        temp = path.with_name(path.name + ".tmp")
        temp.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        os.replace(temp, path)
    except OSError as error:
        _log_error(error)


def _stat_count(value: Any, field: str) -> int:
    """Return one stats counter as a non-negative int, or 0 (logged) when it is malformed.

    A hand-edited or damaged stats file can hold anything JSON allows: null,
    text, a list, or a huge number that loads as infinity. Repairing the one
    bad field keeps every good counter instead of crashing the result screen.
    """

    try:
        count = int(value)
    except (TypeError, ValueError, OverflowError):
        _log_error(ValueError(f"stats field {field!r} was {value!r}; reset to 0"))
        return 0
    return max(0, count)


def load_stats() -> dict:
    """Read lifetime stats, filling in defaults and repairing malformed fields.

    Returns a dict with ``results`` (wins, losses and draws per level, keyed
    by the level number as a string, because JSON object keys are always
    strings), ``final_boss_unlocked``, the last ``level`` and ``colour``
    chosen on the setup screen, and the ``sound`` and ``fullscreen`` choices.

    A missing or unreadable file simply gives the defaults. ``sound`` stays on
    unless the file holds a real JSON ``false``, and the Final Boss stays
    locked unless it holds a real JSON ``true``, so a damaged value can
    neither silence the game nor unlock the boss.
    """

    stats: dict[str, Any] = {
        "results": {str(level): {"wins": 0, "losses": 0, "draws": 0} for level in range(1, FINAL_BOSS_LEVEL + 1)},
        "final_boss_unlocked": False,
        "level": 1,
        "colour": "white",
        "sound": True,
        "fullscreen": False,
        "lessons_read": [],
        "puzzles_solved": [],
    }
    data: Any = {}
    # RecursionError: a file nested thousands of levels deep ("[[[[...")
    # exhausts the JSON reader's recursion before it can report bad JSON.
    with contextlib.suppress(OSError, ValueError, RecursionError):
        data = json.loads(STATS_PATH.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        data = {}
    results = data.get("results")
    for key, record in stats["results"].items():
        saved = results.get(key) if isinstance(results, dict) else None
        if isinstance(saved, dict):
            for field in record:
                record[field] = _stat_count(saved.get(field, 0), f"results[{key}].{field}")
    stats["final_boss_unlocked"] = data.get("final_boss_unlocked") is True
    level = data.get("level")
    if isinstance(level, int) and not isinstance(level, bool) and 1 <= level <= FINAL_BOSS_LEVEL:
        stats["level"] = level
    if data.get("colour") in COLOUR_CHOICES:
        stats["colour"] = data["colour"]
    stats["sound"] = data.get("sound") is not False
    stats["fullscreen"] = data.get("fullscreen") is True
    # Keep only names of lessons and puzzles that exist, each once.
    for field, known in (("lessons_read", {lesson.key for lesson in LESSONS}),
                         ("puzzles_solved", {puzzle.key for puzzle in PUZZLES})):
        saved_list = data.get(field)
        if isinstance(saved_list, list):
            stats[field] = sorted({item for item in saved_list if isinstance(item, str) and item in known})
    return stats


def save_stats(stats: dict) -> None:
    """Persist lifetime stats under ``%APPDATA%`` (a failure is logged, not raised)."""

    _atomic_write(STATS_PATH, stats)


def save_game(game: ChessGame) -> None:
    """Persist the current game so it can be resumed later."""

    _atomic_write(SAVEGAME_PATH, game.to_dict())


def load_saved_game(*, persist: bool = True) -> ChessGame | None:
    """Load the saved game, returning ``None`` if there is no usable save.

    A missing file simply returns ``None``. A damaged file (bad JSON, wrong
    types, an illegal move rejected by ``ChessGame.from_dict``) also returns
    ``None``, but it is first logged to ``error.log`` and renamed to
    ``savegame.bad.json``, so the Resume button greys out instead of failing
    on every click, and the file is kept for anyone who wants to inspect it.

    A file that cannot be read right now (for example, locked by a virus
    scanner or a sync tool) is only logged: its contents may be fine, so it
    stays where it is and Resume can be tried again.

    Beginner note: ``persist=False`` (used by autotests) still reads the
    save, but never writes anything: no log entry and no rename.
    """

    try:
        raw = SAVEGAME_PATH.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as error:
        if persist:
            _log_error(error)
        return None
    try:
        return ChessGame.from_dict(json.loads(raw.decode("utf-8")))
    # ValueError covers bad UTF-8 and bad JSON too (both are ValueErrors).
    # RecursionError covers a file nested thousands of levels deep.
    except (TypeError, ValueError, KeyError, AttributeError, RecursionError) as error:
        if persist:
            _log_error(error)
            with contextlib.suppress(OSError):
                os.replace(SAVEGAME_PATH, SAVEGAME_PATH.with_name("savegame.bad.json"))
        return None


def load_history(*, persist: bool = True) -> list[GameRecord] | None:
    """Load the finished games, newest first; None means the file exists but cannot be read right now.

    A damaged game is skipped and logged, and the others still load. A file
    that is not usable at all is set aside as ``history.bad.json``. The None
    matters: a file that is only locked for a moment must not be mistaken
    for an empty history and then overwritten.
    """

    try:
        raw = HISTORY_PATH.read_bytes()
    except FileNotFoundError:
        return []
    except OSError as error:
        if persist:
            _log_error(error)
        return None
    try:
        records, problems = load_records(json.loads(raw.decode("utf-8")))
    except (ValueError, RecursionError) as error:
        records, problems = [], [error]
        if persist:
            with contextlib.suppress(OSError):
                os.replace(HISTORY_PATH, HISTORY_PATH.with_name("history.bad.json"))
    if persist:
        for problem in problems:
            _log_error(problem)
    return records


def save_history(records: list[GameRecord]) -> None:
    """Persist the finished games."""

    _atomic_write(HISTORY_PATH, {"games": [record.to_dict() for record in records]})


def has_saved_game() -> bool:
    """Return True when a saved game exists on disk."""

    return SAVEGAME_PATH.exists()


def clear_saved_game() -> None:
    """Delete the in-progress save after a finished game."""

    with contextlib.suppress(OSError):
        SAVEGAME_PATH.unlink(missing_ok=True)


class ChessApp:
    """Owns screens, input routing, the game loop, and the bot's pacing.

    ``ChessGame`` owns the rules. ``ChessApp`` owns everything a player sees or
    clicks: menus, the board view, keyboard shortcuts, drawing, save/load, and
    when the bot thinks.

    Key attributes:
        screen: ``"menu"``, ``"setup"``, ``"playing"``, ``"over"``,
            ``"learn"``, ``"lesson"``, ``"puzzle"``, ``"history"`` or
            ``"review"``.
        game: The active ``ChessGame``, or None before the first game.
        view: The ``BoardView`` (where the board is drawn, and which way up).
        selected / targets: The human's picked-up piece and where it can go.
        dragging: True while that piece follows the mouse.
        promotion_moves: The four promotion moves while the picker is open.
        worker / bot_elapsed_ms: The bot's background search and how long
            it has been thinking.
        judge: The bot's background look at a draw the human has offered.
        anim: The piece currently gliding to its square, if any.
        stats: Lifetime results, the Final Boss unlock and the sound choice.
    """

    def __init__(self, persist: bool = True, *, threaded_bot: bool = True, seed: int | None = None) -> None:
        """Create the pygame window and initialise screen-level state.

        ``persist=False`` makes the app read saves but never write or delete
        the savegame or stats files. The hidden autotest uses it so a quick
        self-check can never disturb a player's real progress.
        ``threaded_bot=False`` makes the bot think inside the frame instead of
        on a thread, so tests and the autotest are repeatable.
        """

        self.persist = persist
        self.threaded_bot = threaded_bot
        self.instant_bot = False
        self.rng = random.Random(seed)
        self.stats = load_stats()
        # The autotest (``persist=False``) must never take over the screen.
        self._open_display(fullscreen=persist and self.stats["fullscreen"])
        pygame.display.set_caption(WINDOW_TITLE)
        pygame.display.set_icon(_load_icon())
        self.clock = pygame.time.Clock()
        self.running = True
        self.sounds = audio.SoundBank(SFX_RECIPES, SFX_COOLDOWNS)
        self.music = audio.MusicPlayer(music_notes, MUSIC_LOOP_SECONDS, MUSIC_VOLUME)
        self.music.start(MUSIC_FADE_IN_MS)
        # Levels 6-11 are played by Stockfish, started the first time it is needed.
        # Without it those levels fall back to our own engine at full strength.
        stockfish_path = find_stockfish(Path(_resource_path(".")))
        self.stockfish = StockfishSession([stockfish_path]) if stockfish_path else None

        # What is on screen, and the game being played (None until one starts).
        self.screen = "menu"
        self.game: ChessGame | None = None
        self.view = BoardView(BOARD_ORIGIN, SQUARE_SIZE)
        # The menu and setup screens show the starting position, always white-side down.
        self.menu_view = BoardView(BOARD_ORIGIN, SQUARE_SIZE)
        self.menu_position = Position.start()
        # The piece the human has picked up. A click and a drag share this
        # state: ``dragging`` is only True while the button is held, and
        # ``drag_pos`` is where the piece is then drawn.
        self.selected: int | None = None
        self.targets: dict[int, bool] = {}
        self.dragging = False
        self.drag_pos = (0, 0)
        self.promotion_moves: list[int] = []
        # The bot's background work. At most one of the two runs at a time.
        self.worker: BotWorker | None = None
        self.judge: BotWorker | None = None
        self.bot_elapsed_ms = 0
        self.anim: dict[str, Any] | None = None
        # Short-lived notes for the panel: how long Resign still waits for its
        # second click, and a message that replaces the usual status line.
        self.resign_armed_ms = 0
        self.message = ""
        # Set once the result has been counted, and when that win woke the
        # boss.
        self.result_recorded = False
        self.just_unlocked = False
        # Learn and Puzzles state.
        self.learn_tier = TIERS[0]
        self.lesson: Lesson | None = None
        self.page_index = 0
        self.lesson_position = Position.start()
        self.puzzle_index = 0
        self.puzzle_run: PuzzleRun | None = None
        self.pending_reply: int | None = None
        self.reply_wait_ms = 0
        self.hint_square: int | None = None
        # The last finished games, read from disk the first time they are needed.
        self.review_screen = ReviewScreen()
        self.history_loaded = False

        self.setup_level = int(self.stats["level"])
        # A stats file can name the hidden level without having unlocked it
        # (after hand-editing, say); fall back to the highest open level.
        if self.setup_level == FINAL_BOSS_LEVEL and not self.stats["final_boss_unlocked"]:
            self.setup_level = LEVEL_COUNT
        self.setup_colour = str(self.stats["colour"])
        # A saved "sound": false silences the bank and the music from the first frame.
        self._apply_sound_setting()

    # ----------------------------------------------------------- display
    def _open_display(self, fullscreen: bool) -> None:
        """Open the window, or the whole screen, and fit the page and the fonts to it.

        If the display refuses fullscreen, the game stays in its window: a
        failed switch must never cost the player their game.
        """

        surface = None
        if fullscreen:
            try:
                # (0, 0) means "the size the desktop already has", so the
                # monitor never changes resolution and Alt+Tab stays instant.
                surface = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
            except pygame.error as error:
                if self.persist:
                    _log_error(error)
        self.fullscreen = surface is not None
        if surface is None:
            surface = pygame.display.set_mode(
                _window_size(_desktop_work_area_size(), _window_chrome_size(), _display_scale()))
        self.viewport = _page_rect(surface.get_size())
        scale = self.viewport.width / SCREEN_WIDTH
        self.window = Canvas(surface, scale, self.viewport.topleft)
        self.fonts = ui.make_fonts(scale)
        self.backdrop: pygame.Surface | None = None  # see _draw_backdrop

    def _toggle_fullscreen(self) -> None:
        """Switch between the window and the whole screen, and remember the choice in stats.json."""

        self._open_display(not self.fullscreen)
        # Store what really happened, not what was asked for: the display may
        # have refused.
        self.stats["fullscreen"] = self.fullscreen
        if self.persist:
            save_stats(self.stats)

    # ------------------------------------------------------------- sound
    @property
    def sound_on(self) -> bool:
        """True unless the player has switched sound off (Ctrl+M or a Sound button)."""

        return bool(self.stats.get("sound", True))

    def _toggle_sound(self) -> None:
        """Switch all sound off or back on, and remember the choice in stats.json.

        Muting stops the music at once and blocks every effect; unmuting
        resumes the music and plays a click so the player hears it worked. A
        non-persisting app (the autotest) only changes the setting in memory.
        """

        self.stats["sound"] = not self.sound_on
        self._apply_sound_setting()
        if self.persist:
            save_stats(self.stats)
        if self.sound_on:
            self.sounds.play("click")

    def _apply_sound_setting(self) -> None:
        """Pass the sound setting to the effects bank and the music player."""

        self.sounds.muted = not self.sound_on
        self.music.set_muted(not self.sound_on)

    # ------------------------------------------------------------ buttons
    def buttons(self) -> list[ui.Button]:
        """Return the buttons of the current screen, rebuilt from the current state.

        Rebuilding every frame keeps labels ("Sound: On") and enabled states
        (Resume needs a save, Takeback needs a move to undo) always current.
        """

        if self.screen == "menu":
            return self._menu_buttons()
        if self.screen == "setup":
            return self._setup_buttons()
        # While the promotion picker is open it takes every click, so the
        # buttons behind it are not offered.
        if self.screen == "playing" and not self.promotion_moves:
            return self._play_buttons()
        if self.screen == "over":
            return self._over_buttons()
        if self.screen == "learn":
            return self._learn_buttons()
        if self.screen == "lesson":
            return self._lesson_buttons()
        if self.screen == "puzzle" and not self.promotion_moves:
            return self._puzzle_buttons()
        if self.screen == "history":
            return self.review_screen.list_buttons()
        if self.screen == "review":
            return self.review_screen.review_buttons()
        return []

    def _menu_buttons(self) -> list[ui.Button]:
        """Return the menu's column of buttons, top to bottom.

        Sound and Fullscreen share one row. Resume is greyed out while there is no
        saved game. The last argument of each button is its key, the word
        ``_on_button`` receives when the button is clicked.
        """

        def rect(row: int) -> pygame.Rect:
            """Return the rectangle of menu button ``row``."""

            return pygame.Rect(PANEL_X, MENU_BUTTON_TOP + row * MENU_BUTTON_STEP, PANEL_WIDTH, MENU_BUTTON_HEIGHT)

        # Two half-width buttons in row 5: both start as the full row, then one
        # keeps its left edge and the other its right edge.
        half = (PANEL_WIDTH - 10) // 2
        sound_rect, fullscreen_rect = rect(5), rect(5)
        sound_rect.width = fullscreen_rect.width = half
        fullscreen_rect.right = PANEL_X + PANEL_WIDTH
        return [
            ui.Button(rect(0), "Play", "play"),
            ui.Button(rect(1), "Resume Game", "resume", enabled=has_saved_game()),
            ui.Button(rect(2), "Learn", "learn"),
            ui.Button(rect(3), "Puzzles", "puzzles", enabled=bool(PUZZLES)),
            ui.Button(rect(4), "Review Games", "history"),
            ui.Button(sound_rect, _toggle_label("Sound", self.sound_on), "toggle_sound"),
            ui.Button(fullscreen_rect, _toggle_label("Fullscreen", self.fullscreen), "toggle_fullscreen"),
            ui.Button(rect(6), "Quit", "quit"),
        ]

    def _learn_buttons(self) -> list[ui.Button]:
        """Return the tier tabs, one button per lesson of the chosen tier, and Back.

        A lesson's button key is ``lesson_`` plus the lesson's own key, so the
        handler can find the lesson again from the key alone.
        """

        # Three tabs with two 10-pixel gaps between them.
        third = (PANEL_WIDTH - 2 * 10) // 3
        buttons = [ui.Button(pygame.Rect(PANEL_X + index * (third + 10), LEARN_TAB_Y, third, 44), tier,
                             f"tier_{tier}") for index, tier in enumerate(TIERS)]
        for row, lesson in enumerate(lessons_in(self.learn_tier)):
            rect = pygame.Rect(PANEL_X, LEARN_LIST_TOP + row * LEARN_LIST_STEP, PANEL_WIDTH, LEARN_LIST_HEIGHT)
            buttons.append(ui.Button(rect, lesson.title, f"lesson_{lesson.key}"))
        buttons.append(ui.Button(SETUP_BACK_RECT, "Back", "back"))
        return buttons

    def _lesson_buttons(self) -> list[ui.Button]:
        """Return the page buttons, then Lessons and Menu.

        On the last page the forward button reads "Done": it ticks the lesson off
        and returns to the list instead of turning the page.
        """

        lesson = self.lesson
        assert lesson is not None
        half = (PANEL_WIDTH - 10) // 2
        top, bottom = PLAY_BUTTON_ROWS
        last = self.page_index == len(lesson.pages) - 1
        return [
            ui.Button(pygame.Rect(PANEL_X, top, half, PLAY_BUTTON_HEIGHT), "<", "page_prev",
                      enabled=self.page_index > 0),
            ui.Button(pygame.Rect(PANEL_X + half + 10, top, half, PLAY_BUTTON_HEIGHT), "Done" if last else ">",
                      "page_next"),
            ui.Button(pygame.Rect(PANEL_X, bottom, half, PLAY_BUTTON_HEIGHT), "Lessons", "lessons"),
            ui.Button(pygame.Rect(PANEL_X + half + 10, bottom, half, PLAY_BUTTON_HEIGHT), "Menu", "menu"),
        ]

    def _puzzle_buttons(self) -> list[ui.Button]:
        """Return Hint and Retry, then Previous and Next puzzle, then Menu.

        Hint goes grey once the puzzle is solved. Previous and Next go grey at the
        two ends of the list, which does not wrap around.
        """

        run = self.puzzle_run
        assert run is not None
        half = (PANEL_WIDTH - 10) // 2
        first, second, third = PUZZLE_BUTTON_ROWS
        return [
            ui.Button(pygame.Rect(PANEL_X, first, half, PLAY_BUTTON_HEIGHT), "Hint", "hint", enabled=not run.solved),
            ui.Button(pygame.Rect(PANEL_X + half + 10, first, half, PLAY_BUTTON_HEIGHT), "Retry", "retry"),
            ui.Button(pygame.Rect(PANEL_X, second, half, PLAY_BUTTON_HEIGHT), "<", "puzzle_prev",
                      enabled=self.puzzle_index > 0),
            ui.Button(pygame.Rect(PANEL_X + half + 10, second, half, PLAY_BUTTON_HEIGHT), ">", "puzzle_next",
                      enabled=self.puzzle_index < len(PUZZLES) - 1),
            ui.Button(pygame.Rect(PANEL_X, third, PANEL_WIDTH, PLAY_BUTTON_HEIGHT), "Menu", "menu"),
        ]

    def _setup_buttons(self) -> list[ui.Button]:
        """Return the colour choice, the level notches and arrows, Start and Back.

        The notches carry no text: ``_draw_setup`` paints them, and these buttons
        only make them clickable. The highest level offered depends on whether the
        Final Boss is unlocked.
        """

        third = (PANEL_WIDTH - 2 * 10) // 3
        buttons = [
            ui.Button(pygame.Rect(PANEL_X + index * (third + 10), SETUP_COLOUR_Y, third, SETUP_COLOUR_HEIGHT),
                      choice.title(), f"colour_{choice}",
                      accent=GOLD)
            for index, choice in enumerate(COLOUR_CHOICES)
        ]
        # One invisible button per level notch.
        for number in self._available_levels():
            buttons.append(ui.Button(_notch_rect(number, self._level_count_shown()), "", f"level_{number}"))
        buttons += [
            ui.Button(pygame.Rect(PANEL_X, SETUP_STEPPER_Y, SETUP_STEPPER_SIZE, SETUP_STEPPER_SIZE), "<", "level_prev",
                      enabled=self.setup_level > 1),
            ui.Button(pygame.Rect(PANEL_X + PANEL_WIDTH - SETUP_STEPPER_SIZE, SETUP_STEPPER_Y, SETUP_STEPPER_SIZE,
                                  SETUP_STEPPER_SIZE), ">", "level_next",
                      enabled=self.setup_level < max(self._available_levels())),
            ui.Button(SETUP_START_RECT, "Start Game", "start"),
            ui.Button(SETUP_BACK_RECT, "Back", "back"),
        ]
        return buttons

    def _play_buttons(self) -> list[ui.Button]:
        """Return the six buttons under the move list, in two rows of three.

        Two of them change with the game: Offer Draw turns into Accept while the
        bot's own offer stands, and Resign asks "Confirm?" after the first click.
        """

        game = self.game
        assert game is not None
        playing = game.outcome is None
        human = game.human_colour
        offer, takeback, resign = ui.button_row(PANEL_X, PLAY_BUTTON_ROWS[0], PLAY_TOP_WIDTHS, PLAY_BUTTON_HEIGHT)
        flip, sound, menu = ui.button_row(PANEL_X, PLAY_BUTTON_ROWS[1], PLAY_BOTTOM_WIDTHS, PLAY_BUTTON_HEIGHT)
        # ``draw_offer`` holds the colour that offered. If that is not the
        # human, there is something to accept.
        if game.draw_offer is not None and game.draw_offer != human:
            draw_button = ui.Button(offer, "Accept", "accept_draw")
        else:
            draw_button = ui.Button(offer, "Offer Draw", "offer_draw",
                                    enabled=human is not None and game.can_offer_draw(human))
        return [
            draw_button,
            ui.Button(takeback, "Takeback", "takeback", enabled=game.can_take_back()),
            ui.Button(resign, "Confirm?" if self.resign_armed_ms > 0 else "Resign", "resign",
                      enabled=playing and human is not None, accent=DANGER),
            ui.Button(flip, "Flip", "flip"),
            ui.Button(sound, _toggle_label("Sound", self.sound_on), "toggle_sound"),
            ui.Button(menu, "Menu", "menu"),
        ]

    def _over_buttons(self) -> list[ui.Button]:
        """Rematch, New Game, Review and Menu along the bottom of the result plaque.

        Review opens the newest remembered game, so it is only offered when
        that is the game on the plaque: not after a bot-only game, nor after
        resuming a save that was already over.
        """

        assert self.game is not None
        # (width, label, key) per button. The widths differ because the labels
        # do; each leaves room for the widest system font.
        choices = [(118, "Rematch", "rematch"), (138, "New Game", "new_game"), (122, "Review", "review"),
                   (122, "Menu", "menu")]
        records = self.review_screen.records
        if not records or records[0].game is not self.game:
            del choices[2]
        # Centre the row on the plaque, however many buttons are left.
        widths = tuple(width for width, _label, _key in choices)
        plaque = _over_plaque_rect(self.view)
        left = plaque.centerx - (sum(widths) + 10 * (len(widths) - 1)) // 2
        rects = ui.button_row(left, plaque.bottom - 68, widths, 50)
        return [ui.Button(rect, label, key) for rect, (_width, label, key) in zip(rects, choices, strict=True)]

    def _available_levels(self) -> list[int]:
        """Return the levels the player may choose (the Final Boss only once unlocked)."""

        top = FINAL_BOSS_LEVEL if self.stats["final_boss_unlocked"] else LEVEL_COUNT
        return list(range(1, top + 1))

    def _level_count_shown(self) -> int:
        """Return how many notches the level slider shows."""

        return len(self._available_levels())

    # -------------------------------------------------------------- loop
    def run(self, max_frames: int | None = None) -> None:
        """Run the event loop until the app quits or a test frame limit is reached.

        Beginner note: a game loop repeats the same four steps about ``FPS``
        times a second: handle input events, update the state (timers, the
        bot, animation), draw the next picture off-screen, then ``flip`` it
        onto the display. ``clock.tick(FPS)`` sleeps just long enough to keep
        that pace and returns how many milliseconds the frame took.

        ``max_frames`` is set only by the autotest. It also makes the bot move
        every frame without its minimum delay.
        """

        frames = 0
        if max_frames is not None:
            self.instant_bot = True
        while self.running:
            elapsed = self.clock.tick(FPS)
            for event in pygame.event.get():
                self._handle_event(event)
            self._update(elapsed)
            self._draw()
            pygame.display.flip()
            frames += 1
            if max_frames is not None and frames >= max_frames:
                break
        # The window is closing: stop every background thread, keep what a
        # half-finished analysis found, and let Stockfish's process exit.
        self._cancel_bot()
        if self.review_screen.close():
            self._keep_analysis()
        if self.stockfish is not None:
            self.stockfish.close()

    def _handle_event(self, event: pygame.event.Event) -> None:
        """Route one pygame event to the matching handler."""

        if event.type == pygame.QUIT:
            self.running = False
        # Button 1 is the left button. Positions arrive in window pixels and
        # are turned into page pixels here, so no other code has to think about
        # the window's size.
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self._handle_press(self._window_to_logical(event.pos))
        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self._handle_release(self._window_to_logical(event.pos))
        elif event.type == pygame.MOUSEMOTION and self.dragging:
            self.drag_pos = self._window_to_logical(event.pos)
        elif event.type == pygame.KEYDOWN:
            self._handle_key(event)

    def _logical_mouse_pos(self) -> tuple[int, int]:
        """Return the mouse position in the same coordinates used by buttons."""

        return self._window_to_logical(pygame.mouse.get_pos())

    def _window_to_logical(self, pos: tuple[int, int]) -> tuple[int, int]:
        """Convert a real-window coordinate into the fixed logical layout.

        In fullscreen the page is centred, so its corner is not the screen's:
        measure from the page's corner first, then undo the scale.
        """

        corner = self.viewport.topleft
        return _window_to_logical_point((pos[0] - corner[0], pos[1] - corner[1]), self.viewport.size)

    # ------------------------------------------------------------- input
    def _handle_press(self, pos: tuple[int, int]) -> None:
        """Handle a left-button press at page position ``pos``.

        Buttons come first, then the reviewed game's move list, then the promotion
        picker, and last the board itself.
        """

        for button in self.buttons():
            if button.contains(pos):
                self.sounds.play("click")
                self._on_button(button.key)
                return
        if self.screen == "review":
            self.review_screen.click(pos)
        if self.screen not in ("playing", "puzzle"):
            return
        if self.promotion_moves:
            self._click_promotion(pos)
            return
        square = self.view.square_at(pos)
        if square is not None:
            self._press_square(square, pos)

    def _handle_release(self, pos: tuple[int, int]) -> None:
        """Finish a drag: drop the piece on a legal square, or leave it selected."""

        if not self.dragging:
            return
        self.dragging = False
        # Letting go on the starting square is an ordinary click: the piece
        # stays picked up, waiting for a second click on its target.
        square = self.view.square_at(pos)
        if square is not None and square != self.selected and square in self.targets:
            self._choose_target(square)

    def _handle_key(self, event: pygame.event.Event) -> None:
        """Handle a key press: turn each shortcut into the button it stands for.

        Everywhere: F11 or Alt+Enter fullscreen, Ctrl+M sound, Esc back. During a
        game: Ctrl+Z takeback, F flip, and Q, R, B or N while the promotion picker
        is open. On the setup screen the arrows change the level and Enter starts;
        in a lesson the arrows turn pages; ``REVIEW_KEYS`` lists the review's keys.

        Going through ``_on_button`` means a key can never do something its button
        would not.
        """

        ctrl = bool(event.mod & pygame.KMOD_CTRL)
        # Alt+Enter comes before plain Enter, which starts a game on the setup screen.
        if event.key == pygame.K_F11 or (event.key == pygame.K_RETURN and event.mod & pygame.KMOD_ALT):
            self._toggle_fullscreen()
        elif event.key == pygame.K_m and ctrl:
            self._toggle_sound()
        elif event.key == pygame.K_ESCAPE:
            self._escape()
        elif self.screen == "playing" and self.promotion_moves and event.key in PROMOTION_KEYS:
            self._promote(PROMOTION_KEYS[event.key])
        elif self.screen == "playing" and event.key == pygame.K_z and ctrl:
            self._on_button("takeback")
        elif self.screen in ("playing", "over") and event.key == pygame.K_f:
            self._on_button("flip")
        elif self.screen == "setup" and event.key in (pygame.K_LEFT, pygame.K_RIGHT):
            self._on_button("level_prev" if event.key == pygame.K_LEFT else "level_next")
        elif self.screen == "setup" and event.key == pygame.K_RETURN:
            self._on_button("start")
        elif self.screen == "lesson" and event.key in (pygame.K_LEFT, pygame.K_RIGHT):
            self._on_button("page_prev" if event.key == pygame.K_LEFT else "page_next")
        elif self.screen == "review" and event.key in REVIEW_KEYS:
            self._on_button(REVIEW_KEYS[event.key])

    def _escape(self) -> None:
        """Go back one step at a time.

        The first Esc closes an open promotion picker, or puts down a picked-up
        piece. Only when there is nothing left to cancel does it leave the screen:
        a lesson returns to the lesson list, a review to the game list, and every
        other screen to the menu.
        """

        if self.promotion_moves:
            self.promotion_moves = []
        elif self.selected is not None:
            self._clear_selection()
        elif self.screen == "lesson":
            self._on_button("lessons")
        elif self.screen == "review":
            self._on_button("history")
        elif self.screen in ("playing", "over", "setup", "learn", "puzzle", "history"):
            self._on_button("menu")

    def _on_button(self, key: str) -> None:
        """Do what the button (or shortcut) named ``key`` asks.

        This is the one place every click ends up. It handles the menu and setup
        keys itself and passes the rest to one helper per area: learning, puzzles,
        reviews, and the game in progress. Some keys carry a value after an
        underscore, such as ``level_7`` or ``colour_black``.
        """

        if key == "toggle_sound":
            self._toggle_sound()
        elif key == "toggle_fullscreen":
            self._toggle_fullscreen()
        elif key == "quit":
            self.running = False
        # Leaving a game always stops the bot first, so a late answer can never
        # play a move on another screen.
        elif key in ("play", "new_game"):
            self._cancel_bot()
            self.screen = "setup"
        elif key == "resume":
            saved = load_saved_game(persist=self.persist)
            if saved is not None:
                self.start_game(saved)
        elif key in ("menu", "back"):
            self._cancel_bot()
            self._clear_selection()
            self.promotion_moves = []
            self.screen = "menu"
        elif key.startswith("colour_"):
            self.setup_colour = key.removeprefix("colour_")
        # The digit check tells a notch (``level_7``) from the arrow buttons
        # (``level_prev`` and ``level_next``).
        elif key.startswith("level_") and key[6:].isdigit():
            self.setup_level = int(key[6:])
        elif key == "level_prev":
            self.setup_level = max(1, self.setup_level - 1)
        elif key == "level_next":
            self.setup_level = min(max(self._available_levels()), self.setup_level + 1)
        elif key == "start":
            self._start_from_setup()
        elif key == "rematch":
            self._rematch()
        elif key in ("learn", "lessons") or key.startswith(("tier_", "lesson_", "page_")):
            self._on_learn_button(key)
        elif key in ("puzzles", "hint", "retry", "puzzle_prev", "puzzle_next"):
            self._on_puzzle_button(key)
        elif key in ("history", "review") or key.startswith(("record_", "review_")):
            self._on_review_button(key)
        else:
            self._on_play_button(key)
        # Whichever button left the review, its analysis must not run on behind the next screen.
        if self.screen != "review" and self.review_screen.close():
            self._keep_analysis()

    def _on_learn_button(self, key: str) -> None:
        """Handle the Learn screens: the list, its tier tabs, a lesson and its pages.

        Finishing a lesson's last page marks it as read. The read lessons are kept
        as a sorted list in the stats, because JSON has no set type.
        """

        if key in ("learn", "lessons"):
            self.screen = "learn"
        elif key.startswith("tier_"):
            self.learn_tier = key.removeprefix("tier_")
        elif key.startswith("lesson_"):
            self.lesson = next(lesson for lesson in LESSONS if lesson.key == key.removeprefix("lesson_"))
            self.screen = "lesson"
            self._show_page(0)
        elif self.lesson is not None and key == "page_prev":
            self._show_page(max(0, self.page_index - 1))
        elif self.lesson is not None and key == "page_next":
            if self.page_index < len(self.lesson.pages) - 1:
                self._show_page(self.page_index + 1)
            else:
                # Done on the last page: tick the lesson off (a set, so reading
                # it twice still counts once) and return to the list.
                read = set(self.stats["lessons_read"]) | {self.lesson.key}
                self.stats["lessons_read"] = sorted(read)
                if self.persist:
                    save_stats(self.stats)
                self.screen = "learn"

    def _show_page(self, index: int) -> None:
        """Show page ``index`` of the open lesson.

        The diagram is read from its FEN once, here, rather than on every frame.
        """

        assert self.lesson is not None
        self.page_index = index
        self.lesson_position = Position.from_fen(self.lesson.pages[index].fen)

    def _on_puzzle_button(self, key: str) -> None:
        """Handle the puzzle screen: open it, hint, retry, and the arrows.

        Opening it jumps to the first puzzle that is not solved yet, or to the
        first of all when every one is solved.
        """

        if key == "puzzles":
            solved = set(self.stats["puzzles_solved"])
            self.puzzle_index = next((i for i, puzzle in enumerate(PUZZLES) if puzzle.key not in solved), 0)
            self._start_puzzle()
        elif key == "hint" and self.puzzle_run is not None:
            self.hint_square = self.puzzle_run.hint_square()
            self.message = "The highlighted piece is the one to move."
        elif key == "retry":
            self._start_puzzle()
        elif key == "puzzle_prev":
            self.puzzle_index = max(0, self.puzzle_index - 1)
            self._start_puzzle()
        elif key == "puzzle_next":
            self.puzzle_index = min(len(PUZZLES) - 1, self.puzzle_index + 1)
            self._start_puzzle()

    def _on_review_button(self, key: str) -> None:
        """Open the list of finished games, open one of them, or step through it."""

        if key == "history":
            self._load_history()
            self.screen = "history"
        elif key == "review" or key.startswith("record_"):
            # The result plaque's Review means the game just finished, which is the newest.
            self.review_screen.open(0 if key == "review" else int(key.removeprefix("record_")), self.stockfish,
                                    threaded=self.threaded_bot)
            self.screen = "review"
        else:
            self.review_screen.press(key)

    def _keep_analysis(self, error: Exception | None = None) -> None:
        """Save what a review's analysis has found, and log what stopped it, if anything did."""

        if self.persist:
            if error is not None:
                _log_error(error)
            if self.history_loaded:
                save_history(self.review_screen.records)

    def _load_history(self) -> bool:
        """Read the finished games once per session; return False when the file could not be read.

        Games finished while it could not be read are only in memory so far:
        they go in front of the older ones from the file, and are saved now.
        """

        if not self.history_loaded:
            records = load_history(persist=self.persist)
            if records is None:
                return False
            # ``remember`` puts a game in front, so adding the waiting ones
            # oldest first leaves the newest on top.
            waiting = self.review_screen.records
            for record in reversed(waiting):
                records = remember(records, record)
            self.review_screen.records = records
            self.history_loaded = True
            if waiting and self.persist:
                save_history(records)
        return True

    def _remember_game(self, game: ChessGame) -> None:
        """Add a finished game to the history (on disk too, unless that would lose games it could not read)."""

        readable = self._load_history()
        records = remember(self.review_screen.records, GameRecord(game, time.strftime("%Y-%m-%d")))
        self.review_screen.records = records
        if readable and self.persist:
            save_history(records)

    def _start_puzzle(self) -> None:
        """Set up the current puzzle: a fresh attempt, shown from the solver's side."""

        puzzle = PUZZLES[self.puzzle_index]
        self._cancel_bot()
        self.puzzle_run = PuzzleRun(puzzle)
        # A puzzle borrows an ordinary ChessGame so the normal board input
        # (clicks, drags, the promotion picker) works unchanged. Its level is
        # never used: the bot does not move in the puzzle screen, the run
        # supplies the replies, and puzzles are never saved or scored.
        self.game = ChessGame(human_colour=self.puzzle_run.solver, level=1, start_fen=puzzle.fen)
        self.view.flipped = self.puzzle_run.solver == BLACK
        self.screen = "puzzle"
        # Nothing may leak in from the previous puzzle: no picked-up piece,
        # open picker, gliding move, waiting reply or hint.
        self._clear_selection()
        self.promotion_moves = []
        self.anim = None
        self.pending_reply = None
        self.hint_square = None
        side = "White" if self.puzzle_run.solver == WHITE else "Black"
        self.message = f"{side} to move. {puzzle.title}."

    def _on_play_button(self, key: str) -> None:
        """Draw offers, Takeback, Flip and Resign during a game."""

        game = self.game
        if game is None:
            return
        if key == "flip":
            self.view.flipped = not self.view.flipped
        elif key == "offer_draw" and self.screen == "playing":
            self._offer_draw()
        elif key == "accept_draw" and self.screen == "playing":
            game.accept_draw()
            self._after_move()
        elif key == "takeback" and self.screen == "playing":
            self._cancel_bot()
            if game.takeback():
                self._clear_selection()
                # An open promotion picker belongs to the position just undone.
                self.promotion_moves = []
                self.anim = None
                self.message = "Move taken back."
                self._save_game()
        elif key == "resign" and self.screen == "playing" and game.outcome is None:
            if self.resign_armed_ms > 0:
                self.resign_armed_ms = 0
                self._cancel_bot()
                game.resign()
                self._after_move()
            else:
                self.resign_armed_ms = RESIGN_CONFIRM_MS

    def _offer_draw(self) -> None:
        """Offer the bot a draw; it looks at the position in the background and answers in ``_update``."""

        game = self.game
        assert game is not None and game.human_colour is not None
        game.offer_draw(game.human_colour)
        self._play_event_sounds()
        self.message = f"{level_title(game.level)} {DRAW_CONSIDERED}"
        self.judge = BotWorker(game.position, level_settings(game.level), self.rng.getrandbits(32),
                               threaded=self.threaded_bot, stockfish=self.stockfish, judging=True)
        self.bot_elapsed_ms = 0
        self.judge.start()

    def _press_square(self, square: int, pos: tuple[int, int]) -> None:
        """Pick up one of the human's pieces, or move the picked-up piece to ``square``."""

        game = self.game
        assert game is not None
        # Clicks only count on the human's turn, and not while a move is still
        # gliding into place (the board would not yet show the real position).
        if game.awaiting != "human_move" or self.anim is not None:
            return
        piece = game.position.piece_at(square)
        # Clicking one of your own pieces picks it up (or switches to it).
        if piece != EMPTY and piece * game.position.side > 0:
            self.selected = square
            # Each reachable square, marked True when moving there captures.
            self.targets = {
                move_to(move): game.position.piece_at(move_to(move)) != EMPTY or move_flag(move) == FLAG_EN_PASSANT
                for move in game.moves_from(square)
            }
            self.dragging = True
            self.drag_pos = pos
            self.sounds.play("select")
        # With a piece picked up, a highlighted square moves it there...
        elif self.selected is not None and square in self.targets:
            self._choose_target(square)
        # ...and any other square puts it down with a soft "nope".
        elif self.selected is not None:
            self.sounds.play("illegal")
            self._clear_selection()

    def _choose_target(self, square: int) -> None:
        """Move the selected piece to ``square``, opening the promotion picker when needed."""

        game = self.game
        assert game is not None and self.selected is not None
        moves = [move for move in game.moves_from(self.selected) if move_to(move) == square]
        # Only a promotion has several moves to the same square (one per new
        # piece), so more than one match means "ask which piece".
        if len(moves) > 1:
            self.promotion_moves = moves
            self.dragging = False
            return
        self._play_human(moves[0])

    def _click_promotion(self, pos: tuple[int, int]) -> None:
        """Pick a promotion piece from the picker, or close it by clicking elsewhere."""

        for kind, rect in _promotion_rects(self.view):
            if rect.collidepoint(pos):
                self._promote(kind)
                return
        self.promotion_moves = []

    def _promote(self, kind: int) -> None:
        """Play the open promotion as ``kind``."""

        for move in self.promotion_moves:
            if move_promotion(move) == kind:
                self.promotion_moves = []
                self._play_human(move)
                return

    def _play_human(self, move: int) -> None:
        """Play the human's move (in a puzzle, only if it is the right one)."""

        self._clear_selection()
        if self.screen != "puzzle":
            self._play_move(move)
            return
        run = self.puzzle_run
        assert run is not None
        # The puzzle decides first; only a right move reaches the board. The
        # run keeps its own copy of the position, and the window's game
        # follows it move for move.
        verdict = run.try_move(move)
        if verdict == "wrong":
            self.sounds.play("illegal")
            self.message = "Not quite. Look again: is there something stronger?"
            return
        self.hint_square = None
        self._play_move(move)
        if verdict == "solved":
            self.sounds.play("solved")
            self.message = "Solved! Try the next one."
            if run.puzzle.key not in self.stats["puzzles_solved"]:
                self.stats["puzzles_solved"] = sorted({*self.stats["puzzles_solved"], run.puzzle.key})
                if self.persist:
                    save_stats(self.stats)
        else:
            # The run has already played the opponent's reply on its copy;
            # the window shows it after a short pause, so the solver sees it happen.
            self.message = "Good move! Keep going."
            self.pending_reply = run.position.last_move
            self.reply_wait_ms = PUZZLE_REPLY_DELAY_MS

    def _clear_selection(self) -> None:
        """Drop the picked-up piece."""

        self.selected = None
        self.targets = {}
        self.dragging = False

    # --------------------------------------------------------- game flow
    def _start_from_setup(self) -> None:
        """Start a new game with the setup screen's colour and level, and remember them."""

        colour = self.setup_colour
        if colour == "random":
            colour = self.rng.choice(("white", "black"))
        human = WHITE if colour == "white" else BLACK
        self.stats["level"] = self.setup_level
        self.stats["colour"] = self.setup_colour
        if self.persist:
            save_stats(self.stats)
        self.start_game(ChessGame(human_colour=human, level=self.setup_level))

    def _rematch(self) -> None:
        """Play the same level again with colours swapped."""

        game = self.game
        if game is None or game.human_colour is None:
            self.screen = "setup"
            return
        self.start_game(ChessGame(human_colour=-game.human_colour, level=game.level))

    def start_game(self, game: ChessGame) -> None:
        """Switch into a playable game (new or resumed)."""

        self._cancel_bot()
        # Everything below belongs to one game, so it is set afresh for the new
        # one. A save that was already over opens on its result.
        self.game = game
        self.screen = "playing" if game.outcome is None else "over"
        self.view.flipped = game.human_colour == BLACK
        self._clear_selection()
        self.promotion_moves = []
        self.anim = None
        self.resign_armed_ms = 0
        self.result_recorded = False
        self.just_unlocked = False
        self.message = ""
        self.sounds.play("start")
        self.music.start(MUSIC_FADE_IN_MS)
        self._save_game()

    def _play_move(self, move: int, bot_score: int | None = None) -> None:
        """Play a move for whoever is to move, animate it, and play its sounds."""

        game = self.game
        assert game is not None
        # Look at the moving piece before the move is played, for the
        # animation.
        origin, target = move_from(move), move_to(move)
        piece = game.position.piece_at(origin)
        self._cancel_bot()  # a move also withdraws a draw offer still being considered
        game.play(move, bot_score)
        # The rules have already moved the piece; only its picture still
        # travels. A promoted pawn glides as the new piece: ``move_promotion``
        # gives the kind, and the sign gives the colour (positive for white).
        self.anim = {
            "piece": piece if not move_promotion(move) else move_promotion(move) * (1 if piece > 0 else -1),
            "from": self.view.square_rect(origin).topleft,
            "to": target,
            "elapsed": 0,
        }
        self.message = ""
        self._after_move()

    def _after_move(self) -> None:
        """Play the move's sounds, save, and finish the game if it ended."""

        game = self.game
        assert game is not None
        self._play_event_sounds()
        if self.screen == "puzzle":
            return  # puzzles are never saved, scored or shown as a finished game
        if game.outcome is not None:
            self._finish()
        else:
            self._save_game()

    def _play_event_sounds(self) -> None:
        """Play the effects for whatever just happened in the game."""

        assert self.game is not None
        for name in event_sounds(self.game.drain_events()):
            self.sounds.play(name)

    def _finish(self) -> None:
        """Show the result, record it once, unlock the Final Boss on a clean Level 10 win."""

        game = self.game
        assert game is not None
        self.screen = "over"
        self.message = ""  # let the status line show the result
        self._cancel_bot()
        self._clear_selection()
        if self.persist:
            clear_saved_game()
        # A result counts once per game, even if ``_finish`` runs again for
        # the same game (``start_game`` resets the flag for the next one).
        if self.result_recorded:
            return
        self.result_recorded = True
        result = game.result_for_human()
        self.music.stop(MUSIC_GAME_OVER_FADE_MS)
        if result is not None:  # None: a bot-only game (the autotest) is not recorded
            # Stats are keyed by the level number as text (JSON keys are strings).
            record = self.stats["results"][str(game.level)]
            record[{"win": "wins", "loss": "losses", "draw": "draws"}[result]] += 1
            # The hidden level wakes up after a Level 10 win with no takebacks.
            if game.level == LEVEL_COUNT and game.is_clean_win() and not self.stats["final_boss_unlocked"]:
                self.stats["final_boss_unlocked"] = True
                self.just_unlocked = True
            if self.persist:
                save_stats(self.stats)
            self._remember_game(game)
        if self.just_unlocked:
            self.sounds.play("unlock")
        else:
            self.sounds.play({"win": "win", "loss": "lose"}.get(result or "draw", "draw"))

    def _save_game(self) -> None:
        """Autosave an unfinished game (never from a non-persisting app)."""

        if self.persist and self.screen == "playing" and self.game is not None and self.game.outcome is None:
            save_game(self.game)

    def _cancel_bot(self) -> None:
        """Stop whatever the bot is thinking about (its move or a draw offer) and forget its answer."""

        for busy in (self.worker, self.judge):
            if busy is not None:
                busy.stop()
        self.worker = self.judge = None
        self.bot_elapsed_ms = 0

    # ------------------------------------------------------------ update
    def _update(self, elapsed_ms: int) -> None:
        """Advance the music, the move animation, the resign timer and the bot."""

        self.music.update()
        # Count down the seconds in which a second click on Resign confirms it.
        if self.resign_armed_ms > 0:
            self.resign_armed_ms = max(0, self.resign_armed_ms - elapsed_ms)
        if self.anim is not None:
            self.anim["elapsed"] += elapsed_ms
            if self.anim["elapsed"] >= MOVE_ANIM_MS or self.instant_bot:
                self.anim = None
        if self.screen == "review":
            ended = self.review_screen.update()
            if ended is not None:
                self._keep_analysis(ended.error)
        game = self.game
        # Puzzles: once the solver's move has finished gliding, wait a moment,
        # then play the opponent's scripted reply.
        if self.screen == "puzzle" and self.pending_reply is not None and self.anim is None:
            self.reply_wait_ms -= elapsed_ms
            if self.reply_wait_ms <= 0:
                reply, self.pending_reply = self.pending_reply, None
                self._play_move(reply)
        if self.judge is not None:
            self._hear_draw_answer(elapsed_ms)
            return
        # The bot only thinks during a real game, on its turn, with the board settled.
        if self.screen != "playing" or game is None or game.awaiting != "bot_move" or self.anim is not None:
            return
        # Beginner note: the bot's turn is spread over many frames. The first
        # frame starts a worker thread; later frames just check whether it has
        # finished, so the window keeps drawing and answering clicks meanwhile.
        if self.worker is None:
            self.worker = BotWorker(game.position, level_settings(game.level), self.rng.getrandbits(32),
                                    threaded=self.threaded_bot, stockfish=self.stockfish)
            self.bot_elapsed_ms = 0
            self.worker.start()
            return
        self.bot_elapsed_ms += elapsed_ms
        # Past the time cap, ask the search to wrap up with its best move so far.
        if self.bot_elapsed_ms >= BOT_MAX_THINK_MS:
            self.worker.stop()
        # Wait for the answer, and never reply faster than BOT_MIN_DELAY_MS:
        # an instant reply feels abrupt and is hard to follow.
        if not self.worker.done or (self.bot_elapsed_ms < BOT_MIN_DELAY_MS and not self.instant_bot):
            return
        worker, self.worker = self.worker, None
        if worker.error is not None and self.persist:
            # Logged even when our engine stepped in, so a failing Stockfish shows up.
            _log_error(worker.error)
        # A bot that has known for several turns that it is lost gives up, as a
        # polite player would, rather than making the human play it out to mate.
        if game.human_colour is not None and should_resign(
                [*game.bot_scores, worker.score], self._resign_limit(game.level)):
            game.resign(-game.human_colour)
            self._after_move()
            return
        move = worker.move
        if move is None or move not in game.legal_moves():
            # A failed search must never stall the game: play any legal move.
            if worker.error is None and self.persist:
                _log_error(ValueError("the bot returned no legal move"))
            move = game.legal_moves()[0]
        self._play_move(move, worker.score)
        # With its move played, a bot that sees nothing left to play for offers a draw.
        if (game.human_colour is not None and game.can_offer_draw(-game.human_colour)
                and should_offer_draw(game.bot_scores, game.position.fullmove)):
            game.offer_draw(-game.human_colour)
            self._play_event_sounds()
            self.message = f"{level_title(game.level)} {DRAW_OFFERED}"

    def _hear_draw_answer(self, elapsed_ms: int) -> None:
        """Wait for the bot's opinion of an offered draw, then end the game or play on."""

        game, judge = self.game, self.judge
        assert game is not None and judge is not None
        self.bot_elapsed_ms += elapsed_ms
        if self.bot_elapsed_ms >= BOT_MAX_THINK_MS:
            judge.stop()
        if not judge.done or self.bot_elapsed_ms < BOT_MIN_DELAY_MS:
            return
        self.judge = None
        if judge.error is not None and self.persist:
            _log_error(judge.error)
        # It is the human's turn, so the score is the human's: turn it around.
        opinion = None if judge.score is None else -judge.score
        if accepts_draw(opinion, game.position.fullmove):
            game.accept_draw()
            self._after_move()
        else:
            game.decline_draw()
            self.message = f"{level_title(game.level)} {DRAW_DECLINED}"

    # -------------------------------------------------------------- draw
    def _draw(self) -> None:
        """Draw the current screen, from back to front.

        The backdrop comes first, then the board, the panel, anything laid over the
        board, and the buttons last so that nothing covers them. The two review
        screens draw their own buttons and return early.
        """

        self._draw_backdrop()
        mouse = self._logical_mouse_pos()
        if self.screen == "review":
            self.review_screen.draw_review(self.window, self.fonts, mouse)
            return
        if self.screen == "history":
            self._draw_board(decorative=True)
            self.review_screen.draw_list(self.window, self.fonts, mouse)
            return
        if self.screen in ("menu", "setup", "learn"):
            self._draw_board(decorative=True)
            if self.screen == "menu":
                self._draw_menu()
            elif self.screen == "setup":
                self._draw_setup()
            else:
                self._draw_learn()
        elif self.screen == "lesson":
            self._draw_lesson()
        elif self.screen == "puzzle":
            self._draw_board()
            self._draw_puzzle_panel()
            if self.promotion_moves:
                self._draw_promotion()
        else:
            self._draw_board()
            self._draw_play_panel()
            if self.promotion_moves:
                self._draw_promotion()
            if self.screen == "over":
                self._draw_over()
        # The same list that receives the clicks is drawn, so what you see is
        # always what you can press.
        for button in self.buttons():
            if (button.key.startswith("level_") and button.key[6:].isdigit()) or button.key.startswith("tier_"):
                continue  # notches and tier tabs are drawn by their screens
            self._draw_button(button, mouse)
        if self.screen == "learn":
            self._draw_learn_marks(mouse)

    def _draw_backdrop(self) -> None:
        """Draw what every screen shares: the background, the panel and the empty board.

        Beginner note: these never change, yet they are most of the picture, so
        they are drawn once and kept; every later frame just copies that
        picture, which is much faster on a large screen. ``_open_display``
        forgets it, because a new display needs it at a new size.
        """

        window = self.window
        if self.backdrop is None:
            window.fill(BACKGROUND)
            window.circle(BACKGROUND_GLOW, self.view.rect.center, 520)
            window.rect(PANEL_BG, PANEL_RECT, border_radius=18)
            window.rect(PANEL_EDGE, PANEL_RECT, 2, border_radius=18)
            self.view.draw_squares(window)
            self.backdrop = window.surface.copy()
        window.surface.blit(self.backdrop, (0, 0))

    def _draw_button(self, button: ui.Button, mouse: tuple[int, int]) -> None:
        """Draw one button; the chosen colour on the setup screen and a draw to accept are lit gold."""

        if (button.key == f"colour_{self.setup_colour}" and self.screen == "setup") or button.key == "accept_draw":
            self.window.rect(GOLD, button.rect, border_radius=8)
            ui.draw_text(self.window, self.fonts["button"], button.text, button.rect.center, INK, center=True)
            return
        button.draw(self.window, self.fonts, mouse)

    def _draw_board(self, decorative: bool = False) -> None:
        """Draw the board with its pieces, highlights, and any piece in motion.

        ``decorative`` draws the starting position behind the menus instead of the
        game. A piece that is gliding or being dragged is hidden on its square and
        drawn separately, on top, where it really is at this moment.
        """

        if decorative or self.game is None:
            self.menu_view.draw(self.window, self.menu_position, self.fonts["tiny"])
            return
        game = self.game
        position = game.position
        last = game.last_move
        # A king in check glows: find the king of the side to move. Pieces are
        # numbers whose sign is their colour, so KING times the side is that
        # side's king.
        check_square = None
        if position.in_check():
            check_square = next(index for index in SQUARES if position.piece_at(index) == KING * position.side)
        # Squares whose piece is drawn separately below.
        hidden = set()
        if self.anim is not None:
            hidden.add(self.anim["to"])
        if self.dragging and self.selected is not None:
            hidden.add(self.selected)
        hint: frozenset[int] = frozenset()
        if self.screen == "puzzle" and self.hint_square is not None:
            hint = frozenset({self.hint_square})
        self.view.draw(
            self.window, position, self.fonts["tiny"],
            marks=hint,
            selected=self.selected,
            targets=self.targets,
            last_move=(move_from(last), move_to(last)) if last is not None else None,
            check_square=check_square,
            hidden=frozenset(hidden),
        )
        size = self.view.square_size
        if self.anim is not None:
            # ``t`` runs from 0 (just left) to 1 (arrived); the position is
            # that far along the straight line from start to end.
            start = self.anim["from"]
            end = self.view.square_rect(self.anim["to"]).topleft
            t = min(1.0, self.anim["elapsed"] / MOVE_ANIM_MS)
            t = 1 - (1 - t) ** 3  # ease out: fast at first, settling gently
            x = start[0] + (end[0] - start[0]) * t
            y = start[1] + (end[1] - start[1]) * t
            self.window.piece(self.anim["piece"], (x, y), size)
        if self.dragging and self.selected is not None:
            # Hold the dragged piece by its middle, not by its corner.
            piece = position.piece_at(self.selected)
            self.window.piece(piece, (self.drag_pos[0] - size // 2, self.drag_pos[1] - size // 2), size)

    def _draw_menu(self) -> None:
        """Draw the title, the tagline, and the card with the player's record.

        The record adds up every level. The line under it tells the player how to
        wake the Final Boss, or that it is already awake.
        """

        centre = PANEL_X + PANEL_WIDTH // 2
        ui.draw_text(self.window, self.fonts["huge"], "Chess", (centre, MENU_TITLE_Y), GOLD, center=True)
        ui.draw_text(self.window, self.fonts["body"], "Ten bots to climb. One boss to beat.",
                     (centre, MENU_TAGLINE_Y), SOFT, center=True)
        wins = sum(record["wins"] for record in self.stats["results"].values())
        losses = sum(record["losses"] for record in self.stats["results"].values())
        draws = sum(record["draws"] for record in self.stats["results"].values())
        card = pygame.Rect(PANEL_X, MENU_RECORD_Y, PANEL_WIDTH, 100)
        self.window.rect(PANEL_CARD, card, border_radius=12)
        ui.draw_text(self.window, self.fonts["small"], f"Record: {wins} won, {losses} lost, {draws} drawn",
                     (card.x + 16, card.y + 16), WHITE_TEXT)
        boss = ("The Final Boss is awake." if self.stats["final_boss_unlocked"]
                else "Win at Level 10 without takebacks to wake the Final Boss.")
        boss_rect = pygame.Rect(card.x + 16, card.y + 48, card.width - 32, 48)
        ui.draw_wrapped(self.window, self.fonts["tiny"], boss, boss_rect,
                        BOSS_PURPLE if self.stats["final_boss_unlocked"] else SOFT)

    def _draw_setup(self) -> None:
        """Draw the setup screen's labels, the level notches, and the level's card.

        The card says how strong the level is, describes it, warns when Stockfish is
        missing, and shows the player's record against it. The buttons are drawn
        afterwards by ``_draw``.
        """

        window, fonts = self.window, self.fonts
        ui.draw_text(window, fonts["title"], "New Game", (PANEL_X + PANEL_WIDTH // 2, SETUP_HEADER_Y), GOLD,
                     center=True)
        ui.draw_text(window, fonts["small"], "Play as", (PANEL_X, SETUP_COLOUR_LABEL_Y), SOFT)
        ui.draw_text(window, fonts["small"], "Opponent", (PANEL_X, SETUP_LEVEL_LABEL_Y), SOFT)
        shown = self._level_count_shown()
        mouse = self._logical_mouse_pos()
        for number in self._available_levels():
            # Notches up to the chosen level are filled, like a volume bar. The
            # boss's notch is purple, and the chosen or hovered one gets a
            # white edge.
            rect = _notch_rect(number, shown)
            boss = number == FINAL_BOSS_LEVEL
            fill = (BOSS_PURPLE if boss else GOLD) if number <= self.setup_level else PANEL_CARD
            window.rect(fill, rect, border_radius=6)
            edge = WHITE_TEXT if rect.collidepoint(mouse) or number == self.setup_level else PANEL_EDGE
            window.rect(edge, rect, 2, border_radius=6)
        title = level_title(self.setup_level)
        ui.draw_text(window, fonts["header"], title,
                     (PANEL_X + PANEL_WIDTH // 2, SETUP_STEPPER_Y + SETUP_STEPPER_SIZE // 2),
                     BOSS_PURPLE if self.setup_level == FINAL_BOSS_LEVEL else WHITE_TEXT, center=True)
        card = SETUP_CARD_RECT
        window.rect(PANEL_CARD, card, border_radius=12)
        ui.draw_text(window, fonts["body"], self._strength_text(self.setup_level), (card.x + 18, card.y + 16), GOLD)
        ui.draw_wrapped(window, fonts["small"], level_blurb(self.setup_level),
                        pygame.Rect(card.x + 18, card.y + 56, card.width - 36, 100), WHITE_TEXT)
        note = self._stockfish_note(self.setup_level)
        if note:
            ui.draw_wrapped(window, fonts["small"], note, pygame.Rect(card.x + 18, card.y + 164, card.width - 36, 80),
                            DANGER)
        record = self.stats["results"][str(self.setup_level)]
        ui.draw_text(window, fonts["small"],
                     f"Your record: {record['wins']} won, {record['losses']} lost, {record['draws']} drawn",
                     (card.x + 18, card.bottom - 40), SOFT)

    def _draw_play_panel(self) -> None:
        """Draw the panel beside a game, from top to bottom.

        The opponent's card, the captured pieces, the opening's name, the move list,
        the status line, and at the very bottom either the shortcuts or a warning
        that Stockfish is not playing this level.
        """

        game = self.game
        assert game is not None
        window, fonts = self.window, self.fonts
        card = PLAY_OPPONENT_RECT
        window.rect(PANEL_CARD, card, border_radius=12)
        boss = game.level == FINAL_BOSS_LEVEL
        ui.draw_text(window, fonts["header"], level_title(game.level), (card.x + 16, card.y + 12),
                     BOSS_PURPLE if boss else WHITE_TEXT)
        detail = self._strength_text(game.level)
        if game.human_colour is not None:
            detail += f" - you play {'White' if game.human_colour == WHITE else 'Black'}"
        ui.draw_text(window, fonts["small"], ui.ellipsize(fonts["small"], detail, card.width - 32),
                     (card.x + 16, card.y + 56), SOFT)
        self._draw_trays()
        name = openings.opening_name(game.position)
        if name:
            ui.draw_text(window, fonts["small"], ui.ellipsize(fonts["small"], name, PANEL_WIDTH),
                         (PANEL_X, PLAY_OPENING_Y), GOLD)
        self._draw_move_list()
        ui.draw_wrapped(window, fonts["body"], self._status_text(), PLAY_STATUS_RECT, WHITE_TEXT)
        note = self._stockfish_note(game.level)
        if note:
            ui.draw_wrapped(window, fonts["tiny"], note, PLAY_HINT_RECT, DANGER)
        else:
            ui.draw_wrapped(window, fonts["tiny"], PLAY_HINT, PLAY_HINT_RECT, DISABLED)

    def _draw_learn(self) -> None:
        """Draw the Learn screen's title and how many lessons have been read.

        The tabs and the ticks come from ``_draw_learn_marks``, after the buttons.
        """

        window, fonts = self.window, self.fonts
        ui.draw_text(window, fonts["title"], "Learn", (PANEL_X + PANEL_WIDTH // 2, SETUP_HEADER_Y), GOLD, center=True)
        ui.draw_text(window, fonts["small"], f"Lessons read: {len(self.stats['lessons_read'])} of {len(LESSONS)}",
                     (PANEL_X, SETUP_BACK_RECT.y - 40), SOFT)

    def _draw_learn_marks(self, mouse: tuple[int, int]) -> None:
        """Draw the tier tabs (the chosen one lit) and a green dot on every lesson already read.

        The tabs use a smaller font than buttons so "Intermediate" fits a third of
        the panel under any system font; this runs after the buttons so the dots
        stay on top.
        """

        read = set(self.stats["lessons_read"])
        for button in self._learn_buttons():
            if button.key.startswith("tier_"):
                chosen = button.key == f"tier_{self.learn_tier}"
                hovered = button.rect.collidepoint(mouse)
                self.window.rect(GOLD if chosen else PANEL_CARD, button.rect, border_radius=8)
                self.window.rect(WHITE_TEXT if hovered else PANEL_EDGE, button.rect, 2, border_radius=8)
                font = tab_font(self.fonts, button.text, button.rect.width)
                label = ui.ellipsize(font, button.text, button.rect.width - 8)
                ui.draw_text(self.window, font, label, button.rect.center, INK if chosen else WHITE_TEXT, center=True)
            elif button.key.removeprefix("lesson_") in read:
                self.window.circle(SUCCESS, (button.rect.right - 18, button.rect.centery), 7)

    def _draw_lesson(self) -> None:
        """Draw the open lesson: its diagram on the board, its text in the panel.

        Lessons name squares in chess notation ("e4"); ``parse_square`` turns them
        into the board's own square numbers for the rings and arrows.
        """

        lesson = self.lesson
        assert lesson is not None
        page = lesson.pages[self.page_index]
        window, fonts = self.window, self.fonts
        self.menu_view.draw(window, self.lesson_position, fonts["tiny"],
                            marks=frozenset(parse_square(name) for name in page.highlights),
                            arrows=tuple((parse_square(a), parse_square(b)) for a, b in page.arrows))
        ui.draw_text(window, fonts["small"], lesson.tier, (PANEL_X, 44), GOLD)
        title_rect = pygame.Rect(PANEL_X, 76, PANEL_WIDTH, 100)
        ui.draw_wrapped(window, fonts["header"], lesson.title, title_rect, WHITE_TEXT)
        ui.draw_wrapped(window, fonts["body"], page.text, LEARN_TEXT_RECT, WHITE_TEXT, line_gap=8)
        ui.draw_text(window, fonts["small"], f"Page {self.page_index + 1} of {len(lesson.pages)}",
                     (PANEL_X, PLAY_BUTTON_ROWS[0] - 36), SOFT)

    def _draw_puzzle_panel(self) -> None:
        """Draw the puzzle's number, title and difficulty, and what to do next.

        Difficulty is shown as up to three filled dots. Once the puzzle is solved
        the message turns green and a green dot appears beside it.
        """

        run = self.puzzle_run
        assert run is not None
        window, fonts = self.window, self.fonts
        puzzle = run.puzzle
        ui.draw_text(window, fonts["header"], f"Puzzle {self.puzzle_index + 1} of {len(PUZZLES)}", (PANEL_X, 44),
                     WHITE_TEXT)
        ui.draw_text(window, fonts["body"], puzzle.title, (PANEL_X, 96), GOLD)
        for star in range(3):
            centre = (PANEL_X + PANEL_WIDTH - 80 + star * 26, 108)
            if star < puzzle.difficulty:
                window.circle(GOLD, centre, 9)
            else:
                window.circle(PANEL_EDGE, centre, 9, 2)
        if run.solved:
            window.circle(SUCCESS, (PANEL_X + 10, 160), 10)
        ui.draw_wrapped(window, fonts["body"], self.message, PUZZLE_TEXT_RECT, SUCCESS if run.solved else WHITE_TEXT)
        solved = len(self.stats["puzzles_solved"])
        ui.draw_text(window, fonts["small"], f"Solved: {solved} of {len(PUZZLES)}",
                     (PANEL_X, PUZZLE_BUTTON_ROWS[0] - 40), SOFT)

    def _strength_text(self, number: int) -> str:
        """Return a level's strength line: an estimate for our engine, the setting for Stockfish's levels."""

        level = level_settings(number)
        if level.stockfish_elo is None:
            return f"about {level.elo} Elo"
        prefix = "about " if number == FINAL_BOSS_LEVEL else ""
        return f"{prefix}{level.elo} Elo - Stockfish"

    def _resign_limit(self, number: int) -> int:
        """Return how far behind the bot must be to resign, for the engine that really plays this level."""

        by_stockfish = level_settings(number).stockfish_elo is not None and self._stockfish_note(number) is None
        return STOCKFISH_RESIGN_CP if by_stockfish else RESIGN_CP

    def _stockfish_note(self, number: int) -> str | None:
        """Return a warning when a Stockfish level will be played by our engine instead, else None."""

        if level_settings(number).stockfish_elo is None:
            return None
        if self.stockfish is None:
            return "Stockfish was not found, so our own engine plays this level at full strength."
        if self.stockfish.broken:
            return "Stockfish stopped responding, so our own engine plays on at full strength."
        return None

    def _draw_trays(self) -> None:
        """Show the pieces each side has captured, and who is ahead in material.

        The top row belongs to the player at the top of the board, the bot. Material
        uses the usual values (pawn 1, knight and bishop 3, rook 5, queen 9), and
        only the side that is ahead gets a "+n".
        """

        game = self.game
        assert game is not None
        top_colour = -(game.human_colour or WHITE)
        values = {PAWN: 1, KNIGHT: 3, BISHOP: 3, ROOK: 5, QUEEN: 9}
        if game.captures:
            self.window.rect(TRAY_BG, PLAY_TRAY_RECT, border_radius=8)
        for row, colour in enumerate((top_colour, -top_colour)):
            # ``captures`` holds signed pieces, so a piece whose sign differs
            # from ``colour`` was taken by ``colour``. The most valuable come
            # first.
            taken = sorted((piece for piece in game.captures if piece * colour < 0), key=lambda p: -values[abs(p)])
            x = PANEL_X + 6
            for piece in taken:
                self.window.piece(piece, (x, PLAY_TRAY_Y[row]), PLAY_TRAY_ICON)
                # Overlap the icons by a third, or a long row would not fit.
                x += PLAY_TRAY_ICON * 2 // 3
            gained = sum(values[abs(piece)] for piece in taken)
            lost = sum(values[abs(piece)] for piece in game.captures if piece * colour > 0)
            if gained > lost:
                ui.draw_text(self.window, self.fonts["small"], f"+{gained - lost}", (x + 14, PLAY_TRAY_Y[row] + 4),
                             WHITE_TEXT)

    def _draw_move_list(self) -> None:
        """Draw the moves in numbered pairs, scrolled so the latest are visible."""

        game = self.game
        assert game is not None
        rect = PLAY_MOVES_RECT
        self.window.rect(PANEL_CARD, rect, border_radius=12)
        sans = list(game.sans)
        fields = game.start_fen.split()
        if fields[1] == "b":
            sans.insert(0, "...")  # the game started with black to move
        first_number = int(fields[5]) if len(fields) == 6 else 1
        # Pair the moves up as a scoresheet does: "1. e4 e5", "2. Nf3 Nc6", ...
        rows = [(first_number + index // 2, sans[index:index + 2]) for index in range(0, len(sans), 2)]
        # Show only the rows that fit, newest last, so the list scrolls itself.
        visible = (rect.height - 24) // PLAY_MOVE_ROW
        font = self.fonts["small"]
        y = rect.y + 12
        for number, pair in rows[-visible:]:
            ui.draw_text(self.window, font, f"{number}.", (rect.x + 16, y), SOFT)
            for column, san in enumerate(pair):
                ui.draw_text(self.window, font, san, (rect.x + 80 + column * 130, y), WHITE_TEXT)
            y += PLAY_MOVE_ROW

    def _status_text(self) -> str:
        """Return the line under the move list.

        A message (such as "Level 6 declines the draw.") wins over everything else;
        otherwise it is the result, or whose turn it is.
        """

        game = self.game
        assert game is not None
        if self.message:
            return self.message
        if game.outcome is not None:
            result = game.result_for_human()
            headline = {"win": "You win", "loss": "You lost", "draw": "Draw"}.get(result or "draw", "Game over")
            return f"{headline} - {outcome_text(game)}."
        if game.awaiting == "bot_move":
            return f"{level_title(game.level)} is thinking..."
        return "Check! Your move." if game.position.in_check() else "Your move."

    def _draw_promotion(self) -> None:
        """Draw the four pieces a pawn can become, over a dimmed board.

        The tiles are where ``_click_promotion`` looks for the click, because both
        take them from ``_promotion_rects``.
        """

        game = self.game
        assert game is not None
        # The fourth number of a colour is its opacity, 0 to 255: 140 lets the
        # board show through at a bit under half its brightness.
        with self.window.layer(self.view.rect) as dim:
            dim.fill((0, 0, 0, 140))
        colour = game.position.side
        for kind, rect in _promotion_rects(self.view):
            self.window.rect(PANEL_CARD, rect, border_radius=12)
            self.window.rect(GOLD, rect, 3, border_radius=12)
            self.window.piece(kind * colour, (rect.x + 8, rect.y + 8), rect.width - 16)
        ui.draw_text(self.window, self.fonts["header"], "Promote to:",
                     (self.view.rect.centerx, self.view.rect.centery - PROMOTION_TILE), WHITE_TEXT, center=True)

    def _draw_over(self) -> None:
        """Draw the result plaque over the dimmed board.

        It names the result and how it came about, then the player's record at this
        level. Its last line announces the Final Boss, or tells someone who won
        Level 10 with takebacks why the boss is still asleep.
        """

        game = self.game
        assert game is not None
        plaque = _over_plaque_rect(self.view)
        with self.window.layer(self.view.rect) as shade:
            shade.fill((0, 0, 0, 110))
        self.window.rect(PANEL_BG, plaque, border_radius=18)
        self.window.rect(GOLD, plaque, 3, border_radius=18)
        assert game.outcome is not None
        result = game.result_for_human()
        headline = {"win": "You win!", "loss": "You lost", "draw": "Draw"}.get(result or "draw", "Game over")
        colour = {"win": SUCCESS, "loss": DANGER}.get(result or "", GOLD)
        ui.draw_text(self.window, self.fonts["title"], headline, (plaque.centerx, plaque.y + 52), colour, center=True)
        ui.draw_text(self.window, self.fonts["body"], f"{game.outcome.result} - {outcome_text(game)}",
                     (plaque.centerx, plaque.y + 104), SOFT, center=True)
        record = self.stats["results"][str(game.level)]
        summary = f"{level_title(game.level)}: {record['wins']} won, {record['losses']} lost, {record['draws']} drawn"
        ui.draw_text(self.window, self.fonts["small"], summary, (plaque.centerx, plaque.y + 146), WHITE_TEXT,
                     center=True)
        if self.just_unlocked:
            ui.draw_text(self.window, self.fonts["header"], f"{FINAL_BOSS_NAME} has awoken!",
                         (plaque.centerx, plaque.y + 196), BOSS_PURPLE, center=True)
        elif game.level == LEVEL_COUNT and result == "win" and game.takebacks:
            ui.draw_text(self.window, self.fonts["small"], "Win without takebacks to wake the Final Boss.",
                         (plaque.centerx, plaque.y + 196), SOFT, center=True)


# Keyboard letters for the promotion picker.
PROMOTION_KEYS = {pygame.K_q: QUEEN, pygame.K_r: ROOK, pygame.K_b: BISHOP, pygame.K_n: KNIGHT}
# Keys for stepping through a finished game, and the button each one presses.
REVIEW_KEYS = {pygame.K_LEFT: "review_back", pygame.K_RIGHT: "review_next", pygame.K_HOME: "review_start",
               pygame.K_END: "review_end", pygame.K_f: "review_flip", pygame.K_n: "review_slip"}


def tab_font(fonts: dict[str, ScaledFont], text: str, width: int) -> ScaledFont:
    """Return the small font if ``text`` fits a tab ``width`` wide (with margin), else the tiny one."""

    return fonts["small"] if fonts["small"].size(text)[0] <= width - 12 else fonts["tiny"]


def _notch_rect(number: int, shown: int) -> pygame.Rect:
    """Return the rectangle of level notch ``number`` when ``shown`` notches are drawn, centred in the panel."""

    # The whole row's width: the notches plus the gaps between them, which are
    # one fewer.
    width = shown * SETUP_NOTCH_SIZE + (shown - 1) * SETUP_NOTCH_GAP
    x = PANEL_X + (PANEL_WIDTH - width) // 2 + (number - 1) * (SETUP_NOTCH_SIZE + SETUP_NOTCH_GAP)
    return pygame.Rect(x, SETUP_NOTCH_Y, SETUP_NOTCH_SIZE, SETUP_NOTCH_SIZE)


def _promotion_rects(view: BoardView) -> list[tuple[int, pygame.Rect]]:
    """Return the four promotion tiles, side by side in the middle of the board."""

    total = len(PROMOTION_PIECES) * PROMOTION_TILE + (len(PROMOTION_PIECES) - 1) * 16
    x = view.rect.centerx - total // 2
    y = view.rect.centery - PROMOTION_TILE // 2 + 20
    return [(kind, pygame.Rect(x + index * (PROMOTION_TILE + 16), y, PROMOTION_TILE, PROMOTION_TILE))
            for index, kind in enumerate(PROMOTION_PIECES)]


def _over_plaque_rect(view: BoardView) -> pygame.Rect:
    """Return the result plaque's rectangle, centred on the board."""

    plaque = pygame.Rect((0, 0), OVER_PLAQUE_SIZE)
    plaque.center = view.rect.center
    return plaque


def _toggle_label(label: str, enabled: bool) -> str:
    """Return ``"Label: On"`` or ``"Label: Off"``."""

    return f"{label}: {'On' if enabled else 'Off'}"


def _resource_path(name: str) -> str:
    """Path to a bundled resource, working from source or a frozen .exe."""
    base = getattr(sys, "_MEIPASS", None)
    base_dir = base if base else os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_dir, name)


def _load_icon() -> pygame.Surface:
    """Return the bundled window icon, or the drawn fallback if it cannot load.

    ``chess_icon.png`` is the 256px image from inside ``chess_icon.ico``. The
    .ico itself cannot be loaded here (SDL_image reports "Unsupported ICO
    bitmap format"); PyInstaller still uses it for the .exe's own file and
    taskbar icon (see the spec's ``icon=``).
    """

    try:
        return pygame.image.load(_resource_path(ICON_FILE))
    except (OSError, pygame.error):
        return _make_icon()


def _make_icon() -> pygame.Surface:
    """Draw a fallback icon: a white knight on a wooden square."""

    icon = pygame.Surface((64, 64), pygame.SRCALPHA)
    pygame.draw.rect(icon, (181, 136, 99), (0, 0, 64, 64), border_radius=12)
    icon.blit(piece_surface(KNIGHT, 64), (0, 0))
    return icon


def main() -> None:
    """Initialise pygame, run the app, and always shut pygame down.

    The mixer format is requested before ``pygame.init()`` opens the mixer,
    and the music channel is reserved right after. The ``try``/``finally``
    makes sure ``pygame.quit()`` runs even if the app raises, so the window
    is always closed cleanly.
    """

    # Ask for real pixels on a scaled Windows display (see ``_display_scale``).
    # SDL reads this when pygame starts, and other systems ignore it. "system"
    # rather than "permonitor": with the latter SDL resizes the window by
    # itself whenever it is dragged to a screen with a different scale.
    os.environ.setdefault("SDL_WINDOWS_DPI_AWARENESS", "system")
    audio.init_mixer()
    pygame.init()
    audio.reserve_channels()
    try:
        if os.environ.get("CHESS_AUTOTEST"):
            # Headless self-test: a seeded bot-against-bot game that never
            # touches the player's saves or stats.
            # ``human_colour=None`` lets the bot play both sides.
            app = ChessApp(persist=False, threaded_bot=False, seed=AUTOTEST_SEED)
            app.start_game(ChessGame(human_colour=None, level=AUTOTEST_LEVEL))
            app.run(max_frames=AUTOTEST_FRAMES)
        else:
            ChessApp().run()
    finally:
        pygame.quit()


if __name__ == "__main__":
    main()
