"""Fullscreen checks for the Monopoly window: switching, remembering, drawing and clicking.

The dummy video driver has no real monitor, so these tests pretend there is a
1920x1080 one. Every save path points into a throwaway temp folder.
"""

from __future__ import annotations

import json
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

import board_data
import board_render
import main
import ui
from canvas import ScaledFont
from game import MonopolyGame
from settings import BG, INK, PANEL_BG, SCREEN_HEIGHT, SCREEN_WIDTH

FONTS = ("dejavusans", "liberationsans", "freesans", "arial")
# Page scales to check: a small laptop window, normal size, and 1080p, 1440p and 4K fullscreen.
SCALES = (0.8, 1.0, 1.2, 1.6, 2.4)


def make_game() -> MonopolyGame:
    """Create a deterministic game with seat 0 human and the rest AI."""

    return MonopolyGame([(f"P{seat + 1}", seat == 0) for seat in range(4)], seed=5)


class FullscreenTestCase(unittest.TestCase):
    """Shared set-up: temporary saves and a pretend 1920x1080 monitor."""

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
        """Redirect the save files and record every request for a window."""

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.save_dir = Path(folder.name) / "Monopoly"
        real_set_mode = pygame.display.set_mode
        self.modes: list[tuple[tuple[int, int], int]] = []

        def set_mode(size: tuple[int, int] = (0, 0), flags: int = 0) -> pygame.Surface:
            """Record the request; a (0, 0) fullscreen request opens the whole pretend monitor."""

            self.modes.append((size, flags))
            return real_set_mode(self.SCREEN if flags & pygame.FULLSCREEN else size)

        for owner, name, value in (
            (main, "SAVE_DIR", self.save_dir),
            (main, "SAVEGAME_PATH", self.save_dir / "savegame.json"),
            (main, "STATS_PATH", self.save_dir / "stats.json"),
            (main, "OPTIONS_PATH", self.save_dir / "options.json"),
            (pygame.display, "set_mode", set_mode),
        ):
            patcher = mock.patch.object(owner, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def files(self) -> dict[str, str]:
        """Return the name and contents of every saved file."""

        if not self.save_dir.exists():
            return {}
        return {path.name: path.read_text(encoding="utf-8") for path in self.save_dir.iterdir()}

    def key(self, app: main.MonopolyApp, key: int, mod: int = 0) -> None:
        """Press a key."""

        app._handle_keydown(pygame.event.Event(pygame.KEYDOWN, key=key, mod=mod, unicode=""))

    def button(self, app: main.MonopolyApp, key: str) -> ui.Button:
        """Return the current screen's button with this key."""

        return next(button for button in app._build_buttons() if button.key == key)


class SwitchingTests(FullscreenTestCase):
    """F11, Alt+Enter and the setup button switch between the window and the whole screen."""

    def test_every_way_in_and_out(self) -> None:
        """F11, Alt+Enter and the setup button each toggle, and the label follows."""

        app = main.MonopolyApp()
        self.assertFalse(app.fullscreen)
        self.assertEqual(self.button(app, "toggle_fullscreen").label, "Fullscreen: Off")
        self.key(app, pygame.K_F11)
        self.assertTrue(app.fullscreen)
        self.assertEqual(self.modes[-1], ((0, 0), pygame.FULLSCREEN))
        self.assertEqual(self.button(app, "toggle_fullscreen").label, "Fullscreen: On")
        self.key(app, pygame.K_RETURN, pygame.KMOD_ALT)
        self.assertFalse(app.fullscreen)
        self.assertEqual(self.modes[-1][1], 0)
        app._draw()  # builds the buttons that a click is tested against
        app._handle_click(self.button(app, "toggle_fullscreen").rect.center)
        self.assertTrue(app.fullscreen)

    def test_the_keys_work_during_a_game_and_while_typing_a_name(self) -> None:
        """The switch disturbs neither the game nor a focused name field."""

        app = main.MonopolyApp()
        app.active_field = 0
        self.key(app, pygame.K_RETURN, pygame.KMOD_ALT)
        # Enter alone would have left the name field.
        self.assertEqual((app.fullscreen, app.active_field), (True, 0))
        game = make_game()
        app.start_game(game)
        self.key(app, pygame.K_F11)
        self.assertEqual((app.fullscreen, app.screen, app.game), (False, "playing", game))

    def test_the_choice_is_remembered_beside_the_sound_setting(self) -> None:
        """Quitting in fullscreen starts the next session in fullscreen, and sound keeps its setting."""

        app = main.MonopolyApp()
        app._toggle_sound()
        self.key(app, pygame.K_F11)
        self.assertEqual(json.loads(self.files()["options.json"]), {"sound": False, "fullscreen": True})
        again = main.MonopolyApp()
        self.assertEqual((again.fullscreen, again.sound_on), (True, False))
        self.key(again, pygame.K_F11)
        self.assertFalse(main.MonopolyApp().fullscreen)

    def test_only_a_real_true_starts_in_fullscreen(self) -> None:
        """A damaged setting can never take over the screen."""

        self.save_dir.mkdir(parents=True)
        for text, expected in (("true", True), ("false", False), ('"yes"', False), ("1", False), ("null", False)):
            (self.save_dir / "options.json").write_text(f'{{"fullscreen": {text}}}', encoding="utf-8")
            with self.subTest(saved=text):
                self.assertIs(main.load_options()["fullscreen"], expected)

    def test_a_non_persisting_app_starts_in_a_window_and_never_writes(self) -> None:
        """The autotest ignores a saved fullscreen choice, and toggling there is not saved."""

        self.key(main.MonopolyApp(), pygame.K_F11)
        before = self.files()
        app = main.MonopolyApp(persist=False)
        self.assertFalse(app.fullscreen)
        self.key(app, pygame.K_F11)
        self.key(app, pygame.K_F11)
        self.assertEqual(self.files(), before)

    def test_a_refused_fullscreen_stays_in_the_window(self) -> None:
        """If the display cannot switch, the game carries on in its window and logs why."""

        app = main.MonopolyApp()
        # Keep the working version, so that opening a plain window still
        # succeeds.
        works = pygame.display.set_mode

        def refuse(size: tuple[int, int] = (0, 0), flags: int = 0) -> pygame.Surface:
            """Fail for fullscreen only."""

            if flags & pygame.FULLSCREEN:
                raise pygame.error("no fullscreen here")
            return works(size, flags)

        with mock.patch.object(pygame.display, "set_mode", refuse):
            self.key(app, pygame.K_F11)
        self.assertFalse(app.fullscreen)
        self.assertIs(main.load_options()["fullscreen"], False)
        self.assertIn("no fullscreen here", self.files()["error.log"])
        app._draw()


class DrawingTests(FullscreenTestCase):
    """In fullscreen the page is centred and sharp, and clicks land where they should."""

    def fullscreen_app(self) -> main.MonopolyApp:
        """Return a non-persisting app that covers the pretend monitor."""

        app = main.MonopolyApp(persist=False)
        self.key(app, pygame.K_F11)
        return app

    def real(self, app: main.MonopolyApp, point: tuple[int, int]) -> tuple[int, int]:
        """Return the real pixel of a page point on the 1920x1080 monitor."""

        # 1080 / 880 is a little over 1.227, so the page is 1571 pixels wide
        # and starts 175 pixels from the left.
        return 175 + round(point[0] * 1080 / 880), round(point[1] * 1080 / 880)

    def test_the_page_is_centred_and_as_large_as_fits(self) -> None:
        """On 1920x1080 the 1280x880 page becomes 1571x1080, with equal space left and right."""

        app = self.fullscreen_app()
        # 1920 - 1571 = 349 spare pixels: 175 on the left and 174 on the right.
        self.assertEqual(app.viewport, pygame.Rect(175, 0, 1571, 1080))
        # In a tall window the width is the limit, and the space goes above and
        # below.
        self.assertEqual(main._page_rect((1280, 1600)), pygame.Rect(0, 360, 1280, 880))

    def test_the_sides_are_painted_on_every_screen(self) -> None:
        """No black bars and nothing left over from the last frame beside the page."""

        app = self.fullscreen_app()
        game = make_game()
        game.winner = 0
        for screen in ("setup", "playing", "over"):
            if screen != "setup":
                app.start_game(game)
                app.screen = screen
            app.window.surface.fill((255, 0, 255))
            app._draw()
            with self.subTest(screen=screen):
                for corner in ((2, 2), (2, 1077)):
                    self.assertEqual(app.window.surface.get_at(corner)[:3], BG)
                # Beside the play screen's panel, the panel's colour carries on
                # to the edge of the screen.
                right = PANEL_BG if screen == "playing" else BG
                for corner in ((1917, 2), (1917, 1077)):
                    self.assertEqual(app.window.surface.get_at(corner)[:3], right)

    def test_a_dialog_dims_the_whole_screen(self) -> None:
        """The dark veil behind a dialog reaches past the page to the screen's edges."""

        app = self.fullscreen_app()
        app._draw()
        app.confirm_new_game = True
        app._draw()
        red, green, blue = app.window.surface.get_at((2, 2))[:3]
        self.assertLess(red + green + blue, sum(BG) / 2)

    def test_clicks_land_on_the_right_button_in_fullscreen(self) -> None:
        """A click on the real pixels of the "+" button adds a human player."""

        app = self.fullscreen_app()
        app._draw()
        where = self.real(app, self.button(app, "humans_up").rect.center)
        app._handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=where))
        self.assertEqual(app.human_count, 2)

    def test_the_mouse_is_read_in_page_coordinates(self) -> None:
        """Hovering a tile in fullscreen finds that tile, not the one at the same real pixel."""

        app = self.fullscreen_app()
        for position in (1, 10, 25, 39):
            real = self.real(app, board_render.space_rect(position).center)
            with self.subTest(position=position), mock.patch.object(pygame.mouse, "get_pos", return_value=real):
                self.assertEqual(app._hovered_board_space(app._logical_mouse_pos()), position)

    def test_the_wheel_scrolls_the_trade_side_under_the_cursor(self) -> None:
        """The wheel looks at the page position too, so it scrolls the side the player points at."""

        app = self.fullscreen_app()
        game = make_game()
        app.start_game(game)
        app._open_trade()
        panel = ui.trade_layout(game, app.trade)["panel"]
        real = self.real(app, (panel.right - 60, panel.centery))
        with mock.patch.object(pygame.mouse, "get_pos", return_value=real), \
                mock.patch.object(app, "_scroll_trade") as scroll:
            app._handle_event(pygame.event.Event(pygame.MOUSEWHEEL, y=-1))
        (point, step), _ = scroll.call_args
        self.assertAlmostEqual(point[0], panel.right - 60, delta=1)
        self.assertEqual(step, -1)

    def test_the_kept_board_is_redrawn_at_the_new_size(self) -> None:
        """The empty board is drawn once and kept, until the screen size changes."""

        app = main.MonopolyApp(persist=False)
        app.start_game(make_game())
        app._draw()
        assert app.renderer is not None
        kept = app.renderer._base
        assert kept is not None
        app._draw()
        self.assertIs(app.renderer._base, kept)
        self.key(app, pygame.K_F11)
        app._draw()
        assert app.renderer._base is not None
        # The board is 840 page pixels square, times 1080 / 880.
        self.assertEqual(app.renderer._base.get_size(), (1031, 1031))
        # Its outline is where the page says it is: the left edge of GO.
        x, y = self.real(app, board_render.space_rect(0).midleft)
        self.assertEqual(app.window.surface.get_at((x + 1, y))[:3], INK)


