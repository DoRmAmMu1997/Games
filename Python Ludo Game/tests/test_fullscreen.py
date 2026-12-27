"""Fullscreen checks for the Ludo window: switching, remembering, drawing and clicking.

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

import main
import ui
from canvas import ScaledFont
from game import LudoGame, LudoRules
from settings import SCREEN_HEIGHT, SCREEN_WIDTH

FONTS = ("dejavusans", "liberationsans", "freesans", "arial")
# Page scales to check: a small laptop window, normal size, and 1080p, 1440p and 4K fullscreen.
SCALES = (0.8, 1.0, 1.2, 1.6, 2.4)
MARGIN = 12  # pixels a label must leave inside its button


def make_game(total_players: int = 4) -> LudoGame:
    """Create a deterministic game with seat 0 human and the rest AI."""

    players = [(f"P{i + 1}", i == 0) for i in range(total_players)]
    return LudoGame(players, LudoRules(total_players=total_players), seed=5)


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
        self.save_dir = Path(folder.name) / "Ludo"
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

    def key(self, app: main.LudoApp, key: int, mod: int = 0) -> None:
        """Press a key."""

        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=key, mod=mod, unicode=""))

    def button(self, app: main.LudoApp, key: str) -> ui.Button:
        """Return the current screen's button with this key."""

        return next(button for button in app._buttons_for_screen() if button.key == key)


class SwitchingTests(FullscreenTestCase):
    """F11, Alt+Enter and the setup button switch between the window and the whole screen."""

    def test_every_way_in_and_out(self) -> None:
        """F11, Alt+Enter and the setup button each toggle, and the label follows."""

        app = main.LudoApp()
        self.assertFalse(app.fullscreen)
        self.assertEqual(self.button(app, "toggle_fullscreen").text, "Fullscreen: Off")
        self.key(app, pygame.K_F11)
        self.assertTrue(app.fullscreen)
        self.assertEqual(self.modes[-1], ((0, 0), pygame.FULLSCREEN))
        self.assertEqual(self.button(app, "toggle_fullscreen").text, "Fullscreen: On")
        self.key(app, pygame.K_RETURN, pygame.KMOD_ALT)
        self.assertFalse(app.fullscreen)
        self.assertEqual(self.modes[-1][1], 0)
        app._handle_click(self.button(app, "toggle_fullscreen").rect.center)
        self.assertTrue(app.fullscreen)

    def test_the_keys_work_during_a_game_and_while_typing_a_name(self) -> None:
        """The switch disturbs neither the game nor a focused name field."""

        app = main.LudoApp()
        app.active_field = 0
        self.key(app, pygame.K_RETURN, pygame.KMOD_ALT)
        # Enter alone would have moved on to the next name.
        self.assertEqual((app.fullscreen, app.active_field), (True, 0))
        game = make_game()
        app.start_game(game)
        self.key(app, pygame.K_F11)
        self.assertEqual((app.fullscreen, app.screen, app.game), (False, "playing", game))

    def test_the_choice_is_remembered(self) -> None:
        """Quitting in fullscreen starts the next session in fullscreen, and the counters survive."""

        self.save_dir.mkdir(parents=True)
        (self.save_dir / "stats.json").write_text(json.dumps({"games": 7}), encoding="utf-8")
        app = main.LudoApp()
        self.key(app, pygame.K_F11)
        self.assertTrue(main.LudoApp().fullscreen)
        self.assertEqual(main.load_stats()["games"], 7)
        self.key(app, pygame.K_F11)
        self.assertFalse(main.LudoApp().fullscreen)

    def test_only_a_real_true_starts_in_fullscreen(self) -> None:
        """A damaged setting can never take over the screen."""

        self.save_dir.mkdir(parents=True)
        for text, expected in (("true", True), ("false", False), ('"yes"', False), ("1", False), ("null", False)):
            (self.save_dir / "stats.json").write_text(f'{{"fullscreen": {text}}}', encoding="utf-8")
            with self.subTest(saved=text):
                self.assertIs(main.load_stats()["fullscreen"], expected)

    def test_a_non_persisting_app_starts_in_a_window_and_never_writes(self) -> None:
        """The autotest ignores a saved fullscreen choice, and toggling there is not saved."""

        self.key(main.LudoApp(), pygame.K_F11)
        before = self.files()
        app = main.LudoApp(persist=False)
        self.assertFalse(app.fullscreen)
        self.key(app, pygame.K_F11)
        self.key(app, pygame.K_F11)
        self.assertEqual(self.files(), before)

    def test_a_refused_fullscreen_stays_in_the_window(self) -> None:
        """If the display cannot switch, the game carries on in its window and logs why."""

        app = main.LudoApp()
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
        self.assertIs(main.load_stats()["fullscreen"], False)
        self.assertIn("no fullscreen here", self.files()["error.log"])
        app._draw()


