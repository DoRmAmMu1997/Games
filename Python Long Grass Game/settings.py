"""Shared constants for The Long Grass: rules numbers, layout, colours and save paths.

The rest of the project imports named values from here instead of scattering
magic numbers through the code. The save paths live under ``%APPDATA%`` so
progress survives both source runs and PyInstaller builds.

The file has four parts, in this order: the rules of the game, the window and
its colours, the save files, and the sounds and music.

Want to change the game? This is the place to start. Edit a number, run
``python main.py`` and see what happens. Most texts in the game read their
numbers from here too, so they stay true. After changing a rule, run
``python simulation.py --games 600 --jobs 3``: it plays hundreds of games
without a window and shows whether the game is still fair.

Beginner note: a name in CAPITALS is a *constant*. Python would let you change
it while the game runs, but the capitals are a promise that nobody does.
"""

from __future__ import annotations

import os
import random
from dataclasses import replace
from pathlib import Path

from audio import Note, midi

# ---------------------------------------------------------------------------
# Rules: the calendar and the score
# ---------------------------------------------------------------------------
# There are always four parties at the table; the computer leads those that no
# human wants. In one year every party takes one turn.
TOTAL_PLAYERS = 4
# A term starts with an election and lasts five years, so a whole game is
# 3 x 5 = 15 years long and has at least three elections.
TERMS = 3
YEARS_PER_TERM = 5
TOTAL_YEARS = TERMS * YEARS_PER_TERM
# The most letters a player's name may have, so that it fits every tab and card.
NAME_LENGTH = 14
# Months in power scored at the end of each year. The winner is whoever has
# the most of them after the last term; nothing else counts. Governing alone
# for the whole game would score 15 x 12 = 180.
MONTHS_PM = 12
MONTHS_PARTNER = 5

# ---------------------------------------------------------------------------
# Rules: support and elections
# ---------------------------------------------------------------------------
# Each party has 0 to MAX_SUPPORT support in every region.
MAX_SUPPORT = 20
# Support is raised to this power before seats are shared out. Above 1.0 it
# imitates first-past-the-post: a clear lead wins more seats than its share.
# With 12 points of support against 8, a party wins 62% of the seats that the
# two of them share, and not just 60%.
SUPPORT_POWER = 1.2
# Luck on election night: each party's weight in each region is multiplied by
# a random factor of up to this much either way. At 0.25 a weight of 10 counts
# as anything from 7.5 to 12.5.
SWING = 0.25
# The economy runs from 0 to MAX_ECONOMY. For parties in office every point
# above (or below) the start is worth this share of their election weight: at
# 10 their weight counts 1.25 times, and at 0 only 0.75 times.
MAX_ECONOMY = 10
STARTING_ECONOMY = 5
ECONOMY_EFFECT = 0.05

# ---------------------------------------------------------------------------
# Rules: governments
# ---------------------------------------------------------------------------
# A government has this many cabinet posts. The PM's party keeps at least one;
# the rest are what coalitions are made of.
CABINET_POSTS = 12
# A bloc asks for one post for this many seats (rounded up), less one for each
# point of goodwill it feels towards the party asking, but always at least one.
# A bloc of 30 seats wants 3 posts from a stranger and 1 from a close friend.
SEATS_PER_POST = 14
MAX_GOODWILL = 3
# In a vote a bloc sides with those it likes. For a bloc in the government,
# being in it counts as this many points of goodwill towards the PM.
OFFICE_GOODWILL = 1
# Proposals each party may make before the next one gets its chance.
FORMATION_TRIES = 2
# The posts that the engine's own suggestions offer a rival: a modest offer and
# a generous one.
SUGGESTED_POSTS = (3, 5)
# Support lost by a party whose motion of no confidence fails.
FAILED_MOTION_LOSS = 3
# Support that a year in office costs, because voters tire of any government.
WEARINESS_PM = 2
WEARINESS_PARTNER = 1

