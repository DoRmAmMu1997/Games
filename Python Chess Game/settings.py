"""Shared constants for the Chess desktop game.

The rest of the project imports named values from here instead of scattering
magic numbers through the code. The save paths live under ``%APPDATA%`` so
progress survives both source runs and PyInstaller builds.
"""

from __future__ import annotations

# ---------------------------------------------------------------------------
# Levels
# ---------------------------------------------------------------------------
# Levels 1-10 are our own engine, from about 800 to about 1800 Elo. Level 11,
# "The Final Boss", stays hidden until the player wins a game at Level 10
# without takebacks.
LEVEL_COUNT = 10
FINAL_BOSS_LEVEL = LEVEL_COUNT + 1
