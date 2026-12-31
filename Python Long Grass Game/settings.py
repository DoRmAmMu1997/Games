"""Shared constants for The Long Grass: rules numbers, layout, colours and save paths.

The rest of the project imports named values from here instead of scattering
magic numbers through the code. The save paths live under ``%APPDATA%`` so
progress survives both source runs and PyInstaller builds.
"""

from __future__ import annotations

import os
from pathlib import Path

# ---------------------------------------------------------------------------
# Rules: the calendar and the score
# ---------------------------------------------------------------------------
TOTAL_PLAYERS = 4
TERMS = 3
YEARS_PER_TERM = 5
TOTAL_YEARS = TERMS * YEARS_PER_TERM
# Months in power scored at the end of each year. The winner is whoever has
# the most of them after the last term; nothing else counts.
MONTHS_PM = 12
MONTHS_PARTNER = 5

# ---------------------------------------------------------------------------
# Rules: support and elections
# ---------------------------------------------------------------------------
# Each party has 0 to MAX_SUPPORT support in every region.
MAX_SUPPORT = 20
# Support is raised to this power before seats are shared out. Above 1.0 it
# imitates first-past-the-post: a clear lead wins more seats than its share.
SUPPORT_POWER = 1.2
# Luck on election night: each party's weight in each region is multiplied by
# a random factor of up to this much either way.
SWING = 0.25
# The economy runs from 0 to MAX_ECONOMY. For parties in office every point
# above (or below) the start is worth this share of their election weight.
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
SEATS_PER_POST = 14
MAX_GOODWILL = 3
# In a vote a bloc sides with those it likes. For a bloc in the government,
# being in it counts as this many points of goodwill towards the PM.
OFFICE_GOODWILL = 1
# Proposals each party may make before the next one gets its chance.
FORMATION_TRIES = 2
# Support lost by a party whose motion of no confidence fails.
FAILED_MOTION_LOSS = 3
# Support that a year in office costs, because voters tire of any government.
WEARINESS_PM = 2
WEARINESS_PARTNER = 1

# ---------------------------------------------------------------------------
# Rules: money, in crores of rupees
# ---------------------------------------------------------------------------
STARTING_FUNDS = 30
# Every year each party gets a fixed sum, a crore for so many seats, and money
# for its cabinet posts. Posts earn less as public assets are sold: a party's
# posts times the assets left, divided by ASSETS_PER_CRORE.
YEARLY_FUNDS = 2
SEATS_PER_CRORE = 25
PUBLIC_ASSETS = 4
ASSETS_PER_CRORE = 3
# Paid whenever a token reaches or passes Parliament.
PARLIAMENT_ALLOWANCE = 12
RALLY_COST = 8
# The first campaign of a term, and how much more each further one costs.
CAMPAIGN_COST = 10
CAMPAIGN_STEP = 5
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
# another die's worth.
POACH_SUCCESS = 4
POACH_BASE = 5

# ---------------------------------------------------------------------------
# Rules: the TV debate
# ---------------------------------------------------------------------------
DEBATE_QUESTIONS = 5
# Points of support for a debate score of at least so much, best first. Five
# perfect evasions score 5; five gaffes score -10.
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
# A denial works if a die shows at least the severity plus this.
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
SCREEN_WIDTH = 1280
SCREEN_HEIGHT = 880
FPS = 60
WINDOW_TITLE = "The Long Grass"
# Space kept free around the window when it has to shrink to fit the desktop.
WINDOW_FIT_PADDING = 8

# The board: a ring of 28 spaces around the House.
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
# news worth reading. A click on the board skips the wait.
AI_DELAY_MS = 650
NEWS_DELAY_MS = 1700
# How long the House shows who voted for what, and how quickly the regions
# report on election night.
DIVISION_MS = 3200
REGION_COUNT_MS = 550
# How long a debate shows what the last line was worth.
DEBATE_NOTE_MS = 1300
# Tokens walk this many pixels a second.
TOKEN_SPEED = 620
# The debate clock: seconds for each question (None switches it off).
DEBATE_CLOCKS: dict[str, int | None] = {"normal": 14, "relaxed": 28, "off": None}

# ---------------------------------------------------------------------------
# Colours. Everything is paper on a teak desk: buff folders, green note sheets,
# red tape and violet stamp ink, as in a government office.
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
    """Return the per-user folder used for saves, statistics and options."""

    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return Path(base) / "The Long Grass"


SAVE_DIR = _user_save_dir()
SAVEGAME_PATH = SAVE_DIR / "savegame.json"    # one resumable game
STATS_PATH = SAVE_DIR / "stats.json"          # games played and won
OPTIONS_PATH = SAVE_DIR / "options.json"      # sound, fullscreen and the debate clock