# ---------------------------------------------------------------------------
# Rules: money, in crores of rupees
# ---------------------------------------------------------------------------
# (A crore is ten million. Written out, Rs 8 cr is 80,000,000 rupees.)
STARTING_FUNDS = 30
# Every year each party gets a fixed sum, a crore for so many seats, and money
# for its cabinet posts. Posts earn less as public assets are sold: a party's
# posts times the assets left, divided by ASSETS_PER_CRORE. Eight posts bring
# in 10 crores a year while all four assets are there, and 5 after two sales.
YEARLY_FUNDS = 2
SEATS_PER_CRORE = 25
PUBLIC_ASSETS = 4
ASSETS_PER_CRORE = 3
# Paid whenever a token reaches or passes Parliament.
PARLIAMENT_ALLOWANCE = 12
RALLY_COST = 8
# The first campaign of a term, and how much more each further one costs: 10,
# 15, 20 and so on. Without this rising price the richest party would simply
# campaign every year.
CAMPAIGN_COST = 10
CAMPAIGN_STEP = 5
# Tea with a bloc, an invitation to the resort, and what a dinner with donors
# brings in.
COURT_COST = 8
POACH_COST = 12
SAVE_GAIN = 8

# ---------------------------------------------------------------------------
# Rules: what things win
# ---------------------------------------------------------------------------
# What a campaign wins depends on the region (``Region.campaign``). A big
# rally wins this much more than that, and a small one half as much.
BIG_RALLY_BONUS = 1
STARTING_RECOUNTS = 1
MAX_RECOUNTS = 2
# The resort: a die of at least POACH_SUCCESS moves POACH_BASE members plus
# another die's worth. With POACH_LEAK or less somebody talks to the press.
POACH_SUCCESS = 4
POACH_BASE = 5
POACH_LEAK = 1

# ---------------------------------------------------------------------------
# Rules: the TV debate
# ---------------------------------------------------------------------------
DEBATE_QUESTIONS = 5
# What each reply adds to the score. "silence" is a question that nobody
# answered in time, and "wisdom" a gaffe that a friendly panel misunderstood.
DEBATE_MARKS = {"evasive": 1, "answer": -1, "gaffe": -2, "silence": -1, "wisdom": 1}
# Points of support for a debate score of at least so much, best first. Five
# perfect evasions score 5; five gaffes score -10. A score of 3 is not 4 or
# more, but it is 2 or more, so it wins 2 points. The last line catches
# everything else.
DEBATE_AWARDS = ((4, 4), (2, 2), (0, 0), (-3, -2), (-99, -4))
# Support lost by refusing to appear.
DEBATE_REFUSAL_LOSS = 2

# ---------------------------------------------------------------------------
# Rules: scandals and the long grass
# ---------------------------------------------------------------------------
# Support lost for each step of a scandal's severity.
SCANDAL_LOSS = 2
# A new scandal is 1 to WORST_NEW_SCANDAL; failed denials and years in the long
# grass can make it worse, up to MAX_SEVERITY.
WORST_NEW_SCANDAL = 3
MAX_SEVERITY = 4
# Every year but the first begins with a leak. The PM's party is this many
# times as likely to be in it as anybody else.
PM_SCRUTINY = 2
# A denial works if a die shows at least the severity plus this. A scandal of
# severity 1 can be denied with a 4, 5 or 6, and one of severity 3 only with a 6.
DENY_BASE = 3
# Crores for kicking a file into the long grass, for each step of severity, and
# for watering the grass so that one of your files shrinks by a step.
KICK_COST = 4
WATER_COST = 6
# Support lost by a party that is investigated without result.
INQUIRY_LOSS = 1

# ---------------------------------------------------------------------------
# Rules: bills
# ---------------------------------------------------------------------------
# Bills that lie open for everybody to see; the next one tabled is one of them.
ORDER_PAPER = 3
# Support in each region a populist bill names, by how a party voted on it.
POPULIST_MOVER = 2
POPULIST_AYE = 1
POPULIST_NO = -1
POPULIST_ECONOMY = -1
REFORM_ECONOMY = 2
SELL_OFF_FUNDS = 20
# Support that whoever moved a reform or a sell-off loses in the region it upsets.
BILL_GRUDGE = 1
MONEY_BILL_PM = 12
MONEY_BILL_PARTNER = 4
# Support lost by whoever moved a bill that the House turned down.
LOST_BILL_LOSS = 1

# ---------------------------------------------------------------------------
# Rules: lobbies
# ---------------------------------------------------------------------------
MAX_LOBBIES = 3
# What a lobby space is worth when there is nobody to sign.
LOBBY_TEA = 5
# The perks: less support lost in a year as PM, cash a year, support in the
# first region of a populist bill, the toll a rival pays at a corner, and how
# much dearer each further campaign gets. (The paperwork union loses files, the
# panel shows admire a gaffe, and the resort owners win over a bloc a year.)
KURSI_RELIEF = 1
DIGGERS_FUNDS = 7
GIFTS_GAIN = 1
TOLL = 3
GARLAND_STEP = 3
# How often a term the garland makers want a campaign, and the resort owners a
# bloc courted or members poached.
GARLAND_PROMISE = 2
RESORT_PROMISE = 1
# Support won by voting against your own lobby.
CONSCIENCE_GAIN = 1
# A lobby leaves after this many broken promises, and takes this much along.
BREAKS_BEFORE_WALKOUT = 2
WALKOUT_FUNDS = 10

