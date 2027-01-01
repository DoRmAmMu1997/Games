"""Layout checks: everything has a place of its own, and every text fits it, whatever the font.

The same font name is a different typeface on every system, and some are a
fifth wider than others. These tests set all the texts of the game in several
of them, at several window sizes.
"""

from __future__ import annotations

import itertools
import math
import sys
import unittest
from collections.abc import Iterator
from pathlib import Path
from unittest import mock

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import pygame
from table import govern, make_game, new_game, set_house, sign, to_action
from window import WindowTestCase, font_sets

import board_render
import debate
import dialogs
import main
import settings
import ui
import wording
from board_data import BLOCS, CORNERS, PARTIES, REGION_KEYS, REGIONS, SPACES
from canvas import Canvas
from cards import BILLS, HEADLINES, SCANDALS, headline_news
from game import LongGrassGame
from lettering import Fonts, fit, make_fonts, shorten, wrap
from lobbies import LOBBIES
from models import BuriedFile, Debate, Formation, Scandal, Vote

PAGE = pygame.Rect(0, 0, settings.SCREEN_WIDTH, settings.SCREEN_HEIGHT)


class BoardGeometryTests(unittest.TestCase):
    """Where the 28 spaces are."""

    def test_the_spaces_form_a_closed_ring(self) -> None:
        """They fill the board's edge without a gap or an overlap, and every step is to a neighbour."""

        rects = [board_render.space_rect(position) for position in range(len(SPACES))]
        ring = board_render.BOARD.width ** 2 - board_render.MIDDLE.width ** 2
        self.assertEqual(sum(rect.width * rect.height for rect in rects), ring)
        for first, second in itertools.combinations(rects, 2):
            self.assertFalse(first.colliderect(second))
        for position, rect in enumerate(rects):
            following = rects[(position + 1) % len(rects)]
            self.assertTrue(rect.inflate(2, 2).colliderect(following))

    def test_play_runs_clockwise_from_the_top_left(self) -> None:
        """Parliament is the first corner, and the Long Grass lies opposite."""

        corners = [board_render.space_rect(position).center for position in CORNERS]
        (left, top), (right, _), (_, bottom), _ = corners
        self.assertEqual(corners, [(left, top), (right, top), (right, bottom), (left, bottom)])
        self.assertLess((left, top), (right, bottom))
        self.assertEqual(SPACES[CORNERS[2]].kind, "long_grass")

    def test_a_point_on_a_space_finds_it(self) -> None:
        """The middle of each space leads back to its number, and the middle of the board to none."""

        for position in range(len(SPACES)):
            self.assertEqual(board_render.space_at(board_render.space_rect(position).center), position)
        self.assertIsNone(board_render.space_at(board_render.MIDDLE.center))

    def test_four_tokens_fit_on_a_space(self) -> None:
        """Side by side, inside the space and below its name."""

        radius = board_render.TOKEN_RADIUS + 1
        for position in range(len(SPACES)):
            rect = board_render.space_rect(position)
            places = [board_render.token_center(position, seat) for seat in range(4)]
            for x, y in places:
                self.assertTrue(rect.collidepoint(x - radius, y - radius) and rect.collidepoint(x + radius, y + radius))
            for (first, _), (second, _) in itertools.pairwise(places):
                self.assertGreaterEqual(second - first, 2 * radius - 2)


