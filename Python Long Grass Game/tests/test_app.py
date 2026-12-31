"""Shell checks: the game can be played to the end with the mouse alone, and the window keeps its promises.

The blind clicker knows nothing about the rules. It presses whatever is on
screen, so it would get stuck in any state for which the window forgot a
button.
"""

from __future__ import annotations

import json
import os
import random
import sys
import unittest
from collections import Counter
from pathlib import Path
from unittest import mock

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import pygame
from table import (
    break_scandal,
    finish_year,
    govern,
    load_dice,
    make_game,
    new_game,
    new_house,
    set_house,
    sign,
    skip_to,
    table_bill,
    to_action,
)
from window import WindowTestCase, click, controls, press

import ai
import board_render
import dialogs
import main
import settings
import ui
from board_data import PARTIES, REGION_KEYS
from cards import HEADLINES
from game import LongGrassGame
from models import BuriedFile, Formation, VoteRecord
from parliament import Tally

# Controls that do not play the game.
ASIDE = {"help", "menu", "quit", "to_setup", "toggle_sound", "toggle_fullscreen", "suggest", "back"}


def pick(rng: random.Random, app: main.LongGrassApp) -> object:
    """Return the key of a random control that has something to do with the game."""

    keys = [button.key for button in controls(app) if button.key not in ASIDE]
    # Changing a coalition back and forth leads nowhere, so propose it or give up half of the time.
    final = [key for key in keys if key == "propose" or (isinstance(key, tuple) and isinstance(key[1], tuple))]
    return rng.choice(final if final and rng.random() < 0.5 else keys)


class BlindClickerTests(WindowTestCase):
    """Whole games by random clicks on whatever is on screen."""

    def play(self, seed: int, humans: tuple[int, ...]) -> tuple[main.LongGrassApp, Counter[str]]:
        """Click through one game and count the states in which a human had something to press."""

        rng = random.Random(seed)
        app = main.LongGrassApp()
        app.start_game(new_game(humans=humans, seed=seed))
        seen: Counter[str] = Counter()
        for _ in range(60_000):
            if app.screen == "over":
                return app, seen
            app._update(120)
            game = app._require_game()
            if app.screen == "playing" and (app._human_to_act() or app._results_open()):
                if not seen[game.awaiting] % 25:
                    app._draw()
                seen[game.awaiting] += 1
                click(app, pick(rng, app))
        raise AssertionError(f"seed {seed} does not end, waiting for {app._require_game().awaiting}")

    def test_a_game_can_be_played_with_the_mouse_alone(self) -> None:
        """Four humans at one table reach every state there is, and the last page."""

        seen: Counter[str] = Counter()
        for seed in range(3):
            app, states = self.play(seed, (0, 1, 2, 3))
            seen.update(states)
            app._draw()
            click(app, "to_setup")
            self.assertEqual((app.screen, app.game), ("setup", None))
        self.assertLessEqual({"draft", "recount", "formation", "invitation", "pre_roll", "choose_die", "rally",
                              "scandal", "debate_invite", "debate", "lobby", "session", "inquiry", "resort", "action",
                              "vote"}, set(seen))

    def test_a_game_against_the_computer_is_recorded(self) -> None:
        """One human and three computer players: the result is counted and the saved game removed."""

        app, _states = self.play(5, (2,))
        game = app._require_game()
        self.assertEqual(json.loads(self.files()["stats.json"]),
                         {"games": 1, "wins": int(game.standings()[0].index == 2)})
        self.assertNotIn("savegame.json", self.files())


class SelfTestTests(WindowTestCase):
    """The smoke run that CI starts."""

    def test_it_plays_a_whole_game_and_writes_nothing(self) -> None:
        """From the first election to the last page, within the frames it is given."""

        with mock.patch.dict(os.environ, {"LONG_GRASS_AUTOTEST": "1"}), mock.patch.object(pygame, "quit"), \
                mock.patch.object(main.ui, "draw_over", wraps=ui.draw_over) as last_page:
            main.main()
        last_page.assert_called_once()
        self.assertEqual(self.files(), {})