# ---------------------------------------------------------------------------
# The window, in page coordinates (see canvas.py)
# ---------------------------------------------------------------------------
# Beginner note: every position and size below is measured on an imaginary page
# of 1280 x 880, with (0, 0) at its top left corner; x grows to the right and y
# grows downwards. The canvas fits that page to the real window, whatever its
# size, so nothing else has to think about screen sizes.
SCREEN_WIDTH = 1280
SCREEN_HEIGHT = 880
# How many pictures the window draws in a second.
FPS = 60
# The most time that a single frame may count for, in milliseconds. While the
# window is being dragged or the computer asleep, nobody can do anything.
LONGEST_FRAME_MS = 100
WINDOW_TITLE = "The Long Grass"
# The window's icon, beside main.py or bundled into the exe.
ICON_FILE = "long_grass_icon.png"
# Space kept free around the window when it has to shrink to fit the desktop.
WINDOW_FIT_PADDING = 8

# The board: a ring of 28 spaces around the House. Each side has a corner and
# six ordinary spaces before the next corner begins, so a side is as long as two
# corners and six cells.
BOARD_LEFT = 14
BOARD_TOP = 20
CORNER_SIZE = 120
CELL_SIZE = 100
BOARD_SIZE = 2 * CORNER_SIZE + 6 * CELL_SIZE

# The half-circle of seats: its radii, rows, the size of a seat, and how far
# below the ring its base line lies.
HOUSE_INNER_RADIUS = 100
HOUSE_OUTER_RADIUS = 262
HOUSE_ROWS = 12
SEAT_RADIUS = 5.3
HOUSE_BASE = 276

# Below the House: the news, and at the bottom the long grass.
NEWS_TOP = 308
NEWS_HEIGHT = 122
GRASS_HEIGHT = 150
# The grass is this high when nothing is buried, and grows with every step of
# severity until it reaches GRASS_HEIGHT.
SHORT_GRASS = 34
GRASS_GROWTH = 8

# Dialogs open below the House, so that the seats stay visible.
SHEET_LEFT = 54
SHEET_WIDTH = 760
SHEET_TOP = 448
SHEET_BOTTOM = 864

# The panel on the right.
PANEL_LEFT = 868
PANEL_WIDTH = 400

# ---------------------------------------------------------------------------
# Pace, in milliseconds
# ---------------------------------------------------------------------------
# A computer player waits this long before each decision, and longer after
# news worth reading. Every headline can be seen for that long before the next
# one takes its place. A click on the board skips the wait.
AI_DELAY_MS = 650
NEWS_DELAY_MS = 1700
# How long the House shows who voted for what, and how quickly the regions
# report on election night.
DIVISION_MS = 3200
REGION_COUNT_MS = 550
# How long the dice tumble after a roll.
DICE_MS = 420
# How long a debate shows what the last line was worth.
DEBATE_NOTE_MS = 1300
# Tokens walk this many pixels a second.
TOKEN_SPEED = 620
# New choices have to be on the screen for this long before they can be pressed.
# Nobody can read and decide faster, but the second half of a double click, or a
# click meant to hurry the computer, would otherwise decide something by accident.
PRESS_GUARD_MS = 400
# The debate clock: seconds for each question (None switches it off).
DEBATE_CLOCKS: dict[str, int | None] = {"normal": 14, "relaxed": 28, "off": None}
# The self-test (LONG_GRASS_AUTOTEST=1) plays this seeded game, one decision a
# frame, and stops after at most this many frames.
AUTOTEST_SEED = 11
AUTOTEST_FRAMES = 3000

