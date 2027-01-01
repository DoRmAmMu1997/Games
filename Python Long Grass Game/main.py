"""Program entry point: the window, the run loop, input, and the pace of the game.

``LongGrassApp`` is a thin shell around the engine. It never applies a rule
itself: it turns clicks into engine calls, steps the computer players on a
timer, and shows what happened at a speed a person can follow.

What is on screen follows from ``game.awaiting``. The buttons and the open
dialog are built anew from the game's state every frame, and the very same
lists are used for drawing and for clicks, so the two always agree.

The engine is always ahead -------------------------- A decision changes the
game at once: the token is on its new space, the votes are counted, the
government has fallen. The window then takes its time to show that. The dice
tumble, the token walks, the regions report one by one. Until such a *show* is
over, nobody can decide anything (``_busy``), and nothing on the screen may
give away what is still to come. ``_notice_news`` finds out what has changed
and starts the shows, ``_run_shows`` lets time pass in them, and
``_shown_game`` is the game as far as it may be told already. Headlines wait in
line for the slip of paper in the middle of the board, and each one stays there
until somebody could have read it (``_tell_news``).

A headless self-test runs when the LONG_GRASS_AUTOTEST environment variable is
set: the computer plays a whole game against itself without any pauses, and
nothing is written to the player's files.

Sound: ``audio.py`` synthesises every effect and the march. Effects have the
names of the engine's events, so the shell only passes them on, but not before
the token they belong to has arrived. Ctrl+M switches all sound off and on.

Display: everything is laid out on a 1280x880 page, and ``canvas.Canvas`` draws
that page at the window's (or, in fullscreen, the screen's) real resolution.
Mouse positions are converted back into page coordinates before anything looks
at them.

Where to start reading ---------------------- ``run`` is the heart of the
program. From there follow the input (``_handle_event``), the passing of time
(``_update``) and the picture (``_draw``), one after the other.
"""

from __future__ import annotations

import contextlib
import copy
import ctypes
import json
import math
import os
import random
import sys
import time
from collections.abc import Sequence
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pygame

import ai
import audio
import board_render
import dialogs
import hemicycle
import parliament
import ui
import wording
from board_data import MAJORITY, PARTIES, REGION_KEYS, SPACES, TOTAL_SEATS, region_name
from board_render import BoardRenderer, holder_color, token_center
from canvas import Canvas
from dialogs import Coalition, Sheet
from game import LongGrassGame
from lettering import Color, make_fonts, wrap
from models import Bulletin
from parliament import Holder
from settings import (
    AI_DELAY_MS,
    AUTOTEST_FRAMES,
    AUTOTEST_SEED,
    COURT_COST,
    DEBATE_CLOCKS,
    DEBATE_NOTE_MS,
    DICE_MS,
    DIVISION_MS,
    FAILED_MOTION_LOSS,
    FPS,
    ICON_FILE,
    LONGEST_FRAME_MS,
    MUSIC_FADE_IN_MS,
    MUSIC_GAME_OVER_FADE_MS,
    MUSIC_LOOP_SECONDS,
    MUSIC_VOLUME,
    NAME_LENGTH,
    NEWS_DELAY_MS,
    OPTIONS_PATH,
    PRESS_GUARD_MS,
    REGION_COUNT_MS,
    SAVE_DIR,
    SAVE_GAIN,
    SAVEGAME_PATH,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    SFX_COOLDOWNS,
    SFX_RECIPES,
    STATS_PATH,
    TAPE,
    TOKEN_SPEED,
    TOTAL_PLAYERS,
    WATER_COST,
    WINDOW_FIT_PADDING,
    WINDOW_TITLE,
    march_notes,
)
from ui import Button, SeatSetup, SetupChoices

# What the setup screen calls the speeds of the debate clock.
CLOCK_NAMES = {"normal": "Normal", "relaxed": "Relaxed", "off": "Off"}
# The icon beside each kind of news. A kind that is missing here, such as
# "scandal", has an icon of its own name.
NEWS_ICONS = {
    "election": "commission",
    "recount": "commission",
    "government": "parliament",
    "fall": "parliament",
    "vote": "session",
    "game_over": "parliament",
}
# News that does not come from the engine.
WELCOME = Bulletin("parliament", "The House is empty", "Elections are due. Everybody has promised everything.")
WELCOME_BACK = Bulletin("parliament", "The House resumes", "Nobody has noticed that you were away.")
COUNTING = Bulletin("election", "The votes are being counted", "Every party is confident. That is not a good sign.")
# The buttons that the space bar may press: roll the dice, close the results, close the help page.
SPACE_KEYS = (("roll", ()), "seen_results", "back")