class DisplayScaleTests(FullscreenTestCase):
    """On a scaled Windows display (125%, 150%) the window gets real pixels instead of a blurry enlargement."""

    def test_a_scaled_windows_display_gets_real_pixels(self) -> None:
        """At 150% the window covers the same area as before but has 1.5 times the pixels."""

        # The same desktop described twice: at 100%, and at 150%, where every
        # length is half as large again in real pixels.
        plain = main._window_size((1280, 760), (16, 40), 1.0)
        sharp = main._window_size((1920, 1140), (24, 60), 1.5)
        self.assertEqual(plain, main._fit_window_size((1280, 760), (16, 40)))
        self.assertEqual(sharp, (round(plain[0] * 1.5), round(plain[1] * 1.5)))
        self.assertEqual(main._window_size((3840, 2100), (32, 80), 2.0), (2 * SCREEN_WIDTH, 2 * SCREEN_HEIGHT))
        self.assertEqual(main._display_scale(), 1.0)  # not Windows: nothing to correct

    def test_a_very_large_desktop_gets_a_window_twice_the_size(self) -> None:
        """Where two whole pages fit side by side and on top of each other, the window is doubled.

        A 1280x880 window looks lost on a 4K screen that is not scaled.
        """

        for desktop, chrome, scale, expected in (
            ((1920, 1040), (16, 39), 1.0, 1.0),
            ((2560, 1400), (16, 39), 1.0, 1.0),  # wide enough for two, but not tall enough
            ((3840, 2120), (16, 39), 1.0, 2.0),
            ((3840, 2100), (24, 58), 1.5, 1.5),  # 2560x1400 in the display's enlarged units
            ((1366, 728), (16, 39), 1.0, 1.0),
        ):
            with self.subTest(desktop=desktop, scale=scale):
                self.assertEqual(main._window_scale(desktop, chrome, scale), expected)

    def test_the_window_opens_at_that_size(self) -> None:
        """The app really uses it, and the page fills the larger window."""

        with mock.patch.object(main, "_desktop_work_area_size", return_value=(3840, 2120)):
            app = main.MonopolyApp(persist=False)
        self.assertEqual(self.modes[-1], ((2 * SCREEN_WIDTH, 2 * SCREEN_HEIGHT), 0))
        self.assertEqual(app.window.scale, 2.0)

    def test_the_display_scale_is_read_from_windows(self) -> None:
        """144 dots per inch is 150%; a Windows too old for the call counts as 100%."""

        user32 = mock.Mock()
        user32.GetDpiForSystem.return_value = 144
        with mock.patch.object(main.sys, "platform", "win32"):
            with mock.patch.object(main, "ctypes", mock.Mock(windll=mock.Mock(user32=user32))):
                self.assertEqual(main._display_scale(), 1.5)
            with mock.patch.object(main, "ctypes", mock.Mock(windll=mock.Mock(user32=object()))):
                self.assertEqual(main._display_scale(), 1.0)

    def test_dpi_awareness_is_requested_before_pygame_starts(self) -> None:
        """SDL only reads the request while starting, so it must be in place by then."""

        seen: list[str | None] = []

        def start_pygame() -> None:
            """Note what SDL would read at this moment."""

            seen.append(os.environ.get("SDL_WINDOWS_DPI_AWARENESS"))

        with mock.patch.dict(os.environ, {"MONOPOLY_AUTOTEST": "1"}), \
                mock.patch.object(main.pygame, "init", start_pygame), \
                mock.patch.object(main.audio, "init_mixer"), mock.patch.object(main.audio, "reserve_channels"), \
                mock.patch.object(main, "MonopolyApp"), mock.patch.object(main.pygame, "quit"):
            os.environ.pop("SDL_WINDOWS_DPI_AWARENESS", None)
            main.main()
        self.assertEqual(seen, ["system"])