# ---------------------------------------------------------------------------
# Colours. Everything is paper on a teak desk: buff folders, green note sheets,
# red tape and violet stamp ink, as in a government office.
#
# Beginner note: a colour is three numbers from 0 to 255, for red, green and
# blue light. (0, 0, 0) is black, (255, 255, 255) is white, and (176, 34, 46)
# has a lot of red and little else.
# ---------------------------------------------------------------------------
DESK = (66, 44, 31)
DESK_GRAIN = (75, 51, 36)
NOTE_SHEET = (214, 226, 201)
NOTE_RULE = (190, 207, 176)
FOLDER = (226, 202, 156)
FOLDER_EDGE = (178, 146, 94)
PAPER = (247, 241, 226)
PAPER_SHADE = (230, 219, 194)
INK = (38, 33, 28)
SOFT_INK = (88, 76, 60)
TAPE = (176, 34, 46)
STAMP = (72, 56, 140)
APPROVED = (32, 104, 60)
WHITE = (255, 255, 255)
GRASS = (86, 142, 48)
GRASS_DARK = (50, 96, 38)
GRASS_LIGHT = (136, 184, 74)
EMPTY_SEAT = (196, 210, 184)
# How the House shows a vote.
VOTE_COLORS = {"aye": APPROVED, "no": TAPE, "abstain": (150, 142, 128)}
# One colour for each kind of space.
SPACE_COLORS = {
    "parliament": (158, 82, 58),
    "rally": (196, 118, 20),
    "headline": (74, 74, 78),
    "lobby": (134, 100, 34),
    "scandal": TAPE,
    "debate": (32, 98, 142),
    "session": (40, 104, 76),
    "inquiry": STAMP,
    "long_grass": (70, 120, 42),
    "resort": (16, 122, 126),
    "commission": (96, 44, 116),
}
# The veil over the board behind a full-page overlay: each colour is
# multiplied by this many 255ths.
DIM_LEVEL = 96

# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------
def _user_save_dir() -> Path:
    """Return the per-user folder used for saves, statistics and options.

    Windows keeps the data of programs in the folder that the environment
    variable ``APPDATA`` names. Linux and macOS have no such variable, so
    there the folder is made in the player's home folder.
    """

    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return Path(base) / "The Long Grass"


SAVE_DIR = _user_save_dir()
SAVEGAME_PATH = SAVE_DIR / "savegame.json"    # one resumable game
STATS_PATH = SAVE_DIR / "stats.json"          # games played and won
OPTIONS_PATH = SAVE_DIR / "options.json"      # sound, fullscreen, the debate clock and the computer's level

# ---------------------------------------------------------------------------
# Sound effects
# ---------------------------------------------------------------------------
# Every sound is a recipe: a list of notes that audio.py turns into samples
# when the game starts, so the game ships without a single sound file. Pitches
# are MIDI note numbers: 70 is B flat above middle C, +1 is a semitone and +12
# an octave. Most effects share the march's key, B flat major, so that they fit
# the band. The unpleasant ones leave it on purpose.
#
# A recipe has the name of the engine event it belongs to (see ``_emit`` in
# game.py); "click", "hop", "win" and "lose" belong to the window. "hop@2" is a
# variant of "hop" for the third step of a move (they are counted from 0), a
# little higher than the ones before.
#
# The four functions below are the instruments. Each returns a ``Note`` (see
# audio.py) that already has the right shape, so a recipe only has to say what
# is played, when, how long and how loud. All times are in seconds.
#
# Beginner note: the shape of a note is how its loudness changes. ``attack`` is
# how long it takes to reach full volume, ``decay`` how long it then takes to
# sink to the ``sustain`` level (a share of full volume), where it stays until
# the note ends, and ``release`` how long the last bit takes to die away. A
# bell has a tiny attack and sinks to nothing; a trombone swells and holds.


def strike(pitch: float, start: float, ring: float, volume: float, voice: str = "sine", glide: float = 0.0) -> Note:
    """Return a struck note, such as a bell or a cup: loud at once, then ringing down for ``ring`` seconds.

    ``voice`` picks the kind of wave, and with it the sound: a soft "sine", a
    fuller "triangle" or a bright "pluck". ``glide`` lets the pitch slide, in
    hertz per second; a drop of water slides up.
    """

    return Note(midi(pitch), start, 0.006 + ring, voice, volume, glide=glide, attack=0.006, decay=ring, sustain=0.0,
                release=0.03)


def brass(pitch: float, start: float, length: float, volume: float, glide: float = 0.0) -> Note:
    """Return a note from the brass section: it swells a little and is then held for ``length`` seconds.

    A negative ``glide`` slides the pitch down, which is how a trombone says
    that a government has fallen.
    """

    return Note(midi(pitch), start, length, "square", volume, glide=glide, attack=0.035, decay=0.08, sustain=0.75,
                release=0.08)