class DrawingTests(FullscreenTestCase):
    """In fullscreen the page is centred and sharp, and clicks land where they should."""

    def test_the_page_is_centred_and_as_large_as_fits(self) -> None:
        """On 1920x1080 the 1280x900 page becomes 1536x1080, with equal space left and right."""

        app = main.LudoApp()
        self.key(app, pygame.K_F11)
        # 1080 / 900 = 1.2, so the page is 1280 x 1.2 = 1536 wide. That leaves
        # 1920 - 1536 = 384 pixels, half on each side.
        self.assertEqual(app.viewport, pygame.Rect(192, 0, 1536, 1080))
        # In a tall window the width is the limit, and the space goes above and
        # below.
        self.assertEqual(main._page_rect((1280, 1600)), pygame.Rect(0, 350, 1280, 900))

    def test_the_wallpaper_fills_the_sides_on_every_screen(self) -> None:
        """No black bars: setup, play and game over all paint right up to the screen's edges."""

        app = main.LudoApp(persist=False)
        self.key(app, pygame.K_F11)
        finished = make_game()
        finished.winner = 0
        for screen in ("setup", "playing", "over"):
            if screen != "setup":
                app.start_game(finished)
                app.screen = screen
            app.window.surface.fill((0, 0, 0))
            app._draw()
            with self.subTest(screen=screen):
                for corner in ((2, 2), (1917, 2), (2, 1077), (1917, 1077)):
                    self.assertGreater(app.window.surface.get_at(corner)[2], 60, corner)  # blue, not black

    def test_clicks_land_on_the_right_button_in_fullscreen(self) -> None:
        """A click on the real pixels of the "+" button adds a player."""

        app = main.LudoApp(persist=False)
        self.key(app, pygame.K_F11)
        page_x, page_y = self.button(app, "total_players_next").rect.center
        # From page to screen: times 1.2, then 192 pixels to the right (see
        # the first test).
        real = (192 + round(page_x * 1.2), round(page_y * 1.2))
        app._handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=real))
        self.assertEqual(app.total_players, 5)

    def test_the_kept_board_follows_the_display_and_the_game(self) -> None:
        """The empty board is drawn once and kept, until the screen size or the board changes."""

        app = main.LudoApp(persist=False)
        app.start_game(make_game(4))
        app._draw()
        kept = app.backdrop
        assert kept is not None
        app._draw()
        self.assertIs(app.backdrop, kept)
        self.key(app, pygame.K_F11)
        app._draw()
        assert app.backdrop is not None
        self.assertEqual(app.backdrop.get_size(), self.SCREEN)
        four_players = app.backdrop
        app.start_game(make_game(6))
        app._draw()
        self.assertIsNot(app.backdrop, four_players)

    def test_the_kept_board_draws_the_same_picture(self) -> None:
        """Copying the kept board gives exactly the frame that drawing everything gives."""

        for total_players in (4, 5, 6):
            app = main.LudoApp(persist=False)
            app.start_game(make_game(total_players))
            app._draw()  # draws the board and keeps it
            first = pygame.image.tobytes(app.window.surface, "RGB")
            app._draw()  # copies the kept one
            with self.subTest(total_players=total_players):
                self.assertEqual(pygame.image.tobytes(app.window.surface, "RGB"), first)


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

        with mock.patch.dict(os.environ, {"LUDO_AUTOTEST": "1"}), \
                mock.patch.object(main.pygame, "init", start_pygame), \
                mock.patch.object(main.audio, "init_mixer"), mock.patch.object(main.audio, "reserve_channels"), \
                mock.patch.object(main, "LudoApp"), mock.patch.object(main.pygame, "quit"):
            os.environ.pop("SDL_WINDOWS_DPI_AWARENESS", None)
            main.main()
        self.assertEqual(seen, ["system"])


