"""Headless tests for the window shell in ``main``: input, bot pacing, saves and stats.

Every test runs the real ``ChessApp`` under SDL's dummy video and audio
drivers, with the save folder redirected to a temporary directory. The bot
thinks inside the frame (``threaded_bot=False``), so every run is repeatable.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
os.environ.setdefault("SDL_AUDIODRIVER", "dummy")

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import pygame

import main
import puzzles
import review_screen
from bot import StockfishSession
from chess_rules import BLACK, KNIGHT, QUEEN, WHITE, parse_square
from engine import MATE
from game import ChessGame
from review import GameRecord, Look
from settings import (
    BAR_BLACK,
    BAR_WHITE,
    BOT_MAX_THINK_MS,
    BOT_MIN_DELAY_MS,
    DARK_SQUARE,
    FINAL_BOSS_LEVEL,
    GOLD,
    LEVEL_COUNT,
    LEVELS,
    PUZZLE_REPLY_DELAY_MS,
    RESIGN_CP,
    SCREEN_HEIGHT,
    SCREEN_WIDTH,
    STOCKFISH_RESIGN_CP,
    WINDOW_FIT_PADDING,
)

MATE_IN_ONE = "7k/5Q2/6K1/8/8/8/8/8 w - - 0 1"  # Qg7#
FAKE_UCI = Path(__file__).with_name("fake_uci.py")


class AppTestCase(unittest.TestCase):
    """Shared set-up: pygame once per class, a temporary save folder per test."""

    @classmethod
    def setUpClass(cls) -> None:
        """Start pygame once for the class."""

        pygame.init()

    @classmethod
    def tearDownClass(cls) -> None:
        """Shut pygame down after the class."""

        pygame.quit()

    def setUp(self) -> None:
        """Point every save path at a fresh temporary folder."""

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.save_dir = Path(folder.name) / "Chess"
        for name, value in (("SAVE_DIR", self.save_dir), ("SAVEGAME_PATH", self.save_dir / "savegame.json"),
                            ("STATS_PATH", self.save_dir / "stats.json"),
                            ("HISTORY_PATH", self.save_dir / "history.json")):
            patcher = mock.patch.object(main, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        # No real Stockfish in these tests: every machine then behaves the same.
        no_stockfish = mock.patch.object(main, "find_stockfish", return_value=None)
        no_stockfish.start()
        self.addCleanup(no_stockfish.stop)

    def make_app(self, persist: bool = True) -> main.ChessApp:
        """Build an app whose bot thinks inside the frame."""

        app = main.ChessApp(persist=persist, threaded_bot=False, seed=1)
        self.addCleanup(app._cancel_bot)
        return app

    def start(self, app: main.ChessApp, colour: int = WHITE, level: int = 1, fen: str | None = None) -> ChessGame:
        """Start a game directly and skip its opening animation."""

        game = ChessGame(human_colour=colour, level=level, **({"start_fen": fen} if fen else {}))
        app.start_game(game)
        return game

    def centre(self, app: main.ChessApp, name: str) -> tuple[int, int]:
        """Return the screen centre of a square."""

        return app.view.square_rect(parse_square(name)).center

    def click(self, app: main.ChessApp, pos: tuple[int, int]) -> None:
        """Press and release the left button at ``pos``."""

        app._handle_press(pos)
        app._handle_release(pos)

    def click_square(self, app: main.ChessApp, name: str) -> None:
        """Click the centre of square ``name``."""

        self.click(app, self.centre(app, name))

    def button(self, app: main.ChessApp, key: str) -> main.ui.Button:
        """Return the current screen's button with ``key``."""

        return next(button for button in app.buttons() if button.key == key)

    def press_button(self, app: main.ChessApp, key: str) -> None:
        """Click the current screen's button with ``key``."""

        self.click(app, self.button(app, key).rect.center)

    def let_bot_move(self, app: main.ChessApp) -> None:
        """Advance frames until the bot has moved (or the game ended)."""

        game = app.game
        assert game is not None
        for _frame in range(10):
            if game.awaiting != "bot_move":
                return
            app._update(BOT_MIN_DELAY_MS)
        self.fail("the bot never moved")

    def files(self) -> dict[str, bytes]:
        """Return every file in the save folder by name."""

        if not self.save_dir.exists():
            return {}
        return {path.name: path.read_bytes() for path in sorted(self.save_dir.iterdir())}


class MenuAndSetupTests(AppTestCase):
    """The menu and setup screens lead into a game with the chosen options."""

    def test_menu_has_resume_disabled_without_a_save(self) -> None:
        """A fresh install offers Play, a greyed Resume, Sound and Quit."""

        app = self.make_app()
        self.assertEqual([button.key for button in app.buttons()],
                         ["play", "resume", "learn", "puzzles", "history", "toggle_sound", "toggle_fullscreen", "quit"])
        self.assertFalse(self.button(app, "resume").enabled)
        self.press_button(app, "quit")
        self.assertFalse(app.running)

    def test_setup_choices_start_the_matching_game_and_are_remembered(self) -> None:
        """Choosing Black and Level 7 starts that game, flipped, and saves the choices."""

        app = self.make_app()
        self.press_button(app, "play")
        self.assertEqual(app.screen, "setup")
        self.press_button(app, "colour_black")
        self.press_button(app, "level_7")
        self.press_button(app, "start")
        game = app.game
        assert game is not None
        self.assertEqual((game.human_colour, game.level), (BLACK, 7))
        self.assertTrue(app.view.flipped)
        stats = json.loads((self.save_dir / "stats.json").read_text(encoding="utf-8"))
        self.assertEqual((stats["level"], stats["colour"]), (7, "black"))
        self.assertEqual((self.make_app().setup_level, self.make_app().setup_colour), (7, "black"))

    def test_random_colour_and_level_steppers(self) -> None:
        """Random picks a side; the arrows and keys step through the levels within range."""

        app = self.make_app()
        self.press_button(app, "play")
        self.press_button(app, "colour_random")
        app.setup_level = 1
        # At Level 1 there is nothing below, so the left arrow is grey.
        self.assertFalse(self.button(app, "level_prev").enabled)
        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT, mod=0))
        self.press_button(app, "level_next")
        self.assertEqual(app.setup_level, 3)
        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFT, mod=0))
        self.assertEqual(app.setup_level, 2)
        # Two steps down from Level 2: the second one must stop at Level 1. The
        # button is grey by then and would refuse a real click, so its action
        # is called directly.
        app._on_button("level_prev")
        app._on_button("level_prev")
        self.assertEqual(app.setup_level, 1)
        app.setup_level = LEVEL_COUNT
        app._on_button("level_next")
        self.assertEqual(app.setup_level, LEVEL_COUNT)
        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RETURN, mod=0))
        assert app.game is not None
        self.assertIn(app.game.human_colour, (WHITE, BLACK))

    def test_the_final_boss_notch_appears_only_once_unlocked(self) -> None:
        """Ten notches while locked, eleven after the unlock."""

        app = self.make_app()
        self.press_button(app, "play")
        self.assertFalse(any(button.key == f"level_{FINAL_BOSS_LEVEL}" for button in app.buttons()))
        app.stats["final_boss_unlocked"] = True
        self.press_button(app, f"level_{FINAL_BOSS_LEVEL}")
        self.assertEqual(app.setup_level, FINAL_BOSS_LEVEL)

    def test_a_locked_saved_level_11_falls_back_to_level_10(self) -> None:
        """A stats file naming level 11 without the unlock opens on Level 10."""

        self.save_dir.mkdir(parents=True)
        (self.save_dir / "stats.json").write_text(json.dumps({"level": FINAL_BOSS_LEVEL}), encoding="utf-8")
        self.assertEqual(self.make_app().setup_level, LEVEL_COUNT)

    def test_escape_and_back_return_to_the_menu(self) -> None:
        """Esc on setup, and Back, both go to the menu."""

        app = self.make_app()
        self.press_button(app, "play")
        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
        self.assertEqual(app.screen, "menu")
        self.press_button(app, "play")
        self.press_button(app, "back")
        self.assertEqual(app.screen, "menu")