def knock(start: float, rate: float, volume: float, ring: float = 0.03) -> Note:
    """Return a short burst of noise: dull and wooden at a low ``rate``, a crisp tick at a high one.

    Noise has no pitch. ``rate`` is how often its random value changes in a
    second: a few hundred times sound like a fist on a door, and a few thousand
    like a typewriter.
    """

    return Note(rate, start, 0.001 + ring, "noise", volume, attack=0.001, decay=ring, sustain=0.0, release=0.01)


def swish(start: float, length: float, rate: float, volume: float) -> Note:
    """Return noise that comes and goes: a crowd, water, or something moving through grass."""

    return Note(rate, start, length, "noise", volume, attack=length * 0.45, decay=length * 0.3, sustain=0.5,
                release=length * 0.5)


# Pitches of the B flat major scale above B flat, for tokens on the move.
HOP_SCALE = (70, 72, 74, 75, 77, 79)
# When the two dice come to rest, in seconds; a little before the window's
# dice do (``DICE_MS`` above).
DICE_LAND = 0.34
# Recipes that several events share.
_CROWD = [swish(0.0, 0.55, 2400.0, 0.12), swish(0.12, 0.6, 3300.0, 0.08), brass(65, 0.0, 0.1, 0.12),
          brass(70, 0.13, 0.3, 0.14)]
_GAVEL = [knock(0.0, 900.0, 0.3, 0.05), strike(46, 0.0, 0.08, 0.18, "triangle"), knock(0.16, 900.0, 0.24, 0.05)]
_BELL = [strike(pitch, at * 0.085, 0.16, 0.1, "pluck") for at in range(7) for pitch in (82, 89)]
_COINS = [strike(94, 0.0, 0.12, 0.1, "pluck"), strike(99, 0.07, 0.24, 0.1, "pluck")]

