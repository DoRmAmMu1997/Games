"""Headless pygame wiring checks for the Ludo app."""

from __future__ import annotations

import os
import random
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import pygame

import main
from game import LudoGame, LudoRules
from main import (
    LudoApp,
    _fit_window_size,
    _logical_to_window_point,
    _name_rect,
    _setup_option_row,
    _window_to_logical_point,
)
from settings import MAX_PLAYERS, MIN_PLAYERS


class UiSmokeTests(unittest.TestCase):
    """Small pygame checks that catch broken imports and screen wiring."""

    @classmethod
    def setUpClass(cls) -> None:
        """Initialize pygame once for this test class."""

        pygame.init()

    @classmethod
    def tearDownClass(cls) -> None:
        """Release pygame resources after the smoke tests."""

        pygame.quit()

    def test_setup_buttons_expose_player_and_rule_controls(self) -> None:
        """The setup screen should expose the expected controls."""

        app = LudoApp()
        try:
            keys = {button.key for button in app.setup_buttons()}
            self.assertIn("total_players_next", keys)
            self.assertIn("human_count_next", keys)
            self.assertIn("ai_profile_next", keys)
            self.assertIn("toggle_blockades", keys)
            self.assertIn("start", keys)
        finally:
            app.running = False

    def test_setup_option_rows_keep_labels_values_and_buttons_aligned(self) -> None:
        """Setup option labels, values, and buttons should share row geometry."""

        app = LudoApp()
        try:
            buttons = {button.key: button for button in app.setup_buttons()}
            rows = [
                (0, "total_players_prev", "total_players_next"),
                (1, "human_count_prev", "human_count_next"),
                (2, "ai_profile_prev", "ai_profile_next"),
            ]
            for offset, (row_index, left_key, right_key) in enumerate(rows):
                with self.subTest(row=row_index):
                    row = _setup_option_row(row_index)
                    left_button = buttons[left_key].rect
                    right_button = buttons[right_key].rect

                    self.assertEqual(left_button, row.left_button)
                    self.assertEqual(right_button, row.right_button)
                    self.assertLessEqual(row.label_y + app.fonts["body"].get_height(), row.control_y)
                    self.assertEqual(row.value_center[1], left_button.centery)
                    self.assertEqual(row.value_center[1], right_button.centery)

                    # Each row must end above the next row's label. The last
                    # has no next.
                    if offset + 1 < len(rows):
                        next_row = _setup_option_row(row_index + 1)
                        self.assertLessEqual(left_button.bottom, next_row.label_y)
                        self.assertLessEqual(right_button.bottom, next_row.label_y)
        finally:
            app.running = False

    def test_setup_name_fields_do_not_overlap_buttons_for_large_human_counts(self) -> None:
        """Name fields must stay clear of buttons even with every seat human."""

        app = LudoApp()
        try:
            for human_count in (4, 5, 6):
                with self.subTest(human_count=human_count):
                    app.total_players = human_count
                    app.human_count = human_count
                    buttons = app.setup_buttons()
                    for index in range(human_count):
                        name_rect = _name_rect(index)
                        for button in buttons:
                            self.assertFalse(
                                name_rect.colliderect(button.rect),
                                f"Player {index + 1} name field {name_rect} overlaps "
                                f"{button.key} button {button.rect}.",
                            )
        finally:
            app.running = False

    def test_setup_player_count_stays_within_supported_bounds(self) -> None:
        """The total-players stepper stops at MIN_PLAYERS and MAX_PLAYERS."""

        app = LudoApp()
        try:
            for _ in range(5):
                app._on_setup_button("total_players_prev")
            self.assertEqual(app.total_players, MIN_PLAYERS)
            for _ in range(5):
                app._on_setup_button("total_players_next")
            self.assertEqual(app.total_players, MAX_PLAYERS)
        finally:
            app.running = False

    def test_token_position_falls_back_to_board_layout_without_a_renderer(self) -> None:
        """Before a renderer exists, animation targets come from BoardLayout's pixels."""

        app = LudoApp()
        try:
            app.game = LudoGame([(f"P{i + 1}", i == 0) for i in range(5)], LudoRules(total_players=5), seed=2)
            app.renderer = None
            self.assertEqual(app._token_position(2, 7, 0), app.game.layout.position_for(2, 7, 0))
        finally:
            app.running = False

    def test_human_and_ai_rolls_go_through_the_engine_roll_die(self) -> None:
        """The shell never rolls dice itself; both seat kinds call LudoGame.roll_die."""

        app = LudoApp()
        try:
            players = [("Human", True)] + [(f"AI {index}", False) for index in range(1, 4)]
            game = LudoGame(players, LudoRules(total_players=4), seed=4)
            app.start_game(game)
            # `wraps` lets the real method run and counts the calls.
            with mock.patch.object(game, "roll_die", wraps=game.roll_die) as roll_die, \
                    mock.patch.object(main, "save_game"):
                app._roll_for_human()
                self.assertEqual(roll_die.call_count, 1)
                game.current = 1
                game.awaiting = "pre_roll"
                app._perform_ai_step()
                self.assertEqual(roll_die.call_count, 2)
        finally:
            app.running = False

    def test_a_human_roll_with_only_one_move_plays_it_automatically(self) -> None:
        """A human is not asked to pick when the roll leaves just one possible move."""

        app = LudoApp()
        try:
            players = [("Human", True)] + [(f"AI {index}", False) for index in range(1, 4)]
            game = LudoGame(players, LudoRules(total_players=4), seed=4)
            app.start_game(game)
            game.players[0].tokens[0].steps = 4
            with mock.patch.object(game.rng, "randint", return_value=3), mock.patch.object(main, "save_game"):
                app._roll_for_human()
            self.assertEqual(game.players[0].tokens[0].steps, 7)
            self.assertEqual(app.visible_moves, [])
            self.assertNotEqual(game.awaiting, "choose_move")
        finally:
            app.running = False

    def test_a_human_roll_with_a_real_choice_still_asks(self) -> None:
        """Two different possible moves keep the choice with the player."""

        app = LudoApp()
        try:
            players = [("Human", True)] + [(f"AI {index}", False) for index in range(1, 4)]
            game = LudoGame(players, LudoRules(total_players=4), seed=4)
            app.start_game(game)
            game.players[0].tokens[0].steps = 4
            game.players[0].tokens[1].steps = 10
            with mock.patch.object(game.rng, "randint", return_value=3), mock.patch.object(main, "save_game"):
                app._roll_for_human()
            self.assertEqual(game.awaiting, "choose_move")
            self.assertEqual(len(app.visible_moves), 2)
        finally:
            app.running = False

    def test_scaled_window_size_fits_short_work_area(self) -> None:
        """The real window should shrink when the desktop is shorter than the logical layout."""

        window_size = _fit_window_size((1536, 816), (0, 0))

        self.assertLessEqual(window_size[0], 1536)
        self.assertLessEqual(window_size[1], 816)
        self.assertAlmostEqual(window_size[0] / window_size[1], 1280 / 900, delta=0.02)

    def test_scaled_mouse_coordinates_can_reach_bottom_buttons(self) -> None:
        """Scaled display clicks should map back to logical bottom-button rectangles."""

        display_size = _fit_window_size((1536, 816), (0, 0))
        app = LudoApp()
        try:
            setup_buttons = {button.key: button for button in app.setup_buttons()}
            # Send each button's centre to window pixels and back, as a real
            # click travels, and check that it still lands on the button.
            for key in ("resume", "start"):
                with self.subTest(screen="setup", button=key):
                    window_point = _logical_to_window_point(setup_buttons[key].rect.center, display_size)
                    logical_point = _window_to_logical_point(window_point, display_size)
                    self.assertTrue(setup_buttons[key].rect.collidepoint(logical_point))

            app.screen = "playing"
            players = [(f"P{i + 1}", i == 0) for i in range(4)]
            app.game = LudoGame(players, LudoRules(total_players=4), seed=7)
            play_buttons = {button.key: button for button in app._buttons_for_screen()}
            for key in ("save_quit", "new_game"):
                with self.subTest(screen="playing", button=key):
                    window_point = _logical_to_window_point(play_buttons[key].rect.center, display_size)
                    logical_point = _window_to_logical_point(window_point, display_size)
                    self.assertTrue(play_buttons[key].rect.collidepoint(logical_point))
        finally:
            app.running = False

    def test_autotest_frames_can_render_without_crashing(self) -> None:
        """The app should draw a few headless frames successfully."""

        app = LudoApp()
        try:
            app.run(max_frames=3)
        finally:
            app.running = False


