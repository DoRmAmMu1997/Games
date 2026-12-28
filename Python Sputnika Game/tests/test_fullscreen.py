"""Fullscreen checks for Orbital Orchard: switching, remembering, the sky beside the page, and clicking.

The dummy video driver has no real monitor, so these tests pretend there is a
1920x1080 one. Saves go to a throwaway temp folder.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import pygame

import game as game_module
import main
import rules
import ui
from assets import AssetLibrary, spare_areas
from game import OrbitalOrchardGame
from settings import SCREEN_HEIGHT, SCREEN_WIDTH


class FullscreenTestCase(unittest.TestCase):
    """Shared set-up: temporary saves and a pretend 1920x1080 monitor."""

    SCREEN = (1920, 1080)

    @classmethod
    def setUpClass(cls) -> None:
        """Start pygame once for the class."""

        pygame.init()

    def setUp(self) -> None:
        """Redirect the save file, record every request for a window, and keep the music quiet."""

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.save_dir = Path(folder.name) / "Orbital Orchard"
        real_set_mode = pygame.display.set_mode
        self.modes: list[tuple[tuple[int, int], int]] = []

        def set_mode(size: tuple[int, int] = (0, 0), flags: int = 0) -> pygame.Surface:
            """Record the request; a (0, 0) fullscreen request opens the whole pretend monitor."""

            self.modes.append((size, flags))
            return real_set_mode(self.SCREEN if flags & pygame.FULLSCREEN else size)

        for owner, name, value in (
            (game_module, "SAVE_DATA_DIR", self.save_dir),
            (game_module, "SAVE_DATA_PATH", self.save_dir / "save_data.json"),
            (game_module, "MusicPlayer", mock.Mock()),
            (pygame.display, "set_mode", set_mode),
        ):
            patcher = mock.patch.object(owner, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def saved(self) -> dict:
        """Return the contents of the save file."""

        return json.loads((self.save_dir / "save_data.json").read_text(encoding="utf-8"))

    def fullscreen_game(self) -> OrbitalOrchardGame:
        """Return a non-persisting game that covers the pretend monitor."""

        game = OrbitalOrchardGame(persist=False)
        game._handle_keydown(pygame.K_F11)
        return game


class SwitchingTests(FullscreenTestCase):
    """F11, Alt+Enter and the menu button switch between the window and the whole screen."""

    def test_every_way_in_and_out(self) -> None:
        """F11, Alt+Enter and the menu button each toggle, and the button's label follows."""

        game = OrbitalOrchardGame()
        self.assertFalse(game.fullscreen)
        game._handle_keydown(pygame.K_F11)
        self.assertTrue(game.fullscreen)
        self.assertEqual(self.modes[-1], ((0, 0), pygame.FULLSCREEN))
        game._draw()
        self.assertEqual(game.fullscreen_button.label, "Fullscreen: On")
        game._handle_keydown(pygame.K_RETURN, pygame.KMOD_ALT)
        self.assertFalse(game.fullscreen)
        self.assertEqual(game.scene, "menu")  # Enter alone would have started a run
        game._draw()
        self.assertEqual(game.fullscreen_button.label, "Fullscreen: Off")
        self.assertTrue(game._handle_click(game.fullscreen_button.rect.center))
        self.assertTrue(game.fullscreen)

    def test_switching_does_not_disturb_a_run(self) -> None:
        """Alt+Enter mid-run launches nothing, and F11 leaves the bodies and the scene alone."""

        game = OrbitalOrchardGame(persist=False)
        game.start_round()
        game.drop_current_body()
        bodies = list(game.bodies)
        game.drop_timer = 0.0
        game._handle_keydown(pygame.K_RETURN, pygame.KMOD_ALT)
        game._handle_keydown(pygame.K_F11)
        self.assertEqual((game.scene, game.bodies), ("playing", bodies))

    def test_leaving_fullscreen_restores_the_window_the_player_had(self) -> None:
        """A window the player resized comes back at that size, still resizable."""

        game = OrbitalOrchardGame(persist=False)
        game.window = pygame.display.set_mode((700, 900), pygame.RESIZABLE)
        with mock.patch.object(pygame.display, "get_surface", return_value=game.window):
            pygame.event.post(pygame.event.Event(pygame.VIDEORESIZE, size=(700, 900), w=700, h=900))
            game._handle_events()
        game._handle_keydown(pygame.K_F11)
        game._handle_keydown(pygame.K_F11)
        self.assertEqual(self.modes[-1], ((700, 900), pygame.RESIZABLE))
        self.assertEqual(game.window.get_size(), (700, 900))

    def test_a_resize_event_cannot_end_fullscreen(self) -> None:
        """Switching makes the system send resize events of its own; they must not open a window."""

        game = self.fullscreen_game()
        requests = len(self.modes)
        pygame.event.post(pygame.event.Event(pygame.VIDEORESIZE, size=(640, 800), w=640, h=800))
        game._handle_events()
        self.assertTrue(game.fullscreen)
        self.assertEqual(len(self.modes), requests)
        self.assertEqual(game.window.get_size(), self.SCREEN)

    def test_the_choice_is_remembered(self) -> None:
        """Quitting in fullscreen starts the next session in fullscreen."""

        game = OrbitalOrchardGame()
        game._handle_keydown(pygame.K_F11)
        self.assertIs(self.saved()["fullscreen"], True)
        self.assertTrue(OrbitalOrchardGame().fullscreen)
        game._handle_keydown(pygame.K_F11)
        self.assertFalse(OrbitalOrchardGame().fullscreen)

    def test_only_a_real_true_starts_in_fullscreen(self) -> None:
        """A damaged setting can never take over the screen."""

        for value, expected in ((True, True), (False, False), ("yes", False), (1, False), (None, False)):
            with self.subTest(saved=value):
                self.assertIs(rules.sanitize_progress({"fullscreen": value})["fullscreen"], expected)

    def test_a_non_persisting_game_starts_in_a_window_and_never_writes(self) -> None:
        """The smoke test ignores a saved fullscreen choice, and toggling there is not saved."""

        OrbitalOrchardGame()._handle_keydown(pygame.K_F11)
        before = (self.save_dir / "save_data.json").read_bytes()
        game = OrbitalOrchardGame(persist=False)
        self.assertFalse(game.fullscreen)
        game._handle_keydown(pygame.K_F11)
        game._handle_keydown(pygame.K_F11)
        self.assertEqual((self.save_dir / "save_data.json").read_bytes(), before)

    def test_a_refused_fullscreen_stays_in_the_window(self) -> None:
        """If the display cannot switch, the game carries on in its window and logs why."""

        game = OrbitalOrchardGame()
        # Keep the working version, so that opening a plain window still
        # succeeds.
        works = pygame.display.set_mode

        def refuse(size: tuple[int, int] = (0, 0), flags: int = 0) -> pygame.Surface:
            """Fail for fullscreen only."""

            if flags & pygame.FULLSCREEN:
                raise pygame.error("no fullscreen here")
            return works(size, flags)

        with mock.patch.object(pygame.display, "set_mode", refuse):
            game._handle_keydown(pygame.K_F11)
        self.assertFalse(game.fullscreen)
        self.assertIs(self.saved()["fullscreen"], False)
        self.assertIn("no fullscreen here", (self.save_dir / "error.log").read_text(encoding="utf-8"))
        game._draw()