SFX_RECIPES: dict[str, list[Note]] = {
    # The window: a rubber stamp for every button, and a token's steps.
    "click": [knock(0.0, 800.0, 0.2, 0.03), strike(53, 0.0, 0.05, 0.14, "triangle")],
    "hop": [strike(HOP_SCALE[0], 0.0, 0.07, 0.13), knock(0.0, 1300.0, 0.06, 0.012)],
    **{f"hop@{step}": [strike(pitch, 0.0, 0.07, 0.13), knock(0.0, 1300.0, 0.06, 0.012)]
       for step, pitch in enumerate(HOP_SCALE)},
    # A turn and its money.
    "roll": [*(knock(at, rate, 0.14, 0.022) for at, rate in ((0.0, 2600.0), (0.06, 3300.0), (0.13, 2300.0),
                                                             (0.2, 3000.0), (0.26, 2500.0))),
             knock(DICE_LAND, 1600.0, 0.2, 0.04), knock(DICE_LAND + 0.04, 1400.0, 0.18, 0.04)],
    "funds": _COINS,
    "toll": [*_COINS, knock(0.2, 700.0, 0.16, 0.06)],
    "rally": _CROWD,
    "campaign": _CROWD,
    "court": [strike(96, 0.0, 0.3, 0.09), strike(103, 0.1, 0.35, 0.06), knock(0.0, 5000.0, 0.04, 0.02)],
    "water": [strike(pitch, at, 0.09, 0.14, "sine", 900.0) for pitch, at in ((74, 0.0), (79, 0.14), (72, 0.26))],
    # Elections and governments.
    "election": [*(knock(at * 0.045, 2100.0, 0.05 + at * 0.007, 0.03) for at in range(20)),
                 knock(0.92, 7000.0, 0.14, 0.7), *(brass(pitch, 0.92, 0.5, 0.09) for pitch in (58, 65, 70, 74))],
    "recount": [swish(at * 0.11, 0.09, 4200.0 + at * 300, 0.12) for at in range(5)],
    "government": [*(brass(pitch, at, 0.09, 0.14) for pitch, at in ((65, 0.0), (65, 0.13), (70, 0.26))),
                   *(brass(pitch, 0.4, 0.55, 0.09) for pitch in (62, 70, 74, 77))],
    "fall": [brass(62, 0.0, 0.26, 0.14, -20.0), brass(61, 0.34, 0.26, 0.14, -20.0), brass(60, 0.68, 0.26, 0.14, -20.0),
             brass(59, 1.02, 0.7, 0.16, -45.0)],
    "year_end": [strike(70, 0.0, 0.7, 0.12, "pluck"), strike(82, 0.0, 0.5, 0.05), strike(70, 0.45, 0.9, 0.12, "pluck")],
    # Votes.
    "bill": _BELL,
    "motion": [*_BELL, brass(46, 0.62, 0.4, 0.14)],
    "vote_won": [*_GAVEL, *(brass(pitch, 0.3, 0.3, 0.08) for pitch in (70, 74, 77))],
    "vote_lost": [*_GAVEL, brass(65, 0.3, 0.16, 0.12), brass(61, 0.5, 0.4, 0.12)],
    # Lobbies: two latches of a briefcase, a grumble, and a slammed door.
    "lobby": [knock(0.0, 3600.0, 0.18, 0.015), knock(0.09, 3200.0, 0.18, 0.015), strike(58, 0.12, 0.35, 0.12, "pluck")],
    "lobby_upset": [brass(48, 0.0, 0.2, 0.12, -12.0), brass(47, 0.26, 0.4, 0.12, -22.0)],
    "lobby_walkout": [*(knock(at * 0.16, 1000.0, 0.1, 0.02) for at in range(4)), knock(0.72, 450.0, 0.4, 0.16),
                      strike(36, 0.72, 0.3, 0.3, "triangle")],
    # Scandals and what becomes of them.
    "scandal": [knock(0.0, 6000.0, 0.16, 0.05), brass(53, 0.08, 0.12, 0.15), brass(53, 0.26, 0.12, 0.15),
                brass(47, 0.44, 0.75, 0.18), strike(35, 0.44, 0.7, 0.22, "triangle")],
    "admit": [Note(midi(69), 0.0, 0.5, "triangle", 0.2, glide=-190.0, attack=0.06, decay=0.2, sustain=0.6,
                   release=0.25)],
    "deny_ok": [strike(70, 0.0, 0.08, 0.14, "pluck"), strike(74, 0.09, 0.08, 0.14, "pluck"),
                strike(82, 0.18, 0.3, 0.14, "pluck")],
    "deny_fail": [brass(46, 0.0, 0.34, 0.13), brass(47, 0.0, 0.34, 0.13)],
    "blame": [strike(77, 0.0, 0.14, 0.15, "pluck"), strike(65, 0.17, 0.3, 0.17, "pluck")],
    "kick": [knock(0.0, 420.0, 0.42, 0.09), strike(38, 0.0, 0.12, 0.3, "triangle"), swish(0.12, 0.4, 5200.0, 0.13)],
    "dig": [swish(0.0, 0.2, 4200.0, 0.14), swish(0.2, 0.22, 5000.0, 0.14), strike(58, 0.42, 0.3, 0.16, "pluck")],
    "inquiry": [*(knock(at * 0.24, 2400.0 - at % 2 * 700, 0.14, 0.02) for at in range(4)),
                strike(46, 0.96, 0.5, 0.18, "triangle")],
    # News, television and the resort.
    "headline": [*(knock(at * 0.055, 3000.0 + at % 3 * 400, 0.1, 0.012) for at in range(7)),
                 strike(94, 0.42, 0.4, 0.1, "pluck")],
    "debate": [strike(pitch, at, 0.22, 0.14, "pluck") for pitch, at in ((70, 0.0), (77, 0.12), (74, 0.24), (82, 0.36))],
    "debate_refused": [knock(0.0, 500.0, 0.3, 0.1), brass(53, 0.12, 0.35, 0.12, -30.0)],
    "debate_over": [*(knock(0.02 + (at * 37 % 61) * 0.012, 2800.0 + at * 53 % 900, 0.07, 0.02) for at in range(40)),
                    swish(0.0, 0.7, 3000.0, 0.05)],
    "mark_evasive": [swish(0.0, 0.16, 5200.0, 0.13), strike(82, 0.12, 0.2, 0.12, "pluck")],
    "mark_wisdom": [strike(pitch, at * 0.06, 0.3, 0.1, "pluck") for at, pitch in enumerate((70, 74, 77, 82, 86))],
    "mark_answer": [brass(58, 0.0, 0.12, 0.13), brass(57, 0.17, 0.28, 0.13)],
    "mark_gaffe": [Note(midi(76), 0.0, 0.16, "square", 0.14, glide=-2600.0, attack=0.004, decay=0.05, sustain=0.7,
                        release=0.03), knock(0.17, 600.0, 0.26, 0.08)],
    # Crickets.
    "mark_silence": [Note(midi(102 + pulse % 2 * 0.4), start + pulse * 0.032, 0.012, "sine", 0.07, attack=0.004,
                          decay=0.01, sustain=0.6, release=0.01) for start in (0.0, 0.32) for pulse in range(6)],
    "poach": [knock(0.0, 1800.0, 0.3, 0.12), swish(0.05, 0.4, 2600.0, 0.14),
              strike(82, 0.3, 0.08, 0.1, "sine", 1200.0), strike(86, 0.4, 0.08, 0.08, "sine", 1400.0)],
    "poach_fail": [strike(65, 0.0, 0.14, 0.16, "sine", -500.0), strike(60, 0.18, 0.3, 0.16, "sine", -400.0)],
    # The end: the band at its best, or on its way home.
    "win": [*(brass(pitch, at, 0.12, 0.14) for pitch, at in ((65, 0.0), (70, 0.15), (74, 0.3), (77, 0.45))),
            *(brass(pitch, 0.64, 0.9, 0.08) for pitch in (58, 70, 74, 77, 82)), knock(0.64, 7000.0, 0.13, 0.9)],
    "lose": [brass(65, 0.0, 0.3, 0.13), brass(61, 0.38, 0.3, 0.13), brass(58, 0.76, 0.9, 0.14, -14.0),
             strike(34, 0.76, 0.8, 0.2, "triangle")],
}
# The fewest seconds between two plays of the same effect, so a burst of steps
# or a self-test at full speed never piles up into noise.
SFX_COOLDOWNS = {"hop": 0.05, "roll": 0.1, "click": 0.04, "funds": 0.15, "toll": 0.15, "bill": 0.3, "scandal": 0.3}

