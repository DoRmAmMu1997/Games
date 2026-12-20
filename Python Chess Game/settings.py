"""Shared constants for the Chess desktop game.

The rest of the project imports named values from here instead of scattering
magic numbers through the code. The save paths live under ``%APPDATA%`` so
progress survives both source runs and PyInstaller builds.
"""

from __future__ import annotations

from dataclasses import dataclass

# ---------------------------------------------------------------------------
# Levels
# ---------------------------------------------------------------------------
# Levels 1-10 are our own engine, from about 800 to about 1800 Elo. Level 11,
# "The Final Boss", stays hidden until the player wins a game at Level 10
# without takebacks.
LEVEL_COUNT = 10
FINAL_BOSS_LEVEL = LEVEL_COUNT + 1


@dataclass(frozen=True)
class Level:
    """How strongly the bot plays at one level.

    Beginner note: the bot is weakened in four ways. ``depth`` and ``nodes``
    limit how far ahead it looks (a "node" is one position it examines).
    ``noise_cp`` adds random centipawns (hundredths of a pawn) to each move's
    score, so a weaker bot sometimes prefers a slightly worse move.
    ``blunder_chance`` is the chance of playing a random legal move instead of
    thinking at all. ``book_plies`` is how many half-moves of the opening book
    it may use. The ``elo`` label is approximate, measured by ``calibrate.py``.
    """

    number: int
    name: str
    elo: int
    depth: int
    nodes: int
    noise_cp: int
    blunder_chance: float
    book_plies: int


# Ten levels from about 800 to about 1800 Elo, in ~111-point steps rounded to
# the nearest 10. Each step adds look-ahead and removes noise and blunders.
LEVELS = (
    Level(1, "Level 1", 800, depth=1, nodes=400, noise_cp=260, blunder_chance=0.20, book_plies=2),
    Level(2, "Level 2", 910, depth=1, nodes=600, noise_cp=200, blunder_chance=0.15, book_plies=4),
    Level(3, "Level 3", 1020, depth=2, nodes=1_500, noise_cp=160, blunder_chance=0.11, book_plies=4),
    Level(4, "Level 4", 1130, depth=2, nodes=3_000, noise_cp=120, blunder_chance=0.08, book_plies=6),
    Level(5, "Level 5", 1240, depth=3, nodes=5_000, noise_cp=90, blunder_chance=0.06, book_plies=6),
    Level(6, "Level 6", 1360, depth=3, nodes=8_000, noise_cp=70, blunder_chance=0.04, book_plies=8),
    Level(7, "Level 7", 1470, depth=4, nodes=12_000, noise_cp=50, blunder_chance=0.03, book_plies=8),
    Level(8, "Level 8", 1580, depth=4, nodes=18_000, noise_cp=35, blunder_chance=0.02, book_plies=10),
    Level(9, "Level 9", 1690, depth=5, nodes=26_000, noise_cp=20, blunder_chance=0.01, book_plies=10),
    Level(10, "Level 10", 1800, depth=8, nodes=250_000, noise_cp=10, blunder_chance=0.0, book_plies=12),
)

# Level 11 plays through Stockfish (see stockfish.py). When no Stockfish binary
# is available it falls back to our own engine at full strength: no noise, no
# blunders, a deep search and the whole opening book.
FINAL_BOSS_NAME = "The Final Boss"
FINAL_BOSS_FALLBACK = Level(FINAL_BOSS_LEVEL, FINAL_BOSS_NAME, 2000, depth=64, nodes=600_000, noise_cp=0,
                            blunder_chance=0.0, book_plies=16)

# ---------------------------------------------------------------------------
# Search
# ---------------------------------------------------------------------------
# The search checks its node budget and stop flag every this many nodes.
# Smaller reacts faster to "stop"; larger wastes less time checking.
SEARCH_CHECK_EVERY = 256
# The transposition table is cleared when it grows past this many entries, to
# keep memory bounded during a long game (each entry is a small tuple).
TT_MAX_ENTRIES = 300_000
# Null-move pruning skips this many extra plies ("R") and is only tried at this
# depth or more, and only when the side to move still has some pieces (phase).
NULL_MOVE_REDUCTION = 2
NULL_MOVE_MIN_DEPTH = 3
NULL_MOVE_MIN_PHASE = 4
# Late-move reduction: quiet moves after the first few at this depth or more
# are searched one ply shallower first.
LMR_MIN_DEPTH = 3
LMR_AFTER_MOVES = 4
# Pawn-structure and piece-placement terms of the evaluation, in centipawns,
# as (middlegame, endgame) pairs. Positive is good for the side that has it.
DOUBLED_PAWN = (-10, -22)        # per extra pawn on a file
ISOLATED_PAWN = (-12, -16)       # a pawn with no friendly pawn on either neighbouring file
# A passed pawn (no enemy pawn in front of it on its own or a neighbouring
# file), by how far it has advanced (rank 2 to rank 7 from its own side).
PASSED_PAWN_MG = (0, 5, 10, 15, 25, 40, 60, 0)
PASSED_PAWN_EG = (0, 10, 20, 35, 55, 85, 125, 0)
BISHOP_PAIR = (30, 45)
ROOK_OPEN_FILE = (25, 10)        # no pawns at all on the rook's file
ROOK_SEMI_OPEN_FILE = (12, 6)    # only enemy pawns on it
# A middlegame bonus per own pawn sheltering the king (on the king's file or
# a neighbour, one or two ranks in front), while the king is on its back ranks.
KING_SHIELD_NEAR = 12
KING_SHIELD_FAR = 5
# "Lazy evaluation": when the piece-square score alone is further than this
# outside the search window, the structure terms (rarely worth more) are skipped.
LAZY_EVAL_MARGIN_CP = 200
# Positions whose structure score has been worked out are remembered, up to
# this many, because iterative deepening visits the same positions again.
STRUCTURE_CACHE_MAX = 200_000
# Quiescence "delta pruning": a capture that cannot lift the score within this
# margin of alpha, even winning its victim for free, is skipped.
DELTA_MARGIN_CP = 200

# ---------------------------------------------------------------------------
# Stockfish (the Final Boss)
# ---------------------------------------------------------------------------
# Seconds to wait for the engine to answer a command before giving up on it.
# Thinking time is added on top when it is asked for a move.
UCI_TIMEOUT_S = 10.0
# Seconds to wait for the engine to exit after "quit" before stopping it.
UCI_QUIT_WAIT_S = 2.0
# Debian and Ubuntu install Stockfish here, which is not always on the PATH.
UCI_EXTRA_SEARCH_DIRS = ("/usr/games",)

# ---------------------------------------------------------------------------
# Calibration (calibrate.py, a development tool)
# ---------------------------------------------------------------------------
# A calibration game still going after this many half-moves counts as a draw.
CALIBRATION_MAX_PLIES = 300
# Stockfish's thinking time per move in calibration games, in milliseconds.
CALIBRATION_STOCKFISH_MOVETIME_MS = 300
