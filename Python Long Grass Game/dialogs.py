"""The dialogs: folders that open below the House whenever a player has to decide something.

A ``Sheet`` describes one: a title, a few sentences and a list of choices. Each
``Choice`` carries the engine call it stands for, so the shell needs no
knowledge of what a dialog is about. ``sheet_for`` builds the sheet that
answers the engine's question, whatever it is waiting for.

Two decisions need more than a list and have their own layout further down:
demanding a recount and forming a government.

The way of a dialog is always the same. A function such as ``_rally`` writes
the sheet from the state of the game, ``layout`` works out where its lines and
rows go, ``draw_sheet`` paints it, and the shell uses the same layout to find
out which row was clicked. A sheet is written anew for every frame, so its
prices and odds are always those of this moment.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

import pygame

import ai
import hemicycle
import parliament
import wording
from board_data import (
    BLOCS,
    MAJORITY,
    PARTIES,
    REGION_CAMPAIGNS,
    REGION_KEYS,
    REGIONS,
    SPACES,
    TOTAL_SEATS,
    region_name,
    region_place,
)
from board_render import draw_die, holder_color
from canvas import Canvas
from cards import BILLS, SCANDALS
from game import VOTES, LongGrassGame, Option
from lettering import Color, Fonts, fit, shorten, text_on, wrap
from lobbies import LOBBIES
from models import PartyState
from parliament import Holder
from settings import (
    APPROVED,
    ASSETS_PER_CRORE,
    BIG_RALLY_BONUS,
    CABINET_POSTS,
    COURT_COST,
    DEBATE_AWARDS,
    DEBATE_QUESTIONS,
    DEBATE_REFUSAL_LOSS,
    EMPTY_SEAT,
    FOLDER,
    FOLDER_EDGE,
    INK,
    INQUIRY_LOSS,
    MAX_GOODWILL,
    MAX_SEVERITY,
    MAX_SUPPORT,
    MONTHS_PARTNER,
    NOTE_SHEET,
    PAPER,
    PAPER_SHADE,
    POACH_BASE,
    POACH_COST,
    POACH_LEAK,
    POACH_SUCCESS,
    RALLY_COST,
    SCANDAL_LOSS,
    SHEET_BOTTOM,
    SHEET_LEFT,
    SHEET_TOP,
    SHEET_WIDTH,
    SOFT_INK,
    STAMP,
    TAPE,
    WATER_COST,
)
from ui import Button, poll


# --------------------------------------------------------------------------
# What a dialog says
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Choice:
    """One line of a dialog.

    Attributes:

    - label: the choice itself, in a few words.
    - call: the engine method to call with its arguments, or the name of
      something the window itself does, such as "back".
    - detail: the consequences, below the label.
    - note: a price or a number at the right end.
    - color: marks a party or a bloc.
    - die: draws a die with this value in place of the number of the choice.
    """

    label: str
    call: Option | str
    detail: str = ""
    note: str = ""
    color: Color | None = None
    die: int = 0


@dataclass(frozen=True)
class Sheet:
    """A dialog for the player in ``seat``: its title, a text below it, and the choices in one or two columns."""

    seat: int
    title: str
    text: str
    choices: tuple[Choice, ...]
    columns: int = 1


# The way out of a dialog that the player opened.
BACK = Choice("Back", "back")


def _party_choice(game: LongGrassGame, holder: Holder, call: Option, detail: str, note: str = "") -> Choice:
    """Return a choice about a party or a bloc, marked with its colour."""

    return Choice(game.label(holder), call, detail, note, holder_color(game, holder))


def _expected(game: LongGrassGame, seat: int, region: str, points: int) -> str:
    """Return what points of support in a region should be worth at the next election.

    It is a forecast without luck, from the same function that the computer
    players use, so people do not have to guess what a campaign brings.
    """

    won = min(points, MAX_SUPPORT - game.players[seat].support[region])
    if wording.is_last_term(game):
        return f"+{won} support"
    office = [player.index for player in game.players if game.in_office(player.index)]
    seats = parliament.seats_gained(region, [player.support for player in game.players], office, game.economy, seat,
                                    points)
    return f"+{won} support, worth about {wording.count(round(seats), 'seat')}"


def _lobby_choice(game: LongGrassGame, method: str, key: str) -> Choice:
    """Return the choice to sign a lobby, with its terms."""

    lobby = LOBBIES[key]
    # If a rival still has this lobby, it is on offer because the two have fallen out.
    host = next((player.index for player in game.players if any(deal.key == key for deal in player.lobbies)), None)
    upset = "" if host is None else f" It is upset with {game.label(host)}."
    return Choice(lobby.name, (method, (key,)), f"{lobby.perk} {lobby.string}{upset}")


def _bill_choice(game: LongGrassGame, index: int) -> Choice:
    """Return the choice to table a bill, with what it does and who wants it."""

    card = BILLS[game.order_paper[index]]
    return Choice(card.title, ("table_bill", (index,)), " ".join([wording.bill_effect(card),
                                                                  *wording.wishes(game, card.kind)]))


def _draft(game: LongGrassGame, player: PartyState) -> Sheet:
    """Two lobbies would like a word."""

    choices = tuple(Choice(lobby.name, ("pick_lobby", (lobby.key,)), f"“{lobby.pitch}” {lobby.perk} {lobby.string}")
                    for lobby in (LOBBIES[key] for key in game.deals[player.index]))
    return Sheet(player.index, "Every party needs a backer",
                 "Two lobbies would like a quiet word before the election. Sign one of them. "
                 "The other stays on offer for everybody.", choices)


def _choose_die(game: LongGrassGame, player: PartyState) -> Sheet:
    """Two dice, one move."""

    choices = []
    for index, die in enumerate(game.dice):
        # Where this die leads. The remainder takes the token past Parliament again.
        space = SPACES[(player.position + die) % len(SPACES)]
        choices.append(Choice(space.name, ("choose_die", (index,)), wording.space_help(space), die=die))
    return Sheet(player.index, "Which die do you move by?", "", tuple(choices))


def _rally(game: LongGrassGame, player: PartyState) -> Sheet:
    """A big rally or a small one."""

    region = SPACES[player.position].region
    assert region is not None, "every rally space has a region"
    # The same sums as in the engine's own ``_rally``.
    gain = REGION_CAMPAIGNS[region]
    big = _expected(game, player.index, region, gain + BIG_RALLY_BONUS)
    small = _expected(game, player.index, region, gain // 2)
    text = wording.worth_of_support(game) if wording.is_last_term(game) else ""
    return Sheet(player.index, f"A rally in {region_place(region)}", text, (
        Choice("Hold a big rally", ("hold_rally", (True,)), big, wording.crores(RALLY_COST)),
        Choice("Hold a small rally", ("hold_rally", (False,)), small, "free")))


def _scandal(game: LongGrassGame, player: PartyState) -> Sheet:
    """Up to four ways of not taking responsibility, each with what it costs."""

    scandal = game.scandal
    assert scandal is not None, "there is no scandal"
    card = SCANDALS[scandal.card]
    loss = scandal.severity * SCANDAL_LOSS
    before = game.predecessor(player.index)
    furious = (" The Kursi Makers would take it badly."
               if game.in_office(player.index) and any(deal.key == "kursi" for deal in player.lobbies) else "")
    # What to say about each answer: its label, the consequences, and a price.
    words = {
        "admit": ("Admit it", f"Lose {loss} support, and it is over.{furious}", ""),
        "deny": ("Deny it", f"Works on a roll of {game.deny_needs()} or more. If it fails, things get worse and you "
                            f"have to answer again.", ""),
        "blame": ("Blame the last government", f"You lose {loss // 2} support and "
                  f"{game.label(before) if before is not None else 'nobody'} loses {loss - loss // 2}. "
                  f"This works once a term.", ""),
        "kick": ("Kick it into the long grass", _kick_words(game, player),
                 wording.crores(game.kick_price()) if scandal.severity and not scandal.dug_up else ""),
    }
    choices = []
    # The engine knows which of them are open now.
    for name in game.scandal_choices():
        label, detail, note = words[name]
        choices.append(Choice(label, ("respond_scandal", (name,)), detail, note))
    origin = "Somebody found this in the long grass. " if scandal.dug_up else ""
    return Sheet(player.index, card.title,
                 f"{origin}{card.text} Severity {scandal.severity} of {MAX_SEVERITY}.", tuple(choices))


def _kick_words(game: LongGrassGame, player: PartyState) -> str:
    """Return what happens to a file that is kicked into the long grass."""

    if game.has_perk(player, "paperwork"):
        return "Your friends in the Paperwork Union make sure that nobody ever sees it again."
    return "Nothing happens today. It grows every year, and before every election somebody finds the worst file."


def _debate_invite(game: LongGrassGame, player: PartyState) -> Sheet:
    """An invitation to a studio."""

    furious = " The Panel Shows would never forgive you." if any(deal.key == "panel" for deal in player.lobbies) else ""
    return Sheet(player.index, "You are invited to a television debate",
                 f"{DEBATE_QUESTIONS} questions, live. The country is watching, and the point is not to answer.", (
                     Choice("Go on air", ("join_debate", (True,)),
                            f"Win or lose up to {DEBATE_AWARDS[0][1]} support."),
                     Choice("Send your regrets", ("join_debate", (False,)),
                            f"Lose {DEBATE_REFUSAL_LOSS} support.{furious}")))


def debate_sheet(game: LongGrassGame) -> Sheet:
    """The question on air, and three things to say. No hints here: finding the empty one is the game."""

    debate = game.debate
    assert debate is not None, "nobody is on air"
    question, lines = game.debate_lines()
    return Sheet(game.actor(), question.text, "",
                 tuple(Choice(line, ("answer_question", (index,))) for index, line in enumerate(lines)))


def _lobby(game: LongGrassGame, player: PartyState) -> Sheet:
    """The market for lobbies: those on offer, and those that are upset with a rival."""

    offers = game.lobby_offers(player)
    warning = ("You have a lobby already. With another one, every new scandal starts a step worse."
               if player.lobbies else "Your first lobby is free of charge, so to speak.")
    return Sheet(player.index, "A quiet word with a lobby", warning, (
        *(_lobby_choice(game, "sign_lobby", key) for key in offers),
        Choice("No, thank you", ("sign_lobby", (None,)))), columns=2 if len(offers) > 3 else 1)


def _session(game: LongGrassGame, player: PartyState) -> Sheet:
    """Anybody may bring a bill."""

    return Sheet(player.index, "Parliament is in session", "You may bring one of these bills to a vote.", (
        *(_bill_choice(game, index) for index in game.bills_for(player)),
        Choice("Table nothing", ("table_bill", (None,)))))


def _inquiry(game: LongGrassGame, player: PartyState) -> Sheet:
    """Whose files are the most interesting?"""

    choices = []
    for rival in game.players:
        if rival is player:
            continue
        # The long grass lies open for everybody, so the dialog may tell how
        # bad a rival's files are.
        files = [file.severity for file in game.long_grass if file.owner == rival.index]
        detail = (f"{wording.count(len(files), 'file')} in the long grass. The worst has severity {max(files)}."
                  if files else f"Nothing is buried. The suspicion alone costs {INQUIRY_LOSS} support.")
        choices.append(_party_choice(game, rival.index, ("open_inquiry", (rival.index,)), detail))
    return Sheet(player.index, "Whom do you investigate?", "The committee finds the worst file a party has buried.",
                 tuple(choices))


def _resort(game: LongGrassGame, player: PartyState) -> Sheet:
    """Some members could do with a holiday."""

    # Everybody with members to lose, in the colours of their party.
    targets = tuple(_party_choice(game, holder, ("poach", (holder,)), "",
                                  wording.count(game.house()[holder], "member"))
                    for holder in game.poach_targets(player))
    return Sheet(player.index, f"Whom do you invite to the resort, for {wording.crores(POACH_COST)}?",
                 f"On a roll of {POACH_SUCCESS} or more, {POACH_BASE + 1} to {POACH_BASE + 6} members change sides. "
                 f"On a {POACH_LEAK}, somebody talks to the press.",
                 (*targets, Choice("Nobody", ("poach", (None,)))), columns=2)


def _invitation(game: LongGrassGame, player: PartyState) -> Sheet:
    """Another party needs this one's seats: with whom, for how many posts, and what that is worth."""

    formation = game.formation
    assert formation is not None, "an invitation belongs to a formation"
    leader = formation.order[0]
    posts = formation.offers[player.index]
    # Whoever has joined already.
    members: list[Holder] = [*formation.accepted, *formation.blocs]
    others = f" {wording.listing([game.label(member) for member in members])} would sit beside you." if members else ""
    income = posts * game.assets // ASSETS_PER_CRORE
    return Sheet(player.index, f"{game.label(leader)} would like you in government",
                 f"You are offered {wording.count(posts, 'cabinet post')}.{others}", (
                     Choice("Join the government", ("answer_invitation", (True,)),
                            f"{MONTHS_PARTNER} months in power for every year it lasts, and {wording.crores(income)} "
                            f"a year from your ministries."),
                     Choice("Decline", ("answer_invitation", (False,)),
                            f"{game.label(leader)} may offer more, ask somebody else, or fail.")))