class MoveInputTests(AppTestCase):
    """Clicks and drags become moves; the bot answers."""

    def test_click_click_moves_and_the_bot_replies(self) -> None:
        """e2 then e4 plays 1. e4; the bot then answers."""

        app = self.make_app()
        game = self.start(app)
        self.click_square(app, "e2")
        self.assertEqual(app.selected, parse_square("e2"))
        self.assertEqual(set(app.targets), {parse_square("e3"), parse_square("e4")})
        self.click_square(app, "e4")
        self.assertEqual(game.sans, ["e4"])
        self.let_bot_move(app)
        self.assertEqual(len(game.sans), 2)
        self.assertEqual(game.awaiting, "human_move")

    def test_drag_and_drop_moves(self) -> None:
        """Pressing on g1 and releasing on f3 plays Nf3."""

        app = self.make_app()
        game = self.start(app)
        app._handle_press(self.centre(app, "g1"))
        self.assertTrue(app.dragging)
        motion = pygame.event.Event(pygame.MOUSEMOTION, pos=self.centre(app, "f3"), rel=(0, 0), buttons=(1, 0, 0))
        app._handle_event(motion)
        app._draw()
        app._handle_release(self.centre(app, "f3"))
        self.assertEqual(game.sans, ["Nf3"])

    def test_a_wrong_square_drops_the_selection(self) -> None:
        """Clicking a square the piece cannot reach deselects it without moving."""

        app = self.make_app()
        game = self.start(app)
        self.click_square(app, "e2")
        self.click_square(app, "e5")
        self.assertIsNone(app.selected)
        self.assertEqual(game.sans, [])
        app._handle_release(self.centre(app, "e5"))

    def test_capture_targets_are_marked(self) -> None:
        """Reachable enemy pieces (and en passant) are marked as captures."""

        app = self.make_app()
        self.start(app, fen="4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1")
        self.click_square(app, "e5")
        self.assertEqual(app.targets, {parse_square("e6"): False, parse_square("d6"): True})

    def test_nothing_moves_while_the_bot_is_to_move(self) -> None:
        """A human playing black cannot pick up pieces before the bot's first move."""

        app = self.make_app()
        self.start(app, colour=BLACK)
        self.click_square(app, "e7")
        self.assertIsNone(app.selected)
        self.click(app, (5, 5))  # off the board: nothing happens

    def test_promotion_picker_by_click_key_and_escape(self) -> None:
        """A pawn reaching the last rank opens the picker; a click, a key or Esc resolves it."""

        # By mouse: a click on the knight tile promotes to a knight.
        app = self.make_app()
        game = self.start(app, fen="4k3/1P6/8/8/8/8/8/4K3 w - - 0 1")
        self.click_square(app, "b7")
        self.click_square(app, "b8")
        self.assertEqual(len(app.promotion_moves), 4)
        self.assertEqual(app.buttons(), [])
        app._draw()
        knight_tile = dict(main._promotion_rects(app.view))[KNIGHT]
        self.click(app, knight_tile.center)
        self.assertEqual(game.sans[-1], "b8=N")
        # By keyboard: Esc closes the picker without moving, and Q picks the
        # queen.
        app2 = self.make_app()
        game2 = self.start(app2, fen="4k3/1P6/8/8/8/8/8/4K3 w - - 0 1")
        self.click_square(app2, "b7")
        self.click_square(app2, "b8")
        app2._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
        self.assertEqual(app2.promotion_moves, [])
        self.click_square(app2, "b7")
        self.click_square(app2, "b8")
        app2._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_q, mod=0))
        self.assertEqual(game2.sans[-1], "b8=Q+")
        # By clicking away: the picker closes, and a stray promotion does
        # nothing.
        app3 = self.make_app()
        self.start(app3, fen="4k3/1P6/8/8/8/8/8/4K3 w - - 0 1")
        self.click_square(app3, "b7")
        self.click_square(app3, "b8")
        self.click(app3, (5, 5))  # clicking away closes the picker
        self.assertEqual(app3.promotion_moves, [])
        app3._promote(QUEEN)  # nothing open: no effect

    def test_escape_drops_a_selection_then_leaves_the_game(self) -> None:
        """The first Esc deselects; the next one returns to the menu (the game stays saved)."""

        app = self.make_app()
        self.start(app)
        self.click_square(app, "e2")
        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
        self.assertIsNone(app.selected)
        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
        self.assertEqual(app.screen, "menu")
        self.assertTrue(self.button(app, "resume").enabled)

    def test_flip_by_key_and_button(self) -> None:
        """F and the Flip button turn the board around."""

        app = self.make_app()
        self.start(app)
        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_f, mod=0))
        self.assertTrue(app.view.flipped)
        self.press_button(app, "flip")
        self.assertFalse(app.view.flipped)


class TakebackAndResignTests(AppTestCase):
    """Takeback and the two-click Resign."""

    def test_takeback_returns_to_the_humans_turn(self) -> None:
        """After 1. e4 and the bot's reply, Takeback (or Ctrl+Z) undoes both."""

        app = self.make_app()
        game = self.start(app)
        self.assertFalse(self.button(app, "takeback").enabled)
        self.click_square(app, "e2")
        self.click_square(app, "e4")
        self.let_bot_move(app)
        self.press_button(app, "takeback")
        self.assertEqual(game.sans, [])
        self.assertEqual(app.message, "Move taken back.")
        self.click_square(app, "d2")
        self.click_square(app, "d4")
        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_z, mod=pygame.KMOD_CTRL))
        self.assertEqual(game.takebacks, 2)

    def test_takeback_closes_an_open_promotion_picker(self) -> None:
        """Ctrl+Z with the picker open closes it, so a stale promotion can never be played."""

        app = self.make_app()
        game = self.start(app, fen="4k3/8/P7/8/8/8/8/7K w - - 0 1")
        self.click_square(app, "a6")
        self.click_square(app, "a7")
        self.let_bot_move(app)
        app._update(main.MOVE_ANIM_MS)  # let the bot's move finish gliding
        self.click_square(app, "a7")
        self.click_square(app, "a8")
        self.assertEqual(len(app.promotion_moves), 4)
        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_z, mod=pygame.KMOD_CTRL))
        self.assertEqual(app.promotion_moves, [])
        self.assertEqual(game.sans, [])
        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_q, mod=0))
        self.assertEqual(game.sans, [])

    def test_resign_needs_a_second_click_in_time(self) -> None:
        """The first click arms Resign; it disarms after a while; two quick clicks resign."""

        app = self.make_app()
        game = self.start(app)
        self.press_button(app, "resign")
        self.assertEqual(self.button(app, "resign").text, "Confirm?")
        app._update(main.RESIGN_CONFIRM_MS)
        self.assertEqual(self.button(app, "resign").text, "Resign")
        self.press_button(app, "resign")
        self.press_button(app, "resign")
        self.assertEqual(app.screen, "over")
        self.assertEqual(game.result_for_human(), "loss")
        stats = json.loads((self.save_dir / "stats.json").read_text(encoding="utf-8"))
        self.assertEqual(stats["results"]["1"]["losses"], 1)
        self.assertFalse((self.save_dir / "savegame.json").exists())