# ---------------------------------------------------------------------------
# Music: a march for a brass band that has been celebrating since noon
# ---------------------------------------------------------------------------
# Two beats to the bar. A tuba plays on the beats and the horns answer between
# them, a snare drum keeps everybody together, and two cornets share the tune.
# The second cornet is a little flat and a little late, and nobody comes in
# exactly on time: every note is moved by a tiny random amount (from a fixed
# seed, so the band is always equally drunk).
MUSIC_BPM = 104              # beats per minute
MUSIC_BEATS_PER_BAR = 2
MUSIC_BEAT_SECONDS = 60.0 / MUSIC_BPM
# The volume of the finished track, below that of the effects.
MUSIC_VOLUME = 0.17
MUSIC_FADE_IN_MS = 1500
MUSIC_GAME_OVER_FADE_MS = 700
# The players of the band, by how loud they are.
CORNET_VOLUME = 0.11
SECOND_CORNET_VOLUME = 0.06
SECOND_CORNET_FLAT = 0.22    # semitones
SECOND_CORNET_LATE = 0.035   # seconds
TUBA_VOLUME = 0.24
HORN_VOLUME = 0.035
SNARE_VOLUME = 0.05
STUMBLE = 0.014              # the furthest anybody strays from the beat, in seconds
# Each chord: the tuba's two notes and the horns' three.
MARCH_CHORDS = {
    "Bb": ((46, 41), (62, 65, 70)),
    "Eb": ((39, 46), (63, 67, 70)),
    "F7": ((41, 36), (63, 65, 69)),
    "Gm": ((43, 38), (62, 67, 70)),
}
# The tune, bar by bar: a chord, and the cornets' notes as (beat, length in
# beats, pitch). The first part is the parade, the second the walk home.
MARCH: tuple[tuple[str, tuple[tuple[float, float, int], ...]], ...] = (
    ("Bb", ((0, 0.5, 70), (0.5, 0.5, 70), (1, 0.5, 74), (1.5, 0.5, 77))),
    ("Bb", ((0, 1, 82), (1, 0.5, 79), (1.5, 0.5, 77))),
    ("Eb", ((0, 0.5, 75), (0.5, 0.5, 74), (1, 0.5, 75), (1.5, 0.5, 79))),
    ("Bb", ((0, 1.5, 77), (1.5, 0.5, 74))),
    ("F7", ((0, 0.5, 72), (0.5, 0.5, 72), (1, 0.5, 75), (1.5, 0.5, 77))),
    ("F7", ((0, 1, 81), (1, 0.5, 79), (1.5, 0.5, 75))),
    ("F7", ((0, 0.5, 74), (0.5, 0.5, 77), (1, 0.5, 73), (1.5, 0.5, 72))),
    ("Bb", ((0, 1.2, 70), (1.5, 0.5, 65))),
    ("Bb", ((0, 0.5, 70), (0.5, 0.5, 70), (1, 0.5, 74), (1.5, 0.5, 77))),
    ("Bb", ((0, 1, 82), (1, 0.5, 84), (1.5, 0.5, 82))),
    ("Eb", ((0, 0.5, 79), (0.5, 0.5, 82), (1, 1, 79))),
    ("Gm", ((0, 1, 77), (1, 0.5, 74), (1.5, 0.5, 70))),
    ("Eb", ((0, 0.5, 75), (0.5, 0.5, 74), (1, 0.5, 72), (1.5, 0.5, 70))),
    ("F7", ((0, 0.5, 69), (0.5, 0.5, 72), (1, 0.5, 75), (1.5, 0.5, 81))),
    ("Bb", ((0, 0.5, 82), (0.5, 0.5, 77), (1, 0.5, 74), (1.5, 0.5, 77))),
    ("Bb", ((0, 1.4, 70),)),
    ("Eb", ((0, 1, 67), (1, 1, 70))),
    ("Eb", ((0, 1.5, 75), (1.5, 0.5, 74))),
    ("Bb", ((0, 1, 74), (1, 1, 70))),
    ("Gm", ((0, 1.6, 67),)),
    ("F7", ((0, 1, 65), (1, 1, 69))),
    ("F7", ((0, 1.5, 72), (1.5, 0.5, 74))),
    ("Bb", ((0, 0.5, 70), (0.5, 0.5, 71), (1, 0.5, 72), (1.5, 0.5, 73))),
    ("F7", ((0, 0.8, 74), (1, 0.3, 89), (1.5, 0.5, 65))),    # hic
)
MUSIC_LOOP_SECONDS = len(MARCH) * MUSIC_BEATS_PER_BAR * MUSIC_BEAT_SECONDS