VOTE_WORDS = {"aye": "aye", "no": "no", "abstain": "left the room"}


def _vote(game: LongGrassGame, player: PartyState) -> Sheet:
    """Aye, no, or a sudden appointment elsewhere.

    The sheet tells what the vote is about, which lobbies care, and how the
    others have voted so far. A choice that would break a promise says so.
    """

    vote = game.vote
    assert vote is not None and game.government is not None, "a vote needs a government"
    broken = {}
    if vote.bill is None:
        title = f"No confidence in the {game.label(game.government.pm)} government"
        text = f"{game.label(vote.mover)} moves the motion. If the ayes have it, the government falls."
        if game.in_office(player.index):
            broken["aye"] = "If the government survives, you are no longer part of it."
    else:
        card = BILLS[vote.bill]
        title = card.title
        text = " ".join([card.text, wording.bill_effect(card), *wording.wishes(game, card.kind)])
        # Has this player's own lobby an opinion? Then warn beside every vote that would upset it.
        wish = game.lobby_wishes(card.kind).get(player.index)
        if wish is not None:
            promise = f"This breaks your promise to the {LOBBIES[wish[0]].short}, and wins you a little respect."
            broken = {choice: promise for choice in VOTES if (choice == "aye") != (wish[1] == "aye")}
    # Votes are open, so everybody may know how the others have voted.
    said = [f"{game.label(seat)} {VOTE_WORDS[choice]}" for seat, choice in vote.votes.items()]
    return Sheet(player.index, title, f"{text} So far: {', '.join(said)}.", tuple(
        Choice(label, ("cast_vote", (choice,)), broken.get(choice, ""))
        for choice, label in (("aye", "Vote aye"), ("no", "Vote no"), ("abstain", "Leave the room"))))