class BotResignsTests(AppTestCase):
    """A bot that knows it is lost stops the game instead of playing on to mate."""

    def test_a_hopeless_bot_resigns(self) -> None:
        """King against queen and rook: within a few moves the bot gives up and the human has won."""

        app = self.make_app()
        game = self.start(app, fen="7k/8/8/8/8/8/PPP5/KQR5 w - - 0 1")
        # Quiet pawn moves are enough: they give the bot time to see a hopeless
        # score several turns in a row, which is what makes it resign.
        for san in ("a3", "b3", "c3", "a4", "b4", "c4"):
            if game.outcome is not None:
                break
            app._play_move(game.position.parse_san(san))
            app._update(main.MOVE_ANIM_MS)
            self.let_bot_move(app)
            app._update(main.MOVE_ANIM_MS)
        assert game.outcome is not None
        self.assertEqual((game.outcome.reason, game.result_for_human()), ("resignation", "win"))
        self.assertLessEqual(len(game.sans), 8)
        self.assertEqual(app.screen, "over")
        self.assertEqual(app._status_text(), "You win - Level 1 resigned.")
        self.assertEqual(app.stats["results"]["1"]["wins"], 1)
        app._draw()

    def test_a_level_10_resignation_wakes_the_final_boss(self) -> None:
        """A resignation is a full win, so a clean one at Level 10 unlocks Level 11."""

        app = self.make_app()
        self.start(app, level=10, colour=BLACK)
        # The bot thinks with Level 1's settings here, only to keep the test
        # fast; the game itself is still a Level 10 game.
        with mock.patch.object(main, "level_settings", return_value=LEVELS[0]), \
                mock.patch.object(main, "should_resign", return_value=True):
            app._update(1)
            app._update(BOT_MIN_DELAY_MS)
        self.assertTrue(app.stats["final_boss_unlocked"])

    def test_stockfish_is_trusted_sooner_than_our_engine(self) -> None:
        """The limit follows whichever engine really plays the level, not the level's number."""

        app = self.make_app()
        self.assertEqual(app._resign_limit(1), RESIGN_CP)
        self.assertEqual(app._resign_limit(6), RESIGN_CP)  # no Stockfish here, so our engine plays Level 6
        app.stockfish = mock.Mock(broken=False)
        self.assertEqual(app._resign_limit(1), RESIGN_CP)
        self.assertEqual(app._resign_limit(6), STOCKFISH_RESIGN_CP)
        app.stockfish.broken = True
        self.assertEqual(app._resign_limit(6), RESIGN_CP)

    def test_bots_playing_each_other_never_resign(self) -> None:
        """With no human to spare, the autotest's game runs its course."""

        app = self.make_app()
        app.start_game(ChessGame(human_colour=None, level=1))
        with mock.patch.object(main, "should_resign", return_value=True):
            app._update(1)
            app._update(BOT_MIN_DELAY_MS)
        assert app.game is not None
        self.assertIsNone(app.game.outcome)

    def test_the_result_replaces_an_old_message(self) -> None:
        """A leftover note such as "Move taken back." does not hide how the game ended."""

        app = self.make_app()
        self.start(app)
        app.message = "Move taken back."
        self.press_button(app, "resign")
        self.press_button(app, "resign")
        self.assertEqual(app._status_text(), "You lost - by resignation.")

    def test_your_own_resignation_reads_as_before(self) -> None:
        """Losing by resigning does not claim that the bot resigned."""

        app = self.make_app()
        self.start(app)
        self.press_button(app, "resign")
        self.press_button(app, "resign")
        self.assertEqual(app._status_text(), "You lost - by resignation.")


class DrawOfferTests(AppTestCase):
    """Offer Draw, the bot's answer, and the bot's own offers."""

    # Level and late: one pawn each, nothing to win.
    LEVEL = "4k3/4p3/8/8/8/8/4P3/4K3 w - - 0 45"

    def offer(self, app: main.ChessApp) -> None:
        """Press Offer Draw and wait for the answer."""

        self.press_button(app, "offer_draw")
        app._update(BOT_MIN_DELAY_MS)

    def test_a_fair_offer_is_accepted(self) -> None:
        """In a level endgame the bot shakes hands, and the draw is recorded."""

        app = self.make_app()
        game = self.start(app, fen=self.LEVEL)
        self.press_button(app, "offer_draw")
        self.assertIn("considering", app._status_text())
        self.assertIsNone(game.outcome)  # it takes a moment to think, however quick the engine
        app._update(BOT_MIN_DELAY_MS)
        self.assertEqual((app.screen, app._status_text()), ("over", "Draw - by agreement."))
        self.assertEqual(app.stats["results"]["1"]["draws"], 1)
        app._draw()

    def test_a_winning_bot_declines_and_play_goes_on(self) -> None:
        """A queen up, the bot wants more; the button then rests, and the game is where it was."""

        app = self.make_app()
        game = self.start(app, fen="q3k3/8/8/8/8/8/4P3/4K3 w - - 0 45")
        self.offer(app)
        self.assertIsNone(game.outcome)
        self.assertEqual(app._status_text(), "Level 1 declines the draw.")
        self.assertFalse(self.button(app, "offer_draw").enabled)
        self.click_square(app, "e2")
        self.click_square(app, "e4")
        self.assertEqual(game.sans, ["e4"])

    def test_moving_before_the_answer_withdraws_the_offer(self) -> None:
        """The human may lose patience; the late answer is then ignored."""

        app = self.make_app()
        game = self.start(app, fen=self.LEVEL)
        self.press_button(app, "offer_draw")
        self.click_square(app, "e2")
        self.click_square(app, "e4")
        self.assertIsNone(game.draw_offer)
        self.let_bot_move(app)
        app._update(BOT_MIN_DELAY_MS)
        self.assertIsNone(game.outcome)

    def test_leaving_or_taking_back_forgets_the_question(self) -> None:
        """Nothing answers an offer from a game that is no longer on screen."""

        app = self.make_app()
        self.start(app, fen=self.LEVEL)
        self.press_button(app, "offer_draw")
        app._on_button("menu")
        app._update(BOT_MIN_DELAY_MS)
        self.assertEqual(app.screen, "menu")
        self.assertIsNone(app.judge)

    def test_the_bot_offers_and_the_human_accepts(self) -> None:
        """The offer comes with the bot's move; the button turns into Accept."""

        app = self.make_app()
        game = self.start(app, fen=self.LEVEL)
        # Real offers need a long run of level scores, so the rule is made to
        # say yes at once.
        with mock.patch.object(main, "should_offer_draw", return_value=True):
            app._play_move(game.position.parse_san("e4"))
            app._update(main.MOVE_ANIM_MS)
            self.let_bot_move(app)
        self.assertEqual(game.draw_offer, BLACK)
        self.assertEqual(app._status_text(), "Level 1 offers a draw. Accept, or play on.")
        accept = self.button(app, "accept_draw")
        self.assertEqual(accept.text, "Accept")
        app._draw()
        # A point just inside the button's corner is clear of its label, so the
        # pixel there shows the button's own colour.
        corner = app.window.real_point((accept.rect.x + 12, accept.rect.y + 12))
        self.assertEqual(app.window.surface.get_at(corner)[:3], GOLD)
        self.press_button(app, "accept_draw")
        self.assertEqual((app.screen, app._status_text()), ("over", "Draw - by agreement."))

    def test_playing_on_declines_the_bots_offer(self) -> None:
        """No dialog to dismiss: just move."""

        app = self.make_app()
        game = self.start(app, fen=self.LEVEL)
        with mock.patch.object(main, "should_offer_draw", return_value=True):
            app._play_move(game.position.parse_san("e4"))
            app._update(main.MOVE_ANIM_MS)
            self.let_bot_move(app)
        app._update(main.MOVE_ANIM_MS)
        app._play_move(game.legal_moves()[0])
        self.assertIsNone(game.draw_offer)
        self.assertIsNone(game.outcome)

    def test_a_failing_judge_declines(self) -> None:
        """If the bot cannot form an opinion it says no, and the reason is logged."""

        app = self.make_app()
        self.start(app, fen=self.LEVEL)
        with mock.patch("engine.search", side_effect=RuntimeError("no idea")):
            self.offer(app)
        self.assertEqual(app._status_text(), "Level 1 declines the draw.")
        self.assertIn("no idea", (self.save_dir / "error.log").read_text(encoding="utf-8"))


