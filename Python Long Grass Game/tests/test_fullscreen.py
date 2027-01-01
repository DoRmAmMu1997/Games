"""Fullscreen and window-size checks: switching, remembering, drawing and clicking.

The dummy video driver has no real monitor, so these tests pretend there is a
1920x1080 one. The functions that ask Windows are tested on their own, with
the platform pinned, so they give the same answer on every system.
"""

from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import pygame
from table import make_game
from window import WindowTestCase, click, press

import board_render
import main
from settings import DESK, DESK_GRAIN, SCREEN_HEIGHT, SCREEN_WIDTH

# The real functions, before ``WindowTestCase`` replaces them.
DISPLAY_SCALE = main._display_scale
CHROME_SIZE = main._window_chrome_size


class SwitchingTests(WindowTestCase):
    """F11, Alt+Enter and a button switch between the window and the whole screen."""

    def test_every_way_in_and_out(self) -> None:
        """Both keys and the setup screen's button toggle, and the button says what is on."""

        app = main.LongGrassApp()
        self.assertFalse(app.fullscreen)
        press(app, pygame.K_F11)
        self.assertTrue(app.fullscreen)
        self.assertEqual(self.modes[-1], ((0, 0), pygame.FULLSCREEN))
        self.assertIn("Full screen: on", [button.label for button in app._buttons()])
        press(app, pygame.K_RETURN, mod=pygame.KMOD_ALT)
        self.assertFalse(app.fullscreen)
        click(app, "toggle_fullscreen")
        self.assertTrue(app.fullscreen)

    def test_switching_disturbs_neither_a_game_nor_typing(self) -> None:
        """The keys work everywhere, and Alt+Enter is not taken for Enter."""

        app = main.LongGrassApp()
        app.typing = 0
        press(app, pygame.K_RETURN, mod=pygame.KMOD_ALT)
        self.assertEqual((app.fullscreen, app.typing), (True, 0))
        game = make_game()
        app.start_game(game)
        app._update(0)
        press(app, pygame.K_F11)
        self.assertEqual((app.fullscreen, app.screen, app.game), (False, "playing", game))
        app._draw()

    def test_the_choice_is_remembered(self) -> None:
        """Whoever quits in fullscreen starts there the next time."""

        press(main.LongGrassApp(), pygame.K_F11)
        self.assertIs(json.loads(self.files()["options.json"])["fullscreen"], True)
        again = main.LongGrassApp()
        self.assertTrue(again.fullscreen)
        press(again, pygame.K_F11)
        self.assertFalse(main.LongGrassApp().fullscreen)

    def test_the_self_test_stays_in_a_window_and_writes_nothing(self) -> None:
        """A saved choice does not apply to it."""

        press(main.LongGrassApp(), pygame.K_F11)
        before = self.files()
        app = main.LongGrassApp(persist=False)
        self.assertFalse(app.fullscreen)
        press(app, pygame.K_F11)
        press(app, pygame.K_F11)
        self.assertEqual(self.files(), before)

    def test_a_refused_fullscreen_stays_in_the_window(self) -> None:
        """If the display cannot switch, the game carries on and logs why."""

        app = main.LongGrassApp()
        works = pygame.display.set_mode

        def refuse(size: tuple[int, int] = (0, 0), flags: int = 0) -> pygame.Surface:
            """Fail for fullscreen only."""

            if flags & pygame.FULLSCREEN:
                raise pygame.error("no fullscreen here")
            return works(size, flags)

        with mock.patch.object(pygame.display, "set_mode", refuse):
            press(app, pygame.K_F11)
        # Still in the window, the option says so too, and the reason is in the log.
        self.assertFalse(app.fullscreen)
        self.assertIs(main.load_options()["fullscreen"], False)
        self.assertIn("no fullscreen here", self.files()["error.log"])
        app._draw()