def march_notes() -> list[Note]:
    """Return one loop of the march, as notes for the synthesizer in audio.py.

    The score above only holds the chords and the tune. This function adds the
    band: for every bar it writes out the tuba, the horns, the snare drum and
    both cornets, and lets each of them come in a little early or late.

    Beginner note: the track is exactly one loop long, and the mixer plays it
    end to start. A note still sounding at the end would be cut off with a
    click, so notes that would ring past it are shortened to fade out in time.
    """

    beat = MUSIC_BEAT_SECONDS
    # Its own random generator with a fixed seed: the band stumbles at the same
    # places every time, and never touches the luck of the game.
    feet = random.Random(12)
    notes: list[Note] = []

    def stumble(at: float) -> float:
        """Return a moment close to the right one, but never before the track begins."""

        return max(0.0, at + feet.uniform(-STUMBLE, STUMBLE))

    for bar, (chord, tune) in enumerate(MARCH):
        start = bar * MUSIC_BEATS_PER_BAR * beat
        tuba, horns = MARCH_CHORDS[chord]
        # "Oom" on each beat from the tuba, "pah" halfway to the next one from
        # the horns.
        for count, pitch in enumerate(tuba):
            notes.append(replace(strike(pitch, stumble(start + count * beat), beat * 0.7, TUBA_VOLUME, "triangle"),
                                 attack=0.02))
            after = stumble(start + (count + 0.5) * beat)
            notes += [brass(horn, after, beat * 0.22, HORN_VOLUME) for horn in horns]
        # The snare drum, with a quick double tap that leads into the next bar.
        for at, rate in ((0.0, 1700.0), (0.5, 3000.0), (1.0, 1700.0), (1.5, 3000.0), (1.75, 3000.0)):
            notes.append(knock(stumble(start + at * beat), rate, SNARE_VOLUME, 0.05))
        # The tune twice: once as written, and once a little flat and late.
        for at, length, pitch in tune:
            begin = stumble(start + at * beat)
            notes.append(brass(pitch, begin, length * beat * 0.8, CORNET_VOLUME))
            notes.append(brass(pitch - SECOND_CORNET_FLAT, begin + SECOND_CORNET_LATE, length * beat * 0.7,
                               SECOND_CORNET_VOLUME))
    # Shorten whatever would sound beyond the end of the loop, and drop a note
    # that would have no time left at all.
    fitted = []
    for note in notes:
        room = MUSIC_LOOP_SECONDS - note.start - note.release
        if room > 0:
            fitted.append(replace(note, length=min(note.length, room)))
    return fitted