class MenuButtonTests(FullscreenTestCase):
    """The menu row: Fullscreen, Sound and Quit, side by side under the modal."""

    def test_quit_ends_the_game_from_the_menu(self) -> None:
        """Without a title bar the menu needs its own way out."""

        game = self.fullscreen_game()
        self.assertTrue(game._handle_click(game.quit_button.rect.center))
        self.assertFalse(game.running)

    def test_the_new_buttons_only_work_on_the_menu(self) -> None:
        """During a run a click at the same place launches a body instead of quitting."""

        game = OrbitalOrchardGame(persist=False)
        game.start_round()
        for button in (game.quit_button, game.fullscreen_button):
            self.assertFalse(game._handle_click(button.rect.center))
        self.assertTrue(game.running)
        self.assertFalse(game.fullscreen)

    def test_the_row_is_even_and_its_labels_fit(self) -> None:
        """Equal gaps, one line, labels with room to spare, and hints on the canvas."""

        assets = AssetLibrary()
        row = [ui.FULLSCREEN_BUTTON_MENU, ui.SOUND_BUTTON_MENU, ui.QUIT_BUTTON_MENU]
        self.assertEqual(len({rect.y for rect in row}), 1)
        self.assertEqual(row[1].left - row[0].right, row[2].left - row[1].right)
        # Each button glows 14 px outside its rectangle.
        self.assertGreaterEqual(row[1].left - row[0].right, 2 * 14)
        page = pygame.Rect(0, 0, SCREEN_WIDTH, SCREEN_HEIGHT)
        for rect, labels in zip(row, (("Fullscreen: On", "Fullscreen: Off"), ("Sound: Off",), ("Quit",)), strict=True):
            self.assertTrue(page.contains(rect.inflate(28, 28)))
            for label in labels:
                with self.subTest(label=label):
                    self.assertLessEqual(assets.ui_font.size(label)[0] + 24, rect.w)
        _text, hint = ui.sound_hint_layout(assets, ui.Button(ui.FULLSCREEN_BUTTON_MENU.copy(), ""), ui.FULLSCREEN_HINT)
        self.assertTrue(page.contains(hint))
        self.assertEqual(hint.centerx, ui.FULLSCREEN_BUTTON_MENU.centerx)