class ScaledTextTests(FullscreenTestCase):
    """Labels fit their buttons at every page scale and under every font."""

    def font_sets(self) -> Iterator[tuple[str, dict[str, ScaledFont]]]:
        """Yield the app's font set for every system font in ``FONTS`` at every page scale."""

        real = pygame.font.SysFont
        for name in FONTS:
            for scale in SCALES:
                with mock.patch.object(pygame.font, "SysFont",
                                       lambda _n, size, bold=False, name=name: real(name, size, bold=bold)):
                    yield f"{name} x{scale}", ui.make_fonts(scale)

    def test_every_button_label_fits(self) -> None:
        """Setup, play and game-over labels leave a clear margin inside their buttons."""

        app = main.LudoApp(persist=False)
        buttons = [button for button in app.setup_buttons() if button.text not in ui.STEPPER_SYMBOLS]
        app.start_game(make_game())
        assert app.game is not None
        buttons += app._buttons_for_screen()
        app.screen = "over"
        buttons += app._buttons_for_screen()
        for name, fonts in self.font_sets():
            for button in buttons:
                # "Off" is the wider of the two toggle states.
                text = button.text.replace(": On", ": Off")
                with self.subTest(fonts=name, button=text):
                    self.assertLessEqual(fonts["button"].size(text)[0], button.rect.width - MARGIN)
                    self.assertLessEqual(fonts["button"].get_height(), button.rect.height)

    def test_the_turn_prompt_never_loses_a_line(self) -> None:
        """``draw_wrapped`` drops lines that do not fit, so every prompt must fit its box."""

        app = main.LudoApp(persist=False)
        app.start_game(make_game())
        assert app.game is not None
        prompts = [app._turn_prompt()]
        app.game.awaiting = "choose_move"
        prompts.append(app._turn_prompt())
        app.game.current = 1
        prompts.append(app._turn_prompt())
        self.assertEqual(len(set(prompts)), 3)
        for name, fonts in self.font_sets():
            line = fonts["small"].get_height() + main.PLAY_PROMPT_LINE_GAP
            for prompt in prompts:
                with self.subTest(fonts=name, prompt=prompt):
                    count = len(ui.wrap_lines(fonts["small"], prompt, main.PLAY_PROMPT_RECT.width))
                    self.assertLessEqual(count * line - main.PLAY_PROMPT_LINE_GAP, main.PLAY_PROMPT_RECT.height)

    def test_a_roster_chip_holds_its_two_lines(self) -> None:
        """The name and the counters fit one chip, whatever the scale rounds their heights to."""

        for name, fonts in self.font_sets():
            block = fonts["small"].get_height() + main.PLAY_ROSTER_LINE_GAP + fonts["tiny"].get_height()
            with self.subTest(fonts=name):
                self.assertLessEqual(block, main.PLAY_ROSTER_CHIP_HEIGHT - 4)

    def test_the_fullscreen_button_has_room_of_its_own(self) -> None:
        """It sits on the wallpaper, clear of the board previews' captions and of the setup panel."""

        app = main.LudoApp(persist=False)
        rect = self.button(app, "toggle_fullscreen").rect
        self.assertTrue(pygame.Rect(0, 0, SCREEN_WIDTH, SCREEN_HEIGHT).contains(rect))
        self.assertFalse(rect.colliderect(main.SETUP_PANEL_RECT))
        for name, fonts in self.font_sets():
            captions = main.PREVIEW_CENTERS[0][1] + main.PREVIEW_SIZE // 2 + 18 + fonts["small"].get_height() // 2
            with self.subTest(fonts=name):
                self.assertGreater(rect.top, captions + MARGIN)


if __name__ == "__main__":
    unittest.main()
