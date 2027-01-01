"""Helpers for tests of the window: temporary saves, a pretend monitor, and clicks by meaning.

This is not a test module. ``WindowTestCase`` keeps every test away from the
player's real files and from the real desktop: on Windows the game would
otherwise ask for the true size and scale of the screen.

The tests press buttons by what they do and not by where they are: ``click(app,
"menu")`` finds the button with that key and clicks its real place in the
window, so a button that is hidden or disabled cannot be pressed here either.

Beginner note: the two ``SDL_...DRIVER`` lines below make pygame use a pretend
screen and a pretend sound card. They have to stand above ``import pygame``.
"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import pygame

import main
from canvas import ScaledFont
from game import LongGrassGame
from lettering import make_fonts
from ui import Button

# The typefaces that stand in for each other on different systems. Those that a
# machine does not have fall back to pygame's own font, which is checked too.
FONTS = ("dejavusans", "liberationsans", "verdana", "arial")
# Page scales: a small laptop window, normal size, and 1080p and 4K fullscreen.
SCALES = (0.8, 1.0, 1.23, 2.45)


def font_sets() -> Iterator[tuple[str, dict[str, ScaledFont]]]:
    """Yield the game's fonts set in every typeface of ``FONTS``, and in its own, at every scale."""

    real = pygame.font.SysFont
    for scale in SCALES:
        yield f"the game's own x{scale}", make_fonts(scale)
        for name in FONTS:
            with mock.patch.object(pygame.font, "SysFont",
                                   lambda _name, size, bold=False, face=name: real(face, size, bold=bold)):
                yield f"{name} x{scale}", make_fonts(scale)


class WindowTestCase(unittest.TestCase):
    """Shared set-up: pygame running, temporary saves and a pretend 1920x1080 monitor."""

    SCREEN = (1920, 1080)

    @classmethod
    def setUpClass(cls) -> None:
        """Start pygame once for the class."""

        pygame.init()

    @classmethod
    def tearDownClass(cls) -> None:
        """Shut pygame down after the class."""

        pygame.quit()

    def setUp(self) -> None:
        """Redirect the files, and record every request for a window."""

        # A folder that is deleted after the test, whether it passes or not.
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.save_dir = Path(folder.name) / "The Long Grass"
        real_set_mode = pygame.display.set_mode
        self.modes: list[tuple[tuple[int, int], int]] = []

        def set_mode(size: tuple[int, int] = (0, 0), flags: int = 0) -> pygame.Surface:
            """Record the request; a fullscreen request opens the whole pretend monitor."""

            self.modes.append((size, flags))
            return real_set_mode(self.SCREEN if flags & pygame.FULLSCREEN else size)

        # Replace these for the length of one test: the size of the desktop,
        # the window's borders and the display's scale, and the four paths to
        # files.
        for owner, name, value in (
            (main, "_desktop_work_area_size", lambda: self.SCREEN),
            (main, "_window_chrome_size", lambda: (0, 0)),
            (main, "_display_scale", lambda: 1.0),
            (main, "SAVE_DIR", self.save_dir),
            (main, "SAVEGAME_PATH", self.save_dir / "savegame.json"),
            (main, "STATS_PATH", self.save_dir / "stats.json"),
            (main, "OPTIONS_PATH", self.save_dir / "options.json"),
            (pygame.display, "set_mode", set_mode),
        ):
            # ``addCleanup`` puts the original back, even if the test fails.
            patcher = mock.patch.object(owner, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def files(self) -> dict[str, str]:
        """Return the name and contents of every saved file."""

        if not self.save_dir.exists():
            return {}
        return {path.name: path.read_text(encoding="utf-8") for path in self.save_dir.iterdir()}

    def at_table(self, game: LongGrassGame, persist: bool = False) -> main.LongGrassApp:
        """Return an app showing this game, with nothing left to wait for.

        Whatever the game brings along counts as seen, so the test starts with
        a window that waits for its next input.
        """

        app = main.LongGrassApp(persist=persist)
        app.start_game(game)
        app._update(0)
        app._skip_ahead()
        app.unseen_results = False
        return app


def controls(app: main.LongGrassApp) -> list[Button]:
    """Return everything that can be clicked now."""

    return [button for button in [*app._rows(), *app._buttons()] if button.enabled]


def look(app: main.LongGrassApp) -> None:
    """Take the time to see what is on the screen, so that the next press counts."""

    app._seen_long_enough()
    app.guard_ms = 0


def click(app: main.LongGrassApp, key: object, *, hasty: bool = False) -> None:
    """Click the control with this key, at its real place in the window.

    The point is converted from the page to the window, which the app then
    converts back, so this also checks that conversion.
    """

    if not hasty:
        look(app)
    button = next(button for button in controls(app) if button.key == key)
    corner, scale = app.viewport.topleft, app.window.scale
    where = (corner[0] + round(button.rect.centerx * scale), corner[1] + round(button.rect.centery * scale))
    app._handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=where))


def press(app: main.LongGrassApp, key: int, text: str = "", mod: int = 0, *, hasty: bool = False) -> None:
    """Press a key. ``text`` is the character it stands for, and ``mod`` the keys held down with it."""

    if not hasty:
        look(app)
    app._handle_event(pygame.event.Event(pygame.KEYDOWN, key=key, mod=mod, unicode=text))