class DrawingTests(WindowTestCase):
    """In fullscreen the page is centred and sharp, and clicks land where they should."""

    def fullscreen_app(self) -> main.LongGrassApp:
        """Return an app that covers the pretend monitor."""

        app = main.LongGrassApp(persist=False)
        press(app, pygame.K_F11)
        return app

    def test_the_page_is_centred_and_as_large_as_fits(self) -> None:
        """On 1920x1080 the 1280x880 page becomes 1571x1080, with equal space left and right."""

        self.assertEqual(self.fullscreen_app().viewport, pygame.Rect(175, 0, 1571, 1080))
        # In a tall window the width is the limit.
        self.assertEqual(main._page_rect((1280, 1600)), pygame.Rect(0, 360, 1280, 880))

    def test_the_desk_reaches_the_edges_on_every_screen(self) -> None:
        """No black bars, and nothing left over from the last frame."""

        app = self.fullscreen_app()
        for screen in ("setup", "playing", "over"):
            if screen != "setup":
                app.start_game(make_game())
                app.screen = screen
            app.window.surface.fill((255, 0, 255))
            app._draw()
            with self.subTest(screen=screen):
                for corner in ((2, 2), (1917, 2)):
                    self.assertIn(app.window.surface.get_at(corner)[:3], (DESK, DESK_GRAIN))
                for corner in ((2, 1077), (1917, 1077)):
                    self.assertNotEqual(app.window.surface.get_at(corner)[:3], (255, 0, 255))

    def test_the_help_page_dims_the_whole_screen(self) -> None:
        """The veil reaches past the page."""

        app = self.fullscreen_app()
        app.helping = True
        app._draw()
        self.assertLess(sum(app.window.surface.get_at((2, 2))[:3]), sum(DESK) / 2)

    def test_clicks_and_the_mouse_use_page_coordinates(self) -> None:
        """A click on the real pixels of a button presses it, and a space is found under the real mouse."""

        app = self.fullscreen_app()
        before = app.seats[1].is_human
        click(app, ("human", 1))
        self.assertNotEqual(app.seats[1].is_human, before)
        scale = 1080 / 880
        for position in (1, 9, 16, 24):
            x, y = board_render.space_rect(position).center
            real = (175 + round(x * scale), round(y * scale))
            self.assertEqual(board_render.space_at(app._window_to_logical(real)), position)

    def test_everything_kept_for_one_size_is_made_anew(self) -> None:
        """The empty board is drawn once and kept, until the window's size changes."""

        app = main.LongGrassApp(persist=False)
        app.start_game(make_game())
        app._draw()
        kept = app.renderer
        app._draw()
        self.assertIs(app.renderer, kept)
        self.assertEqual(kept.base.get_size(), (SCREEN_WIDTH, SCREEN_HEIGHT))
        press(app, pygame.K_F11)
        app._draw()
        self.assertEqual(app.renderer.base.get_size(), self.SCREEN)


class WindowSizeTests(WindowTestCase):
    """The window fits the desktop, and gets real pixels on a scaled display."""

    def test_a_small_desktop_gets_a_smaller_window(self) -> None:
        """Everything stays visible beside the taskbar, in the same proportions."""

        width, height = main._window_size((1366, 728), (16, 39), 1.0)
        self.assertLessEqual((height, width), (728 - 39, 1366 - 16))
        self.assertAlmostEqual(width / height, SCREEN_WIDTH / SCREEN_HEIGHT, places=2)

    def test_a_scaled_display_gets_real_pixels(self) -> None:
        """At 150% the window covers the same area as at 100%, with 1.5 times the pixels."""

        plain = main._window_size((1280, 760), (16, 40), 1.0)
        sharp = main._window_size((1920, 1140), (24, 60), 1.5)
        self.assertEqual(sharp, (round(plain[0] * 1.5), round(plain[1] * 1.5)))

    def test_a_very_large_desktop_gets_a_window_twice_the_size(self) -> None:
        """Where two pages fit side by side and on top of each other, as on an unscaled 4K screen."""

        for desktop, chrome, scale, expected in (
            ((1920, 1040), (16, 39), 1.0, 1.0),
            ((2560, 1400), (16, 39), 1.0, 1.0),
            ((3840, 2120), (16, 39), 1.0, 2.0),
            ((3840, 2100), (24, 58), 1.5, 1.5),
        ):
            with self.subTest(desktop=desktop, scale=scale):
                self.assertEqual(main._window_scale(desktop, chrome, scale), expected)

    def test_windows_is_asked_for_the_scale_and_the_borders(self) -> None:
        """144 dots per inch is 150%. Other systems, and a Windows too old for the call, need no correction."""

        user32 = mock.Mock()
        user32.GetDpiForSystem.return_value = 144
        user32.GetSystemMetrics.side_effect = {32: 4, 33: 4, 92: 4, 4: 23}.__getitem__
        known, unknown = (mock.Mock(windll=mock.Mock(user32=api)) for api in (user32, object()))
        for platform, api, scale, chrome in (("win32", known, 1.5, (24, 47)), ("win32", unknown, 1.0, (0, 0)),
                                             ("linux", known, 1.0, (0, 0))):
            with self.subTest(platform=platform), mock.patch.object(main.sys, "platform", platform), \
                    mock.patch.object(main, "ctypes", api):
                self.assertEqual((DISPLAY_SCALE(), CHROME_SIZE()), (scale, chrome))

    def test_dpi_awareness_is_requested_before_pygame_starts(self) -> None:
        """SDL only reads the request while starting."""

        seen: list[str | None] = []

        def start_pygame() -> None:
            """Note what SDL would read at this moment."""

            seen.append(os.environ.get("SDL_WINDOWS_DPI_AWARENESS"))

        # Run the real ``main`` with a pretend pygame and a pretend app, so
        # that only the order of its first steps is left to look at.
        with mock.patch.dict(os.environ, {"LONG_GRASS_AUTOTEST": "1"}), \
                mock.patch.object(main.pygame, "init", start_pygame), \
                mock.patch.object(main, "LongGrassApp"), mock.patch.object(main.pygame, "quit"):
            os.environ.pop("SDL_WINDOWS_DPI_AWARENESS", None)
            main.main()
        self.assertEqual(seen, ["system"])


if __name__ == "__main__":
    unittest.main()