class SetupTests(WindowTestCase):
    """The screen before the game."""

    def test_the_same_seed_deals_the_same_game(self) -> None:
        """The parties on the setup screen and the luck of the game that is started from it."""

        tables = []
        for seed in (7, 7, 8):
            app = main.LongGrassApp(persist=False, seed=seed)
            click(app, "shuffle")
            click(app, "start")
            game = app._require_game()
            tables.append(([player.party for player in game.players], game.deals, game.order_paper))
        self.assertEqual(tables[0], tables[1])
        self.assertNotEqual(tables[0], tables[2])

    def test_every_seat_always_has_its_own_party(self) -> None:
        """However often somebody changes their mind."""

        app = main.LongGrassApp(persist=False, seed=1)
        rng = random.Random(4)
        seen = set()
        for _ in range(60):
            click(app, rng.choice([("party", rng.randrange(4), rng.choice((-1, 1))), "shuffle"]))
            parties = [seat.party for seat in app.seats]
            self.assertEqual(len(set(parties)), 4)
            seen.update(parties)
        self.assertEqual(seen, set(PARTIES))

    def test_a_name_can_be_typed(self) -> None:
        """Clicking the box starts it, Enter ends it, and the game uses it."""

        app = main.LongGrassApp(persist=False, seed=1)
        app._handle_click(ui.name_box(0).center)
        for _ in range(3):
            press(app, pygame.K_BACKSPACE)
        for letter in "Hema h":
            press(app, 0, letter)
        press(app, pygame.K_RETURN)
        self.assertIsNone(app.typing)
        press(app, 0, "x")
        click(app, "start")
        assert app.game is not None
        first = app.game.players[0]
        self.assertEqual((first.name, first.is_human), ("Hema h", True))

    def test_the_help_page_takes_the_keyboard_from_a_name(self) -> None:
        """While it covers the boxes, H closes it and is not a letter, and a click does not reach what is below."""

        app = main.LongGrassApp(persist=False, seed=1)
        app._handle_click(ui.name_box(0).center)
        click(app, "help")
        press(app, pygame.K_h, "h")
        self.assertEqual((app.helping, app.seats[0].name), (False, "You"))
        click(app, "help")
        app._handle_click(ui.name_box(0).center)
        self.assertIsNone(app.typing)

    def test_a_seat_without_a_name_gets_one(self) -> None:
        """Blank names would leave holes in the log."""

        app = main.LongGrassApp(persist=False, seed=1)
        click(app, ("human", 1))
        app.seats[1].name = "  "
        click(app, "start")
        assert app.game is not None
        self.assertEqual(app.game.players[1].name, "Player 2")

    def test_the_settings_reach_the_game_and_the_next_session(self) -> None:
        """Level and debate clock are remembered like the sound."""

        app = main.LongGrassApp(seed=1)
        click(app, ("level", 1))
        click(app, ("clock", -1))
        click(app, "start")
        assert app.game is not None
        self.assertEqual(app.game.ai_profile, "kingmaker")
        again = main.LongGrassApp(seed=1)
        self.assertEqual((again.options["level"], again.options["clock"]), ("kingmaker", "off"))

    def test_a_new_game_asks_before_it_replaces_a_saved_one(self) -> None:
        """The first click only changes the button."""

        app = main.LongGrassApp(seed=1)
        click(app, "start")
        click_through_draft(app)
        self.assertIn("savegame.json", self.files())
        app._press("to_setup")
        click(app, "start")
        self.assertEqual(app.screen, "setup")
        click(app, "start")
        self.assertEqual(app.screen, "playing")

    def test_damaged_files_never_stop_the_game(self) -> None:
        """Options, statistics and a saved game full of nonsense are ignored, and the save is kept aside."""

        self.save_dir.mkdir(parents=True)
        nonsense = '{"games": "many", "wins": -3, "level": 7, "clock": [], "sound": 0}'
        for text in ("", "[]", "{", nonsense, "[" * 100_000):
            for name in ("options.json", "stats.json", "savegame.json"):
                (self.save_dir / name).write_text(text, encoding="utf-8")
            with self.subTest(text=text[:20]):
                app = main.LongGrassApp(seed=1)
                self.assertEqual(app.stats, {"games": 0, "wins": 0})
                self.assertEqual(app.options, {"sound": True, "fullscreen": False, "level": "minister",
                                               "clock": "normal"})
                app._draw()
                click(app, "resume")
                self.assertEqual(app.screen, "setup")
                self.assertIn("savegame.bad.json", self.files())
                self.assertNotIn("resume", [button.key for button in app._buttons()])


def click_through_draft(app: main.LongGrassApp) -> None:
    """Get from the draft to somebody's first turn as quickly as possible."""

    for _ in range(400):
        app._skip_ahead()
        app._update(1000)
        game = app._require_game()
        if game.awaiting == "pre_roll":
            app._update(0)
            return
        if app._results_open():
            click(app, "seen_results")
        elif app._human_to_act():
            click(app, "propose" if game.awaiting == "formation" and game.proposal_error(
                app._plan().blocs, app._plan().offers) is None else next(
                    button.key for button in controls(app) if isinstance(button.key, tuple)
                    and isinstance(button.key[1], tuple)))


class SavingTests(WindowTestCase):
    """The game is saved by itself."""

    def test_the_game_is_saved_at_the_start_of_every_turn(self) -> None:
        """Leaving the table and coming back continues the same turn."""

        app = main.LongGrassApp()
        app.start_game(new_game(seed=8))
        click_through_draft(app)
        app._update(0)
        saved = json.loads(self.files()["savegame.json"])
        self.assertEqual(saved, app._require_game().to_dict())
        press(app, pygame.K_ESCAPE)
        click(app, "to_setup")
        click(app, "resume")
        game = app._require_game()
        self.assertEqual((app.screen, game.awaiting, game.to_dict()), ("playing", "pre_roll", saved))

    def test_a_human_never_acts_before_the_turn_is_saved(self) -> None:
        """Not even in the very frame in which a computer player ends its turn."""

        app = main.LongGrassApp()
        app.start_game(new_game(seed=8))
        click_through_draft(app)
        turns = 0
        for _ in range(4000):
            app._update(200)
            game = app._require_game()
            if app._human_to_act() or app._results_open():
                if game.awaiting == "pre_roll":
                    turns += 1
                    self.assertEqual(json.loads(self.files()["savegame.json"]), game.to_dict())
                    if turns == 4:
                        return
                click(app, pick(random.Random(turns), app))
        self.fail("no four turns")

    def test_the_result_counts_as_soon_as_the_game_is_over(self) -> None:
        """Nobody loses a victory by closing the window, or leaving the table, while the last news is being read."""

        game = make_game()
        game.year = settings.TOTAL_YEARS - 1
        game.players[0].months = 200
        app = self.at_table(game, persist=True)
        main._atomic_write(main.SAVEGAME_PATH, game.to_dict())
        skip_to(game, 3)
        to_action(game)
        app._call_engine("save_money", ())
        self.assertEqual((game.phase, app.screen), ("game_over", "playing"))
        self.assertEqual(json.loads(self.files()["stats.json"]), {"games": 1, "wins": 1})
        self.assertNotIn("savegame.json", self.files())
        while app.screen == "playing":
            app._update(500)
        self.assertEqual((app.screen, app.stats["games"]), ("over", 1), "and it is counted only once")

    def test_a_game_without_humans_is_not_saved(self) -> None:
        """There would be nobody to carry on."""

        app = main.LongGrassApp()
        app.start_game(new_game(humans=(), seed=8))
        for _ in range(60):
            app._update(5000)
        self.assertNotIn("savegame.json", self.files())


