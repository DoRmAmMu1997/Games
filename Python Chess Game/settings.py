"""Shared constants for the Chess desktop game.

The rest of the project imports named values from here instead of scattering
magic numbers through the code. The save paths live under ``%APPDATA%`` so
progress survives both source runs and PyInstaller builds.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path

from audio import Note, midi

# ---------------------------------------------------------------------------
# Window and timing
# ---------------------------------------------------------------------------
WINDOW_TITLE = "Chess"
SCREEN_WIDTH = 1280
SCREEN_HEIGHT = 900
FPS = 60
# Extra pixels kept clear around the window when it is fitted to the desktop.
WINDOW_FIT_PADDING = 8

# The board fills the left of the canvas; the side panel sits on the right.
# All positions are in layout pixels; canvas.py scales them to the real window.
BOARD_ORIGIN = (64, 66)
SQUARE_SIZE = 96
PANEL_X = 876
PANEL_WIDTH = SCREEN_WIDTH - PANEL_X - 24

# A moved piece glides to its square over this many milliseconds.
MOVE_ANIM_MS = 160
# In puzzles, the opponent's reply follows a correct move after this pause.
PUZZLE_REPLY_DELAY_MS = 500
# The bot's move appears no sooner than this after it starts thinking, so a
# quick reply still feels like a reply, and the bot is stopped (playing its
# best move so far) if it is still thinking after the cap.
BOT_MIN_DELAY_MS = 450
BOT_MAX_THINK_MS = 12_000
# The bot resigns when it has judged itself this many centipawns behind on
# this many of its turns in a row. Measured by playing bot games on to the end
# past the point where one side would have resigned:
# - Stockfish's levels, 120 games: at 700, 0 of 109 resigned games would have
#   been saved (at 500, 4 of 117), ending them about 8 moves sooner.
# - our own levels, 160 games: at 1500, 0 of 54, about 10 moves sooner (at 900,
#   7 of 106: weak players often let a won game slip).
RESIGN_TURNS = 3
RESIGN_CP = 1500
STOCKFISH_RESIGN_CP = 700
# Draw offers. "Level" means the bot scores its position within this many
# centipawns of zero. It accepts a draw when it is behind by at least
# DRAW_ACCEPT_BEHIND_CP, or when the game is level (or worse) from move
# DRAW_ACCEPT_LEVEL_MOVE on: before that there is still a game to play.
DRAW_LEVEL_CP = 25
DRAW_ACCEPT_BEHIND_CP = 100
DRAW_ACCEPT_LEVEL_MOVE = 30
# It offers one itself after this many level scores in a row, from this move on.
DRAW_OFFER_TURNS = 8
DRAW_OFFER_MOVE = 40
# After asking, each side plays this many moves before it may ask again.
DRAW_REST_MOVES = 5
BOT_DRAW_REST_MOVES = 10
# Positions our engine examines, at most, to answer a draw offer: enough to
# judge a position well without a long wait. (Reviews use REVIEW_NODES.)
JUDGE_NODES = 40_000
# CHESS_AUTOTEST=1 plays a hidden, seeded bot-against-bot game for this many
# frames, then exits. The fixed seed makes every autotest run identical.
AUTOTEST_FRAMES = 150
AUTOTEST_SEED = 7
AUTOTEST_LEVEL = 1

# ---------------------------------------------------------------------------
# Colours
# ---------------------------------------------------------------------------
BACKGROUND = (26, 28, 36)
BACKGROUND_GLOW = (44, 48, 64)
PANEL_BG = (34, 37, 48)
PANEL_CARD = (46, 50, 64)
PANEL_EDGE = (84, 90, 112)
# Behind the captured pieces: light enough for the black ones, dark enough for the white ones.
TRAY_BG = (114, 120, 142)
# Behind the current move in a reviewed game's move list.
# Darker than the list, so that the marks' colours stay readable on it.
SELECTED_ROW = (20, 22, 30)
# The colours of a mistake and a blunder (an inaccuracy is GOLD). BLUNDER is a
# lighter DANGER, readable in the move list's small text.
MISTAKE = (240, 150, 80)
BLUNDER = (244, 124, 118)
# The evaluation bar beside a reviewed game's board: white's share and black's.
BAR_WHITE = (236, 232, 222)
BAR_BLACK = (58, 56, 64)
INK = (22, 22, 26)
WHITE = (238, 240, 245)
SOFT = (176, 182, 198)
GOLD = (232, 190, 92)
SUCCESS = (112, 198, 122)
DANGER = (228, 98, 92)
DISABLED = (112, 114, 124)
DISABLED_FILL = (38, 40, 50)
BOSS_PURPLE = (170, 92, 230)
# Stepper symbols (-, +, <, >) are drawn as shapes this big (see ui.py).
STEPPER_SYMBOL_HALF = 8
STEPPER_SYMBOL_THICKNESS = 4

# ---------------------------------------------------------------------------
# Saves
# ---------------------------------------------------------------------------


def _user_save_dir() -> Path:
    """Return the per-user folder for saves (``%APPDATA%\\Chess`` on Windows)."""

    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return Path(base) / "Chess"


SAVE_DIR = _user_save_dir()
STATS_PATH = SAVE_DIR / "stats.json"          # results, unlocks, last choices, sound, fullscreen
SAVEGAME_PATH = SAVE_DIR / "savegame.json"    # one resumable in-progress game
HISTORY_PATH = SAVE_DIR / "history.json"      # the last finished games, for review
HISTORY_GAMES = 5
ICON_FILE = "chess_icon.png"

# ---------------------------------------------------------------------------
# Levels
# ---------------------------------------------------------------------------
# The ladder is a hybrid. Levels 1-5 are our own engine (engine.py), tuned
# with calibrate.py to about 800, 910, 1020, 1130 and 1240 Elo. Levels 6-10
# are Stockfish held back with its own UCI_LimitStrength setting to exactly
# 1360, 1470, 1580, 1690 and 1800, so every label sits on the same scale.
# Level 11, "The Final Boss", is Stockfish at about 2850 and stays hidden
# until the player wins a game at Level 10 without takebacks. Without a
# Stockfish binary, levels 6-11 fall back to our engine at full strength.
LEVEL_COUNT = 10
FINAL_BOSS_LEVEL = LEVEL_COUNT + 1
# Stockfish's thinking time per move at levels 6-10 (and in calibrate.py, so
# our levels are measured against the very same opponent), and for the boss.
STOCKFISH_MOVETIME_MS = 500
FINAL_BOSS_MOVETIME_MS = 1500
FINAL_BOSS_ELO = 2850


@dataclass(frozen=True)
class Level:
    """How strongly the bot plays at one level.

    Beginner note: our own engine is weakened in four ways. ``depth`` and
    ``nodes`` limit how far ahead it looks (a "node" is one position it
    examines). ``noise_cp`` adds random centipawns (hundredths of a pawn) to
    each move's score, so a weaker bot sometimes prefers a slightly worse
    move. ``blunder_chance`` is the chance of playing a random legal move
    instead of thinking at all. ``book_plies`` is how many half-moves of the
    opening book it may use.

    When ``stockfish_elo`` is set, Stockfish plays instead, limited to that
    Elo and thinking ``movetime_ms`` per move; the engine fields then describe
    the fallback used when Stockfish is not available.
    """

    number: int
    name: str
    elo: int
    depth: int
    nodes: int
    noise_cp: int
    blunder_chance: float
    book_plies: int
    stockfish_elo: int | None = None
    movetime_ms: int = 0


# Our engine at full strength: no noise, no blunders, a deep search and the
# whole opening book. Levels 6-11 fall back to it when Stockfish is missing.
FULL_STRENGTH = Level(0, "Full strength", 0, depth=64, nodes=400_000, noise_cp=0, blunder_chance=0.0, book_plies=16)

# Levels 1-5 were tuned with calibrate.py (seeded matches, 40-48 games each).
# Level 5 scored 39% against Stockfish held to 1360 (Level 6), on an otherwise
# idle machine. Each lower level then scored 31-41% against the one above it,
# roughly 60-140 Elo a step. Noise costs more than it looks: the
# root search must score every move near the best exactly, which uses up the
# node budget, so a noisy level often finishes one ply less.
LEVELS = (
    Level(1, "Level 1", 800, depth=2, nodes=2_000, noise_cp=40, blunder_chance=0.01, book_plies=4),
    Level(2, "Level 2", 910, depth=3, nodes=4_000, noise_cp=40, blunder_chance=0.0, book_plies=6),
    Level(3, "Level 3", 1020, depth=3, nodes=6_000, noise_cp=25, blunder_chance=0.0, book_plies=8),
    Level(4, "Level 4", 1130, depth=3, nodes=8_000, noise_cp=15, blunder_chance=0.0, book_plies=10),
    Level(5, "Level 5", 1240, depth=3, nodes=20_000, noise_cp=8, blunder_chance=0.0, book_plies=12),
    *(replace(FULL_STRENGTH, number=number, name=f"Level {number}", elo=elo, stockfish_elo=elo,
              movetime_ms=STOCKFISH_MOVETIME_MS)
      for number, elo in ((6, 1360), (7, 1470), (8, 1580), (9, 1690), (10, 1800))),
)

# One line about each level for the setup screen, weakest first.
LEVEL_BLURBS = (
    "Just learned how the pieces move. Leaves pieces hanging and misses easy wins.",
    "Knows the basics, still blunders a piece now and then. A friendly first opponent.",
    "Spots simple captures and threats, but longer combinations slip past it.",
    "Plays sensible openings and punishes loose pieces. Think before you move.",
    "Our own engine near its best: it reads three moves ahead and rarely hangs a piece.",
    "Stockfish, held back to club level. Sees simple tactics, still makes mistakes.",
    "Stockfish, a notch stronger: two- and three-move combinations come naturally.",
    "Stockfish as a solid club player: sharp in tactics, patient in quiet positions.",
    "Stockfish as a strong club player. You will need a real plan to win.",
    "The strongest of the ten. Beat it without takebacks to wake the Final Boss...",
)
FINAL_BOSS_BLURB = "The summit. It punishes every slip and hardly ever slips itself. Good luck."

FINAL_BOSS_NAME = "The Final Boss"
FINAL_BOSS = replace(FULL_STRENGTH, number=FINAL_BOSS_LEVEL, name=FINAL_BOSS_NAME, elo=FINAL_BOSS_ELO,
                     stockfish_elo=FINAL_BOSS_ELO, movetime_ms=FINAL_BOSS_MOVETIME_MS)

# ---------------------------------------------------------------------------
# Reviewing a finished game
# ---------------------------------------------------------------------------
# Stockfish's thinking time per position, at full strength: a 75-move game
# has 151 positions, so its analysis takes about 25 seconds. Compared with
# looks more than four times as long over 300 moves, it judged 266 the same
# and never more than one step off.
REVIEW_MOVETIME_MS = 150
# Our own engine's effort per position when there is no Stockfish (about half
# a second). It rarely calls a good move bad, but it misses subtler mistakes.
REVIEW_NODES = 20_000
# How a move is judged: by how much of the winning chance (0 to 1) it gave
# away. Centipawns alone would mislead: losing a pawn matters in a level
# game and hardly at all when a queen ahead.
REVIEW_INACCURACY = 0.05
REVIEW_MISTAKE = 0.10
REVIEW_BLUNDER = 0.15
# Turns centipawns into a winning chance: 1 / (1 + e^(-k * score)). This k is
# the one Lichess fitted to real games: a pawn ahead wins about 59%.
WIN_CHANCE_SLOPE = 0.00368208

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
BISHOP_PAIR = (30, 45)           # both bishops: together they reach every square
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
# Stockfish (levels 6-11, reviews, and calibrate.py)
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
# (Stockfish thinks STOCKFISH_MOVETIME_MS per move, the same as at levels 6-10.)
CALIBRATION_MAX_PLIES = 300

# ---------------------------------------------------------------------------
# Piece art (pieces.py)
# ---------------------------------------------------------------------------
# Ivory and ebony pieces. Each colour has an outline, plus a detail colour for
# inner strokes (the bishop's slit, the knight's mane) that contrasts with its
# fill so the details read on both light and dark squares.
PIECE_WHITE_FILL = (246, 240, 226)
PIECE_WHITE_OUTLINE = (44, 38, 34)
PIECE_WHITE_DETAIL = (92, 80, 70)
PIECE_BLACK_FILL = (46, 44, 50)
PIECE_BLACK_OUTLINE = (14, 13, 16)
PIECE_BLACK_DETAIL = (196, 192, 200)
# Outline thickness as a fraction of the square, and the shadow's opacity (0-255).
PIECE_OUTLINE_FRACTION = 0.028
PIECE_SHADOW_ALPHA = 70
# Pieces are drawn this many times larger, then smooth-scaled down (antialiasing).
PIECE_SUPERSAMPLE = 4

# ---------------------------------------------------------------------------
# Board (board_render.py)
# ---------------------------------------------------------------------------
# Classic wood colours, and the see-through (RGBA) overlays drawn on top.
LIGHT_SQUARE = (240, 217, 181)
DARK_SQUARE = (181, 136, 99)
BOARD_BORDER = (92, 64, 44)
BOARD_COORD_LIGHT = (240, 217, 181)  # coordinate text on dark squares
BOARD_COORD_DARK = (150, 108, 76)    # coordinate text on light squares
LAST_MOVE_TINT = (246, 222, 90, 105)
SELECTED_TINT = (100, 190, 110, 125)
CHECK_GLOW = (232, 36, 36, 210)
LEGAL_DOT = (24, 24, 28, 80)
LEGAL_CAPTURE_RING = (24, 24, 28, 85)
# A legal-move dot's radius as a fraction of the square.
LEGAL_DOT_FRACTION = 0.16
# Arrows show a move or a line of attack in a lesson, and the better move in a
# review. Gold rings mark the squares a lesson talks about, and a puzzle's hint.
ARROW_COLOUR = (60, 150, 90, 175)
MARK_RING = (232, 190, 92, 220)

# ---------------------------------------------------------------------------
# Sound
# ---------------------------------------------------------------------------
# Every sound is a recipe: a list of `Note`s that audio.py renders into
# samples when the game starts (no audio files ship with the game). Pitches
# are MIDI note numbers through `midi()`: 69 is A4 (440 Hz), +12 is one octave
# up. Piece moves are soft wooden knocks; everything musical is in A minor /
# C major, the key of the music, so effects that overlap the tune stay in tune.
#
# Beginner note:
# - A "pluck" note has no sustain: it rises over a few milliseconds and then
#   rings down over `ring` seconds, like a felt hammer striking a string.
# - Volumes stay well under 1.0 on purpose: a move, a capture and a check can
#   play at once, and their samples add up.
SFX_PLUCK_ATTACK = 0.004  # A struck note reaches full volume this fast (s).
SFX_PLUCK_RELEASE = 0.02  # Fade (s) used when the music loop cuts a pluck short.


def pluck(pitch: float, start: float, ring: float, volume: float, voice: str = "pluck") -> Note:
    """Return a struck note: a near-instant attack, then a ring down to silence.

    Args:
        pitch: MIDI note number (converted to Hz with `midi`).
        start: Seconds from the start of the sound.
        ring: Seconds the note takes to fade from full volume to silence.
        volume: Peak loudness, 0 to 1.
        voice: Wavetable name from audio.py; "pluck" is the soft keyboard tone.

    Beginner note: in ADSR terms (attack, decay, sustain, release) this is a
    tiny attack, a decay of `ring`, and sustain 0: the note is held just long
    enough for the decay to reach silence.
    """

    return Note(midi(pitch), start, SFX_PLUCK_ATTACK + ring, voice, volume, attack=SFX_PLUCK_ATTACK, decay=ring,
                sustain=0.0, release=SFX_PLUCK_RELEASE)


def knock(rate: float, start: float, volume: float, ring: float = 0.03) -> Note:
    """Return a short burst of noise: the "tock" of a wooden piece set down.

    ``rate`` is how many new noise values play per second: a low rate sounds
    dull and woody, a high one bright and clicky.
    """

    return Note(rate, start, 0.012, "noise", volume, attack=0.001, decay=ring, sustain=0.0, release=0.01)


SFX_RECIPES: dict[str, list[Note]] = {
    # A piece is set down: a woody knock with a low body note under it.
    "move": [knock(1800.0, 0.0, 0.2), pluck(52, 0.0, 0.07, 0.16, voice="triangle")],
    # A capture: a heavier double knock, the taken piece clattering away.
    "capture": [
        knock(1200.0, 0.0, 0.26, ring=0.05),
        pluck(45, 0.0, 0.12, 0.24, voice="triangle"),
        knock(2600.0, 0.07, 0.12),
    ],
    # Castling: king then rook, two quick knocks.
    "castle": [knock(1800.0, 0.0, 0.18), knock(1500.0, 0.11, 0.18), pluck(52, 0.11, 0.08, 0.14, "triangle")],
    # A pawn promotes: a rising C major sparkle.
    "promote": [pluck(pitch, index * 0.06, 0.3, 0.17, voice="sine") for index, pitch in enumerate((72, 76, 79, 84))],
    # Check: a clear two-note warning, a fourth apart.
    "check": [pluck(76, 0.0, 0.18, 0.2, voice="sine"), pluck(81, 0.09, 0.3, 0.2, voice="sine")],
    # A click on a square the selected piece cannot reach: a soft low "nope".
    "illegal": [pluck(48, 0.0, 0.06, 0.16, voice="square"), pluck(47, 0.08, 0.08, 0.14, voice="square")],
    # A piece is picked up: a tiny, quiet tick.
    "select": [knock(4200.0, 0.0, 0.05, ring=0.02), pluck(88, 0.0, 0.04, 0.05, voice="sine")],
    # A short, soft two-note click for every button.
    "click": [pluck(84, 0.0, 0.05, 0.2, voice="sine"), pluck(91, 0.012, 0.04, 0.07, voice="sine")],
    # A puzzle solved: a quick, bright C major run up to a high sparkle.
    "solved": [pluck(pitch, index * 0.05, 0.25, 0.16, voice="sine")
               for index, pitch in enumerate((72, 76, 79, 84, 88))],
    # A hand held out: a draw is offered (two warm notes, asking).
    "draw_offer": [pluck(69, 0.0, 0.35, 0.2), pluck(74, 0.16, 0.5, 0.2)],
    # A new game begins: an open A minor chord, struck low to high.
    "start": [pluck(pitch, index * 0.08, 0.5, 0.16) for index, pitch in enumerate((57, 64, 69, 72))],
}
# The fewest seconds between two plays of the same effect. The autotest
# plays a move every frame; these keep such bursts a gentle patter.
SFX_COOLDOWNS: dict[str, float] = {"move": 0.03, "capture": 0.03, "click": 0.04, "illegal": 0.15, "select": 0.03}

# Game-over jingles: the music fades out and one of these plays.
SFX_RECIPES.update(
    {
        # The human won: an ascending A major fanfare that settles on a chord.
        "win": [
            *(pluck(pitch, index * 0.12, 0.3, 0.24) for index, pitch in enumerate((69, 73, 76, 81))),
            *(Note(midi(pitch), 0.5, 0.7, "triangle", 0.12, attack=0.03, decay=0.2, sustain=0.6, release=0.6)
              for pitch in (81, 85, 88)),
            Note(midi(45), 0.5, 0.7, "sine", 0.22, attack=0.05, decay=0.2, sustain=0.8, release=0.6),
        ],
        # The bot won: a gentle descending A minor phrase.
        "lose": [
            Note(midi(76), 0.0, 0.26, "triangle", 0.24, attack=0.015, decay=0.1, sustain=0.6, release=0.2),
            Note(midi(72), 0.32, 0.26, "triangle", 0.24, attack=0.015, decay=0.1, sustain=0.6, release=0.2),
            Note(midi(69), 0.64, 0.7, "triangle", 0.26, attack=0.015, decay=0.2, sustain=0.6, release=0.5),
            Note(midi(45), 0.64, 0.7, "sine", 0.2, attack=0.2, decay=0.2, sustain=0.8, release=0.5),
        ],
        # A draw: two calm notes that come to rest on an open fifth.
        "draw": [
            pluck(72, 0.0, 0.4, 0.2),
            pluck(74, 0.3, 0.4, 0.2),
            *(Note(midi(pitch), 0.6, 0.6, "triangle", 0.12, attack=0.03, decay=0.2, sustain=0.6, release=0.5)
              for pitch in (64, 71)),
        ],
        # The Final Boss is unlocked: a low, ominous rumble, then a minor fanfare.
        "unlock": [
            Note(midi(33), 0.0, 0.9, "triangle", 0.28, glide=8.0, attack=0.2, decay=0.3, sustain=0.7, release=0.4),
            Note(160.0, 0.0, 0.6, "noise", 0.05, attack=0.3, decay=0.3, sustain=0.4, release=0.3),
            *(pluck(pitch, 0.7 + index * 0.11, 0.4, 0.22, voice="square") for index, pitch in enumerate((57, 60, 64))),
            Note(midi(69), 1.05, 0.8, "triangle", 0.22, attack=0.02, decay=0.2, sustain=0.7, release=0.6),
            Note(midi(45), 1.05, 0.8, "sine", 0.2, attack=0.05, decay=0.2, sustain=0.8, release=0.6),
        ],
    }
)

# Music: a calm waltz in A minor, rendered once into a loop that plays on the
# reserved mixer channel 0 (see `music_notes`). A soft keyboard melody rides
# an "oom-pah-pah": the bass plays the chord's root on beat 1, and a quiet
# chord answers on beats 2 and 3.
MUSIC_BPM = 96  # Beats per minute: an unhurried waltz, good for thinking.
MUSIC_BEATS_PER_BAR = 3
MUSIC_BEAT_SECONDS = 60.0 / MUSIC_BPM
MUSIC_VOLUME = 0.2  # Channel volume: low, so effects sit on top of the music.
MUSIC_FADE_IN_MS = 1800
MUSIC_GAME_OVER_FADE_MS = 700
# Each chord: (bass root, the three notes of the "pah-pah"), as MIDI numbers.
MUSIC_CHORDS: dict[str, tuple[int, tuple[int, int, int]]] = {
    "Am": (45, (57, 60, 64)),
    "F": (41, (57, 60, 65)),
    "C": (48, (55, 60, 64)),
    "G": (43, (55, 59, 62)),
    "Dm": (50, (57, 62, 65)),
    "E": (40, (56, 59, 64)),
}
# The tune, one bar per entry: the chord, then the melody notes as (beat in
# the bar, length in beats, MIDI pitch). Bars 1-8 ask a question that ends on
# the home chord; bars 9-16 climb higher and fall back home.
MUSIC_SCORE: tuple[tuple[str, tuple[tuple[float, float, int], ...]], ...] = (
    ("Am", ((0, 1, 76), (1, 1, 72), (2, 1, 69))),
    ("F", ((0, 2, 77), (2, 1, 76))),
    ("C", ((0, 1, 79), (1, 1, 76), (2, 1, 72))),
    ("G", ((0, 3, 74),)),
    ("Am", ((0, 1, 72), (1, 1, 76), (2, 1, 81))),
    ("Dm", ((0, 2, 77), (2, 1, 74))),
    ("E", ((0, 1, 71), (1, 1, 74), (2, 1, 80))),
    ("Am", ((0, 3, 76),)),
    ("F", ((0, 1, 72), (1, 1, 77), (2, 1, 81))),
    ("C", ((0, 2, 79), (2, 1, 76))),
    ("Dm", ((0, 1, 74), (1, 1, 77), (2, 1, 81))),
    ("E", ((0, 3, 80),)),
    ("Am", ((0, 1, 81), (1, 1, 76), (2, 1, 72))),
    ("F", ((0, 1, 77), (1, 1, 72), (2, 1, 69))),
    ("E", ((0, 1, 71), (1, 1, 68), (2, 1, 64))),
    ("Am", ((0, 3, 69),)),
)
MUSIC_BARS = len(MUSIC_SCORE)
# 16 bars x 3 beats = 48 beats, and one beat is 60 / 96 s, so 48 x 0.625 = 30 s exactly.
MUSIC_LOOP_SECONDS = MUSIC_BARS * MUSIC_BEATS_PER_BAR * MUSIC_BEAT_SECONDS
MUSIC_MELODY_VOLUME = 0.2
MUSIC_MELODY_RING = 1.6  # A melody note rings this many times its written length (legato).
MUSIC_BASS_VOLUME = 0.22
MUSIC_BASS_RING = 1.6  # Beats a bass note rings.
MUSIC_CHORD_VOLUME = 0.05  # Per chord note; three of them sound together.
MUSIC_CHORD_RING = 0.6  # Beats an off-beat chord rings.


def music_notes() -> list[Note]:
    """Return one loop of the waltz (see `MUSIC_SCORE`).

    Every note ends by `MUSIC_LOOP_SECONDS`: a note that would ring past the
    end is shortened so its release fade finishes exactly there, so the loop
    restarts without a click.

    Beginner note: times are worked out in beats and turned into seconds by
    multiplying by `MUSIC_BEAT_SECONDS`, so changing `MUSIC_BPM` speeds up or
    slows down the whole tune (and the loop length) together.
    """

    beat = MUSIC_BEAT_SECONDS
    notes: list[Note] = []
    for bar, (chord, melody) in enumerate(MUSIC_SCORE):
        start = bar * MUSIC_BEATS_PER_BAR * beat
        root, triad = MUSIC_CHORDS[chord]
        # The melody: each note rings a little past its written length, so
        # neighbouring notes overlap and the tune flows.
        for at, length, pitch in melody:
            notes.append(pluck(pitch, start + at * beat, length * beat * MUSIC_MELODY_RING, MUSIC_MELODY_VOLUME))
        # The waltz underneath: the bass on beat 1, the chord on beats 2 and 3.
        # Beats count from 0 here, so those are 1 and 2.
        notes.append(pluck(root, start, MUSIC_BASS_RING * beat, MUSIC_BASS_VOLUME, "triangle"))
        for beat_index in (1, 2):
            for pitch in triad:
                notes.append(pluck(pitch, start + beat_index * beat, MUSIC_CHORD_RING * beat, MUSIC_CHORD_VOLUME))
    # Fit every note inside the loop: one that would ring past the end gets a
    # shorter held part so its release ends exactly at MUSIC_LOOP_SECONDS; one
    # that starts too late for even its release to fit is dropped.
    fitted = []
    for note in notes:
        room = MUSIC_LOOP_SECONDS - note.start - note.release
        if note.end > MUSIC_LOOP_SECONDS:
            if room <= 0:
                continue
            note = replace(note, length=room)
        fitted.append(note)
    return fitted