# Which function writes the dialog for which state of ``game.awaiting``.
_SHEETS = {
    "draft": _draft,
    "choose_die": _choose_die,
    "rally": _rally,
    "scandal": _scandal,
    "debate_invite": _debate_invite,
    "lobby": _lobby,
    "session": _session,
    "inquiry": _inquiry,
    "resort": _resort,
    "invitation": _invitation,
    "vote": _vote,
}


def sheet_for(game: LongGrassGame) -> Sheet | None:
    """Return the dialog for the decision the engine is waiting for, or None if it needs no list of choices."""

    if game.awaiting == "debate":
        return debate_sheet(game)
    builder = _SHEETS.get(game.awaiting)
    return builder(game, game.players[game.actor()]) if builder is not None else None


# --------------------------------------------------------------------------
# Dialogs a player opens from the action bar
# --------------------------------------------------------------------------
def campaign_sheet(game: LongGrassGame) -> Sheet:
    """Where to campaign: every region with room for more support, and what it should bring."""

    player = game.players[game.actor()]
    choices = [Choice(region_name(key), ("campaign", (key,)),
                      _expected(game, player.index, key, REGION_CAMPAIGNS[key]),
                      f"{player.support[key]} of {MAX_SUPPORT}")
               for key in REGION_KEYS if game.can_campaign(player, key)]
    return Sheet(player.index, f"Where do you campaign, for {wording.crores(game.campaign_price(player))}?",
                 f"{wording.worth_of_support(game)} Each further campaign this term costs "
                 f"{wording.crores(game.campaign_step(player))} more.", (*choices, BACK), columns=2)


