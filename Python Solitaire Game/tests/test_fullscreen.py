"""Fullscreen checks for Solitaire: switching, remembering, and a board that grows with its cards, text and clicks.

As in the other test files, no real window is opened: the app is built with
``object.__new__`` and mock widgets, so the tests check what it asks tkinter
to do.
"""

from __future__ import annotations

import contextlib
import json
import random
import sys
import tempfile
import tkinter as tk
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import solitaire
from solitaire import (
    CANVAS_HEIGHT,
    CARD_HEIGHT,
    CARD_WIDTH,
    HEADER_FONT,
    STATUS_FONT,
    WINDOW_HEIGHT,
    WINDOW_WIDTH,
    KlondikeGame,
    SolitaireApp,
)


class FakeVar:
    """A stand-in for ``tk.StringVar`` that works without a window."""

    def __init__(self) -> None:
        """Start empty."""

        self.value = ""

    def set(self, value: str) -> None:
        """Remember the value."""

        self.value = value

    def get(self) -> str:
        """Return the last value."""

        return self.value


class FullscreenTestCase(unittest.TestCase):
    """Shared set-up: an app with mock widgets on a pretend 1920x1080 monitor, not on Windows."""

    def setUp(self) -> None:
        """Build the app with its save file in a throwaway folder."""

        # On a real Windows PC the game would ask Windows about the actual desktop
        # instead of the pretend one. Tests about Windows switch this to "win32".
        platform = mock.patch.object(solitaire.sys, "platform", "linux")
        platform.start()
        self.addCleanup(platform.stop)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "scores.json"
        # The mock window and canvas record every call the app makes.
        self.root = mock.Mock()
        self.root.winfo_screenwidth.return_value = 1920
        self.root.winfo_screenheight.return_value = 1080
        # The window's place: 300 pixels in, and partly above the screen's
        # upper edge.
        self.root.winfo_x.return_value = 300
        self.root.winfo_y.return_value = -40
        self.canvas = mock.Mock()
        self.button, self.status = mock.Mock(), mock.Mock()
        self.app = self.make_app()

    def make_app(self) -> SolitaireApp:
        """Return a headless app built around the mock widgets."""

        app = object.__new__(SolitaireApp)
        app.root = self.root
        app.canvas = self.canvas
        app.audio = mock.Mock()
        app.game = KlondikeGame(str(self.path), rng=random.Random(3))
        app.selection = app.hint_move = app.animation = None
        app.auto_solving = False
        app.auto_solve_seen_states = set()
        app.history = []
        for name in ("score_var", "high_score_var", "time_var", "stats_var", "status_var", "sound_var",
                     "fullscreen_var"):
            setattr(app, name, FakeVar())
        app.started_at = 0.0
        app.elapsed_seconds = 0
        app.text_widgets = [(self.button, HEADER_FONT), (self.status, STATUS_FONT)]
        return app

    def resize(self, app: SolitaireApp, width: int, height: int) -> None:
        """Send the canvas the resize event that tkinter sends when the window changes."""

        app.on_canvas_resize(mock.Mock(width=width, height=height))

    def go_fullscreen(self) -> None:
        """Switch on fullscreen; the header leaves the canvas 1920x988 pixels."""

        self.app.toggle_fullscreen()
        # 988 / 760 = 1.3, so the 860-pixel board becomes 1118 wide. That
        # leaves 1920 - 1118 = 802 pixels: 401 on each side.
        self.resize(self.app, 1920, 988)

    def saved(self) -> dict:
        """Return the contents of the save file."""

        return json.loads(self.path.read_text(encoding="utf-8"))