class LawnTests(WindowTestCase):
    """The grass grows with what is hidden in it."""

    def test_it_grows_and_stops_at_its_full_height(self) -> None:
        """Every step of severity adds a little, up to a limit."""

        heights = [board_render.grass_height([4] * files) for files in range(8)]
        self.assertEqual(heights, sorted(heights))
        self.assertEqual((heights[0], heights[-1]), (settings.SHORT_GRASS, settings.GRASS_HEIGHT))

    def test_worse_files_stick_out_further(self) -> None:
        """A file of severity 4 can hardly be overlooked, and all of them stay on the lawn."""

        rects = board_render.file_rects([1, 4, 2])
        self.assertLess(rects[1].top, rects[2].top)
        self.assertLess(rects[2].top, rects[0].top)
        lawn = board_render.GRASS_RECT
        for severities in ([1], [2], [3], [4], [1, 1], [1, 4, 2], [4] * 8):
            for rect in board_render.file_rects(severities):
                with self.subTest(severities=severities):
                    self.assertGreaterEqual(rect.left, lawn.left)
                    self.assertLess(rect.right, lawn.right - 100)
                    self.assertLessEqual(rect.bottom, lawn.bottom)

    def test_the_lawn_ends_where_the_spaces_begin(self) -> None:
        """Not even a leaning folder paints over the row of spaces below."""

        app = main.LongGrassApp(persist=False)
        below = pygame.Rect(board_render.GRASS_RECT.left, board_render.GRASS_RECT.bottom + 1,
                            board_render.GRASS_RECT.width, 60)
        before = app.renderer.base.subsurface(app.window.real_rect(below)).copy()
        app.window.surface.blit(app.renderer.base, (0, 0))
        app.renderer.draw_grass(app.window, [((240, 126, 38), 1), ((74, 168, 226), 1)])
        after = app.window.surface.subsurface(app.window.real_rect(below))
        self.assertEqual(pygame.image.tobytes(before, "RGB"), pygame.image.tobytes(after, "RGB"))


class HouseTests(WindowTestCase):
    """The words in the middle of the half-circle."""

    def test_no_word_touches_a_seat(self) -> None:
        """The seats curve inwards, so the line at the top has the least room, and "Congress governs" is long."""

        # Everything that can stand there: a title, a number and a caption below each other.
        lines = [(board_render.HOUSE_TITLE, f"{party.short} governs") for party in PARTIES.values()]
        lines += [(board_render.HOUSE_TITLE, title) for title in ("Nobody governs", "Your coalition", "Ayes and noes",
                                                                  "Counting")]
        lines += [(board_render.HOUSE_TOTAL, total) for total in ("543", "272 : 271")]
        lines += [(board_render.HOUSE_CAPTION, caption) for caption in (
            "272 needed", "before the election", "carried", *(f"{region.name} is in" for region in REGIONS))]
        for name, fonts in font_sets():
            for (keys, above), text in lines:
                font = board_render.house_font(fonts, keys, text, above)
                width, height = font.size(text)
                with self.subTest(fonts=name, text=text):
                    # The upper corners of a line are what comes closest to the
                    # seats. ``hypot`` is their distance from the centre of the
                    # half-circle.
                    corner = math.hypot(width / 2, above + height / 2)
                    self.assertLessEqual(corner, settings.HOUSE_INNER_RADIUS - settings.SEAT_RADIUS)


class PanelTests(WindowTestCase):
    """The cards, the log and the action bar beside the board."""

    def test_nothing_in_the_panel_overlaps(self) -> None:
        """From the calendar at the top to the last button."""

        parts = [ui.HEADER_RECT, *(ui.card_rect(seat) for seat in range(4)), ui.LOG_RECT, ui.PROMPT_RECT,
                 *(ui.bar_slot(slot) for slot in range(8))]
        for first, second in itertools.combinations(parts, 2):
            self.assertFalse(first.colliderect(second), (first, second))
        for part in parts:
            self.assertTrue(PAGE.contains(part))
            self.assertFalse(part.colliderect(board_render.BOARD))

    def test_a_full_card_has_room_for_everything(self) -> None:
        """Charts and three lobbies side by side, below the longest possible lines of text."""

        for name, fonts in font_sets():
            card = ui.card_rect(0)
            chart = ui.chart_rect(0, 0)
            with self.subTest(fonts=name):
                # The three lines of text end above the bar chart,
                texts = card.top + 52 + fonts["label_min"].get_height()
                self.assertLessEqual(texts, chart.top)
                # and the longest role, sum and party name end before the score begins.
                longest = fonts["label_min"].size("Waiting for a government")[0]
                self.assertLess(card.left + ui.CHART_LEFT + longest, card.right - 70)
                seats = fonts["label"].size("543 seats, Rs 1000 cr")[0]
                self.assertLess(card.left + ui.CHART_LEFT + seats, card.right - 80)
                for party in PARTIES.values():
                    self.assertLess(fonts["head"].size(party.short)[0], 130)
        self.assertLess(ui.chart_rect(0, 6).right, ui.badge_rect(0, 0).left)
        self.assertLess(ui.badge_rect(0, 2).bottom, ui.card_rect(0).bottom)

    def test_lobby_badges_are_never_cut(self) -> None:
        """Not even an upset one."""

        for name, fonts in font_sets():
            for lobby in LOBBIES.values():
                label = f"{lobby.short}, upset"
                room = ui.badge_rect(0, 0).width - 8
                with self.subTest(fonts=name, lobby=lobby.key):
                    self.assertLessEqual(fit(fonts, ("label_min", "tile_min"), label, room).size(label)[0], room)

    def test_a_hint_never_covers_the_buttons(self) -> None:
        """Whoever points at one action can still read the others."""

        canvas = Canvas(pygame.Surface(PAGE.size))
        with mock.patch.object(canvas, "rect") as drawn:
            for slot in range(8):
                ui.draw_tip(canvas, make_fonts(), ui.Tip("Campaign", "Win support. " * 12), ui.bar_slot(slot).center)
        for call in drawn.call_args_list:
            self.assertFalse(call.args[1].colliderect(ui.BAR_RECT))
            self.assertTrue(PAGE.contains(call.args[1]))

    def test_the_log_stays_on_its_sheet(self) -> None:
        """Long entries are wrapped, and old ones make room."""

        game = make_game()
        game.log = [f"{number}: the Rubber Stamp and Paperwork Union walks out of the room" for number in range(30)]
        for name, fonts in font_sets():
            lines = ui.log_lines(fonts, game)
            font = fonts["text_min"]
            with self.subTest(fonts=name):
                self.assertTrue(lines[-1].endswith("room"))
                self.assertGreaterEqual(len(lines), 3)
                self.assertLessEqual(len(lines) * font.get_height(), ui.LOG_RECT.height - 5)
                self.assertLessEqual(max(font.size(line)[0] for line in lines), ui.LOG_RECT.width - 20)