class SideSkyTests(FullscreenTestCase):
    """In fullscreen the night sky carries on beside the page, without a seam."""

    def test_the_spare_areas_surround_the_page(self) -> None:
        """A wide screen has space left and right, a tall one above and below, an exact fit none."""

        wide = pygame.Rect(528, 0, 864, 1080)
        self.assertEqual(spare_areas((1920, 1080), wide),
                         [pygame.Rect(0, 0, 528, 1080), pygame.Rect(1392, 0, 528, 1080)])
        tall = pygame.Rect(0, 285, 1080, 1350)
        self.assertEqual(spare_areas((1080, 1920), tall),
                         [pygame.Rect(0, 0, 1080, 285), pygame.Rect(0, 1635, 1080, 285)])
        self.assertEqual(spare_areas((864, 1080), pygame.Rect(0, 0, 864, 1080)), [])

    def test_the_sides_are_sky_and_not_black_bars(self) -> None:
        """Every spare area is painted, and holds stars."""

        game = self.fullscreen_game()
        game.start_round()
        game.window.fill((255, 0, 255))
        game._draw()
        for area in spare_areas(self.SCREEN, game.render_rect):
            pixels = {tuple(game.window.get_at((x, y))[:3])
                      for x in range(area.left, area.right) for y in range(area.top, area.bottom, 3)}
            with self.subTest(area=area):
                self.assertNotIn((255, 0, 255), pixels)
                self.assertGreater(max(sum(pixel) for pixel in pixels), 350, "no star in sight")

    def test_no_seam_where_the_page_meets_the_sky(self) -> None:
        """In every scene the page's outermost column and the sky next to it have the same colours.

        All stars are taken away first, because one that happens to sit on
        the edge would look like a difference. A distant planet's rim may
        cross the edge at a slant, so single rows may differ a little; a real
        seam would show in every row.
        """

        game = self.fullscreen_game()
        game.assets.stars, game.assets.sparkles = [], []
        game._draw()  # builds the sky
        sky = game.side_sky
        assert sky is not None
        for piece in sky:
            piece.stars, piece.sparkles = [], []
        page = game.render_rect
        for scene in ("menu", "playing", "paused", "game_over"):
            game.scene = scene
            game._draw()
            for side, inner, outer in (("left", page.left, page.left - 1), ("right", page.right - 1, page.right)):
                steps = []
                for y in range(page.height):
                    a, b = game.window.get_at((inner, y)), game.window.get_at((outer, y))
                    steps.append(max(abs(a[channel] - b[channel]) for channel in range(3)))
                with self.subTest(scene=scene, side=side):
                    self.assertLess(sum(steps) / len(steps), 3)
                    self.assertLess(max(steps), 20)

    def test_the_sky_is_built_once_per_screen_size(self) -> None:
        """Building it takes a while, so later frames reuse it, and a window needs none."""

        game = self.fullscreen_game()
        game._draw()
        sky = game.side_sky
        assert sky is not None
        game._draw()
        self.assertIs(game.side_sky, sky)
        game._handle_keydown(pygame.K_F11)
        game._draw()
        self.assertIsNone(game.side_sky)

    def test_clicks_land_on_the_right_button_and_not_beside_the_page(self) -> None:
        """Real pixels are mapped back to the page, and a click in the side sky does nothing."""

        game = self.fullscreen_game()
        x, y = game.play_button.rect.center
        # 1080 / 1280 is 0.84375, so the page is 864 pixels wide and starts
        # 528 pixels from the left.
        real = (528 + round(x * 0.84375), round(y * 0.84375))
        pygame.event.clear()
        pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(100, real[1])))
        game._handle_events()
        self.assertEqual(game.scene, "menu")
        pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=real))
        game._handle_events()
        self.assertEqual(game.scene, "playing")