def court_sheet(game: LongGrassGame) -> Sheet:
    """Whom to have tea with: every bloc that could still like this player more."""

    player = game.players[game.actor()]
    choices = [_party_choice(game, bloc, ("court", (bloc,)),
                             f"Likes you {game.goodwill[bloc][player.index]} of {MAX_GOODWILL}."
                             + (" In government." if game.in_office(bloc) else ""),
                             wording.count(game.bloc_seats[bloc], "seat"))
               for bloc in BLOCS if game.can_court(player, bloc)]
    return Sheet(player.index, f"With whom do you have tea, for {wording.crores(COURT_COST)}?",
                 "A bloc votes with those it likes, and joins their governments for fewer posts. "
                 "At the end of every term it forgets one point.",
                 (*choices, BACK), columns=2)


def bill_sheet(game: LongGrassGame) -> Sheet:
    """What to bring before the House."""

    player = game.players[game.actor()]
    choices = [_bill_choice(game, index) for index in range(len(game.order_paper)) if game.can_table(player, index)]
    return Sheet(player.index, "Which bill do you table?",
                 "One a year. You still have your action afterwards.", (*choices, BACK))


def water_sheet(game: LongGrassGame) -> Sheet:
    """Which file should disappear a little more?"""

    player = game.players[game.actor()]
    choices = []
    for index, file in enumerate(game.long_grass):
        if game.can_water(player, index):
            after = f"shrinks to {file.severity - 1}" if file.severity > 1 else "is forgotten"
            choices.append(Choice(SCANDALS[file.card].title, ("water_grass", (index,)),
                                  f"Severity {file.severity}. With enough water it {after}."))
    return Sheet(player.index, f"Which file do you water, for {wording.crores(WATER_COST)}?",
                 "The higher the grass, the harder it is to find anything.", (*choices, BACK),
                 columns=2 if len(choices) > 3 else 1)


def menu_sheet(game: LongGrassGame, sound: bool, fullscreen: bool) -> Sheet:
    """Everything that is not politics. Its choices are names of things that the window does."""

    saving = "The game is saved at the start of every turn." if any(player.is_human for player in game.players) else \
        "Nobody plays this game, so it is not saved."
    return Sheet(game.actor(), "Menu", saving, (
        Choice("Carry on", "back"),
        Choice(f"Sound: {'on' if sound else 'off'}", "toggle_sound"),
        Choice(f"Full screen: {'on' if fullscreen else 'off'}", "toggle_fullscreen"),
        Choice("How to play", "help"),
        Choice("Leave the table", "to_setup")), columns=2)


# The dialogs that the buttons of the action bar open.
ACTION_SHEETS = {"campaign": campaign_sheet, "court": court_sheet, "bill": bill_sheet, "water": water_sheet}


# --------------------------------------------------------------------------
# Laying a sheet out, and drawing it
# --------------------------------------------------------------------------
# Space around the text of a sheet, between its rows, and for the number in front of a choice.
MARGIN = 20
ROW_GAP = 6
KEY_WIDTH = 34


@dataclass(frozen=True)
class Row:
    """Where a choice is drawn, and its explanation broken into lines."""

    rect: pygame.Rect
    choice: Choice
    detail: list[str]


@dataclass(frozen=True)
class Layout:
    """Where everything on a sheet goes."""

    rect: pygame.Rect
    title: list[str]
    text: list[str]
    text_top: int
    rows: list[Row] = field(default_factory=list)