class ResultTests(AppTestCase):
    """Results are recorded once, and a clean Level 10 win wakes the Final Boss."""

    def test_a_clean_level_10_win_unlocks_the_final_boss(self) -> None:
        """Mating at Level 10 without takebacks unlocks level 11 and saves it."""

        app = self.make_app()
        game = self.start(app, level=LEVEL_COUNT, fen=MATE_IN_ONE)
        with mock.patch.object(app.sounds, "play") as play:
            app._play_move(game.position.parse_san("Qg7#"))
        play.assert_any_call("unlock")
        self.assertTrue(app.just_unlocked)
        app._draw()
        stats = json.loads((self.save_dir / "stats.json").read_text(encoding="utf-8"))
        self.assertTrue(stats["final_boss_unlocked"])
        self.assertEqual(stats["results"][str(LEVEL_COUNT)]["wins"], 1)
        app._finish()  # a second call records nothing more
        self.assertEqual(app.stats["results"][str(LEVEL_COUNT)]["wins"], 1)

    def test_a_win_with_takebacks_does_not_unlock(self) -> None:
        """A Level 10 win that used a takeback is a win, but the boss stays asleep."""

        app = self.make_app()
        game = self.start(app, level=LEVEL_COUNT, fen="7k/8/6K1/8/8/8/8/5Q2 w - - 0 1")
        app._play_move(game.position.parse_san("Qe2"))
        self.press_button(app, "takeback")
        app._play_move(game.position.parse_san("Qf8#"))
        self.assertEqual(game.result_for_human(), "win")
        self.assertFalse(app.stats["final_boss_unlocked"])
        app._draw()

    def test_jingles_for_each_result(self) -> None:
        """A loss plays "lose" and a draw plays "draw"."""

        app = self.make_app()
        lost = self.start(app, colour=BLACK, fen="7k/5Q2/6K1/8/8/8/8/8 w - - 0 1")
        with mock.patch.object(app.sounds, "play") as play:
            app._play_move(lost.position.parse_san("Qg7#"))
        play.assert_any_call("lose")
        drawn = self.start(app, colour=WHITE, fen="7k/8/6K1/5Q2/8/8/8/8 w - - 0 1")
        with mock.patch.object(app.sounds, "play") as play:
            app._play_move(drawn.position.parse_san("Qf7"))
        play.assert_any_call("draw")

    def test_rematch_swaps_colours_and_new_game_goes_to_setup(self) -> None:
        """Rematch plays the same level with the other colour; New Game opens setup."""

        app = self.make_app()
        game = self.start(app, level=3)
        app._on_button("resign")
        app._on_button("resign")
        self.press_button(app, "rematch")
        assert app.game is not None
        self.assertEqual((app.game.human_colour, app.game.level), (BLACK, 3))
        self.assertIsNot(app.game, game)
        app._on_button("resign")
        app._on_button("resign")
        self.press_button(app, "new_game")
        self.assertEqual(app.screen, "setup")

    def test_rematch_without_a_human_goes_to_setup(self) -> None:
        """A finished bot-only game has no colours to swap."""

        app = self.make_app()
        app.start_game(ChessGame(human_colour=None, level=1, start_fen="8/8/8/4k3/8/8/8/4K3 w - - 0 1"))
        self.assertEqual(app.screen, "over")
        app._on_button("rematch")
        self.assertEqual(app.screen, "setup")


class BotPacingTests(AppTestCase):
    """The bot waits a moment, is stopped when slow, and never stalls the game."""

    def test_the_bot_waits_its_minimum_delay(self) -> None:
        """A finished search is held back until the minimum delay has passed."""

        app = self.make_app()
        game = self.start(app, colour=BLACK)
        app._update(16)  # starts the worker (which thinks at once here)
        app._update(16)
        self.assertEqual(game.sans, [])
        app._update(BOT_MIN_DELAY_MS)
        self.assertEqual(len(game.sans), 1)

    def test_a_slow_bot_is_told_to_stop(self) -> None:
        """Past the think-time cap the worker is asked for its best move so far."""

        app = self.make_app()
        self.start(app, colour=BLACK)
        worker = mock.Mock(done=False, move=None, error=None)
        with mock.patch.object(main, "BotWorker", return_value=worker):
            app._update(16)
            app._update(BOT_MAX_THINK_MS)
        worker.stop.assert_called()

    def test_a_failed_search_is_logged_and_a_legal_move_played(self) -> None:
        """If the bot errors, the game logs it and plays a legal move instead of hanging."""

        app = self.make_app()
        game = self.start(app, colour=BLACK)
        worker = mock.Mock(done=True, move=None, error=RuntimeError("boom"))
        with mock.patch.object(main, "BotWorker", return_value=worker):
            app._update(16)
            app._update(BOT_MIN_DELAY_MS)
        self.assertEqual(len(game.sans), 1)
        self.assertIn("boom", (self.save_dir / "error.log").read_text(encoding="utf-8"))


class StockfishLevelTests(AppTestCase):
    """Levels 6-11 ask Stockfish, and say so when our engine has to stand in."""

    def fake_session(self, mode: str) -> StockfishSession:
        """Return a session driving the fake UCI engine in ``mode``."""

        log = self.save_dir.parent / "uci.log"
        session = StockfishSession([sys.executable, str(FAKE_UCI), mode, str(log)])
        self.addCleanup(session.close)
        return session

    def test_a_stockfish_level_plays_stockfish_moves(self) -> None:
        """At Level 6 the bot's move comes from the engine."""

        app = self.make_app()
        app.stockfish = self.fake_session("good")
        game = self.start(app, colour=BLACK, level=6)
        self.let_bot_move(app)
        self.assertEqual(game.sans, ["e4"])
        self.assertIsNone(app._stockfish_note(6))

    def test_a_crashing_stockfish_is_logged_and_noticed(self) -> None:
        """A crash is logged, our engine still moves, and the panel says what happened."""

        app = self.make_app()
        app.stockfish = self.fake_session("crash")
        game = self.start(app, colour=BLACK, level=6)
        self.let_bot_move(app)
        self.assertEqual(len(game.sans), 1)
        self.assertIn("Stockfish failed", (self.save_dir / "error.log").read_text(encoding="utf-8"))
        self.assertIn("stopped responding", app._stockfish_note(6) or "")
        app._draw()

    def test_without_stockfish_the_levels_carry_a_note(self) -> None:
        """No Stockfish: levels 6-11 explain that our engine plays them; 1-5 need no note."""

        app = self.make_app()
        self.assertIsNone(app.stockfish)
        self.assertIsNone(app._stockfish_note(5))
        self.assertIn("not found", app._stockfish_note(6) or "")
        self.assertIn("not found", app._stockfish_note(FINAL_BOSS_LEVEL) or "")
        self.assertEqual(app._strength_text(3), "about 1020 Elo")
        self.assertEqual(app._strength_text(6), "1360 Elo - Stockfish")
        self.assertEqual(app._strength_text(FINAL_BOSS_LEVEL), "about 2850 Elo - Stockfish")
        app._on_button("play")
        app.setup_level = 7
        app._draw()
        self.start(app, level=7)
        app._draw()

    def test_the_session_is_closed_when_the_app_stops(self) -> None:
        """Quitting the loop shuts Stockfish down."""

        app = self.make_app()
        app.stockfish = mock.Mock()
        pygame.event.post(pygame.event.Event(pygame.QUIT))
        app.run()
        app.stockfish.close.assert_called_once()

    def test_a_found_stockfish_gets_a_session(self) -> None:
        """When a binary is found the app prepares (but does not start) a session."""

        with mock.patch.object(main, "find_stockfish", return_value="/opt/stockfish"):
            app = self.make_app()
        self.assertIsInstance(app.stockfish, StockfishSession)


class LearnTests(AppTestCase):
    """The Learn screen lists lessons by tier, pages through them, and remembers what was read."""

    def test_open_a_lesson_page_through_it_and_mark_it_read(self) -> None:
        """Advanced, then The Lucena position: Next pages through, Done marks it read and saves."""

        app = self.make_app()
        self.press_button(app, "learn")
        self.assertEqual(app.screen, "learn")
        app._draw()
        self.press_button(app, "tier_Advanced")
        self.press_button(app, "lesson_lucena")
        self.assertEqual((app.screen, app.page_index), ("lesson", 0))
        self.assertFalse(self.button(app, "page_prev").enabled)
        app._draw()
        # This lesson has two pages, so the second one is the last and its Next
        # button says Done.
        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_RIGHT, mod=0))
        self.assertEqual(app.page_index, 1)
        self.assertEqual(self.button(app, "page_next").text, "Done")
        app._draw()
        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_LEFT, mod=0))
        self.assertEqual(app.page_index, 0)
        # Forward once more, then Done.
        self.press_button(app, "page_next")
        self.press_button(app, "page_next")
        self.assertEqual(app.screen, "learn")
        stats = json.loads((self.save_dir / "stats.json").read_text(encoding="utf-8"))
        self.assertEqual(stats["lessons_read"], ["lucena"])
        app._draw()

    def test_escape_backs_out_of_lessons(self) -> None:
        """Esc leaves a lesson for the list, and the list for the menu."""

        app = self.make_app()
        app._on_button("learn")
        app._on_button("lesson_board")
        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
        self.assertEqual(app.screen, "learn")
        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
        self.assertEqual(app.screen, "menu")