class MouseBesideThePageTests(FullscreenTestCase):
    """During a run the whole screen aims and launches, not only the page in its middle."""

    def setUp(self) -> None:
        """Start a run in fullscreen; the page covers x = 528 to 1391 of 1920."""

        super().setUp()
        self.game = self.fullscreen_game()
        self.game.start_round()
        pygame.event.clear()

    def send(self, kind: int, **values: Any) -> None:
        """Send one mouse event through the game."""

        pygame.event.post(pygame.event.Event(kind, **values))
        self.game._handle_events()

    def test_the_launcher_follows_the_mouse_past_the_page(self) -> None:
        """Left of the page means as far left as the launcher can go, and the same on the right."""

        radius = game_module.TIERS[self.game.current_tier].radius
        leftmost, rightmost = self.game.world.allowed_spawn_x(radius)
        for x, expected in ((100, leftmost), (1800, rightmost)):
            with self.subTest(mouse=x), mock.patch.object(pygame.mouse, "get_pos", return_value=(x, 300)):
                self.game._update_spawn_aim(0.016)
                self.assertEqual(self.game.spawn_x, expected)

    def test_a_mouse_resting_beside_the_page_leaves_the_keyboard_alone(self) -> None:
        """A player who pushed the mouse aside steers with the keys; moving the mouse takes over again."""

        radius = game_module.TIERS[self.game.current_tier].radius
        leftmost, rightmost = self.game.world.allowed_spawn_x(radius)
        keys = mock.MagicMock()
        keys.__getitem__.side_effect = lambda key: key == pygame.K_RIGHT
        with mock.patch.object(pygame.mouse, "get_pos", return_value=(100, 300)) as mouse:
            self.game._update_spawn_aim(0.016)
            self.assertEqual(self.game.spawn_x, leftmost)
            with mock.patch.object(pygame.key, "get_pressed", return_value=keys):
                for _ in range(60):
                    self.game._update_spawn_aim(0.016)
            self.assertEqual(self.game.spawn_x, rightmost)
            mouse.return_value = (101, 300)
            self.game._update_spawn_aim(0.016)
            self.assertEqual(self.game.spawn_x, leftmost)

    def test_a_click_beside_the_page_launches(self) -> None:
        """The player aims with the mouse there, so the click must count too."""

        self.send(pygame.MOUSEBUTTONDOWN, button=1, pos=(100, 300))
        self.assertEqual(len(self.game.bodies), 1)

    def test_a_right_drag_keeps_turning_the_aim_beyond_the_page(self) -> None:
        """Dragging out to the side carries on, and may even start there."""

        self.send(pygame.MOUSEBUTTONDOWN, button=3, pos=(960, 700))
        self.send(pygame.MOUSEMOTION, pos=(100, 700), rel=(-860, 0), buttons=(0, 0, 1))
        far_left = self.game.launch_angle
        self.assertLess(far_left, -20)
        self.send(pygame.MOUSEBUTTONUP, button=3, pos=(100, 700))
        self.send(pygame.MOUSEBUTTONDOWN, button=3, pos=(1800, 700))
        self.assertTrue(self.game.angle_dragging)
        self.assertGreater(self.game.launch_angle, 20)

    def test_outside_a_run_a_click_beside_the_page_does_nothing(self) -> None:
        """Only buttons can be clicked in the menus, and those are all on the page."""

        for scene in ("menu", "paused", "game_over"):
            self.game.scene = scene
            self.send(pygame.MOUSEBUTTONDOWN, button=1, pos=(100, 300))
            with self.subTest(scene=scene):
                self.assertEqual((self.game.scene, self.game.bodies), (scene, []))