def layout(fonts: Fonts, sheet: Sheet) -> Layout:
    """Measure a sheet and return where its parts go.

    A folder opens at the same height below the House every time. One with a
    lot to say grows upwards instead of off the page.
    """

    width = SHEET_WIDTH - 2 * MARGIN
    title = wrap(fonts["head"], sheet.title, width)
    text = wrap(fonts["text"], sheet.text, width)
    # How much room the title and the text take. The first row comes below them.
    head = 22 + len(title) * fonts["head"].get_height()
    head += len(text) * fonts["text"].get_height() + 4 if text else 0
    column = (width - (sheet.columns - 1) * ROW_GAP) // sheet.columns
    rows = []
    y = head
    # Go through the choices line by line; with two columns a line holds two.
    # Both get the height that the longer explanation needs.
    for start in range(0, len(sheet.choices), sheet.columns):
        group = sheet.choices[start:start + sheet.columns]
        # Every explanation broken into lines, to see how tall this row has to be.
        details = [wrap(fonts["text"], choice.detail, column - KEY_WIDTH - 22) for choice in group]
        height = 10 + fonts["name"].get_height() + max(len(lines) for lines in details) * fonts["text"].get_height()
        for index, (choice, lines) in enumerate(zip(group, details, strict=True)):
            rows.append((pygame.Rect(MARGIN + index * (column + ROW_GAP), y, column, height), choice, lines))
        y += height + ROW_GAP
    # Now the height is known, and with it where the folder has to begin.
    height = y + 10
    top = SHEET_TOP if SHEET_TOP + height <= SHEET_BOTTOM else SHEET_BOTTOM - height
    rect = pygame.Rect(SHEET_LEFT, top, SHEET_WIDTH, height)
    return Layout(rect, title, text, top + 14 + len(title) * fonts["head"].get_height() + 4,
                  [Row(area.move(rect.topleft), choice, lines) for area, choice, lines in rows])


def draw_folder(canvas: Canvas, fonts: Fonts, game: LongGrassGame, seat: int, rect: pygame.Rect) -> None:
    """Draw an open folder. The tab says whose decision it is, in the party's colour."""

    party = PARTIES[game.players[seat].party]
    owner = f"{party.short}, {game.players[seat].name}"
    tab = pygame.Rect(rect.left + 14, rect.top - 24, fonts["label"].size(owner)[0] + 28, 30)
    canvas.rect(party.color, tab, border_radius=7)
    canvas.rect(INK, tab, 1, border_radius=7)
    canvas.rect(FOLDER, rect, border_radius=5)
    canvas.rect(FOLDER_EDGE, rect, 2, border_radius=5)
    canvas.text(fonts["label"], owner, (tab.left + 14, tab.top + 3), text_on(party.color))


def draw_sheet(canvas: Canvas, fonts: Fonts, game: LongGrassGame, sheet: Sheet, mouse: tuple[int, int],
               stamp: tuple[int | None, str, Color] | None = None) -> None:
    """Draw a dialog. ``stamp`` marks one choice as made: which, the verdict and its colour."""

    plan = layout(fonts, sheet)
    draw_folder(canvas, fonts, game, sheet.seat, plan.rect)
    y = plan.rect.top + 14
    for line in plan.title:
        canvas.text(fonts["head"], line, (plan.rect.left + MARGIN, y), INK)
        y += fonts["head"].get_height()
    for index, line in enumerate(plan.text):
        canvas.text(fonts["text"], line,
                    (plan.rect.left + MARGIN, plan.text_top + index * fonts["text"].get_height()), INK)
    # A choice lights up under the mouse, unless one has just been made.
    for number, row in enumerate(plan.rows, start=1):
        _draw_row(canvas, fonts, row, number, stamp is None and row.rect.collidepoint(mouse))
        if stamp is not None and stamp[0] == number - 1:
            draw_stamp(canvas, fonts, (row.rect.right - 74, row.rect.centery), stamp[1], stamp[2])


def _draw_row(canvas: Canvas, fonts: Fonts, row: Row, number: int, hovered: bool) -> None:
    """Draw one choice on its own slip of paper."""

    rect, choice = row.rect, row.choice
    canvas.rect((255, 252, 242) if hovered else PAPER, rect, border_radius=4)
    canvas.rect(STAMP if hovered else FOLDER_EDGE, rect, 2 if hovered else 1, border_radius=4)
    if choice.color is not None:
        canvas.rect(choice.color, pygame.Rect(rect.left, rect.top, 8, rect.height), border_radius=4)
    height = fonts["name"].get_height()
    if choice.die:
        draw_die(canvas, pygame.Rect(rect.left + 8, rect.centery - 13, 26, 26), choice.die)
    else:
        canvas.text(fonts["label"], str(number), (rect.left + 22, rect.top + 5 + height / 2), STAMP, center=True)
    note_width = fonts["label"].size(choice.note)[0] if choice.note else 0
    # The label gets the room that the price at the right end leaves.
    font = fit(fonts, ("name", "label", "label_min"), choice.label, rect.width - KEY_WIDTH - note_width - 24)
    canvas.text(font, choice.label, (rect.left + KEY_WIDTH + 6, rect.top + 5), INK)
    if choice.note:
        canvas.text(fonts["label"], choice.note, (rect.right - 12 - note_width, rect.top + 7), STAMP)
    for index, line in enumerate(row.detail):
        canvas.text(fonts["text"], line,
                    (rect.left + KEY_WIDTH + 6, rect.top + 5 + height + index * fonts["text"].get_height()), SOFT_INK)