class SwitchingTests(FullscreenTestCase):
    """The button, F11 and Alt+Enter toggle; Esc only leaves; the choice is saved."""

    def test_toggling_switches_the_window_and_the_label(self) -> None:
        """Fullscreen needs a resizable window; leaving restores the fixed one, its size and its place."""

        self.app.toggle_fullscreen()
        self.assertTrue(self.app.fullscreen)
        self.root.attributes.assert_called_with("-fullscreen", True)
        self.root.resizable.assert_called_with(True, True)
        self.assertEqual(self.app.fullscreen_var.get(), "Fullscreen: On")
        self.app.toggle_fullscreen()
        self.assertFalse(self.app.fullscreen)
        self.root.attributes.assert_called_with("-fullscreen", False)
        self.root.resizable.assert_called_with(False, False)
        self.root.geometry.assert_called_with(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}+300+-40")
        self.assertEqual(self.app.fullscreen_var.get(), "Fullscreen: Off")

    def test_a_game_that_started_in_fullscreen_opens_its_window_in_the_middle(self) -> None:
        """There was no window yet whose place could be remembered."""

        self.root.winfo_viewable.return_value = False
        self.app.fit_window()
        self.app.toggle_fullscreen()
        self.app.toggle_fullscreen()
        # (1920 - 860) / 2 and (1080 - 860) / 2.
        self.root.geometry.assert_called_with(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}+530+110")

    def test_escape_leaves_fullscreen_but_never_enters_it(self) -> None:
        """Without a title bar the player needs a way out; in the window Esc does nothing."""

        self.app.leave_fullscreen()
        self.root.attributes.assert_not_called()
        self.app.toggle_fullscreen()
        self.app.leave_fullscreen(mock.Mock())
        self.assertFalse(self.app.fullscreen)

    def test_the_choice_is_saved_beside_the_sound_setting(self) -> None:
        """The next start opens as the last one ended, and the statistics survive."""

        self.app.game.wins = 4
        self.app.game.sound_muted = True
        self.app.toggle_fullscreen()
        self.assertEqual({key: self.saved()[key] for key in ("wins", "muted", "fullscreen")},
                         {"wins": 4, "muted": True, "fullscreen": True})
        self.assertTrue(KlondikeGame(str(self.path)).fullscreen)
        self.app.leave_fullscreen()
        self.assertFalse(KlondikeGame(str(self.path)).fullscreen)

    def test_only_a_real_true_starts_in_fullscreen(self) -> None:
        """A damaged setting can never take over the screen."""

        for text, expected in (("true", True), ("false", False), ('"yes"', False), ("1", False), ("null", False)):
            self.path.write_text(f'{{"fullscreen": {text}}}', encoding="utf-8")
            with self.subTest(saved=text):
                self.assertIs(KlondikeGame(str(self.path)).fullscreen, expected)

    def test_a_refused_fullscreen_stays_in_the_window(self) -> None:
        """If the display cannot switch, the game carries on in its window and logs why."""

        def attributes(_name: str, on: bool) -> None:
            """Fail for fullscreen only."""

            if on:
                raise tk.TclError("no fullscreen here")

        self.root.attributes.side_effect = attributes
        self.app.toggle_fullscreen()
        self.assertFalse(self.app.fullscreen)
        self.assertIs(self.saved()["fullscreen"], False)
        self.root.resizable.assert_called_with(False, False)
        self.assertIn("no fullscreen here", (self.path.parent / "error.log").read_text(encoding="utf-8"))

    def key(self, name: str) -> None:
        """Send the event tkinter reports for one key, such as ``<F11>``."""

        bound = {call.args[0]: call.args[1] for call in self.root.bind.call_args_list}
        bound[name](mock.Mock())

    def run_after(self) -> None:
        """Let the time pass for whatever the app asked ``root.after`` to do."""

        for call in self.root.after.call_args_list:
            call.args[1]()
        self.root.after.reset_mock()

    def test_the_keys_are_connected(self) -> None:
        """F11 and Alt+Enter toggle, and Esc leaves."""

        self.app.bind_fullscreen_keys()
        for name, release, expected in (("<F11>", "<KeyRelease-F11>", True),
                                        ("<Alt-Return>", "<KeyRelease-Return>", False),
                                        ("<Alt-Return>", "<KeyRelease-Return>", True)):
            self.key(name)
            self.key(release)
            self.run_after()
            self.assertIs(self.app.fullscreen, expected)
        self.key("<Escape>")
        self.assertFalse(self.app.fullscreen)

    def test_holding_a_key_switches_only_once(self) -> None:
        """A held key sends its event again and again; only a new press counts."""

        self.app.bind_fullscreen_keys()
        for _ in range(5):
            self.key("<F11>")
        self.assertTrue(self.app.fullscreen)
        self.key("<KeyRelease-F11>")
        self.run_after()
        self.key("<F11>")
        self.assertFalse(self.app.fullscreen)

    def test_repeats_that_look_like_releases_do_not_count_either(self) -> None:
        """On Linux every repeat is a release followed at once by a new press."""

        self.app.bind_fullscreen_keys()
        self.key("<F11>")
        for _ in range(5):
            self.key("<KeyRelease-F11>")
            self.key("<F11>")
        self.assertTrue(self.app.fullscreen)

    def test_a_lost_release_does_not_block_the_key(self) -> None:
        """If the release never arrives, the key works again once it has been silent for a while."""

        self.app.bind_fullscreen_keys()
        self.key("<F11>")
        self.assertEqual(self.root.after.call_args.args[0], solitaire.KEY_SILENT_MS)
        self.run_after()
        self.key("<F11>")
        self.assertFalse(self.app.fullscreen)


