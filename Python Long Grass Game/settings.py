"""Shared constants for The Long Grass: rules numbers, layout, colours and save paths.

The rest of the project imports named values from here instead of scattering
magic numbers through the code. The save paths live under ``%APPDATA%`` so
progress survives both source runs and PyInstaller builds.
"""

from __future__ import annotations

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