# Two small puzzles with known answers: name, title, position, solution (the
# solver's moves and the replies in turn, in UCI text) and difficulty.
TEST_PUZZLES = (
    puzzles.Puzzle("test-ladder", "Mate in 2", "6k1/8/8/8/8/8/R7/1R4K1 w - - 0 1", ("b1b7", "g8f8", "a2a8"), 2),
    puzzles.Puzzle("test-black", "Mate in 1", "r5k1/8/8/8/8/8/5PPP/6K1 b - - 0 1", ("a8a1",), 1),
)


class PuzzleScreenTests(AppTestCase):
    """Puzzles: right moves advance with the reply played for you, wrong ones are refused."""

    def setUp(self) -> None:
        """Use two small known puzzles instead of the shipped set."""

        super().setUp()
        patcher = mock.patch.object(main, "PUZZLES", TEST_PUZZLES)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_solve_a_puzzle_with_the_reply_played_for_you(self) -> None:
        """A wrong move is refused; the right ones solve it, and the solve is saved but no game is."""

        app = self.make_app()
        self.press_button(app, "puzzles")
        self.assertEqual(app.screen, "puzzle")
        app._draw()
        # 1. Ra7 is legal but is not the solution.
        self.click_square(app, "a2")
        self.click_square(app, "a7")
        self.assertIn("Not quite", app.message)
        # 1. Rb7 is; after a short wait the game plays black's king move
        # itself.
        self.click_square(app, "b1")
        self.click_square(app, "b7")
        self.assertIn("Good move", app.message)
        app._update(16)  # the move's animation finishes first (the bot never moves here)
        app.anim = None
        app._update(PUZZLE_REPLY_DELAY_MS)
        assert app.game is not None
        self.assertEqual(len(app.game.sans), 2)
        app.anim = None
        # 2. Ra8 is mate, which solves it.
        self.click_square(app, "a2")
        self.click_square(app, "a8")
        self.assertIn("Solved", app.message)
        self.assertEqual(app.screen, "puzzle")
        stats = json.loads((self.save_dir / "stats.json").read_text(encoding="utf-8"))
        self.assertEqual(stats["puzzles_solved"], ["test-ladder"])
        self.assertFalse((self.save_dir / "savegame.json").exists())
        app._draw()

    def test_hint_retry_and_moving_between_puzzles(self) -> None:
        """Hint rings the piece to move; Next opens the black puzzle flipped; Retry starts over."""

        app = self.make_app()
        app.stats["puzzles_solved"] = ["test-ladder"]
        app._on_button("puzzles")  # opens the first unsolved puzzle
        self.assertEqual(app.puzzle_index, 1)
        self.assertTrue(app.view.flipped)
        self.press_button(app, "puzzle_prev")
        self.assertEqual(app.puzzle_index, 0)
        self.press_button(app, "hint")
        self.assertEqual(app.hint_square, parse_square("b1"))
        app._draw()
        self.click_square(app, "b1")
        self.click_square(app, "b7")
        self.press_button(app, "retry")
        assert app.game is not None
        self.assertEqual(app.game.sans, [])
        self.press_button(app, "puzzle_next")
        self.assertFalse(self.button(app, "puzzle_next").enabled)
        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_ESCAPE, mod=0))
        self.assertEqual(app.screen, "menu")

    def test_unknown_saved_names_are_dropped(self) -> None:
        """Stats keep only lessons and puzzles that exist, each once."""

        self.save_dir.mkdir(parents=True)
        (self.save_dir / "stats.json").write_text(json.dumps({
            "lessons_read": ["board", "board", "nope", 3], "puzzles_solved": ["test-black", "gone"]}), encoding="utf-8")
        stats = main.load_stats()
        self.assertEqual((stats["lessons_read"], stats["puzzles_solved"]), (["board"], ["test-black"]))


class PersistenceTests(AppTestCase):
    """Games and stats are saved and restored, and damaged files are handled."""

    def test_resume_restores_the_saved_game(self) -> None:
        """A game left mid-way can be resumed from the menu, bot thinking included."""

        app = self.make_app()
        self.start(app, level=4)
        self.click_square(app, "e2")
        self.click_square(app, "e4")
        app._on_button("menu")
        again = self.make_app()
        self.assertTrue(self.button(again, "resume").enabled)
        self.press_button(again, "resume")
        assert again.game is not None
        self.assertEqual((again.game.sans, again.game.level), (["e4"], 4))
        self.let_bot_move(again)

    def test_a_damaged_save_is_set_aside_and_resume_greys_out(self) -> None:
        """Bad JSON is logged and renamed, so Resume no longer offers it."""

        self.save_dir.mkdir(parents=True)
        (self.save_dir / "savegame.json").write_text("{not json", encoding="utf-8")
        app = self.make_app()
        self.press_button(app, "resume")
        self.assertEqual(app.screen, "menu")
        self.assertFalse(main.has_saved_game())
        self.assertTrue((self.save_dir / "savegame.bad.json").exists())
        self.assertTrue((self.save_dir / "error.log").exists())

    def test_a_read_error_leaves_the_save_alone(self) -> None:
        """A temporarily locked file is logged but not renamed."""

        self.save_dir.mkdir(parents=True)
        (self.save_dir / "savegame.json").write_text("{}", encoding="utf-8")
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError("locked")):
            self.assertIsNone(main.load_saved_game())
        self.assertTrue(main.has_saved_game())

    def test_a_non_persisting_app_never_writes(self) -> None:
        """Starting, moving, resigning, muting and saving write nothing at all."""

        self.save_dir.mkdir(parents=True)
        (self.save_dir / "savegame.json").write_text("{broken", encoding="utf-8")
        before = self.files()
        app = self.make_app(persist=False)
        # Everything below would normally write a file: setting a broken save
        # aside, saving a game, the sound setting, a result, an unlock, and the
        # error log.
        app._on_button("resume")
        self.start(app)
        self.click_square(app, "e2")
        self.click_square(app, "e4")
        self.let_bot_move(app)
        app._toggle_sound()
        app._on_button("resign")
        app._on_button("resign")
        game = self.start(app, level=LEVEL_COUNT, fen=MATE_IN_ONE)
        app._play_move(game.position.parse_san("Qg7#"))
        self.assertTrue(app.stats["final_boss_unlocked"])
        # A failed search is normally logged, so it is the last thing to try.
        worker = mock.Mock(done=True, move=None, error=RuntimeError("boom"))
        self.start(app, colour=BLACK)
        with mock.patch.object(main, "BotWorker", return_value=worker):
            app._update(16)
            app._update(BOT_MIN_DELAY_MS)
        self.assertEqual(self.files(), before)

    def test_damaged_stats_are_repaired_field_by_field(self) -> None:
        """Bad counters reset to 0, the boss stays locked unless truly true, sound stays on."""

        self.save_dir.mkdir(parents=True)
        # `"level": true` is a trap: Python counts True as the number 1, but it
        # is not a level anybody chose.
        (self.save_dir / "stats.json").write_text(json.dumps({
            "results": {"1": {"wins": "lots", "losses": 2, "draws": -4}, "2": "nope"},
            "final_boss_unlocked": "yes",
            "level": True,
            "colour": "purple",
            "sound": "maybe",
        }), encoding="utf-8")
        stats = main.load_stats()
        self.assertEqual(stats["results"]["1"], {"wins": 0, "losses": 2, "draws": 0})
        self.assertEqual(stats["results"]["2"], {"wins": 0, "losses": 0, "draws": 0})
        self.assertFalse(stats["final_boss_unlocked"])
        self.assertEqual((stats["level"], stats["colour"], stats["sound"]), (1, "white", True))
        # Whole files that make no sense: the wrong kind of JSON, no JSON at
        # all, and lists nested so deep that the JSON reader gives up.
        for text in ("[1, 2]", "not json", "[" * 5000):
            (self.save_dir / "stats.json").write_text(text, encoding="utf-8")
            with self.subTest(text=text[:10]):
                self.assertEqual(main.load_stats()["level"], 1)

    def test_ctrl_m_toggles_sound_and_remembers_it(self) -> None:
        """Muting is saved, so the next app starts muted; unmuting clicks."""

        app = self.make_app()
        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_m, mod=pygame.KMOD_CTRL))
        self.assertFalse(app.sound_on)
        self.assertTrue(self.make_app().sounds.muted)
        with mock.patch.object(app.sounds, "play") as play:
            self.press_button(app, "toggle_sound")
        self.assertTrue(app.sound_on)
        play.assert_any_call("click")

    def test_save_write_failures_are_logged_not_raised(self) -> None:
        """A disk error while saving goes to error.log; the game carries on."""

        app = self.make_app()
        self.start(app)
        with mock.patch.object(Path, "write_text", side_effect=OSError("disk full")):
            main.save_stats(app.stats)
        self.assertIn("disk full", (self.save_dir / "error.log").read_text(encoding="utf-8"))
        with mock.patch.object(Path, "open", side_effect=OSError("no log either")):
            main._log_error(ValueError("lost"))