class ScalingTests(FullscreenTestCase):
    """In fullscreen the whole board grows in proportion and sits in the middle."""

    def created(self, name: str) -> list:
        """Return the recorded canvas calls of one kind, such as ``create_text``."""

        return [call for call in self.canvas.method_calls if call[0] == name]

    def test_the_window_draws_exactly_as_before(self) -> None:
        """In the window nothing is scaled or moved, whatever size the canvas reports."""

        self.resize(self.app, WINDOW_WIDTH, 776)
        self.assertEqual((self.app.scale, self.app.board_x), (1.0, 0.0))
        self.app.redraw()
        self.assertEqual(self.created("scale") + self.created("move"), [])

    def test_the_board_is_as_large_as_fits_and_centred(self) -> None:
        """A wide canvas is limited by its height, a narrow one by its width."""

        self.go_fullscreen()
        self.assertAlmostEqual(self.app.scale, 1.3)
        self.assertAlmostEqual(self.app.board_x, 401)
        self.resize(self.app, 1032, 1800)
        self.assertAlmostEqual(self.app.scale, 1.2)
        self.assertAlmostEqual(self.app.board_x, 0)

    def test_every_item_is_scaled_and_then_centred(self) -> None:
        """The board is drawn in layout pixels first; then all of it is enlarged and shifted at once."""

        self.go_fullscreen()
        self.canvas.reset_mock()
        self.app.redraw()
        names = [call[0] for call in self.canvas.method_calls]
        self.assertEqual(names[-2:], ["scale", "move"])
        self.assertNotIn("scale", names[:-2])
        scale, move = self.created("scale")[0].args, self.created("move")[0].args
        self.assertEqual(scale[:3], ("all", 0, 0))
        self.assertAlmostEqual(scale[3], 1.3)
        self.assertAlmostEqual(scale[4], 1.3)
        self.assertEqual((move[0], move[2]), ("all", 0))
        self.assertAlmostEqual(move[1], 401)

    def test_text_and_outlines_grow_with_the_cards(self) -> None:
        """Scaling a tkinter canvas leaves fonts and line widths alone, so the app enlarges those itself."""

        self.app.redraw()
        small = [(call.kwargs["text"], call.kwargs["font"][1]) for call in self.created("create_text")]
        widths = [call.kwargs["width"] for call in self.created("create_polygon") if "width" in call.kwargs]
        self.go_fullscreen()
        self.canvas.reset_mock()
        self.app.redraw()
        large = [(call.kwargs["text"], call.kwargs["font"][1]) for call in self.created("create_text")]
        self.assertEqual([(text, round(size * 1.3)) for text, size in small], large)
        grown = [call.kwargs["width"] for call in self.created("create_polygon") if "width" in call.kwargs]
        for before, after in zip(widths, grown, strict=True):
            self.assertAlmostEqual(after, before * 1.3)
        # The four empty foundations have dashed outlines. With the old gaps
        # the thicker dashes would run together.
        dashes = {call.kwargs["dash"] for call in self.created("create_polygon") if "dash" in call.kwargs}
        self.assertEqual(dashes, {(8, 4)})

    def test_the_felt_reaches_both_edges_of_the_screen(self) -> None:
        """The table, its lighter band and the divider are as wide as the canvas, not just the board."""

        self.go_fullscreen()
        self.canvas.reset_mock()
        self.app.draw_table_surface()
        for call in self.created("create_rectangle"):
            left, _top, right, _bottom = call.args
            self.assertAlmostEqual(left * 1.3 + 401, 0)
            self.assertAlmostEqual(right * 1.3 + 401, 1920)

    def test_clicks_find_the_enlarged_piles(self) -> None:
        """A click on the stock where it is really drawn turns over a card; beside the board nothing happens."""

        self.go_fullscreen()
        x1, y1, _x2, _y2 = self.app.stock_rect()
        before = len(self.app.game.stock)
        # The same spot in layout pixels is the stock, but on the real screen
        # it is empty felt.
        self.app.on_canvas_click(mock.Mock(x=x1 + CARD_WIDTH / 2, y=y1 + CARD_HEIGHT / 2))
        self.assertEqual(len(self.app.game.stock), before)
        real = mock.Mock(x=401 + (x1 + CARD_WIDTH / 2) * 1.3, y=(y1 + CARD_HEIGHT / 2) * 1.3)
        self.app.on_canvas_click(real)
        self.assertEqual(len(self.app.game.stock), before - 1)

    def test_a_double_click_uses_the_same_places(self) -> None:
        """Double-clicking an ace where it is drawn sends it to its foundation."""

        self.go_fullscreen()
        game = self.app.game
        game.waste = [solitaire.Card("hearts", 1, face_up=True)]
        x1, y1, _x2, _y2 = self.app.waste_rect()
        with mock.patch.object(self.app, "animate_move") as animate:
            self.app.on_canvas_double_click(mock.Mock(x=401 + (x1 + 10) * 1.3, y=(y1 + 10) * 1.3))
        self.assertEqual(animate.call_args.kwargs["destination_type"], "foundation")

    def test_the_header_text_grows_too_and_shrinks_back(self) -> None:
        """Every label and button above the board gets a larger font in fullscreen."""

        self.app.toggle_fullscreen()
        # The 860-pixel window grows by 1080 / 860 = 1.26 times.
        self.button.configure.assert_called_with(font=("Arial", 14, "bold"))
        self.status.configure.assert_called_with(font=("Arial", 13))
        self.app.toggle_fullscreen()
        self.button.configure.assert_called_with(font=HEADER_FONT)
        self.status.configure.assert_called_with(font=STATUS_FONT)

    def test_the_board_is_redrawn_only_when_its_size_changes(self) -> None:
        """tkinter also sends the event when nothing important changed; then the board is left alone."""

        self.go_fullscreen()
        with mock.patch.object(self.app, "redraw") as redraw:
            self.resize(self.app, 1920, 988)
            redraw.assert_not_called()
            self.resize(self.app, 2560, 1300)
            redraw.assert_called_once_with()

    def test_confetti_covers_the_screen_and_falls_in_proportion(self) -> None:
        """The win celebration is enlarged like the board, and its pieces move by scaled steps."""

        self.go_fullscreen()
        self.app.game.won = True
        self.canvas.reset_mock()
        self.canvas.create_rectangle.side_effect = range(100, 200)
        with mock.patch.object(solitaire.random, "uniform", return_value=10.0):
            self.app._play_win_celebration(mock.Mock())
        lefts = [call.args[0] * 1.3 + 401 for call in self.created("create_rectangle")]
        self.assertLess(min(lefts), 401)
        self.assertGreater(max(lefts), 1519)
        self.assertEqual(self.created("scale")[0].args[0], "celebration")
        # The first move centres everything; the next ones make the pieces fall.
        fall = self.created("move")[1].args
        self.assertEqual(fall, (100, 13.0, 13.0))