class PageTests(WindowTestCase):
    """The setup screen, the help page and the last page."""

    def test_setup_controls_do_not_overlap(self) -> None:
        """Buttons, name boxes and the lawn each have their own place."""

        seats = [ui.SeatSetup(party, True, "") for party in ("bjp", "inc", "aap", "tmc")]
        choices = ui.SetupChoices("Backbencher", "Relaxed", True, True, True)
        areas = [button.rect for button in ui.setup_buttons(seats, choices)] + [ui.name_box(seat) for seat in range(4)]
        for first, second in itertools.combinations(areas, 2):
            self.assertFalse(first.colliderect(second), (first, second))
        for area in areas:
            self.assertTrue(PAGE.contains(area))

    def test_button_labels_are_never_cut(self) -> None:
        """On the setup screen, in the action bar and on the last page."""

        seats = [ui.SeatSetup(party, False, "") for party in ("bjp", "inc", "aap", "tmc")]
        buttons = [*ui.setup_buttons(seats, ui.SetupChoices("Backbencher", "Relaxed", False, False, True, True)),
                   *ui.help_buttons(), *ui.over_buttons(), *dialogs.results_buttons(None), *dialogs.results_buttons(0)]
        buttons += [ui.Button(ui.bar_slot(0), label, "x") for label in (
            "Campaign, Rs 100 cr", "Court a bloc, Rs 8 cr", "Move no confidence", "Water the grass, Rs 6 cr")]
        for name, fonts in font_sets():
            for button in buttons:
                room = button.rect.width - 8
                font = fit(fonts, ("label", "label_min", "tile_min"), button.label, button.rect.width - 12)
                with self.subTest(fonts=name, button=button.label):
                    self.assertEqual(shorten(font, button.label, room), button.label)

    def test_the_help_page_fits(self) -> None:
        """Both columns end above the button."""

        for name, fonts in font_sets():
            plan = ui.help_plan(fonts)
            with self.subTest(fonts=name):
                for key, text, (x, y) in plan:
                    self.assertLessEqual(y + fonts[key].get_height(), ui.HELP_BOTTOM)
                    self.assertLess(x + fonts[key].size(text)[0], ui.HELP_RECT.right)

    def test_every_party_name_and_the_disclaimer_fit_the_setup_screen(self) -> None:
        """The full names under the short ones, and the small print above the grass."""

        for name, fonts in font_sets():
            with self.subTest(fonts=name):
                for party in PARTIES.values():
                    self.assertLess(fonts["text_min"].size(party.name)[0], 270, party.name)
                lines = wrap(fonts["text"], wording.DISCLAIMER, ui.SETUP_SHEET.width)
                self.assertLess(588 + len(lines) * fonts["text"].get_height(), settings.SCREEN_HEIGHT - 150)