class DialogTests(WindowTestCase):
    """What clicks and keys do while a dialog is open."""

    def ready(self) -> LongGrassGame:
        """Return a game in which seat 0 is PM and may act."""

        game = make_game()
        set_house(game, (180, 120, 90, 60), {"tdp": 60})
        govern(game, 0, {3: 3}, {"tdp": 4})
        to_action(game)
        return game

    def test_a_dialog_from_the_action_bar_can_be_closed_again(self) -> None:
        """Back, Esc and 0 all lead to the action bar, and nothing has been spent."""

        for close in (lambda app: click(app, "back"), lambda app: press(app, pygame.K_ESCAPE),
                      lambda app: press(app, pygame.K_0, "0")):
            app = self.at_table(self.ready())
            click(app, "campaign")
            self.assertEqual(len(app._rows()), len(REGION_KEYS) + 1)
            close(app)
            self.assertIsNone(app.opened)
            self.assertEqual((app._require_game().awaiting, app._require_game().players[0].funds), ("action", 30))

    def test_a_choice_can_be_made_by_number_or_with_enter(self) -> None:
        """The second row by its number, the first with Enter."""

        for key, text, region in ((pygame.K_2, "2", REGION_KEYS[1]), (pygame.K_RETURN, "\r", REGION_KEYS[0])):
            with self.subTest(text=text):
                app = self.at_table(self.ready())
                before = dict(app._require_game().players[0].support)
                click(app, "campaign")
                press(app, key, text)
                player = app._require_game().players[0]
                self.assertGreater(player.support[region], before[region])
                self.assertIsNone(app.opened)

    def test_a_die_is_picked_by_what_it_shows(self) -> None:
        """The dialog and the board show the values of the dice, so the keys mean those and not the rows."""

        for dice, key, steps in (((5, 1), "1", 1), ((5, 1), "5", 5), ((2, 6), "2", 2), ((3, 1), "0", 1),
                                 ((3, 4), "1", 0)):
            with self.subTest(dice=dice, key=key):
                game = make_game()
                app = self.at_table(game)
                load_dice(game, *dice)
                click(app, ("roll", ()))
                app._update(settings.DICE_MS)
                press(app, pygame.K_0 + int(key), key)
                self.assertEqual(game.players[0].position, steps)

    def test_the_space_bar_never_decides_anything(self) -> None:
        """It rolls the dice and skips waits, but in a dialog it does nothing."""

        game = make_game()
        break_scandal(game, 0, 1)
        app = self.at_table(game)
        press(app, pygame.K_SPACE, " ")
        self.assertEqual(game.awaiting, "scandal")
        app = self.at_table(make_game())
        press(app, pygame.K_SPACE, " ")
        self.assertNotEqual(app._require_game().dice, (0, 0))

    def test_the_space_bar_accepts_no_result_and_proposes_no_government(self) -> None:
        """Tapping it to get through election night stops at the first question, but does close the results."""

        app = self.at_table(new_house())
        game = app._require_game()
        self.assertEqual((game.awaiting, game.actor()), ("recount", 0))
        press(app, pygame.K_SPACE, " ")
        self.assertEqual((game.awaiting, game.actor()), ("recount", 0))

        game = make_game(humans=(1,))
        set_house(game, (130, 150, 90, 60), {"tdp": 60, "jdu": 30})
        game.government = None
        game.formation = Formation([1, 0, 2, 3], settings.FORMATION_TRIES, fallen=False)
        game.agenda.insert(0, ("designate",))
        game._advance()
        app = self.at_table(game)
        press(app, pygame.K_SPACE, " ")
        self.assertEqual((game.awaiting, game.actor()), ("formation", 1))

        app.unseen_results = True
        self.assertTrue(app._results_open())
        press(app, pygame.K_SPACE, " ")
        self.assertFalse(app._results_open())

        app = main.LongGrassApp(persist=False)
        press(app, pygame.K_SPACE, " ")
        self.assertEqual(app.screen, "setup")

    def test_every_button_of_the_action_bar_does_something(self) -> None:
        """Each opens its dialog or ends the turn."""

        game = self.ready()
        game.long_grass = [BuriedFile(0, 1, 2)]
        app = self.at_table(game)
        for key in ("campaign", "court", "bill", "water"):
            with self.subTest(key):
                click(app, key)
                self.assertEqual(app.opened, key)
                app._draw()
                click(app, "back")
        click(app, ("save_money", ()))
        self.assertEqual(game.current, 1)

    def test_a_disabled_action_says_why(self) -> None:
        """The PM cannot move no confidence in itself; the hint explains who can."""

        app = self.at_table(self.ready())
        button = next(button for button in app._buttons() if button.key == ("move_no_confidence", ()))
        self.assertFalse(button.enabled)
        self.assertIn("opposition", button.hint)
        with mock.patch.object(pygame.mouse, "get_pos", return_value=button.rect.center), \
                mock.patch.object(ui, "draw_tip") as tip:
            app.viewport = pygame.Rect(0, 0, settings.SCREEN_WIDTH, settings.SCREEN_HEIGHT)
            app._draw()
        self.assertIn("opposition", tip.call_args.args[2].text)

    def test_help_and_menu_stop_the_computer(self) -> None:
        """Nobody moves while a human reads the rules."""

        game = make_game()
        skip_to(game, 1)
        app = self.at_table(game)
        for key in ("help", "menu"):
            with self.subTest(key):
                click(app, key)
                app._draw()
                for _ in range(20):
                    app._update(1000)
                self.assertEqual((game.awaiting, game.current), ("pre_roll", 1))
                click(app, "back")
        app._update(5000)
        self.assertNotEqual(game.awaiting, "pre_roll")