class DisplayScaleTests(FullscreenTestCase):
    """On a scaled Windows display (125%, 150%) the window gets real pixels instead of a blurry enlargement."""

    def window_size(self, desktop: tuple[int, int], scale: float) -> tuple[int, int]:
        """Return the starting window size on a pretend desktop with this display scale."""

        info = mock.Mock(current_w=desktop[0], current_h=desktop[1])
        with mock.patch.object(pygame.display, "Info", return_value=info), \
                mock.patch.object(game_module, "_display_scale", return_value=scale):
            return OrbitalOrchardGame._recommended_window_size(mock.Mock())

    def test_a_scaled_windows_display_gets_real_pixels(self) -> None:
        """At 150% the window covers the same area as before but has 1.5 times the pixels."""

        plain = self.window_size((1280, 960), 1.0)
        sharp = self.window_size((1920, 1440), 1.5)
        self.assertEqual(plain, (691, 864))
        self.assertAlmostEqual(sharp[0], plain[0] * 1.5, delta=2)
        self.assertAlmostEqual(sharp[1], plain[1] * 1.5, delta=2)
        # On a big desktop the window stops at the canvas's own size, in the
        # display's enlarged units.
        self.assertEqual(self.window_size((3840, 4000), 2.0), (2 * SCREEN_WIDTH, 2 * SCREEN_HEIGHT))
        self.assertEqual(game_module._display_scale(), 1.0)  # not Windows: nothing to correct

    def test_the_display_scale_is_read_from_windows(self) -> None:
        """144 dots per inch is 150%; a Windows too old for the call counts as 100%."""

        user32 = mock.Mock()
        user32.GetDpiForSystem.return_value = 144
        with mock.patch.object(game_module.sys, "platform", "win32"):
            with mock.patch.object(game_module, "ctypes", mock.Mock(windll=mock.Mock(user32=user32))):
                self.assertEqual(game_module._display_scale(), 1.5)
            with mock.patch.object(game_module, "ctypes", mock.Mock(windll=mock.Mock(user32=object()))):
                self.assertEqual(game_module._display_scale(), 1.0)

    def test_dpi_awareness_is_requested_before_pygame_starts(self) -> None:
        """SDL only reads the request while starting, so it must be in place by then."""

        seen: list[str | None] = []

        def start_pygame() -> None:
            """Note what SDL would read at this moment."""

            seen.append(os.environ.get("SDL_WINDOWS_DPI_AWARENESS"))

        with mock.patch.dict(os.environ, {"ORBITAL_ORCHARD_AUTOTEST": "1"}), \
                mock.patch.object(main.pygame, "init", start_pygame), \
                mock.patch.object(main, "init_mixer"), mock.patch.object(main, "reserve_channels"), \
                mock.patch.object(main, "OrbitalOrchardGame"), mock.patch.object(main.pygame, "quit"):
            os.environ.pop("SDL_WINDOWS_DPI_AWARENESS", None)
            main.main()
        self.assertEqual(seen, ["system"])


if __name__ == "__main__":
    unittest.main()