class DisplayScaleTests(FullscreenTestCase):
    """On a scaled Windows display (125%, 150%) the window gets real pixels instead of a blurry enlargement."""

    def test_the_display_scale_is_read_from_windows(self) -> None:
        """144 dots per inch is 150%; elsewhere, or on an old Windows, it is 100%."""

        self.assertEqual(solitaire._display_scale(), 1.0)
        user32 = mock.Mock()
        user32.GetDpiForSystem.return_value = 144
        with mock.patch.object(solitaire.sys, "platform", "win32"):
            with mock.patch.object(solitaire, "ctypes", mock.Mock(windll=mock.Mock(user32=user32))):
                self.assertEqual(solitaire._display_scale(), 1.5)
            with mock.patch.object(solitaire, "ctypes", mock.Mock(windll=mock.Mock(user32=object()))):
                self.assertEqual(solitaire._display_scale(), 1.0)

    def test_real_pixels_are_requested_before_the_window_opens(self) -> None:
        """Windows only listens before the first window exists."""

        order = mock.Mock()
        with mock.patch.object(solitaire, "_ask_for_real_pixels", order.ask), \
                mock.patch.object(solitaire.tk, "Tk", order.tk), \
                mock.patch.object(solitaire, "SolitaireApp", order.app):
            solitaire.main()
        self.assertEqual([call[0] for call in order.mock_calls[:3]], ["ask", "tk", "app"])

    def test_asking_for_real_pixels_never_fails(self) -> None:
        """Other systems skip the call, and a Windows without it carries on unscaled."""

        solitaire._ask_for_real_pixels()
        shcore = mock.Mock()
        with mock.patch.object(solitaire.sys, "platform", "win32"):
            with mock.patch.object(solitaire, "ctypes", mock.Mock(windll=mock.Mock(shcore=shcore))):
                solitaire._ask_for_real_pixels()
            shcore.SetProcessDpiAwareness.assert_called_once_with(1)
            with mock.patch.object(solitaire, "ctypes", mock.Mock(windll=object())):
                solitaire._ask_for_real_pixels()

    def test_a_scaled_window_is_larger_and_so_is_everything_in_it(self) -> None:
        """At 150% the window has 1.5 times the pixels, and the board, text and clicks follow."""

        self.app.window_scale = 1.5
        self.app.toggle_fullscreen()
        self.app.toggle_fullscreen()
        self.assertIn(f"{round(WINDOW_WIDTH * 1.5)}x{round(WINDOW_HEIGHT * 1.5)}", self.root.geometry.call_args.args[0])
        self.assertEqual((self.app.scale, self.app.board_x), (1.5, 0.0))
        self.button.configure.assert_called_with(font=("Arial", 16, "bold"))
        self.assertEqual(self.app.layout_point(mock.Mock(x=150, y=300)), (100, 200))