class DrawingAndWindowTests(AppTestCase):
    """Every screen draws, the window fits the desktop, and the autotest loop runs."""

    def test_every_screen_draws(self) -> None:
        """Menu, setup (locked and unlocked), play (check, animation, drag) and over all draw."""

        app = self.make_app()
        app._draw()
        app._on_button("play")
        app._draw()
        app.stats["final_boss_unlocked"] = True
        app.setup_level = FINAL_BOSS_LEVEL
        app._draw()
        self.start(app, colour=BLACK)
        self.let_bot_move(app)
        app._draw()
        # A king in check gets a red glow.
        checked = self.start(app, colour=BLACK, fen="4k3/8/8/8/8/8/8/4R1K1 b - - 0 1")
        self.assertTrue(checked.position.in_check())
        app._draw()
        # A move played without the window has no animation; one played through
        # it is drawn part-way across the board.
        opened = self.start(app)
        opened.play(opened.position.parse_san("e4"))
        app._draw()
        app._play_move(opened.position.parse_san("e5"))
        app._draw()
        app._update(1)
        app._draw()

    def test_window_fits_and_points_map_both_ways(self) -> None:
        """The window shrinks to a small desktop, and clicks map back to the canvas."""

        self.assertEqual(main._fit_window_size((4000, 3000)), (SCREEN_WIDTH, SCREEN_HEIGHT))
        width, height = main._fit_window_size((1366, 768), (16, 40))
        self.assertLessEqual(height, 768 - 40)
        point = main._logical_to_window_point((640, 450), (width, height))
        back = main._window_to_logical_point(point, (width, height))
        # Going to window pixels and back rounds twice, so the point may land a
        # pixel or two away.
        self.assertLessEqual(abs(back[0] - 640) + abs(back[1] - 450), 4)
        self.assertEqual(main._window_to_logical_point((-5, 99999), (width, height)), (0, SCREEN_HEIGHT - 1))
        self.assertGreater(main._desktop_work_area_size()[0], 0)

    def test_the_icon_loads_or_falls_back(self) -> None:
        """A missing icon file falls back to the drawn knight."""

        with mock.patch.object(main, "_resource_path", return_value="/no/such/icon.png"):
            self.assertEqual(main._load_icon().get_size(), (64, 64))

    def test_a_short_bot_only_run_finishes(self) -> None:
        """The autotest loop plays bot moves every frame and exits cleanly."""

        app = self.make_app(persist=False)
        app.start_game(ChessGame(human_colour=None, level=1))
        pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=(5, 5)))
        pygame.event.post(pygame.event.Event(pygame.MOUSEBUTTONUP, button=1, pos=(5, 5)))
        pygame.event.post(pygame.event.Event(pygame.KEYDOWN, key=pygame.K_f, mod=0))
        app.run(max_frames=12)
        assert app.game is not None
        self.assertGreater(len(app.game.sans), 3)
        pygame.event.post(pygame.event.Event(pygame.QUIT))
        app.run()
        self.assertFalse(app.running)

    def test_event_sounds_skip_game_over(self) -> None:
        """Game over has its own jingle, so it is not mapped to an effect."""

        self.assertEqual(main.event_sounds(["capture", "check", "game_over"]), ["capture", "check"])