class HasteTests(WindowTestCase):
    """One click too many must never decide something that nobody has read."""

    def test_a_double_click_does_not_give_up_the_first_try(self) -> None:
        """"Let others try" appears right where "Accept the result" was."""

        game = new_house()
        set_house(game, (200, 120, 90, 60), {"tdp": 60})
        for player in game.players[1:]:
            player.recounts = 0
        game.agenda = [("form", None, None)]
        app = self.at_table(game)
        where = next(button for button in controls(app) if button.key == ("accept_result", ())).rect.center
        click(app, ("accept_result", ()))
        self.assertEqual((game.awaiting, game.actor()), ("formation", 0))
        self.assertTrue(any(button.hit(where) for button in controls(app)), "there is a button under the mouse")
        app._handle_click(where)
        self.assertEqual((game.awaiting, game.actor()), ("formation", 0))
        app._update(settings.PRESS_GUARD_MS)
        app._handle_click(where)
        self.assertNotEqual((game.awaiting, game.actor()), ("formation", 0), "once it has been seen, it works")

    def test_a_double_click_does_not_replace_a_saved_game(self) -> None:
        """The question whether to replace it has to be read first."""

        main._atomic_write(main.SAVEGAME_PATH, make_game().to_dict())
        app = main.LongGrassApp(seed=1)
        click(app, "start")
        click(app, "start", hasty=True)
        self.assertEqual((app.screen, app.sure), ("setup", True))
        click(app, "start")
        self.assertEqual(app.screen, "playing")

    def test_nobody_decides_for_the_next_person(self) -> None:
        """Two people share the mouse and the keyboard. Each is asked, however fast the other one was."""

        app = main.LongGrassApp(persist=False)
        game = new_game(humans=(0, 1))
        app.start_game(game)
        first = app._rows()[0]
        click(app, first.key)
        self.assertEqual((game.awaiting, game.actor()), ("draft", 1))
        app._handle_click(first.rect.center)
        press(app, pygame.K_RETURN, "\r", hasty=True)
        press(app, pygame.K_1, "1", hasty=True)
        self.assertEqual((game.awaiting, game.actor()), ("draft", 1))
        press(app, pygame.K_1, "1")
        self.assertEqual(len(game.players[1].lobbies), 1)

    def test_the_same_answer_twice_needs_two_looks(self) -> None:
        """A denial that fails asks again with the same words in the same place, but it is another decision."""

        game = make_game()
        break_scandal(game, 0, 1)
        load_dice(game, 1, 1)
        app = self.at_table(game)
        click(app, ("respond_scandal", ("deny",)))
        click(app, ("respond_scandal", ("deny",)), hasty=True)
        assert game.scandal is not None
        self.assertEqual(game.scandal.severity, 2)

    def test_quick_clicks_on_the_same_buttons_all_count(self) -> None:
        """Nothing new appears while posts are offered, so nobody has to wait."""

        game = make_game()
        set_house(game, (150, 130, 90, 60), {"tdp": 60})
        game.government = None
        game.formation = Formation([0, 1, 2, 3], settings.FORMATION_TRIES, fallen=False)
        game.agenda.insert(0, ("designate",))
        game._advance()
        app = self.at_table(game)
        app.coalition = dialogs.Coalition([], {})
        click(app, ("offer", 1, 1))
        for _ in range(3):
            click(app, ("offer", 1, 1), hasty=True)
        self.assertEqual(app.coalition.offers, {1: 4})

    def test_hurrying_the_computer_needs_no_patience(self) -> None:
        """A click on the board always skips what is being shown."""

        app = self.at_table(make_game())
        app._send_token(1, 5)
        app._handle_click(board_render.MIDDLE.center)
        self.assertFalse(app._walking())


