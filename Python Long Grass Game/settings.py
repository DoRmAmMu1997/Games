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