class ReviewGamesTests(AppTestCase):
    """Finished games are remembered, listed and replayed."""

    def setUp(self) -> None:
        """Keep the analysis short in these tests."""

        super().setUp()
        patcher = mock.patch("review.REVIEW_NODES", 1500)
        patcher.start()
        self.addCleanup(patcher.stop)

    def finish_a_game(self, app: main.ChessApp, colour: int = WHITE, level: int = 1) -> ChessGame:
        """Play 1. e4 e5 2. Nf3 and give up."""

        game = self.start(app, colour=colour, level=level)
        for san in ("e4", "e5", "Nf3"):
            app._play_move(game.position.parse_san(san))
        app.anim = None
        self.press_button(app, "resign")
        self.press_button(app, "resign")
        return game

    def key(self, app: main.ChessApp, key: int) -> None:
        """Press a key."""

        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=key, mod=0))

    def test_nothing_to_review_yet(self) -> None:
        """A fresh install shows an empty list with a hint, not an error."""

        app = self.make_app()
        self.press_button(app, "history")
        self.assertEqual([button.key for button in app.buttons()], ["back"])
        app._draw()
        self.press_button(app, "back")
        self.assertEqual(app.screen, "menu")

    def test_the_last_five_games_are_kept_newest_first(self) -> None:
        """Six finished games leave five in history.json, and a new session still lists them."""

        app = self.make_app()
        for level in range(1, 7):
            self.finish_a_game(app, level=level)
        again = self.make_app()
        self.press_button(again, "history")
        self.assertEqual([r.game.level for r in again.review_screen.records], [6, 5, 4, 3, 2])
        self.assertEqual(len(json.loads((self.save_dir / "history.json").read_text(encoding="utf-8"))["games"]), 5)
        again._draw()

    def test_replaying_with_buttons_and_keys(self) -> None:
        """Forward, back, start and end move through the game; the board follows."""

        app = self.make_app()
        self.finish_a_game(app)
        self.press_button(app, "review")  # on the result plaque: straight to this game
        review = app.review_screen.review
        assert review is not None
        self.assertEqual((app.screen, review.ply), ("review", 0))
        app._draw()
        for key, ply in (("review_next", 1), ("review_end", 3), ("review_back", 2), ("review_start", 0)):
            self.press_button(app, key)
            with self.subTest(button=key):
                self.assertEqual(review.ply, ply)
            app._draw()
        for code, ply in ((pygame.K_RIGHT, 1), (pygame.K_END, 3), (pygame.K_LEFT, 2), (pygame.K_HOME, 0)):
            self.key(app, code)
            with self.subTest(key=code):
                self.assertEqual(review.ply, ply)

    def test_clicking_a_move_jumps_to_it(self) -> None:
        """Every move in the list is a link to the position after it."""

        app = self.make_app()
        self.finish_a_game(app)
        self.press_button(app, "review")
        review = app.review_screen.review
        assert review is not None
        for ply, rect in app.review_screen.move_rects():
            self.click(app, rect.center)
            with self.subTest(ply=ply):
                self.assertEqual(review.ply, ply)
        self.assertEqual(ply, 3)

    def test_a_black_players_game_is_shown_from_blacks_side(self) -> None:
        """The board is the way up it was played; F and the button turn it."""

        app = self.make_app()
        self.finish_a_game(app, colour=BLACK)
        self.press_button(app, "review")
        self.assertTrue(app.review_screen.view.flipped)
        self.key(app, pygame.K_f)
        self.assertFalse(app.review_screen.view.flipped)
        self.press_button(app, "review_flip")
        self.assertTrue(app.review_screen.view.flipped)

    def analyse(self, app: main.ChessApp) -> None:
        """Let the analysis of the open game finish (it runs inside the frame in tests)."""

        app._update(1)
        app._update(1)

    def test_the_open_game_is_analysed_once_and_kept(self) -> None:
        """Opening a review analyses it; the result is saved, so the next session shows it at once."""

        app = self.make_app()
        self.finish_a_game(app)
        self.press_button(app, "review")
        self.analyse(app)
        record = app.review_screen.records[0]
        # Three moves make four positions, the start included, and each is
        # looked at once.
        self.assertEqual(len(record.looks), 4)
        app._draw()
        again = self.make_app()
        self.press_button(again, "history")
        self.assertEqual(again.review_screen.records[0].looks, record.looks)
        with mock.patch("engine.search", side_effect=AssertionError("analysed twice")):
            self.press_button(again, "record_0")
            self.analyse(again)

    def test_mistakes_are_marked_and_linked(self) -> None:
        """Next Mistake walks through the player's own slips and explains each."""

        app = self.make_app()
        game = self.start(app, colour=BLACK)
        # Scholar's Mate: black's third move, 3...Nf6, allows 4. Qxf7#. It is
        # the sixth half-move of the game, hence step 6 below.
        for san in ["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6", "Qxf7#"]:
            app._play_move(game.position.parse_san(san))
        self.assertEqual(app.screen, "over")
        self.press_button(app, "review")
        self.assertFalse(self.button(app, "review_slip").enabled)  # nothing known yet
        self.analyse(app)
        review = app.review_screen.review
        assert review is not None
        self.press_button(app, "review_slip")
        self.assertEqual(review.ply, 6)
        self.assertRegex(app.review_screen.comment(), r"Nf6 was a blunder\. Better: \S+")
        app._draw()
        self.assertFalse(self.button(app, "review_slip").enabled)

    def test_leaving_stops_the_analysis_and_keeps_its_progress(self) -> None:
        """No engine keeps running behind the menu, and nothing is worked out twice."""

        for leave in ("history", "menu", "quit"):
            app = self.make_app()
            self.finish_a_game(app)
            self.press_button(app, "review")
            worker = mock.Mock(looks=[Look(20, "e2e4")], done=False, error=None)
            app.review_screen.worker = worker
            if leave == "quit":
                app.run(max_frames=1)
            else:
                app._update(1)
                app._on_button(leave)
            with self.subTest(leave=leave):
                worker.stop.assert_called_once()
                self.assertIsNone(app.review_screen.worker)
                saved = json.loads((self.save_dir / "history.json").read_text(encoding="utf-8"))
                self.assertEqual(saved["games"][0]["looks"], [[20, "e2e4"]])

    def test_a_failed_analysis_is_logged_and_the_replay_still_works(self) -> None:
        """An engine error costs the marks, not the game."""

        app = self.make_app()
        self.finish_a_game(app)
        with mock.patch("engine.search", side_effect=RuntimeError("no idea")):
            self.press_button(app, "review")
            self.analyse(app)
        self.assertIn("no idea", (self.save_dir / "error.log").read_text(encoding="utf-8"))
        self.press_button(app, "review_next")
        app._draw()

    def test_escape_goes_back_one_screen_at_a_time(self) -> None:
        """Review, then the list, then the menu."""

        app = self.make_app()
        self.finish_a_game(app)
        app._on_button("menu")
        self.press_button(app, "history")
        self.press_button(app, "record_0")
        self.assertEqual(app.screen, "review")
        for screen in ("history", "menu"):
            self.key(app, pygame.K_ESCAPE)
            self.assertEqual(app.screen, screen)

    def test_a_non_persisting_app_remembers_nothing_on_disk(self) -> None:
        """Its games can be reviewed until it closes, but no file appears."""

        app = self.make_app(persist=False)
        self.finish_a_game(app)
        self.press_button(app, "review")
        self.assertEqual(app.screen, "review")
        self.assertEqual(self.files(), {})

    def test_bot_only_games_and_puzzles_are_not_remembered(self) -> None:
        """Only games the player played are worth studying."""

        app = self.make_app()
        app.start_game(ChessGame(human_colour=None, level=1, start_fen=MATE_IN_ONE))
        app._play_move(app.game.position.parse_san("Qg7#") if app.game else 0)
        self.assertEqual(app.screen, "over")
        self.assertNotIn("review", [button.key for button in app.buttons()])
        self.assertNotIn("history.json", self.files())

    def test_a_damaged_history_costs_only_the_damaged_games(self) -> None:
        """The rest load, and each problem is logged once."""

        app = self.make_app()
        self.finish_a_game(app)
        self.finish_a_game(app)
        path = self.save_dir / "history.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        # Give the first of the two games an impossible move.
        data["games"][0]["game"]["moves"] = ["e2e5"]
        path.write_text(json.dumps(data), encoding="utf-8")
        app = self.make_app()
        self.press_button(app, "history")
        self.assertEqual(len(app.review_screen.records), 1)
        self.assertIn("e2e5", (self.save_dir / "error.log").read_text(encoding="utf-8"))
        # Files that cannot be read at all: cut-off JSON, bytes that are not
        # text, and lists nested far too deep.
        for junk in (b"{", b"\xff\xfe", b"[" * 100_000):
            path.write_bytes(junk)
            with self.subTest(junk=junk[:3]):
                app = self.make_app()
                self.press_button(app, "history")
                self.assertEqual(app.review_screen.records, [])

    def test_games_finished_while_the_history_was_locked_join_it_later(self) -> None:
        """Once the file can be read again, the games kept in memory go in front of the saved ones."""

        self.finish_a_game(self.make_app(), level=3)
        app = self.make_app()
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError("locked")):
            self.finish_a_game(app, level=7)
            self.finish_a_game(app, level=8)
        app._on_button("menu")
        self.press_button(app, "history")
        self.assertEqual([r.game.level for r in app.review_screen.records], [8, 7, 3])
        again = self.make_app()
        self.press_button(again, "history")
        self.assertEqual([r.game.level for r in again.review_screen.records], [8, 7, 3])

    def test_a_finished_save_offers_no_review(self) -> None:
        """A save that was already over was never remembered here, so there is nothing to open."""

        app = self.make_app()
        self.finish_a_game(app)
        over = ChessGame(human_colour=WHITE, level=3)
        for san in ("f3", "e5", "g4", "Qh4#"):
            over.play(over.position.parse_san(san))
        # First in a fresh app that has not looked at its history yet, then in
        # one that remembers a different game, which must not be opened instead.
        for history in ("empty", "holding another game"):
            if history == "empty":
                app = self.make_app()
            else:
                self.finish_a_game(app)
            (self.save_dir / "savegame.json").write_text(json.dumps(over.to_dict()), encoding="utf-8")
            app._on_button("menu")
            self.press_button(app, "resume")
            with self.subTest(history=history):
                self.assertEqual(app.screen, "over")
                self.assertNotIn("review", [button.key for button in app.buttons()])

    def test_a_history_that_cannot_be_read_is_not_overwritten(self) -> None:
        """If the file is locked for a moment, finishing a game must not wipe the older ones."""

        app = self.make_app()
        self.finish_a_game(app)
        app = self.make_app()
        before = (self.save_dir / "history.json").read_bytes()
        with mock.patch.object(Path, "read_bytes", side_effect=PermissionError("locked")):
            self.finish_a_game(app)
        self.assertEqual((self.save_dir / "history.json").read_bytes(), before)


class EvaluationBarTests(AppTestCase):
    """The bar beside the board shows who is winning."""

    def test_the_split_follows_the_score_and_the_side_of_the_board(self) -> None:
        """White's share grows with white's chances, from white's end of the board."""

        app = self.make_app(persist=False)
        game = ChessGame(human_colour=WHITE, level=1)
        game.resign()
        # A score of 300 centipawns: white is three pawns better, so white's
        # share reaches past the middle of the bar.
        app.review_screen.records = [GameRecord(game, "2026-12-24", [Look(300, "e2e4")])]
        app._on_button("record_0")
        bar = review_screen.BAR
        # A few pixels in from each end, past the bar's rounded corners.
        top, bottom = bar.top + 9, bar.bottom - 9
        for flipped, white_end, black_end in ((False, bottom, top), (True, top, bottom)):
            app.review_screen.view.flipped = flipped
            app._draw()
            with self.subTest(flipped=flipped):
                for y, colour in ((white_end, BAR_WHITE), (bar.centery, BAR_WHITE), (black_end, BAR_BLACK)):
                    self.assertEqual(app.window.surface.get_at(app.window.real_point((bar.centerx, y)))[:3], colour)

    def test_scores_read_like_sentences(self) -> None:
        """Nobody should need to know what a centipawn is."""

        self.assertEqual(review_screen.score_text(0), "Level")
        self.assertEqual(review_screen.score_text(320), "White +3.2")
        self.assertEqual(review_screen.score_text(-75), "Black +0.8")
        # Mate scores count half-moves: five half-moves are three moves by the
        # winner, with two replies between them.
        self.assertEqual(review_screen.score_text(MATE - 5), "White mates in 3")
        self.assertEqual(review_screen.score_text(-MATE + 2), "Black mates in 1")
        self.assertEqual(review_screen.score_text(-MATE), "Black has won")