class PromiseTests(WindowTestCase):
    """What the texts tell a player before a decision is what the engine then does."""

    def acting(self, year: int = 0) -> LongGrassGame:
        """Return a game in which seat 0 is in opposition and may act."""

        game = make_game()
        set_house(game, (150, 120, 90, 60), {"tdp": 60, "jdu": 63})
        govern(game, 1, {2: 4}, {"tdp": 4, "jdu": 1})
        game.year = year
        to_action(game)
        return game

    def test_the_campaign_dialog_knows_the_garland_makers_price(self) -> None:
        """Whoever has signed them pays less for every further campaign, and reads so."""

        for lobbies, step in (((), settings.CAMPAIGN_STEP), (("garland",), settings.GARLAND_STEP)):
            with self.subTest(lobbies=lobbies):
                game = self.acting()
                sign(game, 0, *lobbies)
                text = dialogs.campaign_sheet(game).text
                before = game.campaign_price(game.players[0])
                game.campaign("south")
                self.assertEqual(game.campaign_price(game.players[0]) - before, step)
                self.assertIn(f"Rs {step} cr more", text)

    def test_support_is_not_sold_as_seats_when_no_election_is_left(self) -> None:
        """In the last term only a snap election could still count it, and after that nothing at all."""

        for year, snap_used, words in ((3, False, "at the next election"), (12, False, "snap election"),
                                       (12, True, "nothing")):
            with self.subTest(year=year, snap_used=snap_used):
                game = self.acting(year)
                game.snap_used = snap_used
                sheets = [dialogs.campaign_sheet(game)]
                game.players[0].position, game.awaiting = 1, "rally"
                rally = dialogs.sheet_for(game)
                assert rally is not None
                sheets.append(rally)
                for sheet in sheets:
                    details = " ".join(choice.detail for choice in sheet.choices)
                    self.assertEqual("seat" in details, year == 3, details)
                self.assertIn(words, sheets[0].text)
                self.assertIn(words if year == 12 else "", rally.text)

    def test_nobody_is_promised_more_support_than_there_is_room_for(self) -> None:
        """With 19 of 20 points even the largest campaign wins a single one."""

        game = self.acting()
        game.players[0].support["northeast"] = settings.MAX_SUPPORT - 1
        details = {choice.label: choice.detail for choice in dialogs.campaign_sheet(game).choices}
        self.assertTrue(details["North-East"].startswith("+1 support"), details["North-East"])

    def test_goodwill_is_said_to_fade(self) -> None:
        """The dialog warns before the money is spent, and at the end of the term it comes true."""

        game = self.acting(settings.YEARS_PER_TERM - 1)
        self.assertIn("forgets one point", dialogs.court_sheet(game).text)
        game.court("tdp")
        self.assertEqual(game.goodwill["tdp"][0], 1)
        finish_year(game)
        self.assertEqual(game.goodwill["tdp"][0], 0)

    def test_the_motion_s_button_says_what_there_is_to_win(self) -> None:
        """Whoever brings a government down may form the next one before the largest party."""

        app = self.at_table(self.acting())
        button = next(button for button in app._buttons() if button.key == ("move_no_confidence", ()))
        self.assertTrue(button.enabled)
        self.assertIn("form the next one first", button.hint)
        self.assertIn(f"lose {settings.FAILED_MOTION_LOSS} support", button.hint)

    def test_a_second_recount_has_to_wait_for_another_election(self) -> None:
        """The engine asks once per election. Somebody with two is told so."""

        game = new_house()
        game.players[0].recounts = 2
        self.assertIn("2 recounts, one per election", dialogs.results_text(game, 0))
        game.demand_recount("south")
        self.assertEqual((game.awaiting, game.actor(), game.players[0].recounts), ("recount", 1, 1))
        self.assertIn("You have 1 recount.", dialogs.results_text(game, 0))

    def test_the_coalition_dialog_counts_the_posts_that_can_be_given_away(self) -> None:
        """The party that leads always keeps one."""

        game = make_game(humans=(1,))
        set_house(game, (130, 150, 90, 60), {"tdp": 60, "jdu": 30})
        game.government = None
        game.formation = Formation([1, 0, 2, 3], settings.FORMATION_TRIES, fallen=False)
        game.agenda.insert(0, ("designate",))
        game._advance()
        app = self.at_table(game)
        with mock.patch.object(main.ui.Canvas, "text") as write:
            app._draw()
        texts = " ".join(call.args[1] for call in write.call_args_list)
        self.assertIn(f"you can give away {settings.CABINET_POSTS - 1}", texts)
        self.assertEqual(game.proposal_error((), {0: settings.CABINET_POSTS}),
                         f"That is {settings.CABINET_POSTS} posts. You can give away {settings.CABINET_POSTS - 1}.")


