"""Text-fit checks for every screen, under several fonts.

CI machines resolve font names differently (DejaVu Sans, Liberation Sans, or
pygame's built-in default), so every check runs once per font and leaves real
margin instead of asserting a one-pixel fit.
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
import openings
import review_screen
import ui
from canvas import ScaledFont
from chess_rules import WHITE
from game import ChessGame
from lessons import LESSONS, TIERS
from settings import FINAL_BOSS_BLURB, FINAL_BOSS_LEVEL, LEVEL_BLURBS

FONTS = ("dejavusans", "liberationsans", "freesans", "arial")
# Page scales to check: a small laptop window, normal size, and 1080p, 1440p and 4K fullscreen.
SCALES = (0.8, 1.0, 1.2, 1.6, 2.4)
MARGIN = 12  # pixels a label must leave inside its button


def lines_needed(font: ScaledFont, text: str, width: int) -> int:
    """Return how many wrapped lines ``text`` takes at ``width`` pixels."""

    return len(ui.wrap_lines(font, text, width))


class LayoutTests(unittest.TestCase):
    """Every label, blurb, lesson page and message fits its space under every font."""

    @classmethod
    def setUpClass(cls) -> None:
        """Start pygame once for the class."""

        pygame.init()

    @classmethod
    def tearDownClass(cls) -> None:
        """Shut pygame down after the class."""

        pygame.quit()

    def setUp(self) -> None:
        """Keep saves in a temporary folder and Stockfish out of the way."""

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        save_dir = Path(folder.name) / "Chess"
        for name, value in (("SAVE_DIR", save_dir), ("SAVEGAME_PATH", save_dir / "savegame.json"),
                            ("STATS_PATH", save_dir / "stats.json"), ("HISTORY_PATH", save_dir / "history.json"),
                            ("find_stockfish", lambda _path: None)):
            patcher = mock.patch.object(main, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def font_sets(self) -> Iterator[tuple[str, dict[str, ScaledFont]]]:
        """Yield the app's font set for every system font in ``FONTS`` at every page scale."""

        real = pygame.font.SysFont
        for name in FONTS:
            for scale in SCALES:
                with mock.patch.object(pygame.font, "SysFont",
                                       lambda _n, size, bold=False, name=name: real(name, size, bold=bold)):
                    yield f"{name} x{scale}", ui.make_fonts(scale)

    def every_button(self, app: main.ChessApp) -> list[ui.Button]:
        """Return the buttons of every screen, in their widest states."""

        app.stats["final_boss_unlocked"] = True
        buttons = app._menu_buttons()
        app.screen = "setup"
        buttons += app._setup_buttons()
        app.start_game(ChessGame(human_colour=WHITE, level=1))
        app.resign_armed_ms = 1
        buttons += app._play_buttons()
        for tier in TIERS:
            app.learn_tier = tier
            buttons += app._learn_buttons()
        app._on_button(f"lesson_{LESSONS[0].key}")
        buttons += app._lesson_buttons()
        app.start_game(ChessGame(human_colour=WHITE, level=1))
        assert app.game is not None
        app.game.resign()
        app._after_move()
        buttons += app._over_buttons()  # with Review, now that the game is remembered
        app._on_button("review")
        buttons += app.review_screen.review_buttons()
        return buttons

    def test_button_labels_fit(self) -> None:
        """Each button's label (tier tabs in the small font) fits with margin."""

        app = main.ChessApp(persist=False, threaded_bot=False, seed=1)
        buttons = self.every_button(app)
        for name, fonts in self.font_sets():
            for button in buttons:
                font = main.tab_font(fonts, button.text, button.rect.width) if button.key.startswith("tier_") \
                    else fonts["button"]
                with self.subTest(font=name, label=button.text):
                    self.assertLessEqual(font.size(button.text)[0], button.rect.width - MARGIN)

    def test_level_card_text_fits(self) -> None:
        """Each level blurb fits its 100 px box, and the Stockfish note its 80 px box."""

        note = "Stockfish was not found, so our own engine plays this level at full strength."
        width = main.SETUP_CARD_RECT.width - 36
        for name, fonts in self.font_sets():
            small = fonts["small"]
            line = small.get_height() + 4
            for blurb in (*LEVEL_BLURBS, FINAL_BOSS_BLURB):
                with self.subTest(font=name, blurb=blurb[:20]):
                    self.assertLessEqual(lines_needed(small, blurb, width) * line, 100)
            self.assertLessEqual(lines_needed(small, note, width) * line, 80)

    def test_every_lesson_page_fits(self) -> None:
        """Each page fits the lesson text box, and each title fits in two lines."""

        for name, fonts in self.font_sets():
            body, header = fonts["body"], fonts["header"]
            for lesson in LESSONS:
                with self.subTest(font=name, lesson=lesson.key):
                    self.assertLessEqual(lines_needed(header, lesson.title, main.PANEL_WIDTH), 2)
                    for page in lesson.pages:
                        height = lines_needed(body, page.text, main.LEARN_TEXT_RECT.width) * (body.get_height() + 8)
                        self.assertLessEqual(height, main.LEARN_TEXT_RECT.height - 40)

    def test_panel_messages_fit(self) -> None:
        """The longest status and puzzle messages fit their boxes."""

        messages = ("Not quite. Look again: is there something stronger?",
                    "The highlighted piece is the one to move.", "Black to move. Win material.",
                    f"{main.level_title(FINAL_BOSS_LEVEL)} is thinking...", "You lost - insufficient material.",
                    *(f"{main.level_title(FINAL_BOSS_LEVEL)} {text}" for text in (
                        main.DRAW_OFFERED, main.DRAW_CONSIDERED, main.DRAW_DECLINED)),
                    f"You win - {main.level_title(FINAL_BOSS_LEVEL)} resigned.")
        for name, fonts in self.font_sets():
            body = fonts["body"]
            for message in messages:
                with self.subTest(font=name, message=message):
                    lines = lines_needed(body, message, main.PANEL_WIDTH)
                    self.assertLessEqual(lines * (body.get_height() + 4), main.PLAY_STATUS_RECT.height + 4)

    def test_review_texts_fit(self) -> None:
        """The empty list's hint and a comment with the longest opening name fit their boxes."""

        longest = max((name for name, _line in openings.OPENING_LINES), key=len)
        for name, fonts in self.font_sets():
            body = fonts["body"]
            for text, box, gap in ((review_screen.NOTHING_YET, review_screen.LIST_HINT, 8),
                                   (f"Move 188 of 188. {longest}", review_screen.COMMENT, 4)):
                with self.subTest(font=name, text=text[:20]):
                    lines = lines_needed(body, text, box.width)
                    self.assertLessEqual(lines * (body.get_height() + gap) - gap, box.height)

    def test_analysis_texts_fit_side_by_side(self) -> None:
        """The score leaves room for the progress, and each tally for the next one."""

        first, second, third = review_screen.TALLY_COLUMNS
        for name, fonts in self.font_sets():
            small = fonts["small"]
            with self.subTest(font=name):
                score = max(fonts["body"].size(text)[0] for text in ("White mates in 88", "Analysing..."))
                self.assertLess(score + 8 + small.size("100% analysed")[0], main.PANEL_WIDTH)
                self.assertLess(small.size(main.level_title(FINAL_BOSS_LEVEL))[0] + 8, first)
                for text, room in (("88 ?!", second - first), ("88 ?", third - second),
                                   ("88 ??", main.PANEL_WIDTH - third)):
                    self.assertLess(small.size(text)[0] + 4, room)
                for san in ("Qa1xb2+??", "exd8=Q+??"):
                    self.assertLess(small.size(san)[0], review_screen.MOVE_WIDTH)

    def test_the_shortcut_hint_fits_in_two_lines(self) -> None:
        """Every shortcut, F11 included, is readable under the play buttons."""

        self.assertIn("F11 fullscreen", main.PLAY_HINT)
        for name, fonts in self.font_sets():
            with self.subTest(font=name):
                self.assertLessEqual(lines_needed(fonts["tiny"], main.PLAY_HINT, main.PANEL_WIDTH), 2)


if __name__ == "__main__":
    unittest.main()