class FullscreenTests(AppTestCase):
    """F11, Alt+Enter and the menu button switch between the window and the whole screen."""

    SCREEN = (1920, 1080)

    def setUp(self) -> None:
        """Pretend the monitor is 1920x1080 (the dummy video driver has no real screen)."""

        super().setUp()
        real_set_mode = pygame.display.set_mode
        self.modes: list[tuple[tuple[int, int], int]] = []

        def set_mode(size: tuple[int, int] = (0, 0), flags: int = 0) -> pygame.Surface:
            """Record the request; a (0, 0) fullscreen request opens the whole pretend monitor."""

            self.modes.append((size, flags))
            return real_set_mode(self.SCREEN if flags & pygame.FULLSCREEN else size)

        patcher = mock.patch.object(pygame.display, "set_mode", set_mode)
        patcher.start()
        self.addCleanup(patcher.stop)

    def key(self, app: main.ChessApp, key: int, mod: int = 0) -> None:
        """Press a key."""

        app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=key, mod=mod))

    def test_every_way_in_and_out(self) -> None:
        """F11, Alt+Enter and the menu button each toggle, and the label follows."""

        app = self.make_app()
        self.assertFalse(app.fullscreen)
        self.assertEqual(self.button(app, "toggle_fullscreen").text, "Fullscreen: Off")
        self.key(app, pygame.K_F11)
        self.assertTrue(app.fullscreen)
        self.assertEqual(self.modes[-1], ((0, 0), pygame.FULLSCREEN))
        self.assertEqual(self.button(app, "toggle_fullscreen").text, "Fullscreen: On")
        self.key(app, pygame.K_RETURN, pygame.KMOD_ALT)
        self.assertFalse(app.fullscreen)
        self.assertEqual(self.modes[-1][1], 0)
        self.press_button(app, "toggle_fullscreen")
        self.assertTrue(app.fullscreen)

    def test_alt_enter_on_the_setup_screen_does_not_start_a_game(self) -> None:
        """Enter alone starts the game there; with Alt it only switches the display."""

        app = self.make_app()
        app._on_button("play")
        self.key(app, pygame.K_RETURN, pygame.KMOD_ALT)
        self.assertEqual((app.screen, app.fullscreen), ("setup", True))

    def test_the_page_is_centred_and_as_large_as_fits(self) -> None:
        """On 1920x1080 the 1280x900 page becomes 1536x1080, with equal space left and right."""

        app = self.make_app()
        self.key(app, pygame.K_F11)
        # 1080 / 900 = 1.2, so the page is 1280 x 1.2 = 1536 wide. That leaves
        # 1920 - 1536 = 384 pixels, half on each side.
        self.assertEqual(app.viewport, pygame.Rect(192, 0, 1536, 1080))
        # In a tall window the width is the limit, and the space goes above and
        # below.
        self.assertEqual(main._page_rect((1280, 1600)), pygame.Rect(0, 350, 1280, 900))
        app._draw()
        surface = app.window.surface
        self.assertEqual(surface.get_at((2, 2))[:3], main.BACKGROUND)  # the side is background, not black

    def test_the_kept_background_follows_the_display(self) -> None:
        """The empty board is drawn once and kept; after a switch it is redrawn at the new size."""

        app = self.make_app()
        app._draw()
        kept = app.backdrop
        app._draw()
        self.assertIs(app.backdrop, kept)
        self.key(app, pygame.K_F11)
        app._draw()
        assert app.backdrop is not None
        self.assertEqual(app.backdrop.get_size(), self.SCREEN)
        d4 = app.view.square_rect(parse_square("d4")).center  # an empty dark square
        # From page to screen: times 1.2, then 192 pixels to the right (see the
        # test above).
        real = (192 + round(d4[0] * 1.2), round(d4[1] * 1.2))
        self.assertEqual(app.window.surface.get_at(real)[:3], DARK_SQUARE)

    def test_clicks_land_on_the_right_square_in_fullscreen(self) -> None:
        """A real-pixel click on e2 picks up the e2 pawn."""

        app = self.make_app()
        self.start(app)
        self.key(app, pygame.K_F11)
        page_x, page_y = self.centre(app, "e2")
        real = (192 + round(page_x * 1.2), round(page_y * 1.2))
        app._handle_event(pygame.event.Event(pygame.MOUSEBUTTONDOWN, button=1, pos=real))
        self.assertEqual(app.selected, parse_square("e2"))

    def test_the_choice_is_remembered(self) -> None:
        """Quitting in fullscreen starts the next session in fullscreen."""

        app = self.make_app()
        self.key(app, pygame.K_F11)
        self.assertTrue(self.make_app().fullscreen)
        self.key(app, pygame.K_F11)
        self.assertFalse(self.make_app().fullscreen)

    def test_a_non_persisting_app_starts_in_a_window_and_never_writes(self) -> None:
        """The autotest ignores a saved fullscreen choice, and toggling there is not saved."""

        self.key(self.make_app(), pygame.K_F11)
        before = self.files()
        app = self.make_app(persist=False)
        self.assertFalse(app.fullscreen)
        self.key(app, pygame.K_F11)
        self.key(app, pygame.K_F11)
        self.assertEqual(self.files(), before)

    def test_a_refused_fullscreen_stays_in_the_window(self) -> None:
        """If the display cannot switch, the game carries on in its window and logs why."""

        app = self.make_app()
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
        self.assertIn("no fullscreen here", (self.save_dir / "error.log").read_text(encoding="utf-8"))
        app._draw()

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

    def test_the_window_border_size_is_read_from_windows(self) -> None:
        """Windows reports its borders and title bar; other systems, and a failed call, count as none."""

        # GetSystemMetrics numbers: 32/33 frame width/height, 92 padded border, 4 title bar.
        user32 = mock.Mock()
        user32.GetSystemMetrics.side_effect = {32: 5, 33: 6, 92: 3, 4: 20}.__getitem__
        with mock.patch.object(main.sys, "platform", "win32"):
            with mock.patch.object(main, "ctypes", mock.Mock(windll=mock.Mock(user32=user32))):
                # Both sides of the frame, plus the title bar on top, plus the spare margin.
                self.assertEqual(main._window_chrome_size(),
                                 (2 * (5 + 3) + WINDOW_FIT_PADDING, 20 + 2 * (6 + 3) + WINDOW_FIT_PADDING))
            with mock.patch.object(main, "ctypes", mock.Mock(windll=mock.Mock(user32=object()))):
                self.assertEqual(main._window_chrome_size(), (0, 0))
        # The platform is pinned here too, so this also holds when the tests run on Windows.
        with mock.patch.object(main.sys, "platform", "linux"):
            self.assertEqual(main._window_chrome_size(), (0, 0))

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

        with mock.patch.dict(os.environ, {"CHESS_AUTOTEST": "1"}), \
                mock.patch.object(main.pygame, "init", start_pygame), \
                mock.patch.object(main.audio, "init_mixer"), mock.patch.object(main.audio, "reserve_channels"), \
                mock.patch.object(main, "ChessApp"), mock.patch.object(main.pygame, "quit"):
            os.environ.pop("SDL_WINDOWS_DPI_AWARENESS", None)
            main.main()
        self.assertEqual(seen, ["system"])


if __name__ == "__main__":
    unittest.main()