class CoalitionTests(WindowTestCase):
    """Putting a government together."""

    def forming(self) -> main.LongGrassApp:
        """Return an app in which human seat 1 tries to form a government."""

        game = make_game(humans=(1,))
        set_house(game, (130, 150, 90, 60), {"tdp": 60, "jdu": 30})
        game.government = None
        game.formation = Formation([1, 0, 2, 3], settings.FORMATION_TRIES, fallen=False)
        game.agenda.insert(0, ("designate",))
        game._advance()
        return self.at_table(game)

    def test_it_starts_with_a_plan_that_works(self) -> None:
        """A newcomer can simply propose what the adviser suggests."""

        app = self.forming()
        game = app._require_game()
        self.assertIsNone(game.proposal_error(app._plan().blocs, app._plan().offers))
        click(app, "propose")
        self.assertEqual(game.awaiting, "invitation")

    def test_partners_are_added_and_removed(self) -> None:
        """Blocs with a click, rivals post by post, and the House shows the result."""

        app = self.forming()
        app._plan()
        app.coalition = dialogs.Coalition([], {})
        for key in (("bloc", "tdp"), ("offer", 2, 1), ("offer", 2, 1), ("bloc", "jdu"), ("bloc", "jdu")):
            click(app, key)
        self.assertEqual((app._plan().blocs, app._plan().offers), (["tdp"], {2: 2}))
        _colors, _title, total, _caption = app._house_view((0, 0), None)
        self.assertEqual(total, str(150 + 60 + 90))
        click(app, ("offer", 2, -1))
        click(app, ("offer", 2, -1))
        self.assertEqual(app._plan().offers, {})
        self.assertNotIn("propose", [button.key for button in controls(app)])

    def test_every_attempt_starts_with_a_fresh_suggestion(self) -> None:
        """Also if the same player is asked again in the same term, in a House that has changed in the meantime."""

        app = self.forming()
        game = app._require_game()
        old = app._plan()
        click(app, ("pass_formation", ()))
        set_house(game, (130, 150, 90, 60), {"ss": 60, "bjd": 30})
        game.government = None
        game.formation = Formation([1, 0, 2, 3], settings.FORMATION_TRIES, fallen=True)
        game.agenda.insert(0, ("designate",))
        game._advance()
        plan = app._plan()
        self.assertIsNot(plan, old)
        self.assertIsNone(game.proposal_error(plan.blocs, plan.offers))

    def test_asking_for_advice_does_not_change_the_luck(self) -> None:
        """The dialog opens with a suggestion. The next dice are the same, however often somebody looks at it."""

        app = self.forming()
        game = app._require_game()
        before = game.rng.getstate()
        click(app, "suggest")
        app.coalition = None
        app._plan()
        self.assertEqual(game.rng.getstate(), before)

    def test_other_ideas_are_a_click_away(self) -> None:
        """Every suggestion can be proposed as it is, and they go round in a circle."""

        app = self.forming()
        game = app._require_game()
        first = dialogs.suggestion(game)
        plans = []
        for _ in range(12):
            click(app, "suggest")
            plans.append((tuple(app._plan().blocs), tuple(app._plan().offers.items())))
            self.assertIsNone(game.proposal_error(app._plan().blocs, app._plan().offers))
        self.assertGreater(len(set(plans)), 1)
        self.assertIn((tuple(first.blocs), tuple(first.offers.items())), plans)


class DebateTests(WindowTestCase):
    """Live television."""

    def on_air(self, humans: tuple[int, ...] = (0,)) -> main.LongGrassApp:
        """Return an app in which seat 0 faces the first question."""

        game = make_game(humans=humans)
        game.players[0].position = 5
        load_dice(game, 1, 1)
        game.roll()
        game.join_debate(True)
        return self.at_table(game)

    def test_a_line_is_judged_for_everybody_to_see(self) -> None:
        """The old question stays on screen with its verdict before the next one appears."""

        app = self.on_air()
        game = app._require_game()
        assert game.debate is not None
        question = dialogs.debate_sheet(game).title
        click(app, ("answer_question", (game.debate.orders[0].index("evasive"),)))
        assert app.note is not None
        self.assertEqual((app.note.sheet.title, app.note.marks), (question, ["evasive"]))
        self.assertEqual(app._rows(), [])
        app._draw()
        app._update(settings.DEBATE_NOTE_MS + 1)
        self.assertIsNone(app.note)
        self.assertEqual(len(app._rows()), 3)

    def test_silence_when_the_clock_runs_out(self) -> None:
        """With the clock off, a player may think for as long as they like."""

        for clock, marks in (("normal", ["silence"]), ("off", [])):
            with self.subTest(clock=clock):
                app = self.on_air()
                app.options["clock"] = clock
                debate = app._require_game().debate
                assert debate is not None
                for _ in range(16):
                    app._update(1000)
                    app._draw()
                    if debate.marks:
                        break
                self.assertEqual(debate.marks, marks)

    def test_a_long_pause_does_not_use_up_the_clock(self) -> None:
        """While somebody drags the window no frame is drawn, and nobody could answer."""

        app = self.on_air()
        app.clock = mock.Mock()
        app.clock.tick.return_value = 30_000
        with mock.patch.object(pygame.display, "flip", side_effect=lambda: setattr(app, "running", False)):
            app.run()
        debate = app._require_game().debate
        assert debate is not None
        self.assertEqual(debate.marks, [])

    def test_the_computer_s_debate_can_be_watched_or_skipped(self) -> None:
        """Its lines are shown one after the other, until somebody clicks."""

        app = self.on_air(humans=(1,))
        app._update(5000)
        assert app.note is not None
        self.assertIsNotNone(app.note.line)
        app._draw()
        app._handle_click(board_render.MIDDLE.center)
        for _ in range(8):
            app._update(5000)
            self.assertIsNone(app.note)
        self.assertIsNone(app._require_game().debate)