class SpaceLabelTests(WindowTestCase):
    """The names on the board."""

    def test_every_space_has_room_for_its_name(self) -> None:
        """The whole name, inside the space, and clear of the icon and the tokens."""

        for name, fonts in font_sets():
            for space in SPACES:
                label = board_render.space_label(fonts, space)
                rect = board_render.space_rect(space.position)
                height = sum(font.get_height() for font, _line, _color in label)
                with self.subTest(fonts=name, space=space.name):
                    self.assertTrue(" ".join(line for _font, line, _color in label).startswith(space.name))
                    self.assertLess(max(font.size(line)[0] for font, line, _color in label), rect.width)
                    room = rect.bottom - board_render.TOKEN_STRIP - board_render.icon_rect(space).bottom
                    self.assertLessEqual(height, room)


class SheetTests(WindowTestCase):
    """Every dialog the game can show, with every card in it."""

    def sheets(self) -> Iterator[tuple[str, LongGrassGame, dialogs.Sheet]]:
        """Yield each kind of dialog at its longest.

        Every card, bill and question is shown once, with as many lobbies,
        partners and prices around it as possible. What fits here fits in a
        real game.
        """

        # A crowded table: long party names, a full coalition and seven lobbies signed.
        game = make_game(humans=(0, 1, 2, 3), parties=("inc", "bjp", "cpim", "tmc"))
        set_house(game, (128, 110, 96, 94), {"jdu": 18, "sad": 12, "ss": 16, "tdp": 22, "bjd": 14, "npp": 6})
        govern(game, 1)
        govern(game, 0, {3: 4}, {"tdp": 2})
        sign(game, 0, "kursi", "paperwork")
        sign(game, 1, "gifts", "toll")
        sign(game, 2, "diggers", "resort", "panel")
        game.players[0].name = "Venkatanarasimha"[:settings.NAME_LENGTH]
        to_action(game)
        yield "campaign", game, dialogs.campaign_sheet(game)
        yield "court", game, dialogs.court_sheet(game)
        yield "menu", game, dialogs.menu_sheet(game, False, False)
        # Six files to water.
        game.long_grass = [BuriedFile(0, card, 3) for card in range(6)]
        yield "water", game, dialogs.water_sheet(game)
        # All bills, three at a time, before the action and in a session.
        for start in range(0, len(BILLS) - 2, 2):
            game.order_paper = [start, start + 1, start + 2]
            yield f"bills {start}", game, dialogs.bill_sheet(game)
            game.awaiting = "session"
            yield f"session {start}", game, self.sheet(game)
            game.awaiting = "action"
        # Voting on each of them, with everybody else's vote known.
        for number, card in enumerate(BILLS):
            game.vote = Vote("bill", 1, {1: "aye", 2: "abstain", 3: "abstain"}, [0], number)
            game.awaiting = "vote"
            yield f"vote on {card.title}", game, self.sheet(game)
        game.vote = Vote("motion", 1, {1: "aye", 0: "no"}, [2])
        yield "motion", game, self.sheet(game)
        # Every scandal, dug up, and one that can still be buried.
        for number, scandal in enumerate(SCANDALS):
            game.scandal = Scandal(0, number, 3, True)
            game.awaiting = "scandal"
            yield scandal.title, game, self.sheet(game)
        game.scandal = Scandal(0, 1, 3, False)
        yield "a fresh scandal", game, self.sheet(game)
        # The spaces that ask for a decision.
        for state, position in (("rally", 1), ("debate_invite", 6), ("inquiry", 7), ("resort", 19)):
            game.players[0].position, game.awaiting = position, state
            yield state, game, self.sheet(game)
        # Every debate question, those about the lobbies included.
        for number, question in enumerate([*debate.QUESTIONS, *debate.LOBBY_QUESTIONS.values()]):
            key: int | str = number if number < len(debate.QUESTIONS) else \
                list(debate.LOBBY_QUESTIONS)[number - len(debate.QUESTIONS)]
            game.debate = Debate([key], [list(debate.LINE_KINDS)])
            game.awaiting = "debate"
            yield question.text, game, dialogs.debate_sheet(game)
        # Dice that lead to the spaces with the longest explanations.
        for position, dice in ((0, (3, 6)), (11, (1, 4)), (18, (1, 3))):
            game.players[0].position, game.dice, game.awaiting = position, dice, "choose_die"
            yield f"dice from {position}", game, self.sheet(game)
        # An invitation to a coalition that has nearly everybody in it.
        game.formation = Formation([1, 0], 2, False, blocs=tuple(BLOCS)[:5], offers={0: 4, 2: 3, 3: 2},
                                   accepted=[2, 3])
        game.awaiting = "invitation"
        yield "invitation", game, self.sheet(game)

        # The draft, with every lobby once.
        draft = new_game()
        keys = list(LOBBIES)
        for first, second in zip(keys[::2], keys[1::2], strict=True):
            draft.deals[0] = (first, second)
            yield f"draft {first}", draft, self.sheet(draft)
        # The lobby market with one to seven lobbies on offer.
        market = make_game()
        market.awaiting = "lobby"
        for offers in range(1, len(LOBBIES)):
            market.market = list(LOBBIES)[:offers]
            yield f"{offers} lobbies", market, self.sheet(market)
        rivals = make_game(parties=("bjp", "inc", "cpim", "tmc"))
        rivals.awaiting = "lobby"
        for seat, held in ((1, keys[:3]), (2, keys[3:6])):
            sign(rivals, seat, *held)
            for deal in rivals.players[seat].lobbies:
                deal.upset_until = rivals.year
        yield "six upset lobbies", rivals, self.sheet(rivals)

    def sheet(self, game: LongGrassGame) -> dialogs.Sheet:
        """Return the dialog for the state the game is in."""

        sheet = dialogs.sheet_for(game)
        assert sheet is not None
        return sheet

    def check(self, fonts: Fonts, sheet: dialogs.Sheet) -> None:
        """Assert that a dialog fits the page, and that its texts fit the dialog."""

        # The folder stays on the page and leaves the top of the House visible.
        plan = dialogs.layout(fonts, sheet)
        self.assertLessEqual(plan.rect.bottom, settings.SHEET_BOTTOM)
        self.assertGreaterEqual(plan.rect.top, board_render.MIDDLE.top + 60)
        # No line of the title or the text is wider than the folder.
        width = settings.SHEET_WIDTH - 2 * dialogs.MARGIN
        for key, lines in (("head", plan.title), ("text", plan.text)):
            for line in lines:
                self.assertLessEqual(fonts[key].size(line)[0], width, line)
        # No two choices overlap.
        for first, second in itertools.combinations(plan.rows, 2):
            self.assertFalse(first.rect.colliderect(second.rect))
        # Every choice lies inside the folder and below the text. Its label has
        # room beside the price, and its explanation ends above its lower edge.
        text_bottom = plan.text_top + len(plan.text) * fonts["text"].get_height()
        for row in plan.rows:
            self.assertTrue(plan.rect.contains(row.rect))
            self.assertGreaterEqual(row.rect.top, text_bottom if plan.text else plan.rect.top)
            note = fonts["label"].size(row.choice.note)[0] if row.choice.note else 0
            room = row.rect.width - dialogs.KEY_WIDTH - note - 18
            font = fit(fonts, ("name", "label", "label_min"), row.choice.label, room - 6)
            self.assertLessEqual(font.size(row.choice.label)[0], room, row.choice.label)
            bottom = row.rect.top + 5 + fonts["name"].get_height() + len(row.detail) * fonts["text"].get_height()
            self.assertLessEqual(bottom, row.rect.bottom)
            for line in row.detail:
                self.assertLessEqual(fonts["text"].size(line)[0], row.rect.width - dialogs.KEY_WIDTH - 10, line)

    def test_every_dialog_fits(self) -> None:
        """Whatever card is drawn and whatever font the system has."""

        everything = list(self.sheets())
        self.assertGreater(len(everything), 100)
        for name, fonts in font_sets():
            for title, _game, sheet in everything:
                with self.subTest(fonts=name, dialog=title):
                    self.check(fonts, sheet)

    def test_the_line_above_the_results_fits(self) -> None:
        """It is never cut off, whatever it has to say."""

        game = make_game()
        room = settings.SHEET_WIDTH - 2 * dialogs.MARGIN
        for name, fonts in font_sets():
            for recounts, viewer in ((0, None), (1, 0), (2, 0)):
                game.players[0].recounts = recounts
                text = dialogs.results_text(game, viewer)
                with self.subTest(fonts=name, text=text):
                    self.assertLess(fonts["text"].size(text)[0], room)

    def test_the_news_fits_its_slip_of_paper(self) -> None:
        """Every scandal, headline and bill, in at most two lines of headline and a few of text."""

        # Each kind of news as the engine words it, with the longest party name.
        longest = "Congress"
        news = [(f"{longest}: {card.title}", f"Dug up from the long grass. {card.text}") for card in SCANDALS]
        news += [headline_news(card, longest) for card in HEADLINES]
        news += [(f"{card.title} passes, 291 to 240", card.text) for card in BILLS]
        news += [(f"The {lobby.name} walks out", f"It leaves {longest} for {longest} and takes Rs 10 cr along.")
                 for lobby in LOBBIES.values()]
        width = board_render.NEWS_RECT.width - 78
        for name, fonts in font_sets():
            for title, text in news:
                titles, lines = wrap(fonts["head"], title, width), wrap(fonts["text"], text, width)
                height = 16 + len(titles) * fonts["head"].get_height() + len(lines) * fonts["text"].get_height()
                with self.subTest(fonts=name, news=title):
                    self.assertLessEqual(len(titles), 2)
                    self.assertLessEqual(height, board_render.NEWS_RECT.height)