def draw_stamp(canvas: Canvas, fonts: Fonts, centre: tuple[float, float], text: str, color: Color) -> None:
    """Stamp a verdict on a sheet."""

    width, height = fonts["name"].size(text)
    rect = pygame.Rect(0, 0, width + 22, height + 8)
    rect.center = (round(centre[0]), round(centre[1]))
    canvas.rect(PAPER, rect, border_radius=5)
    canvas.rect(color, rect, 3, border_radius=5)
    canvas.text(fonts["name"], text, rect.center, color, center=True)


# --------------------------------------------------------------------------
# The debate
# --------------------------------------------------------------------------
# What each mark is called, and whether it was good.
VERDICTS = {
    "evasive": ("Dodged", APPROVED),
    "wisdom": ("Wisdom!", APPROVED),
    "answer": ("You answered", TAPE),
    "gaffe": ("Gaffe", TAPE),
    "silence": ("Silence", TAPE),
}


def draw_studio(canvas: Canvas, fonts: Fonts, rect: pygame.Rect, marks: Sequence[str], left: float | None) -> None:
    """Draw the marks so far above the sheet, and the clock: the share of time that is ``left``, if it runs.

    There is a small circle for each of the five questions, green for a good
    answer and red for a bad one. The clock is a bar that gets shorter, and
    turns red when time is running out.
    """

    for index in range(DEBATE_QUESTIONS):
        centre = (rect.right - 24 - (DEBATE_QUESTIONS - 1 - index) * 24, rect.top - 13)
        done = index < len(marks)
        canvas.smooth_circle(INK, centre, 10)
        canvas.smooth_circle(VERDICTS[marks[index]][1] if done else EMPTY_SEAT, centre, 9)
        canvas.text(fonts["label_min"], str(index + 1), centre, PAPER if done else INK, center=True)
    if left is not None:
        bar = pygame.Rect(rect.left, rect.top + 3, rect.width, 6)
        canvas.rect(PAPER_SHADE, bar)
        canvas.rect(TAPE if left < 0.3 else STAMP, pygame.Rect(bar.left, bar.top, round(bar.width * left), bar.height))


# --------------------------------------------------------------------------
# Election results
# --------------------------------------------------------------------------
RESULTS_RECT = pygame.Rect(SHEET_LEFT, SHEET_TOP, SHEET_WIDTH, 408)
_RESULT_TOP, _RESULT_ROW = 84, 32
_REGION_COLUMN, _SEAT_COLUMN = 126, 92


def _result_row(row: int) -> int:
    """Return the top of a line of the results table."""

    return RESULTS_RECT.top + _RESULT_TOP + row * _RESULT_ROW


def results_buttons(recount_for: int | None) -> list[Button]:
    """Return the buttons of the results: one recount a region if somebody may demand one.

    ``recount_for`` is the seat that may, or None if the results are only to be
    read.
    """

    bottom = RESULTS_RECT.bottom - 48
    if recount_for is None:
        return [Button((RESULTS_RECT.right - 200, bottom, 180, 36), "Carry on", "seen_results", color=TAPE)]
    buttons = [Button((RESULTS_RECT.right - 118, _result_row(row) + 2, 98, 26), "Recount", ("demand_recount", (key,)))
               for row, key in enumerate(REGION_KEYS)]
    return [Button((RESULTS_RECT.right - 240, bottom, 220, 36), "Accept the result", ("accept_result", ()),
                   color=TAPE), *buttons]


def results_text(game: LongGrassGame, recount_for: int | None) -> str:
    """Return the line above the table: what happens next, or what the player in seat ``recount_for`` can do."""

    if recount_for is None:
        return "The largest party tries to form a government first."
    recounts = game.players[recount_for].recounts
    held = wording.count(recounts, "recount") + (", one per election" if recounts > 1 else "")
    return f"You have {held}. In brackets: the seats luck gave you or took away."