class ShowTests(WindowTestCase):
    """What the window shows before anybody may decide again."""

    def test_election_night_does_not_give_the_result_away(self) -> None:
        """Regions report one after the other, and only then can anybody act. A click ends the wait."""

        app = main.LongGrassApp(persist=False)
        game = new_game()
        app.start_game(game)
        while game.awaiting == "draft":
            game.pick_lobby(game.deals[game.actor()][0])
        app._update(0)
        self.assertFalse(app._human_to_act())
        self.assertEqual(sum(app._counted(game).values()), 0)
        app._draw()
        app._update(settings.REGION_COUNT_MS + 1)
        self.assertEqual(sum(app._counted(game).values()), 139)
        app._handle_click(board_render.MIDDLE.center)
        app._update(0)
        self.assertTrue(app._human_to_act())
        self.assertEqual({button.key for button in app._buttons()} & {("accept_result", ())}, {("accept_result", ())})

    def test_a_result_is_not_shown_for_a_single_frame_too_early(self) -> None:
        """The count begins in the same frame in which the last computer player's decision starts the election."""

        for humans in ((0,), (3,)):
            with self.subTest(humans=humans):
                app = main.LongGrassApp(persist=False)
                game = new_game(humans=humans)
                app.start_game(game)
                while not game.election_count:
                    if app._human_to_act():
                        click(app, ("pick_lobby", (game.deals[game.actor()][0],)))
                    else:
                        app._update(1000)
                self.assertEqual(app.count_ms, 0)
                self.assertFalse(app._human_to_act())

    def test_the_result_waits_to_be_read(self) -> None:
        """A human without a recount still sees who won before the talks begin."""

        game = new_house()
        for player in game.players:
            player.recounts = 0
        while game.awaiting == "recount":
            game.accept_result()
        app = main.LongGrassApp(persist=False)
        app.start_game(game)
        app._seen["election"] = 0
        app._update(0)
        app._skip_ahead()
        self.assertTrue(app._results_open())
        self.assertIn("result", app._prompt())
        app._draw()
        awaiting = (game.awaiting, game.actor())
        app._update(60_000)
        self.assertEqual((game.awaiting, game.actor()), awaiting)
        press(app, pygame.K_RETURN)
        self.assertFalse(app._results_open())

    def test_a_vote_lights_up_the_house(self) -> None:
        """While votes are cast, pointing at a choice shows what it would do; afterwards the result stays a while."""

        game = make_game(humans=(1,))
        set_house(game, (150, 120, 90, 60), {"tdp": 40, "jdu": 30})
        govern(game, 0, {3: 4}, {"tdp": 3})
        game.goodwill["jdu"][1] = 2
        table_bill(game, "reform")
        to_action(game)
        game.table_bill(0)
        app = self.at_table(game)
        no = next(row for row in app._rows() if row.key == ("cast_vote", ("no",)))
        self.assertEqual(app._house_view((0, 0), app._sheet())[2], "190 : 0")
        self.assertEqual(app._house_view(no.rect.center, app._sheet())[2], "190 : 150")
        click(app, ("cast_vote", ("no",)))
        while game.awaiting == "vote":
            app._update(5000)
        app._update(0)
        self.assertGreater(app.division_ms, 0)
        colors, _title, _total, verdict = app._house_view((0, 0), None)
        self.assertIn(verdict, ("carried", "lost"))
        self.assertIn(settings.VOTE_COLORS["aye"], colors)
        app._draw()

    def test_the_same_vote_again_is_shown_again(self) -> None:
        """A second result that is equal to the first in every number is still news, and so is an equal bulletin."""

        game = make_game()
        app = self.at_table(game)
        for _ in range(2):
            game.last_vote = VoteRecord("motion", "No confidence", {0: "aye", 1: "no"}, Tally(100, 200, 0))
            game._announce("vote", "The motion is lost", "Again.")
            app.wait_ms = 0
            app._notice_news()
            self.assertEqual((app.division_ms, app.wait_ms), (settings.DIVISION_MS, settings.NEWS_DELAY_MS))
            app._skip_ahead()
            app._notice_news()
            self.assertEqual(app.division_ms, 0)

    def test_the_dice_tumble_once_before_the_player_chooses(self) -> None:
        """They come to rest, then the dialog opens, and the chosen die moves the token without another tumble."""

        game = make_game()
        app = self.at_table(game)
        load_dice(game, 5, 2)
        click(app, ("roll", ()))
        self.assertEqual(app.dice_ms, settings.DICE_MS)
        self.assertFalse(app._human_to_act())
        app._update(settings.DICE_MS)
        self.assertEqual((game.awaiting, app._human_to_act()), ("choose_die", True))
        click(app, ("choose_die", (0,)))
        self.assertEqual((app.dice_ms, len(app.routes[0])), (0, 5))

    def test_the_panel_waits_for_the_token(self) -> None:
        """The log, the money, the economy and the lawn tell what happened on a space, so they must not run ahead."""

        game = make_game()
        title = "Group chats go quiet for a day"
        game.headline_deck.order = [[card.title for card in HEADLINES].index(title)]
        game.players[0].position = 1
        app = self.at_table(game)
        load_dice(game, 1, 1)
        with mock.patch.object(ui, "draw_panel") as panel, \
                mock.patch.object(app.renderer, "draw_grass", wraps=app.renderer.draw_grass):
            click(app, ("roll", ()))
            self.assertEqual((game.economy, title in game.log), (settings.STARTING_ECONOMY + 1, True))
            app._draw()
            shown, prompt = panel.call_args.args[2:4]
            self.assertEqual((shown.economy, shown.players[0].funds), (settings.STARTING_ECONOMY, 30))
            self.assertNotIn(title, shown.log)
            self.assertIn("on the move", prompt)
            while app._walking():
                app._update(50)
            app._draw()
            self.assertIs(panel.call_args.args[2], game)

    def test_news_that_comes_together_is_told_one_after_the_other(self) -> None:
        """Who forms the government is worth reading, even if a scandal breaks in the same moment."""

        game = make_game()
        skip_to(game, 1)
        app = self.at_table(game)
        for title in ("A government", "A scandal"):
            game._announce("headline", title)
        app._notice_news()
        self.assertEqual(app._news_shown().title, "A government")
        app._update(settings.NEWS_DELAY_MS)
        self.assertEqual((app._news_shown().title, game.awaiting), ("A scandal", "pre_roll"))
        app._update(settings.NEWS_DELAY_MS - 1)
        self.assertEqual(game.awaiting, "pre_roll", "the computer waits until both have been read")
        app._update(1)
        self.assertNotEqual(game.awaiting, "pre_roll")

    def test_no_news_is_lost_between_computer_players(self) -> None:
        """From the first election to the second year after the second, every headline is on the screen at some time."""

        game = new_game(humans=(), seed=4)
        app = main.LongGrassApp(persist=False)
        app.start_game(game)
        everything: list[str] = []
        told: set[str] = set()
        announce = game._announce

        def write_down(kind: str, title: str, text: str = "") -> None:
            """Remember every headline of the engine on its way to the window."""

            everything.append(title)
            announce(kind, title, text)

        with mock.patch.object(game, "_announce", write_down):
            while game.year < 7:
                app._update(300)
                told.add(app._news_shown().title)
        self.assertGreater(len(everything), 30)
        self.assertLessEqual(set(everything[:-5]), told)

    def test_an_old_vote_is_not_shown_on_a_new_house(self) -> None:
        """If a term ends with a motion that fails, the election follows at once. The vote belongs to the old seats."""

        game = new_house()
        app = self.at_table(game)
        app._seen["election"] = 0
        game.last_vote = VoteRecord("motion", "No confidence", {0: "aye", 1: "no"}, Tally(100, 200, 0))
        app._notice_news()
        self.assertEqual((app.count_ms, app.division_ms), (0, 0))

    def test_tokens_walk_from_space_to_space(self) -> None:
        """The dice tumble first, then the token visits every space on the way, and only then the dialog opens."""

        game = make_game()
        game.players[0].position = 26
        app = self.at_table(game)
        load_dice(game, 3, 3)
        click(app, ("roll", ()))
        app._update(0)
        self.assertFalse(app._human_to_act())
        self.assertEqual(len(app.routes[0]), 3)
        app._draw()
        for _ in range(200):
            app._update(16)
        self.assertEqual(app.places[0], board_render.token_center(1, 0))
        self.assertEqual((game.awaiting, app._human_to_act()), ("rally", True))

    def test_pointing_at_things_explains_them(self) -> None:
        """A space, a region's bar and a lobby each have an explanation; the desk has none."""

        game = make_game()
        sign(game, 2, "toll")
        app = self.at_table(game)
        for pos, words in ((board_render.space_rect(14).center, "buried"), (ui.chart_rect(0, 1).center, "132 seats"),
                           (ui.badge_rect(2, 2).center, "Rivals pay"), ((2, 2), None)):
            tip = ui.tip_at(game, pos)
            with self.subTest(words=words):
                self.assertEqual(tip is None, words is None)
                if tip is not None and words is not None:
                    self.assertIn(words, tip.text)
                    app._draw()
                    ui.draw_tip(app.window, app.fonts, tip, pos)