class WindowFitTests(FullscreenTestCase):
    """The window cannot be resized, so it must fit on the desktop, or cards at the bottom would be out of reach."""

    def windows(self, *, work_area: tuple[int, int, int, int] | None, dpi: int) -> mock.Mock:
        """Return a stand-in for ``ctypes`` on a Windows PC.

        ``work_area`` is the left, top, right and bottom edge of the desktop
        without its taskbar, or None if Windows does not say.
        """

        def parameters(_action: int, _size: int, rect: solitaire.wintypes.RECT, _flags: int) -> bool:
            """Fill in the rectangle like ``SystemParametersInfoW`` and report success."""

            if work_area is None:
                return False
            rect.left, rect.top, rect.right, rect.bottom = work_area
            return True

        user32 = mock.Mock()
        user32.GetDpiForSystem.return_value = dpi
        user32.SystemParametersInfoW.side_effect = parameters
        # Frame width and height, title bar height, and the padded border.
        user32.GetSystemMetrics.side_effect = {32: 4, 33: 4, 4: 23, 92: 4}.__getitem__
        return mock.Mock(windll=mock.Mock(user32=user32), byref=lambda rect: rect)

    def on_windows(self, **screen: Any) -> contextlib.ExitStack:
        """Pretend to run on such a Windows PC until the returned block ends."""

        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(solitaire.sys, "platform", "win32"))
            stack.enter_context(mock.patch.object(solitaire, "ctypes", self.windows(**screen)))
            return stack.pop_all()

    def test_the_scale_is_the_displays_own_unless_the_window_would_not_fit(self) -> None:
        """``free`` is the room for the inside of the window, in real pixels."""

        for free, display_scale, expected in (
            ((1900, 1000), 1.0, 1.0),
            ((1900, 1000), 1.5, 1000 / WINDOW_HEIGHT),  # 1290 pixels would be too tall
            ((2540, 1320), 1.5, 1.5),
            ((1000, 1800), 1.5, 1000 / WINDOW_WIDTH),  # a monitor turned on its side
            ((1350, 688), 1.0, 688 / WINDOW_HEIGHT),  # a small laptop
        ):
            with self.subTest(free=free, display_scale=display_scale):
                self.assertEqual(solitaire._fitted_scale(free, display_scale), expected)

    def test_a_scaled_window_fits_beside_the_taskbar(self) -> None:
        """At 150% on a 1920x1080 screen all of the window is visible, title bar included."""

        for work_area in ((0, 0, 1920, 1020), (0, 60, 1920, 1080), (90, 0, 1920, 1080)):
            with self.subTest(work_area=work_area), self.on_windows(work_area=work_area, dpi=144):
                self.app.fit_window()
                size, x, y = self.root.geometry.call_args.args[0].split("+")
                width, height = map(int, size.split("x"))
                left, top, right, bottom = work_area
                self.assertGreaterEqual(int(x), left)
                self.assertGreaterEqual(int(y), top)
                # 16 and 39 pixels are the frame and the title bar.
                self.assertLessEqual(int(x) + width + 16, right)
                self.assertLessEqual(int(y) + height + 39, bottom)
                self.assertGreater(height, WINDOW_HEIGHT)
                # The board has the window's scale, so nothing in it is cut off.
                self.assertEqual(self.app.scale, self.app.window_scale)
                self.assertEqual(height, round(WINDOW_HEIGHT * self.app.scale))

    def test_the_shrunk_window_keeps_its_scale_after_fullscreen(self) -> None:
        """Leaving fullscreen goes back to the size that fits, not to the display's own scale."""

        with self.on_windows(work_area=(0, 0, 1920, 1020), dpi=144):
            self.app.fit_window()
            before = self.root.geometry.call_args.args[0].split("+")[0]
            self.app.toggle_fullscreen()
            self.app.toggle_fullscreen()
        self.assertEqual(self.root.geometry.call_args.args[0].split("+")[0], before)

    def test_the_headers_paddings_shrink_with_a_small_window(self) -> None:
        """Smaller letters alone are not enough: with full paddings, long statistics would be cut off."""

        frame, label = mock.Mock(), mock.Mock()
        self.app.paddings = [(frame.configure, {"padx": 12, "pady": 10}), (label.pack_configure, {"padx": (0, 10)})]
        with self.on_windows(work_area=(0, 0, 1366, 728), dpi=96):
            self.app.fit_window()
        self.app.fit_text()
        # (728 - 47) / 860 = 0.79 times the layout's size.
        frame.configure.assert_called_with(padx=9, pady=7)
        label.pack_configure.assert_called_with(padx=(0, 7))
        # Larger windows and fullscreen have room to spare and keep them as they are.
        self.app.toggle_fullscreen()
        frame.configure.assert_called_with(padx=12, pady=10)
        label.pack_configure.assert_called_with(padx=(0, 10))

    def test_text_is_enlarged_only_once(self) -> None:
        """tkinter must not enlarge fonts for a scaled display as well, even where the window had to shrink."""

        for dpi, calls in ((96, []), (144, [mock.call("tk", "scaling", 96 / 72)])):
            self.root.tk.call.reset_mock()
            with self.subTest(dpi=dpi), self.on_windows(work_area=(0, 0, 1920, 1020), dpi=dpi):
                self.app.fit_window()
                self.assertEqual(self.root.tk.call.call_args_list, calls)

    def test_without_an_answer_from_windows_the_whole_screen_counts(self) -> None:
        """That is also what other systems use, and they report no frame."""

        self.assertEqual(solitaire._desktop_area(self.root), (0, 0, 1920, 1080))
        self.assertEqual(solitaire._window_chrome_size(), (0, 0))
        with self.on_windows(work_area=None, dpi=96):
            self.assertEqual(solitaire._desktop_area(self.root), (0, 0, 1920, 1080))
        with mock.patch.object(solitaire.sys, "platform", "win32"), \
                mock.patch.object(solitaire, "ctypes", mock.Mock(windll=object())):
            self.assertEqual(solitaire._desktop_area(self.root), (0, 0, 1920, 1080))
            self.assertEqual(solitaire._window_chrome_size(), (0, 0))