def draw_results(canvas: Canvas, fonts: Fonts, game: LongGrassGame, viewer: int, recount_for: int | None) -> None:
    """Draw the result by region for ``viewer``. Whoever may demand a recount also sees where luck was unkind.

    It is a table with a row for each region and a column for each party, and
    one for all blocs together.
    """

    assert game.results is not None, "there has been no election"
    draw_folder(canvas, fonts, game, viewer, RESULTS_RECT)
    left = RESULTS_RECT.left + MARGIN
    canvas.text(fonts["head"], "The people have spoken" if recount_for is None else "Do you accept this result?",
                (left, RESULTS_RECT.top + 12), INK)
    canvas.text(fonts["text"], shorten(fonts["text"], results_text(game, recount_for), SHEET_WIDTH - 2 * MARGIN),
                (left, RESULTS_RECT.top + 38), SOFT_INK)
    # Where each column begins: four parties and the blocs.
    columns = [left + _REGION_COLUMN + _SEAT_COLUMN * index for index in range(len(game.players) + 1)]
    for x, name in zip(columns, [*(game.label(player.index) for player in game.players), "Blocs"], strict=True):
        canvas.text(fonts["label"], name, (x, RESULTS_RECT.top + 62), INK)
    for row, region in enumerate(REGIONS):
        y = _result_row(row)
        # Every other row has a lighter ground, so that the eye keeps to its line.
        if row % 2 == 0:
            stripe = pygame.Rect(RESULTS_RECT.left + 10, y, SHEET_WIDTH - 20, _RESULT_ROW - 2)
            canvas.rect(PAPER, stripe, border_radius=3)
        # Everybody's seats in this region, first the parties and then all blocs added up.
        result = game.results[region.key]
        canvas.text(fonts["label"], f"{region.name}, {region.seats}", (left, y + 6), INK)
        for player, x in zip(game.players, columns, strict=False):
            seats = result[player.index]
            canvas.text(fonts["label"], str(seats), (x, y + 6), INK)
            if player.index == recount_for:
                # What the region gave, less what this support should win on an ordinary day.
                luck = seats - round(poll(game, region.key, game.judged)[player.index])
                canvas.text(fonts["label_min"], f"({luck:+d})" if luck else "(0)", (x + 28, y + 7),
                            TAPE if luck < 0 else APPROVED)
        canvas.text(fonts["label"], str(sum(result[bloc] for bloc in BLOCS)), (columns[-1], y + 6), SOFT_INK)
    # The last line adds up the whole country.
    y = _result_row(len(REGIONS)) + 4
    canvas.text(fonts["name"], "All of India", (left, y), INK)
    for player, x in zip(game.players, columns, strict=False):
        canvas.text(fonts["name"], str(player.seats), (x, y), INK)
    canvas.text(fonts["name"], str(sum(game.bloc_seats.values())), (columns[-1], y), SOFT_INK)


# --------------------------------------------------------------------------
# Forming a government
# --------------------------------------------------------------------------
@dataclass
class Coalition:
    """The government a human is putting together: the blocs, and the posts offered to rivals.

    It lives in the window and not in the engine, which hears of it only when
    it is proposed.
    """

    blocs: list[str]
    offers: dict[int, int]

    def members(self, leader: int) -> list[Holder]:
        """Return everybody in it, the leader first."""

        return [leader, *self.offers, *self.blocs]

    def seating(self, game: LongGrassGame, leader: int) -> list[Holder]:
        """Return the members in the order in which they sit in the House."""

        members = self.members(leader)
        return [holder for holder in hemicycle.sitting_order(game.house(), members) if holder in members]


FORM_RECT = pygame.Rect(SHEET_LEFT, SHEET_TOP, SHEET_WIDTH, SHEET_BOTTOM - SHEET_TOP)
_FORM_TOP = FORM_RECT.top + 74
_HALF = (SHEET_WIDTH - 2 * MARGIN - 16) // 2


def suggestion(game: LongGrassGame) -> Coalition:
    """Return the coalition a sharp computer player would propose, or an empty one if there is none.

    Asking for advice costs nothing, not even the luck of the next dice.
    """

    with ai.only_looking(game):
        # A profile without any noise never misjudges.
        plan = ai.Mind(game, ai.Profile("Adviser", wit=1.0, noise=0.0)).best_plan(game.actor())
    return Coalition([], {}) if plan is None else Coalition(list(plan.blocs), dict(plan.partners))


def _rivals(game: LongGrassGame) -> list[PartyState]:
    """Return the players who could be invited: everybody else with seats."""

    return [player for player in game.players if player.index != game.actor() and player.seats]


def _rival_rect(index: int) -> pygame.Rect:
    """Return the row of a rival party."""

    return pygame.Rect(FORM_RECT.left + MARGIN, _FORM_TOP + index * 56, _HALF, 50)


def _bloc_rect(index: int) -> pygame.Rect:
    """Return the row of a bloc."""

    return pygame.Rect(FORM_RECT.left + MARGIN + _HALF + 16, _FORM_TOP + index * 32, _HALF, 28)


def _rival_mood(game: LongGrassGame, leader: int, rival: PartyState) -> str:
    """Return what a rival has refused so far, and what a computer player would like. A human has to be asked."""

    formation = game.formation
    refused = formation.refusals.get((leader, rival.index), 0) if formation is not None else 0
    parts = [f"refused {refused}"] if refused else []
    if not rival.is_human:
        price = max(ai.asking_posts(game, rival.index, leader), refused + 1)
        parts.append(f"would like {wording.count(price, 'post')}")
    return ", ".join(parts) or "has a mind of their own"