class FormationTests(WindowTestCase):
    """The dialog for building a coalition."""

    def test_its_controls_have_room_of_their_own(self) -> None:
        """Three rivals and seven blocs, the bar of seats and three buttons."""

        # Every bloc has seats, so every row of the dialog is needed.
        game = make_game(humans=(1,))
        set_house(game, (110, 120, 90, 60), dict.fromkeys(BLOCS, 20))
        game.government = None
        game.formation = Formation([1, 0, 2, 3], settings.FORMATION_TRIES, fallen=False)
        game.agenda.insert(0, ("designate",))
        game._advance()
        buttons = dialogs.formation_buttons(game, dialogs.Coalition([], {}))
        # Minus and plus for three rivals, seven blocs, and the three buttons at the bottom.
        self.assertEqual(len(buttons), 3 * 2 + 7 + 3)
        # The bar that shows the majority is not a button, but nothing may cover it either.
        bar = pygame.Rect(dialogs.FORM_RECT.left, dialogs.FORM_RECT.bottom - 110, dialogs.FORM_RECT.width, 50)
        for first, second in itertools.combinations([*(button.rect for button in buttons), bar], 2):
            self.assertFalse(first.colliderect(second), (first, second))
        for button in buttons:
            self.assertTrue(dialogs.FORM_RECT.contains(button.rect))

    def test_a_rival_s_price_is_always_told(self) -> None:
        """Also after a refusal. A human's price is nobody's business. All of it fits beside the buttons."""

        game = make_game(humans=(0, 1))
        set_house(game, (110, 120, 90, 60))
        game.formation = Formation([1, 0, 2, 3], 1, fallen=False, refusals={(1, 2): 2, (1, 0): 3, (1, 3): 11})
        moods = [dialogs._rival_mood(game, 1, game.players[seat]) for seat in (0, 2, 3)]
        self.assertEqual(moods, ["refused 3", "refused 2, would like 4 posts", "refused 11, would like 12 posts"])
        game.formation.refusals = {}
        self.assertEqual(dialogs._rival_mood(game, 1, game.players[0]), "has a mind of their own")
        for name, fonts in font_sets():
            for mood in (*moods, "has a mind of their own"):
                with self.subTest(fonts=name, mood=mood):
                    font = fit(fonts, ("text", "text_min"), mood, 216)
                    self.assertLessEqual(font.size(mood)[0], 222)

    def test_the_results_have_a_line_for_every_region(self) -> None:
        """And a button beside each for a recount."""

        buttons = dialogs.results_buttons(0)
        self.assertEqual({button.key for button in buttons[1:]}, {("demand_recount", (key,)) for key in REGION_KEYS})
        for first, second in itertools.combinations(buttons, 2):
            self.assertFalse(first.rect.colliderect(second.rect))
        for button in buttons:
            self.assertTrue(dialogs.RESULTS_RECT.contains(button.rect))


if __name__ == "__main__":
    unittest.main()