class ScaledTextTests(FullscreenTestCase):
    """Text fits its place at every page scale and under every font."""

    def font_sets(self) -> Iterator[tuple[str, dict[str, ScaledFont]]]:
        """Yield the app's font set for every system font in ``FONTS`` at every page scale."""

        real = pygame.font.SysFont
        for name in FONTS:
            for scale in SCALES:
                with mock.patch.object(pygame.font, "SysFont",
                                       lambda _n, size, bold=False, name=name: real(name, size, bold=bold)):
                    yield f"{name} x{scale}", ui.make_fonts(scale)

    def test_setup_button_labels_are_never_cut(self) -> None:
        """Every setup label is shown in full, the new Fullscreen toggle included."""

        for name, fonts in self.font_sets():
            for button in ui.setup_buttons(has_save=True, sound_on=False, fullscreen=False):
                with self.subTest(fonts=name, button=button.label):
                    self.assertEqual(button.fitted_label(fonts)[0], button.label)

    def test_every_tile_label_fits_its_tile(self) -> None:
        """All names of all boards stay inside their tiles, whatever the scale rounds the letters to."""

        for name, fonts in self.font_sets():
            for theme in board_data.THEME_ORDER:
                for space in board_data.build_board(theme):
                    font, lines = board_render.tile_label(fonts, space)
                    width, depth = board_render.label_room(space.position)
                    with self.subTest(fonts=name, theme=theme, space=space.name):
                        self.assertLessEqual(max(font.size(line)[0] for line in lines), width)
                        self.assertLessEqual(len(lines) * board_render.label_pitch(font), depth + 1)

    def test_the_fullscreen_button_has_room_of_its_own(self) -> None:
        """It sits under Sound, clear of every other control, the titles and the info panel."""

        buttons = ui.setup_buttons(has_save=True)
        rect = next(button.rect for button in buttons if button.key == "toggle_fullscreen")
        others = [button.rect for button in buttons if button.key != "toggle_fullscreen"]
        others += [ui.setup_name_field_rect(index) for index in range(4)] + [pygame.Rect(470, 205, 720, 410)]
        self.assertTrue(pygame.Rect(0, 0, SCREEN_WIDTH, SCREEN_HEIGHT).contains(rect))
        for other in others:
            self.assertFalse(rect.inflate(8, 8).colliderect(other), other)
        for name, fonts in self.font_sets():
            subtitle = fonts["small"].size("Four players. Choose how many are human -- the rest are AI.")[0]
            with self.subTest(fonts=name):
                self.assertGreater(rect.left, SCREEN_WIDTH // 2 + subtitle // 2 + 8)


if __name__ == "__main__":
    unittest.main()