class StaleMoveTests(unittest.TestCase):
    """Keyboard input must always act on the engine's current legal moves."""

    @classmethod
    def setUpClass(cls) -> None:
        """Initialize pygame once for the stale-move checks."""

        pygame.init()

    @classmethod
    def tearDownClass(cls) -> None:
        """Release pygame after the stale-move checks."""

        pygame.quit()

    def test_move_roll_move_keys_in_one_frame_do_not_replay_a_stale_move(self) -> None:
        """Pressing 1, R, 2 before the next redraw never plays the old roll's move.

        After a 6 every yard token may enter. Key 1 enters token 1 and earns a
        bonus roll; R rolls a 2 (seed 1), which only token 1 can use, so that
        move is made automatically and the turn passes. Key 2 must not replay
        the old "enter token 2 with a 6" move from the previous roll's list.
        """

        app = LudoApp()
        try:
            players = [("Human", True)] + [(f"AI {index}", False) for index in range(1, 4)]
            game = LudoGame(players, LudoRules(total_players=4), seed=1)
            app.start_game(game)
            game.record_roll(6)
            game.rng = random.Random(1)  # the next roll is a 2, never a 6
            with mock.patch.object(main, "save_game"):
                app._draw()  # one real frame builds the visible move list
                self.assertEqual(len(app.visible_moves), 4)
                for key, text in ((pygame.K_1, "1"), (pygame.K_r, "r"), (pygame.K_2, "2")):
                    app._handle_key(pygame.event.Event(pygame.KEYDOWN, key=key, unicode=text, mod=0))

            self.assertEqual(game.last_roll, 2)
            self.assertEqual([token.steps for token in game.players[0].tokens], [2, -1, -1, -1])
            self.assertNotEqual(game.current, 0)
            self.assertEqual(app.visible_moves, [])
        finally:
            app.running = False


if __name__ == "__main__":
    unittest.main()