class SettingsTests(WindowTestCase):
    """Settings that can be changed at any time."""

    def test_sound_is_switched_from_everywhere_and_remembered(self) -> None:
        """Ctrl+M, the setup screen and the menu."""

        app = main.LongGrassApp()
        press(app, pygame.K_m, mod=pygame.KMOD_CTRL)
        self.assertIs(json.loads(self.files()["options.json"])["sound"], False)
        click(app, "toggle_sound")
        app.start_game(make_game())
        app._update(0)
        click(app, "menu")
        click(app, "toggle_sound")
        self.assertIs(main.LongGrassApp().options["sound"], False)

    def test_h_opens_the_help_page_and_esc_closes_it(self) -> None:
        """On every screen, but not while a name is being typed."""

        app = main.LongGrassApp(persist=False)
        app.typing = 0
        press(app, pygame.K_h, "h")
        self.assertFalse(app.helping)
        app.typing = None
        press(app, pygame.K_h, "h")
        self.assertTrue(app.helping)
        press(app, pygame.K_ESCAPE)
        self.assertFalse(app.helping)

    def test_closing_the_window_ends_the_program(self) -> None:
        """Like the quit button."""

        for act in (lambda app: app._handle_event(pygame.event.Event(pygame.QUIT)), lambda app: click(app, "quit")):
            app = main.LongGrassApp(persist=False)
            act(app)
            self.assertFalse(app.running)

    def test_the_levels_have_names(self) -> None:
        """What the setup screen shows is what the computer plays."""

        app = main.LongGrassApp(persist=False)
        shown = set()
        for _ in ai.PROFILES:
            click(app, ("level", 1))
            shown.add(app._setup_choices().level)
        self.assertEqual(shown, {profile.name for profile in ai.PROFILES.values()})


if __name__ == "__main__":
    unittest.main()