class ButtonTests(FullscreenTestCase):
    """The status row holds both toggles, and the help text mentions the keys."""

    def test_the_fullscreen_toggle_sits_beside_sound(self) -> None:
        """Both are packed at the right end before the message, so a long message cannot push them out."""

        with mock.patch("solitaire.tk.Frame"), mock.patch("solitaire.tk.Label") as label, \
                mock.patch("solitaire.tk.Button") as button, mock.patch("solitaire.tk.Canvas") as canvas:
            self.app.build_ui()
        toggles = {call.kwargs["command"]: call.kwargs.get("textvariable") for call in button.call_args_list}
        self.assertIs(toggles[self.app.toggle_fullscreen], self.app.fullscreen_var)
        self.assertIs(toggles[self.app.toggle_sound], self.app.sound_var)
        # The header row's paddings can shrink later: its frame, and each label's and button's gaps.
        self.assertEqual(len(self.app.paddings), 1 + 4 + 2 * 4)
        # Every button and label can be given a larger font later.
        self.assertEqual(len(self.app.text_widgets), button.call_count + label.call_count)
        canvas.return_value.bind.assert_any_call("<Configure>", self.app.on_canvas_resize)
        self.assertEqual(canvas.call_args.kwargs["height"], CANVAS_HEIGHT)

    def test_the_help_text_names_the_keys(self) -> None:
        """A player without a title bar can look up how to leave."""

        with mock.patch.object(solitaire.messagebox, "showinfo") as showinfo:
            self.app.show_help()
        text = showinfo.call_args.args[1]
        self.assertIn("F11", text)
        self.assertIn("Esc", text)


if __name__ == "__main__":
    unittest.main()