def formation_buttons(game: LongGrassGame, plan: Coalition) -> list[Button]:
    """Return the buttons for putting a coalition together.

    Minus and plus change the posts offered to a rival, and a click on a bloc
    invites it or leaves it out. The button that proposes the result works only
    while the engine has nothing to say against it.
    """

    leader = game.actor()
    buttons = []
    # Minus and plus for every rival. Nobody can be offered fewer than no posts, or all of them.
    for index, rival in enumerate(_rivals(game)):
        row = _rival_rect(index)
        offer = plan.offers.get(rival.index, 0)
        buttons += [Button((row.right - 112, row.top + 9, 32, 32), "-", ("offer", rival.index, -1), enabled=offer > 0),
                    Button((row.right - 38, row.top + 9, 32, 32), "+", ("offer", rival.index, 1),
                           enabled=offer < CABINET_POSTS - 1)]
    # One button for every bloc with seats; it is violet while the bloc is invited.
    for index, bloc in enumerate(bloc for bloc in BLOCS if game.bloc_seats[bloc]):
        chosen = bloc in plan.blocs
        words = (f"{game.label(bloc)}: {wording.count(game.bloc_seats[bloc], 'seat')} for "
                 f"{wording.count(game.bloc_price(bloc, leader), 'post')}")
        buttons.append(Button(_bloc_rect(index), words, ("bloc", bloc), color=STAMP if chosen else PAPER))
    bottom = FORM_RECT.bottom - 46
    # The engine judges the plan as it stands now.
    error = game.proposal_error(plan.blocs, plan.offers)
    buttons += [Button((FORM_RECT.left + MARGIN, bottom, 250, 36), "Propose this government", "propose",
                       enabled=error is None, color=TAPE),
                Button((FORM_RECT.left + MARGIN + 260, bottom, 170, 36), "Suggest another", "suggest"),
                Button((FORM_RECT.right - MARGIN - 200, bottom, 200, 36), "Let others try", ("pass_formation", ()))]
    return buttons


def draw_formation(canvas: Canvas, fonts: Fonts, game: LongGrassGame, plan: Coalition) -> None:
    """Draw the rivals with their prices, and what the coalition adds up to. The buttons are drawn by the shell."""

    leader = game.actor()
    formation = game.formation
    assert formation is not None, "nobody is forming a government"
    draw_folder(canvas, fonts, game, leader, FORM_RECT)
    left = FORM_RECT.left + MARGIN
    canvas.text(fonts["head"], "Form a government", (left, FORM_RECT.top + 12), INK)
    # Top right: how often this party may still ask.
    tries = f"{wording.count(formation.tries, 'proposal')} left"
    canvas.text(fonts["label"], tries, (FORM_RECT.right - MARGIN - fonts["label"].size(tries)[0], FORM_RECT.top + 16),
                STAMP)
    words = (f"Find partners for {MAJORITY} seats. Everybody wants cabinet posts, and you can give away "
             f"{CABINET_POSTS - 1}.")
    canvas.text(fonts["text"], shorten(fonts["text"], words, SHEET_WIDTH - 2 * MARGIN), (left, FORM_RECT.top + 40),
                SOFT_INK)
    # A row for each rival: seats, mood, and the posts offered between the two buttons.
    for index, rival in enumerate(_rivals(game)):
        row = _rival_rect(index)
        canvas.rect(PAPER, row, border_radius=4)
        canvas.rect(holder_color(game, rival.index), pygame.Rect(row.left, row.top, 8, row.height), border_radius=4)
        canvas.text(fonts["name"], f"{game.label(rival.index)}: {wording.count(rival.seats, 'seat')}",
                    (row.left + 18, row.top + 5), INK)
        mood = _rival_mood(game, leader, rival)
        font = fit(fonts, ("text", "text_min"), mood, row.width - 136)
        canvas.text(font, mood, (row.left + 18, row.top + 27), SOFT_INK)
        offer = str(plan.offers.get(rival.index, 0))
        canvas.text(fonts["head"], offer, (row.right - 59, row.centery), INK, center=True)
    _draw_total(canvas, fonts, game, plan)


def _draw_total(canvas: Canvas, fonts: Fonts, game: LongGrassGame, plan: Coalition) -> None:
    """Draw a bar of seats with the majority marked, and say what is still missing."""

    leader = game.actor()
    house = game.house()
    bar = pygame.Rect(FORM_RECT.left + MARGIN, FORM_RECT.bottom - 104, SHEET_WIDTH - 2 * MARGIN, 18)
    canvas.rect(NOTE_SHEET, bar)
    x = float(bar.left)
    # One piece for each member, as wide as its share of the House.
    for member in plan.seating(game, leader):
        width = bar.width * house[member] / TOTAL_SEATS
        canvas.rect(holder_color(game, member), pygame.Rect(round(x), bar.top, round(x + width) - round(x), bar.height))
        x += width
    # The red line that the bar has to reach.
    goal = bar.left + bar.width * MAJORITY / TOTAL_SEATS
    canvas.line(TAPE, (goal, bar.top - 5), (goal, bar.bottom + 5), 3)
    seats = game.seats_of(plan.members(leader))
    given = sum(plan.offers.values()) + sum(game.bloc_price(bloc, leader) for bloc in plan.blocs)
    error = game.proposal_error(plan.blocs, plan.offers)
    verdict = error if error is not None else (f"That makes {seats} seats. You keep {CABINET_POSTS - given} of "
                                               f"{CABINET_POSTS} posts.")
    canvas.text(fonts["label"], verdict, (bar.left, bar.bottom + 8), TAPE if error else APPROVED)