# --------------------------------------------------------------------------
# Window geometry (the same helpers as in the other games)
# --------------------------------------------------------------------------
def _fit_window_size(
    available_size: tuple[int, int],
    chrome_size: tuple[int, int] = (0, 0),
) -> tuple[int, int]:
    """Return the largest client size, in the canvas's proportions, that fits the desktop.

    The layout is written for a fixed ``SCREEN_WIDTH`` by ``SCREEN_HEIGHT``
    page. This helper only decides how large the real OS window should be.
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


def _window_scale(
    available_size: tuple[int, int],
    chrome_size: tuple[int, int],
    display_scale: float,
) -> float:
    """Return how much larger than its layout size the window is drawn on this desktop.

    That is the display's own scale. On a desktop so large that whole pages
    fit into it more than once in both directions, such as a 4K screen without
    display scaling, the page is doubled as well, or the window would look
    lost there.
    """
    across = (available_size[0] - chrome_size[0]) / display_scale // SCREEN_WIDTH
    down = (available_size[1] - chrome_size[1]) / display_scale // SCREEN_HEIGHT
    return display_scale * max(1, min(across, down))


def _page_rect(surface_size: tuple[int, int]) -> pygame.Rect:
    """Return where the page goes on a surface: as large as fits in its proportions, and centred."""

    width, height = surface_size
    scale = min(width / SCREEN_WIDTH, height / SCREEN_HEIGHT)
    page = pygame.Rect(0, 0, round(SCREEN_WIDTH * scale), round(SCREEN_HEIGHT * scale))
    page.center = (width // 2, height // 2)
    return page


# --------------------------------------------------------------------------
# Files
# --------------------------------------------------------------------------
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


def _resource_path(name: str) -> str:
    """Path to a bundled resource, working from source or a frozen .exe."""
    base = getattr(sys, "_MEIPASS", None)
    base_dir = base if base else os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base_dir, name)


def _read_object(path: Path, *, persist: bool) -> dict[str, Any]:
    """Return the JSON object in a small settings file, or an empty one if it is missing or damaged."""

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"{path.name} is not a JSON object")
        return data
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError) as error:
        if persist:
            _log_error(error)
        return {}


def load_stats(*, persist: bool = True) -> dict[str, int]:
    """Read how many games were played and won. Anything that is not a sensible number counts as 0."""

    data = _read_object(STATS_PATH, persist=persist)
    stats = {}
    for key in ("games", "wins"):
        value = data.get(key, 0)
        stats[key] = value if isinstance(value, int) and not isinstance(value, bool) and value > 0 else 0
    return stats


def load_options(*, persist: bool = True) -> dict[str, Any]:
    """Read the player's options, with a sensible default for whatever is missing or damaged.

    Sound stays on unless the file holds a real ``false``, and fullscreen off
    unless it holds a real ``true``, so a damaged value can neither silence
    the game nor take over the screen.
    """

    data = _read_object(OPTIONS_PATH, persist=persist)
    level, clock = data.get("level"), data.get("clock")
    return {
        "sound": data.get("sound", True) is not False,
        "fullscreen": data.get("fullscreen") is True,
        "level": level if isinstance(level, str) and level in ai.PROFILES else "minister",
        "clock": clock if isinstance(clock, str) and clock in DEBATE_CLOCKS else "normal",
    }


def load_saved_game(*, persist: bool = True) -> LongGrassGame | None:
    """Load the saved game, returning ``None`` if there is no usable save.

    A damaged file is logged and renamed to ``savegame.bad.json``, so the
    resume button disappears instead of failing on every click, and the file is
    kept for anyone who wants to look at it. A file that cannot be read right
    now (say, locked by a virus scanner) stays where it is.

    Beginner note: a save file comes from outside the program, so anything may
    be in it. The engine checks every value, and whatever is wrong ends up in
    the ``except`` below instead of crashing the game later.
    """

    try:
        # First only read the file: there may be none, or it may be out of reach for the moment.
        raw = SAVEGAME_PATH.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as error:
        if persist:
            _log_error(error)
        return None
    try:
        # Then make sense of it.
        game = LongGrassGame.from_dict(json.loads(raw.decode("utf-8")))
        if game.ai_profile not in ai.PROFILES:
            raise ValueError(f"Unknown level: {game.ai_profile!r}")
        return game
    except (TypeError, ValueError, KeyError, AttributeError, OverflowError, RecursionError) as error:
        if persist:
            _log_error(error)
            with contextlib.suppress(OSError):
                os.replace(SAVEGAME_PATH, SAVEGAME_PATH.with_name("savegame.bad.json"))
        return None


def has_saved_game() -> bool:
    """True if there is a saved game to carry on with."""

    return SAVEGAME_PATH.exists()


def clear_saved_game() -> None:
    """Delete the saved game, because it has been finished."""

    with contextlib.suppress(OSError):
        SAVEGAME_PATH.unlink(missing_ok=True)


# --------------------------------------------------------------------------
# The application
# --------------------------------------------------------------------------
@dataclass
class DebateNote:
    """One finished question of a debate, shown for a moment: what was said and what it was worth.

    Attributes:

    - sheet: the dialog with the question. It is kept, because the engine has
      moved on to the next one already.
    - marks: how all questions so far went.
    - line: which of the three lines was chosen, or None if time ran out.
    - left_ms: for how many more milliseconds the note is shown.
    """

    sheet: Sheet
    marks: list[str]
    line: int | None
    left_ms: float


class LongGrassApp:
    """Owns the window and the run loop, and routes input to the engine.

    Key attributes:

    - ``screen``: "setup", "playing" or "over".
    - ``game``: the engine, or None before the first game.
    - ``opened``: a dialog the player opened from the action bar ("campaign",
      "court", "bill", "water" or "menu"), or None. ``helping`` is True while
      the help page covers everything.
    - ``coalition``: the government a human is putting together.
    - ``sounds`` and ``music``: the effects and the march; both are silent
      without a sound card.
    - ``dice_ms``, ``division_ms``, ``note``, ``wait_ms``: the tumbling dice,
      the result of a vote, the verdict in a debate and the pause before the
      computer's next decision, with the time that each has left. ``count_ms``
      runs the other way: it says how far the count on election night has got.
    - ``headline`` and ``unread``: the news on the slip of paper, and what is
      to be told after it. ``news_ms`` is the time that the headline still has
      for itself.
    - ``before``: a copy of the game from before the latest decision, to be
      shown until the picture has caught up.
    - ``places`` and ``routes``: where each token is drawn, and the points it
      still has to walk to.
    - ``guard_ms``: for how much longer new choices ignore a press.
    - ``dealer``: the random generator that deals the parties and gives every
      new game its luck.
    - ``persist``: False in the self-test, so nothing is written to disk.

    Names that begin with an underscore are used only inside this class.
    """

    def __init__(self, persist: bool = True, seed: int | None = None) -> None:
        """Open the window and show the setup screen.

        Options and statistics are read even if ``persist`` is False; they are
        only never written. ``seed`` makes the parties and the games of this
        window repeatable, which the tests need.
        """

        self.persist = persist
        self.options = load_options(persist=persist)
        self.stats = load_stats(persist=persist)
        self.running = True
        self.clock = pygame.time.Clock()
        self.screen = "setup"
        self.game: LongGrassGame | None = None
        # The self-test must never take over the screen.
        self._open_display(fullscreen=persist and self.options["fullscreen"])
        pygame.display.set_caption(WINDOW_TITLE)
        self.sounds = audio.SoundBank(SFX_RECIPES, SFX_COOLDOWNS)
        # The march is rendered in the background and starts when it is ready.
        self.music = audio.MusicPlayer(march_notes, MUSIC_LOOP_SECONDS, MUSIC_VOLUME)
        self.music.start(MUSIC_FADE_IN_MS)
        self._apply_sound_setting()

        # Deals the parties, and gives every new game its own luck.
        self.dealer = random.Random(seed)
        # The parties are dealt at random, so the game itself takes no side.
        self.seats = [SeatSetup(party, seat == 0, "You" if seat == 0 else wording.LEADERS[seat])
                      for seat, party in enumerate(self.dealer.sample(sorted(PARTIES), TOTAL_PLAYERS))]
        self.typing: int | None = None
        self.sure = False    # the player has been warned that a new game replaces the saved one
        self.helping = False
        self.decisions = 0    # made by humans at this window so far
        self.guard_ms = 0.0
        self._showing: tuple | None = None    # what could be pressed when it was last looked at
        self._reset_table()

    def _reset_table(self) -> None:
        """Forget everything that was being shown about a game, so that nothing of it leaks into the next one."""

        # The open dialog, and the coalition that is being put together in it.
        self.opened: str | None = None
        self.coalition: Coalition | None = None
        self._ideas = 0
        # The shows. Most timers hold the milliseconds that are left;
        # ``count_ms`` counts up instead.
        self.note: DebateNote | None = None
        self.wait_ms = 0.0
        self.count_ms: float | None = None    # None: no votes are being counted
        self.division_ms = 0.0
        self.dice_ms = 0.0
        self.headline: Bulletin | None = None    # what the news slip tells now, and what it still has to tell
        self.unread: list[Bulletin] = []
        self.news_ms = 0.0
        self.before: LongGrassGame | None = None    # the game before a token set off, to be shown until it arrives
        self.recorded = False    # the result of a finished game has been counted
        self.clock_ms: float | None = None
        self.unseen_results = False
        self.skipping_debate = False
        # The tokens by seat: where each is drawn, the way it still has to go,
        # how many steps it has taken on it, and the space it has walked to.
        self.places: dict[int, tuple[float, float]] = {}
        self.routes: dict[int, list[tuple[float, float]]] = {}
        self.steps: dict[int, int] = {}
        self._walked: dict[int, int] = {}
        # The latest dice, election, vote and turn that have been noticed.
        self._seen: dict[str, object] = {}
        self._unheard: list[str] = []    # events whose sound waits for a token to arrive

    # ------------------------------------------------------------------
    # Window, fullscreen and options
    # ------------------------------------------------------------------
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
            desktop, chrome = _desktop_work_area_size(), _window_chrome_size()
            surface = pygame.display.set_mode(
                _window_size(desktop, chrome, _window_scale(desktop, chrome, _display_scale())))
        self.viewport = _page_rect(surface.get_size())
        scale = self.viewport.width / SCREEN_WIDTH
        self.window = Canvas(surface, scale, self.viewport.topleft)
        self.fonts = make_fonts(scale)
        self.renderer = BoardRenderer(self.window, self.fonts)

    def _toggle_fullscreen(self) -> None:
        """Switch between the window and the whole screen, and remember the choice."""

        self._open_display(not self.fullscreen)
        # Store what really happened, not what was asked for: the display may
        # have refused.
        self._set_option("fullscreen", self.fullscreen)

    def _set_option(self, key: str, value: object) -> None:
        """Change an option and write it to disk. ``key`` is "sound", "fullscreen", "level" or "clock"."""

        self.options[key] = value
        if self.persist:
            _atomic_write(OPTIONS_PATH, self.options)

    def _toggle_sound(self) -> None:
        """Switch all sound off or back on. Switching it on answers with a click."""

        self._set_option("sound", not self.options["sound"])
        self._apply_sound_setting()
        self.sounds.play("click")

    def _apply_sound_setting(self) -> None:
        """Pass the setting on to the effects and the music."""

        self.sounds.muted = not self.options["sound"]
        self.music.set_muted(not self.options["sound"])

    def _window_to_logical(self, pos: tuple[int, int]) -> tuple[int, int]:
        """Convert a point of the real window into page coordinates.

        In fullscreen the page is centred, so its corner is not the screen's:
        measure from the page's corner first, then undo the scale.
        """

        corner = self.viewport.topleft
        return _window_to_logical_point((pos[0] - corner[0], pos[1] - corner[1]), self.viewport.size)

    # ------------------------------------------------------------------
    # Starting and ending a game
    # ------------------------------------------------------------------
    def _require_game(self) -> LongGrassGame:
        """Return the game, on code paths that only run while there is one."""

        assert self.game is not None, "no game on this screen"
        return self.game

    def start_game(self, game: LongGrassGame) -> None:
        """Sit down at the table with this game, whether it is new or was resumed."""

        self._reset_table()
        self.game = game
        self.screen = "playing"
        self.helping = False
        # Put the tokens on their spaces, with nowhere to go.
        for player in game.players:
            self.places[player.index] = token_center(player.position, player.index)
            self.routes[player.index] = []
            self._walked[player.index] = player.position
        self.wait_ms = AI_DELAY_MS
        # What a resumed game brings along is not news.
        turn = (game.year, game.current) if game.awaiting == "pre_roll" else None
        self._seen = {"election": game.election_count, "vote": game.last_vote, "turn": turn, "dice": game.dice}
        self.headline = game.bulletin
        game.drain_news()

    def _start_from_setup(self) -> None:
        """Start the game that the setup screen describes. A seat without a name is called "Player 1" and so on."""

        table = [(seat.name.strip() or f"Player {number + 1}", seat.is_human, seat.party)
                 for number, seat in enumerate(self.seats)]
        self.start_game(LongGrassGame(table, self.dealer.getrandbits(32), self.options["level"]))

    def _to_setup(self) -> None:
        """Leave the table. The game was saved at the start of the turn, so it can be resumed there."""

        # The band stopped playing when the game was over.
        if self.screen == "over":
            self.music.start(MUSIC_FADE_IN_MS)
        self.screen = "setup"
        self.game = None
        self.sure = False
        self._reset_table()

    def _finish(self) -> None:
        """Let the band finish and show the last page, once the last news has been read."""

        self._record_result()
        self.screen = "over"
        self.opened = None
        won = self._require_game().standings()[0].is_human
        self.music.stop(MUSIC_GAME_OVER_FADE_MS)
        self.sounds.play("win" if won or not self._watched() else "lose")

    def _record_result(self) -> None:
        """Count a finished game, once, and delete its save.

        This happens as soon as the game is over. The last news is still being
        read then, and somebody may close the window while it is.
        """

        if self.recorded:
            return
        self.recorded = True
        self.stats["games"] += 1
        self.stats["wins"] += self._require_game().standings()[0].is_human
        if self.persist:
            _atomic_write(STATS_PATH, self.stats)
            if self._watched():
                # A game between computers was never saved, so the saved one is somebody else's.
                clear_saved_game()

    def _watched(self) -> bool:
        """True if at least one human sits at the table."""

        return any(player.is_human for player in self._require_game().players)

    # ------------------------------------------------------------------
    # The run loop
    # ------------------------------------------------------------------
    def run(self, max_frames: int | None = None) -> None:
        """Run until the window is closed, or (the self-test) without pauses until the last page or ``max_frames``.

        Beginner note: this is the classic game loop. Every pass handles all
        waiting input, updates the state, and draws a whole new frame.
        ``clock.tick(FPS)`` sleeps just long enough to hold the loop at FPS
        frames per second, and returns how many milliseconds have passed.
        Everything that moves uses that number, so the game runs at the same
        speed on a slow computer, only less smoothly. A frame that took very
        long, because the window was being dragged, counts for no more than
        LONGEST_FRAME_MS.
        """

        hurry = max_frames is not None
        frames = 0
        while self.running and (max_frames is None or frames < max_frames):
            elapsed = min(LONGEST_FRAME_MS, self.clock.tick(0 if hurry else FPS))
            for event in pygame.event.get():
                self._handle_event(event)
            self._update(elapsed, hurry)
            self._draw()
            # Until here the new frame was drawn out of sight; now it replaces the old one.
            pygame.display.flip()
            frames += 1
            if hurry and self.screen == "over":
                return

    def _update(self, elapsed: float, hurry: bool = False) -> None:
        """Let ``elapsed`` milliseconds pass: finish what is being shown, then let the computer decide.

        ``hurry`` is the self-test's speed: every show is skipped, and the
        computer decides once in every frame.
        """

        self.music.update()
        # Time also passes for the guard, and new choices start it again.
        self._tick("guard_ms", elapsed)
        self._seen_long_enough()
        if self.screen != "playing":
            return
        game = self._require_game()
        self._run_shows(elapsed)
        self._notice_news()
        if hurry:
            # Tokens first, then whatever they have walked into.
            self._skip_ahead()
            self._notice_news()
            self._skip_ahead()
        self._play_events()
        # Several headlines are told one after the other, and the computer
        # waits for the last of them. A human need not wait. This has to be
        # asked before the last one leaves the queue, or its first moment would
        # count as waiting already.
        telling = bool(self.unread)
        if self._news_in_sight():
            self._tick("news_ms", elapsed)
            self._tell_news()
        # Time stands still behind the help page and the menu, also for the debate clock.
        if self._busy() or self.helping or self.opened == "menu":
            return
        # Give the last news a moment before the final page covers it.
        if game.phase == "game_over":
            if not telling and self._tick("wait_ms", elapsed):
                self._finish()
        elif game.players[game.actor()].is_human or self._results_open():
            self._run_debate_clock(elapsed)
        elif hurry or (not telling and self._tick("wait_ms", elapsed)):
            self._let_computer_decide()

    def _tick(self, name: str, elapsed: float) -> bool:
        """Count a timer down, and return True once it has run out.

        ``name`` is the attribute that holds the timer, such as "wait_ms". It
        never goes below 0.
        """

        setattr(self, name, max(0.0, getattr(self, name) - elapsed))
        return getattr(self, name) == 0

    def _let_computer_decide(self) -> None:
        """Make one decision for a computer player, and show its debates line by line.

        If somebody has skipped the debate, all the questions that are left are
        answered at once.
        """

        game = self._require_game()
        self._remember()
        if self.skipping_debate:
            while game.awaiting == "debate":
                game.drain_events()    # what is skipped is not heard either
                ai.take_action(game)
        elif game.awaiting == "debate":
            self._answer(None, by_computer=True)
        else:
            ai.take_action(game)
        self.wait_ms = AI_DELAY_MS
        self._notice_news()

    def _remember(self) -> None:
        """Keep a copy of the game before a decision.

        The engine will be ahead of the picture at once. While a token is on
        its way, the panel and the lawn show this copy, so that they give
        nothing away.
        """

        game = self._require_game()
        # The copy is only looked at, so it can share the random generator.
        self.before = copy.deepcopy(game, {id(game.rng): game.rng})

    def _shown_game(self) -> LongGrassGame:
        """Return the game as far as it may be told: as it was, while the picture is still catching up."""

        behind = self._walking() or self._election_waits()
        return self.before if self.before is not None and behind else self._require_game()

    def _election_waits(self) -> bool:
        """True while the last vote of a term is being shown, and the election that followed at once has to wait."""

        # The vote is on the screen, and the engine has held more elections
        # than the window has noticed.
        return bool(self.division_ms) and self._seen["election"] != self._require_game().election_count

    def _news_in_sight(self) -> bool:
        """True if the news slip can be read: no dialog lies over it, and it does not report a count."""

        return not self.helping and self.count_ms is None and self._dialog_rect() is None

    def _tell_news(self) -> None:
        """Put the next headline on the news slip, as soon as the one before has been in sight for long enough."""

        # Nothing to tell, or the last headline still needs its time, or the
        # next one would give an election away.
        if not self.unread or self.news_ms or (self._election_waits() and self.unread[0].kind == "election"):
            return
        self.headline = self.unread.pop(0)
        self.news_ms = self.wait_ms = NEWS_DELAY_MS

    def _notice_news(self) -> None:
        """Compare the engine with what has been shown so far, and start showing what is new.

        This runs right after every decision, so nothing is given away even for
        a single frame. A token walks to its new place before anything that
        happened there is told, because the engine is always ahead of the
        picture.
        """

        game = self._require_game()
        if game.phase == "game_over":
            self._record_result()
        # The dice were rolled (at the start of a turn they are put back to 0 and 0).
        if self._news("dice", game.dice) and any(game.dice):
            self.dice_ms = DICE_MS
        # Somebody stands on another space than the one their token has walked to.
        for player in game.players:
            if player.position != self._walked[player.index]:
                self._send_token(player.index, player.position)
        if self._walking():
            return
        # A vote: colour the House with its result for a while.
        if self._news("vote", game.last_vote):
            self.division_ms = DIVISION_MS
        # An election: start the count, unless the vote before it is still
        # being shown. Humans may then read the result before play goes on.
        if not self._election_waits() and self._news("election", game.election_count):
            self.count_ms = 0.0
            self.unseen_results = self._watched()
        # New headlines go to the end of the line, and the first one on the slip if that is free.
        self.unread += game.drain_news()
        self._tell_news()
        if game.awaiting != "debate":
            self.skipping_debate = False
        # A new turn begins, and this is the moment at which a game can be saved.
        if game.awaiting == "pre_roll" and self._news("turn", (game.year, game.current)) and self.persist \
                and self._watched():
            _atomic_write(SAVEGAME_PATH, game.to_dict())

    def _play_events(self) -> None:
        """Play the sounds of what the engine reported: the dice at once, the rest when the picture is there too."""

        self._unheard += self._require_game().drain_events()
        if self._walking():
            now = [kind for kind in self._unheard if kind == "roll"]
            self._unheard = [kind for kind in self._unheard if kind != "roll"]
        else:
            # While an election has to wait, neither it nor anything after it may be heard.
            end = self._unheard.index("election") if self._election_waits() else len(self._unheard)
            now, self._unheard = self._unheard[:end], self._unheard[end:]
        # Several equal events sound only once. A dict keeps the order, which a set would not.
        for kind in dict.fromkeys(now):
            self.sounds.play(kind)

    def _news(self, kind: str, latest: object) -> bool:
        """Return True, once, if something has changed since it was last looked at.

        Two votes can be equal in every detail and still be two events, so
        those are only the same if they are the same object.
        """

        seen = self._seen.get(kind)
        if seen is latest or (isinstance(latest, (int, tuple)) and seen == latest):
            return False
        self._seen[kind] = latest
        return True

    def _send_token(self, seat: int, position: int) -> None:
        """Let a token walk from space to space until it reaches ``position``.

        ``_walked`` holds the space at the end of its way, so the same move is
        not noticed twice.
        """

        start = self._walked[seat]
        # The remainder counts the steps correctly past the end of the board, from space 27 to 0.
        steps = (position - start) % len(SPACES)
        self.steps[seat] = 0
        self.routes[seat] = [token_center((start + step) % len(SPACES), seat) for step in range(1, steps + 1)]
        self._walked[seat] = position

    def _run_shows(self, elapsed: float) -> None:
        """Move everything that is being shown along by ``elapsed`` milliseconds."""

        # The token waits until the dice have come to rest.
        if self.dice_ms:
            self._tick("dice_ms", elapsed)
        else:
            self._walk_tokens(TOKEN_SPEED * elapsed / 1000)
        # One region reports after the other, and the full result stays for one more beat.
        if self.count_ms is not None:
            self.count_ms += elapsed
            if self.count_ms >= REGION_COUNT_MS * (len(REGION_KEYS) + 1):
                self.count_ms = None
        elif self.note is not None:
            self.note.left_ms -= elapsed
            if self.note.left_ms <= 0:
                self.note = None
        else:
            self._tick("division_ms", elapsed)

    def _walk_tokens(self, distance: float) -> None:
        """Move each token along its route. One frame may finish several short steps.

        Beginner note: ``distance`` is a budget. The token spends it on the way
        to the next point of its route. If something is left when it gets
        there, it goes on to the point after that, so its speed is the same at
        any frame rate. With an endless budget it jumps to the end.
        """

        for seat, route in self.routes.items():
            left = distance
            while route and left > 0:
                here, there = self.places[seat], route[0]
                gap = pygame.Vector2(there).distance_to(here)
                # Arrived: drop this point from the route, with a little hop that climbs the scale.
                if gap <= left:
                    self.places[seat] = there
                    route.pop(0)
                    if distance != math.inf:
                        self.sounds.play("hop", pitch_step=self.steps[seat])
                    self.steps[seat] += 1
                else:
                    # Not there yet: go as far as the budget reaches.
                    point = pygame.Vector2(here).move_towards(there, left)
                    self.places[seat] = (point.x, point.y)
                left -= gap

    def _busy(self) -> bool:
        """True while something is being shown that the next decision should wait for."""

        return bool(self.count_ms is not None or self.note is not None or self.division_ms or self._walking())

    def _walking(self) -> bool:
        """True while the dice tumble or a token is on its way."""

        return bool(self.dice_ms or any(self.routes.values()))

    def _skip_ahead(self) -> None:
        """Finish everything that is being shown at once. The game itself is not touched."""

        self.count_ms = None
        self.note = None
        self.division_ms = self.dice_ms = self.wait_ms = self.news_ms = 0.0
        if self.unread:
            self.headline = self.unread[-1]
            self.unread = []
        self._walk_tokens(math.inf)

    # ------------------------------------------------------------------
    # Debates
    # ------------------------------------------------------------------
    def _run_debate_clock(self, elapsed: float) -> None:
        """Give a human a limited time for each question, if the clock is on.

        ``clock_ms`` is None while no clock is running, so the first call for a
        new question starts it with the full time.
        """

        game = self._require_game()
        seconds = DEBATE_CLOCKS[self.options["clock"]]
        if game.awaiting != "debate" or seconds is None:
            self.clock_ms = None
            return
        self.clock_ms = (seconds * 1000 if self.clock_ms is None else self.clock_ms) - elapsed
        if self.clock_ms <= 0:
            self._answer(None)

    def _answer(self, line: int | None, *, by_computer: bool = False) -> None:
        """Say a line in a debate (None is silence), and show for a moment what it was worth.

        The engine moves on to the next question at once, so the note keeps
        the old one.
        """

        game = self._require_game()
        debate = game.debate
        assert debate is not None, "nobody is on air"
        # Keep the question and the order of its lines before the engine moves on.
        sheet = dialogs.debate_sheet(game)
        order = debate.orders[debate.index]
        if by_computer:
            ai.take_action(game)
        else:
            game.answer_question(line)
        # Look up which line the computer chose. A gaffe that was taken for
        # wisdom is marked as wisdom, but it was still the gaffe.
        mark = debate.marks[-1]
        if by_computer:
            line = order.index({"wisdom": "gaffe"}.get(mark, mark))
        self.note = DebateNote(sheet, list(debate.marks), line, DEBATE_NOTE_MS)
        self.clock_ms = None

    # ------------------------------------------------------------------
    # Input
    # ------------------------------------------------------------------
    def _handle_event(self, event: pygame.event.Event) -> None:
        """Turn one pygame event into a click or a key press, or end the game."""

        if event.type == pygame.QUIT:
            self.running = False
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self._handle_click(self._window_to_logical(event.pos))
        elif event.type == pygame.KEYDOWN:
            self._handle_key(event)

    def _handle_click(self, pos: tuple[int, int]) -> None:
        """Press whatever is under the mouse. A click on nothing skips the wait.

        ``pos`` is a point of the page. Choices in a dialog come first, then
        the buttons, and on the setup screen the boxes for the names. A button
        that has only just appeared swallows the click and does nothing.
        """

        for button in [*self._rows(), *self._buttons()]:
            if button.hit(pos):
                if self._seen_long_enough():
                    self.typing = None
                    self.sounds.play("click")
                    self._press(button.key)
                return
        # The help page covers everything, so nothing below it can be clicked.
        if self.helping:
            return
        if self.screen == "setup":
            # A click into a name starts typing there, and a click anywhere else ends it.
            boxes = [number for number, seat in enumerate(self.seats)
                     if seat.is_human and ui.name_box(number).collidepoint(pos)]
            self.typing = boxes[0] if boxes else None
        elif self.screen == "playing":
            self._hurry()

    def _seen_long_enough(self) -> bool:
        """True if what can be pressed now has been on the screen for long enough to be seen.

        New choices often appear right under the mouse. Without a guard, the
        second half of a double click would press them, and so would a click
        that was meant to hurry the computer. The guard starts again whenever
        the choices change, and also after every decision, because the same
        question can come twice in a row.

        Beginner note: ``showing`` is a tuple of everything that decides which
        controls there are. Comparing it with the last one tells whether
        something has changed, without comparing the controls themselves.
        """

        at_table = self.screen == "playing"
        showing = (self.screen, self.helping, self.opened, self.sure, self.decisions,
                   at_table and self._human_to_act(), at_table and self._results_open())
        if showing != self._showing:
            self._showing = showing
            self.guard_ms = PRESS_GUARD_MS
        return not self.guard_ms

    def _hurry(self) -> None:
        """Skip what is being shown, including the rest of a computer player's debate."""

        game = self._require_game()
        if game.awaiting == "debate" and not game.players[game.actor()].is_human:
            self.skipping_debate = True
        self._skip_ahead()

    def _handle_key(self, event: pygame.event.Event) -> None:
        """Route a key: display and sound first, then typing, then choices by number.

        The order matters. F11 and Ctrl+M always work, and while a name is
        being typed an "h" is a letter and does not open the help page.
        """

        if event.key == pygame.K_F11 or (event.key == pygame.K_RETURN and event.mod & pygame.KMOD_ALT):
            self._toggle_fullscreen()
        elif event.key == pygame.K_m and event.mod & pygame.KMOD_CTRL:
            self._toggle_sound()
        elif self.screen == "setup" and self.typing is not None:
            self._type_name(event)
        elif event.key == pygame.K_ESCAPE:
            self._go_back()
        elif event.key == pygame.K_h:
            self.helping = not self.helping
        else:
            self._choose_by_key(event)

    def _type_name(self, event: pygame.event.Event) -> None:
        """Edit the name in the active box."""

        assert self.typing is not None, "no name box is active"
        seat = self.seats[self.typing]
        if event.key == pygame.K_BACKSPACE:
            seat.name = seat.name[:-1]
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_ESCAPE, pygame.K_TAB):
            self.typing = None
        # ``unicode`` is the character that a key press stands for, and empty
        # for keys such as Shift.
        elif event.unicode and event.unicode.isprintable() and len(seat.name) < NAME_LENGTH:
            seat.name += event.unicode

    def _go_back(self) -> None:
        """Close whatever is open; with nothing open, open the menu."""

        if self.helping:
            self.helping = False
        elif self.screen == "playing":
            self.opened = None if self.opened else "menu"

    def _choose_by_key(self, event: pygame.event.Event) -> None:
        """Pick a choice by its number, or press the main button with Enter or the space bar.

        A choice has the number that stands beside it. In the dialog for the
        dice that is the value of the die. The main button is the red one. If a
        list of choices is open instead, Enter takes the first of them. The
        space bar only presses the harmless buttons (see SPACE_KEYS); with
        nothing to press it skips what is being shown.
        """

        sheet, rows = self._sheet(), self._rows()
        chosen: list[Button] = []
        if event.unicode and event.unicode in "0123456789" and sheet is not None:
            # A choice has the number that stands beside it, and a die shows its own. 0 is the last
            # choice, which is usually the way out.
            numbers = [choice.die or place for place, choice in enumerate(sheet.choices, start=1)]
            wanted = int(event.unicode) or numbers[-1]
            chosen = [row for row, number in zip(rows, numbers, strict=False) if number == wanted]
        elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
            # Space never makes a decision by itself, so it is safe to skip with.
            chosen = [button for button in self._buttons() if button.enabled and button.color == TAPE
                      and (event.key != pygame.K_SPACE or button.key in SPACE_KEYS)]
            if not chosen and event.key != pygame.K_SPACE:
                chosen = rows
            if not chosen and self.screen == "playing":
                self._hurry()
        if chosen and self._seen_long_enough():
            self._press(chosen[0].key)

    # ------------------------------------------------------------------
    # What buttons do
    # ------------------------------------------------------------------
    def _press(self, key: Any) -> None:
        """Carry out what a button or a choice stands for.

        A key comes in one of three forms:

        - a text such as "help" is something the window does itself;
        - ``("campaign", ("south",))``, a name with a tuple of arguments, is a
          call of the engine;
        - anything else, such as ``("party", 2, 1)``, changes the setup screen
          or the coalition being put together.
        """

        if isinstance(key, str):
            self._press_named(key)
        elif isinstance(key[1], tuple):
            self._call_engine(*key)
        elif self.screen == "setup":
            self._change_setup(*key)
        else:
            self._change_coalition(*key)

    def _call_engine(self, name: str, arguments: tuple) -> None:
        """Make a decision for the human whose turn it is: call the engine method with this name."""

        self.decisions += 1
        self.opened = None
        self.coalition = None    # the next attempt starts with a fresh suggestion
        self.unseen_results = False
        self.wait_ms = AI_DELAY_MS
        self._remember()
        if name == "answer_question":
            self._answer(*arguments)
        else:
            getattr(self._require_game(), name)(*arguments)
        self._notice_news()

    def _press_named(self, key: str) -> None:
        """Carry out one of the window's own buttons."""

        if key in ("campaign", "court", "bill", "water", "menu"):
            self.opened = key
        elif key == "back":
            self.helping = False
            self.opened = None
        elif key == "help":
            self.helping = True
            self.opened = None
        elif key == "seen_results":
            self.unseen_results = False
        elif key == "suggest":
            self._suggest()
        elif key == "propose":
            assert self.coalition is not None, "nothing to propose"
            self._call_engine("propose_government", (tuple(self.coalition.blocs), dict(self.coalition.offers)))
        elif key == "toggle_sound":
            self._toggle_sound()
        elif key == "toggle_fullscreen":
            self._toggle_fullscreen()
        elif key == "to_setup":
            self._to_setup()
        elif key == "shuffle":
            for seat, party in zip(self.seats, self.dealer.sample(sorted(PARTIES), TOTAL_PLAYERS), strict=True):
                seat.party = party
        elif key == "start":
            # A second click confirms that a saved game may be replaced. Only games with people are saved.
            if self.sure or not has_saved_game() or not any(seat.is_human for seat in self.seats):
                self._start_from_setup()
            self.sure = True
        elif key == "resume":
            game = load_saved_game(persist=self.persist)
            if game is not None:
                self.start_game(game)
        elif key == "quit":
            self.running = False

    def _change_setup(self, what: str, value: int, step: int = 0) -> None:
        """Change a seat or a setting on the setup screen.

        ``what`` is "party" or "human" with the number of a seat, or "level" or
        "clock" with the step to the next or the last setting.
        """

        self.sure = False
        if what == "party":
            self._next_party(value, step)
        elif what == "human":
            seat = self.seats[value]
            seat.is_human = not seat.is_human
            seat.name = f"Player {value + 1}" if seat.is_human else wording.LEADERS[value]
            self.typing = None
        else:
            # Go to the neighbour in the list of names; the remainder leads
            # from the last back to the first.
            names = list(ai.PROFILES) if what == "level" else list(DEBATE_CLOCKS)
            self._set_option(what, names[(names.index(self.options[what]) + value) % len(names)])

    def _next_party(self, number: int, step: int) -> None:
        """Give a seat the next party that no other seat has."""

        parties = list(PARTIES)
        taken = {seat.party for seat in self.seats}
        index = parties.index(self.seats[number].party)
        # Skip the parties that sit at the table, the present one included.
        while parties[index] in taken:
            index = (index + step) % len(parties)
        self.seats[number].party = parties[index]

    # ------------------------------------------------------------------
    # Putting a coalition together
    # ------------------------------------------------------------------
    def _plan(self) -> Coalition:
        """Return the coalition being put together, starting from a good suggestion for each new attempt.

        ``_call_engine`` throws the plan away with every decision, so there is
        none when somebody is asked to form a government, or asked again after
        a refusal.
        """

        if self.coalition is None:
            self.coalition = dialogs.suggestion(self._require_game())
            self._ideas = 0
        return self.coalition

    def _suggest(self) -> None:
        """Offer another coalition as a starting point, going round all the simple ones."""

        game = self._require_game()
        ideas = [dialogs.suggestion(game), *(Coalition(list(blocs), dict(offers))
                                             for blocs, offers in game.simple_coalitions())]
        self._ideas = (self._ideas + 1) % len(ideas)
        self.coalition = ideas[self._ideas]

    def _change_coalition(self, what: str, holder: Any, step: int = 0) -> None:
        """Invite a bloc or leave it out, or change the posts offered to a rival.

        ``what`` is "offer" with the rival's seat and the step, or "bloc" with
        its key.
        """

        plan = self._plan()
        if what == "offer":
            # An offer of no posts takes the rival out of the coalition.
            posts = plan.offers.get(holder, 0) + step
            plan.offers = {**plan.offers, holder: posts} if posts > 0 else \
                {rival: offer for rival, offer in plan.offers.items() if rival != holder}
        elif holder in plan.blocs:
            plan.blocs.remove(holder)
        else:
            plan.blocs.append(holder)

    # ------------------------------------------------------------------
    # What can be pressed right now
    # ------------------------------------------------------------------
    def _human_to_act(self) -> bool:
        """True if the engine waits for a human and nothing else is being shown.

        Everything that lets somebody decide asks here first, so no click can
        get ahead of what is still being shown.
        """

        game = self._require_game()
        return (game.phase == "playing" and game.players[game.actor()].is_human and not self._busy()
                and not self._results_open())

    def _results_open(self) -> bool:
        """True while the election result waits to be read by a human who is not asked for a recount anyway.

        It steps aside if somebody has to answer a scandal first.
        """

        game = self._require_game()
        return self.unseen_results and self.count_ms is None and game.awaiting not in ("recount", "scandal")

    def _sheet(self) -> Sheet | None:
        """Return the dialog that is open now, if it is a list of choices.

        The menu covers everything else, then comes the last question of a
        debate while its note is shown, then a dialog that the player has
        opened, and finally the engine's own question.
        """

        if self.screen != "playing":
            return None
        game = self._require_game()
        if self.opened == "menu":
            return dialogs.menu_sheet(game, self.options["sound"], self.fullscreen)
        if self.note is not None:
            return self.note.sheet
        if not self._human_to_act():
            return None
        if self.opened is not None:
            return dialogs.ACTION_SHEETS[self.opened](game)
        return dialogs.sheet_for(game)

    def _rows(self) -> list[Button]:
        """Return the choices of the open dialog as clickable areas.

        They come from the same layout that draws the dialog. While the note on
        a debate is shown its lines are only there to be read.
        """

        sheet = self._sheet()
        if sheet is None or self.helping or (self.note is not None and self.opened is None):
            return []
        return [Button(row.rect, row.choice.label, row.choice.call) for row in dialogs.layout(self.fonts, sheet).rows]

    def _buttons(self) -> list[Button]:
        """Return the buttons that are drawn as buttons, for whatever is on the screen now."""

        # Full pages have buttons of their own, and nothing else can be pressed on them.
        if self.helping:
            return ui.help_buttons()
        if self.screen == "setup":
            return ui.setup_buttons(self.seats, self._setup_choices())
        if self.screen == "over":
            return ui.over_buttons()
        game = self._require_game()
        # At the table two buttons are always there. The rest depends on what the engine waits for.
        buttons = [Button(ui.bar_slot(6), "How to play", "help"), Button(ui.bar_slot(7), "Menu", "menu")]
        if self.opened == "menu":
            return buttons
        if self._results_open():
            buttons += dialogs.results_buttons(None)
        elif self._human_to_act():
            if game.awaiting == "recount":
                buttons += dialogs.results_buttons(game.actor())
            elif game.awaiting == "formation":
                buttons += dialogs.formation_buttons(game, self._plan())
            elif game.awaiting == "pre_roll":
                buttons.append(Button(ui.bar_slot(0, columns=2), "Roll the dice", ("roll", ()), color=TAPE))
            elif game.awaiting == "action" and self.opened is None:
                buttons += self._action_buttons(game)
        return buttons

    def _action_buttons(self, game: LongGrassGame) -> list[Button]:
        """Return the five actions that end a turn, and the PM's bill, which does not.

        All six are always there. Those that are not possible now are disabled.
        The hints say what each is good for, and who may use it.
        """

        # The engine lists what is possible; a set of the method names is all that is needed here.
        methods = {name for name, _arguments in game.options()}
        price = game.campaign_price(game.players[game.actor()])
        return [
            Button(ui.bar_slot(0), f"Campaign, {wording.crores(price)}", "campaign", enabled="campaign" in methods,
                   hint=f"Win support in a region of your choice. {wording.worth_of_support(game)}"),
            Button(ui.bar_slot(1), f"Court a bloc, {wording.crores(COURT_COST)}", "court", enabled="court" in methods,
                   hint="A bloc that likes you votes with you and asks for fewer cabinet posts."),
            Button(ui.bar_slot(2), "Table a bill", "bill", enabled="table_bill" in methods,
                   hint="Only the PM, once a year. You still have your action afterwards."),
            Button(ui.bar_slot(3), "Move no confidence", ("move_no_confidence", ()),
                   enabled="move_no_confidence" in methods,
                   hint=f"Only from the opposition, once a year for the whole table. If the government falls, you may "
                        f"try to form the next one first. If not, you lose {FAILED_MOTION_LOSS} support."),
            Button(ui.bar_slot(4), f"Water the grass, {wording.crores(WATER_COST)}", "water",
                   enabled="water_grass" in methods, hint="Make one of your buried files a step smaller."),
            Button(ui.bar_slot(5), f"Raise funds, {wording.crores(SAVE_GAIN)}", ("save_money", ()),
                   hint="A dinner with donors. It is always possible."),
        ]

    def _setup_choices(self) -> SetupChoices:
        """Return the settings as the setup screen shows them."""

        return SetupChoices(ai.PROFILES[self.options["level"]].name, CLOCK_NAMES[self.options["clock"]],
                            self.options["sound"], self.fullscreen, has_saved_game(), self.sure)

    # ------------------------------------------------------------------
    # Drawing
    # ------------------------------------------------------------------
    def _draw(self) -> None:
        """Draw the current screen, its buttons, and the note that explains what the mouse points at.

        Every frame starts from the empty desk or board, which covers the last
        one.
        """

        mouse = self._window_to_logical(pygame.mouse.get_pos())
        self.window.surface.blit(self.renderer.base if self.screen == "playing" else self.renderer.desk, (0, 0))
        # The help page has only its own button, although the screen behind it is still drawn.
        buttons = self._buttons()
        if self.screen == "setup":
            # Every party has something to hide, even before the game begins.
            self.renderer.draw_meadow(self.window, [PARTIES[seat.party].color for seat in self.seats])
            ui.draw_setup(self.window, self.fonts, self.seats, self._setup_choices(), self.stats, self.typing)
        elif self.screen == "over":
            game = self._require_game()
            self.renderer.draw_meadow(self.window, [holder_color(game, file.owner) for file in game.long_grass])
            ui.draw_over(self.window, self.fonts, game)
        else:
            self._draw_table(mouse, buttons)
        if self.helping:
            ui.draw_help(self.window, self.fonts)
        for button in buttons:
            button.draw(self.window, self.fonts, mouse)
        if self.screen == "playing" and not self.helping:
            self._draw_tip(mouse, buttons)

    def _draw_table(self, mouse: tuple[int, int], buttons: Sequence[Button]) -> None:
        """Draw the board with everything on it, the panel, and at most one dialog."""

        game, shown = self._require_game(), self._shown_game()
        renderer, window = self.renderer, self.window
        sheet = self._sheet()
        # The board, from the back to the front. ``shown`` is the game as far
        # as it may be told; the dice are always the real ones, because they
        # come first.
        renderer.draw_house(window, *self._house_view(mouse, sheet))
        files = [(holder_color(shown, file.owner), file.severity) for file in shown.long_grass]
        renderer.draw_grass(window, files)
        renderer.draw_sign(window, len(files))
        self._draw_news()
        for rect, value in zip(board_render.DICE_RECTS, game.dice, strict=True):
            if value:
                board_render.draw_die(window, rect, random.randint(1, 6) if self.dice_ms else value)
        # Mark both spaces that the player could move to.
        if game.awaiting == "choose_die" and not self._busy():
            for die in game.dice:
                renderer.draw_landing(window, (game.players[game.current].position + die) % len(SPACES), die)
        renderer.draw_tokens(window, game, self.places)
        ui.draw_panel(window, self.fonts, shown, self._prompt(),
                      shown.house() if self.count_ms is None else self._counted(game))

        # At most one dialog on top of it.
        if self._results_open() and self.opened is None:
            viewer = next(player.index for player in game.players if player.is_human)
            dialogs.draw_results(window, self.fonts, game, viewer, None)
        elif sheet is not None:
            self._draw_sheet(game, sheet, mouse)
        elif self._human_to_act() and game.awaiting == "recount":
            dialogs.draw_results(window, self.fonts, game, game.actor(), game.actor())
        elif self._human_to_act() and game.awaiting == "formation":
            dialogs.draw_formation(window, self.fonts, game, self._plan())

    def _draw_sheet(self, game: LongGrassGame, sheet: Sheet, mouse: tuple[int, int]) -> None:
        """Draw a dialog, and in a debate the marks, the clock and the verdict on the last line."""

        note = self.note if self.opened is None else None
        # A verdict is stamped on the line that was chosen, while the note on it is shown.
        stamp = None
        if note is not None:
            text, color = dialogs.VERDICTS[note.marks[-1]]
            stamp = (note.line, text, color)
        dialogs.draw_sheet(self.window, self.fonts, game, sheet, mouse, stamp)
        debating = self.opened is None and (note is not None or game.awaiting == "debate")
        if debating:
            rect = dialogs.layout(self.fonts, sheet).rect
            marks = note.marks if note is not None else game.debate.marks if game.debate is not None else []
            seconds = DEBATE_CLOCKS[self.options["clock"]]
            # The clock shows only while it runs.
            left = None if note is not None or seconds is None or self.clock_ms is None else \
                max(0.0, self.clock_ms / (seconds * 1000))
            dialogs.draw_studio(self.window, self.fonts, rect, marks, left)
            if note is not None and note.line is None:
                dialogs.draw_stamp(self.window, self.fonts, rect.center, *dialogs.VERDICTS["silence"])

    def _news_shown(self) -> Bulletin:
        """Return the headline to be shown now, or a word of welcome before anything has happened.

        It may be older than the engine's latest: news waits until the token
        has arrived, and several headlines are told one after the other.
        """

        if self.count_ms is not None:
            return COUNTING
        if self.headline is not None:
            return self.headline
        return WELCOME_BACK if self._require_game().election_count else WELCOME

    def _draw_news(self) -> None:
        """Draw the news on its slip of paper."""

        news = self._news_shown()
        lines = wrap(self.fonts["text"], news.text, board_render.NEWS_RECT.width - 78)
        self.renderer.draw_news(self.window, NEWS_ICONS.get(news.kind, news.kind), news.title, lines)

    def _house_view(self, mouse: tuple[int, int],
                    sheet: Sheet | None) -> tuple[list[Color | None], str, str, str]:
        """Return the seats' colours and the words in the middle of the House, whatever it is showing.

        The House shows, in this order: the count on election night, the result
        of a vote, a vote that is still being taken, a coalition that is being
        put together, and otherwise the parties in and out of government. The
        answer is (a colour for each of the 543 seats, a title, a number, a
        caption).
        """

        game = self._require_game()
        house = game.house()
        if self.count_ms is not None and game.results is not None:
            return self._count_view(game)
        if self.division_ms and game.last_vote is not None:
            record = game.last_vote
            # Members may have moved since, and after an election the whole House is new.
            return self._vote_view(record.votes, record.house, "carried" if record.tally.carried else "lost")
        # While the mouse is on a choice, show what the House would look like
        # with that vote, the blocs included.
        if game.awaiting == "vote" and game.vote is not None:
            votes = dict(game.vote.votes)
            if self._human_to_act() and sheet is not None:
                for row in self._rows():
                    if row.hit(mouse) and isinstance(row.key, tuple) and row.key[0] == "cast_vote":
                        votes[game.actor()] = row.key[1][0]
            votes.update((bloc, game.bloc_vote(bloc, votes)) for bloc, seats in game.bloc_seats.items() if seats)
            return self._vote_view(votes, house, "so far")
        # Only the members of the coalition get their colours. The rest stays empty.
        if game.awaiting == "formation" and self._human_to_act():
            members = self._plan().members(game.actor())
            order = hemicycle.sitting_order(house, members)
            colors = [holder_color(game, holder) if holder in members else None
                      for holder in hemicycle.fill_seats(house, order, TOTAL_SEATS) if holder is not None]
            return colors, "Your coalition", str(game.seats_of(members)), f"{MAJORITY} needed"
        # The usual view: everybody's seats, with the government on the left.
        government = game.government
        members = [] if government is None else [government.pm, *government.partners, *government.blocs]
        order = hemicycle.sitting_order(house, members)
        seats = [None if holder is None else holder_color(game, holder)
                 for holder in hemicycle.fill_seats(house, order, TOTAL_SEATS)]
        if government is None:
            return seats, "Nobody governs", "" if not any(house.values()) else str(MAJORITY), \
                "before the election" if not any(house.values()) else "seats needed"
        caption = "a minority" if game.is_minority() else f"{MAJORITY} needed"
        return seats, f"{game.label(government.pm)} governs", str(game.government_seats()), caption

    def _count_view(self, game: LongGrassGame) -> tuple[list[Color | None], str, str, str]:
        """Show election night: the seats of the regions that have reported so far."""

        counted = self._counted(game)
        order = hemicycle.sitting_order(counted, ())
        colors = [None if holder is None else holder_color(game, holder)
                  for holder in hemicycle.fill_seats(counted, order, TOTAL_SEATS)]
        reported = self._reported()
        caption = f"{region_name(reported[-1])} is in" if reported else "Nothing yet"
        return colors, "Counting", str(sum(counted.values())), caption

    def _reported(self) -> tuple[str, ...]:
        """Return the regions that have finished counting: one more for every REGION_COUNT_MS."""

        assert self.count_ms is not None, "no votes are being counted"
        return REGION_KEYS[:int(self.count_ms // REGION_COUNT_MS)]

    def _counted(self, game: LongGrassGame) -> dict[Holder, int]:
        """Return everybody's seats in the regions that have reported so far, as {holder: seats}."""

        assert game.results is not None, "there has been no election"
        counted: dict[Holder, int] = dict.fromkeys(game.house(), 0)
        for region in self._reported():
            for holder, seats in game.results[region].items():
                counted[holder] += seats
        return counted

    def _vote_view(self, votes: dict[Holder, str], house: dict[Holder, int],
                   caption: str) -> tuple[list[Color | None], str, str, str]:
        """Show a vote: ayes on the left, then those who stay out of it, then noes.

        ``votes`` says who voted how, and ``house`` how many seats each of them
        had. For a finished vote those are the seats of the day on which it was
        taken.
        """

        # Sort by vote. An empty text stands for somebody who has not voted yet.
        places = {"aye": 0, "abstain": 1, "": 2, "no": 3}
        order = sorted((holder for holder in house if house[holder]),
                       key=lambda holder: places[votes.get(holder, "")])
        tally = parliament.tally(votes, house)
        return board_render.vote_colors(votes, order, house), "Ayes and noes", f"{tally.ayes} : {tally.noes}", caption

    def _prompt(self) -> str:
        """Say who has to do what, for the line above the action bar."""

        game = self._require_game()
        if game.phase == "game_over":
            return "The last year is over."
        if self.count_ms is not None or self._election_waits():
            return "The votes are being counted."
        if self._results_open():
            return "Read the result, and then carry on."
        # While a token walks, speak of whoever is moving. The engine may be
        # waiting for somebody else already, and that would give away what
        # happens on arrival.
        player = game.players[game.current if self._walking() else game.actor()]
        name = f"{player.name} ({game.label(player.index)})"
        if self._walking():
            return f"{name} is on the move."
        if not player.is_human:
            return f"{name} is thinking."
        # A few states get words of their own.
        words = {"pre_roll": "roll the dice", "action": "what do you do this year?", "formation": "find a majority",
                 "recount": "accept or recount?", "vote": "how do you vote?", "debate": "do not answer"}
        return f"{name}, {words.get(game.awaiting, 'your decision')}"

    def _dialog_rect(self) -> pygame.Rect | None:
        """Return the area that the open dialog covers, or None."""

        sheet = self._sheet()
        if sheet is not None:
            return dialogs.layout(self.fonts, sheet).rect
        if self._results_open():
            return dialogs.RESULTS_RECT
        custom = {"recount": dialogs.RESULTS_RECT, "formation": dialogs.FORM_RECT}
        return custom.get(self._require_game().awaiting) if self._human_to_act() else None

    def _draw_tip(self, mouse: tuple[int, int], buttons: Sequence[Button]) -> None:
        """Explain the button, space, region or lobby under the mouse, unless a dialog covers it."""

        dialog = self._dialog_rect()
        tip = next((ui.Tip(button.label, button.hint) for button in buttons
                    if button.hint and button.rect.collidepoint(mouse)), None)
        if tip is None and (dialog is None or not dialog.collidepoint(mouse)):
            tip = ui.tip_at(self._shown_game(), mouse)
        if tip is not None:
            ui.draw_tip(self.window, self.fonts, tip, mouse)


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------
def main() -> None:
    """Initialize pygame, run the app, and always shut pygame down.

    Beginner note: ``finally`` runs whatever happens above it, even after an
    error, so the window never stays open behind a crashed program.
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
        icon = _resource_path(ICON_FILE)
        if os.path.exists(icon):
            with contextlib.suppress(pygame.error):
                pygame.display.set_icon(pygame.image.load(icon))
        # The self-test: four computer players, a fixed seed, and no files.
        if os.environ.get("LONG_GRASS_AUTOTEST"):
            app = LongGrassApp(persist=False)
            table = [(wording.LEADERS[seat], False, party) for seat, party in enumerate(list(PARTIES)[:TOTAL_PLAYERS])]
            app.start_game(LongGrassGame(table, seed=AUTOTEST_SEED))
            app.run(max_frames=AUTOTEST_FRAMES)
        else:
            LongGrassApp().run()
    finally:
        pygame.quit()


if __name__ == "__main__":
    main()
