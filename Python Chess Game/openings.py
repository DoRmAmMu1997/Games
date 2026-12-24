"""The opening book: named opening lines the bot plays from and the window displays.

Every entry is a name and a line of moves in SAN from the starting position.
At import the lines are replayed once to build two tables keyed by position
hash (``Position.zobrist``):

- ``_NAMES`` maps a position to the name of the line that ends there, so the
  window can show "Sicilian Defense" as soon as 1. e4 c5 is played. Because the
  key is the position, not the move order, transpositions are recognised.
- ``_BOOK`` maps a position to the moves the book continues with, weighted by
  how many lines go through each, so popular moves are chosen more often.

Beginner note: an opening "book" is how chess programs avoid thinking hard
about well-known first moves. The names below are the standard ones you will
find in any opening reference; when two names are common, the more widespread
one is used. Lines are listed general-first, so a position reached by several
lines keeps the name of the most general one.
"""

from __future__ import annotations

import random
import threading

import engine
from chess_rules import START_FEN, Position
from settings import Level

OPENING_LINES: tuple[tuple[str, str], ...] = (
    # ---------------------------------------------------------- 1. e4 e5
    ("King's Pawn Opening", "e4"),
    ("Open Game", "e4 e5"),
    ("King's Knight Opening", "e4 e5 Nf3"),
    ("King's Knight Opening: Normal Variation", "e4 e5 Nf3 Nc6"),
    ("Ruy Lopez", "e4 e5 Nf3 Nc6 Bb5"),
    ("Ruy Lopez: Morphy Defense", "e4 e5 Nf3 Nc6 Bb5 a6"),
    ("Ruy Lopez: Exchange Variation", "e4 e5 Nf3 Nc6 Bb5 a6 Bxc6"),
    ("Ruy Lopez: Closed", "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7"),
    ("Ruy Lopez: Closed, Main Line", "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Be7 Re1 b5 Bb3 d6 c3 O-O"),
    ("Ruy Lopez: Open Variation", "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6 O-O Nxe4"),
    ("Ruy Lopez: Berlin Defense", "e4 e5 Nf3 Nc6 Bb5 Nf6"),
    ("Ruy Lopez: Berlin Defense, Berlin Wall", "e4 e5 Nf3 Nc6 Bb5 Nf6 O-O Nxe4 d4 Nd6 Bxc6 dxc6 dxe5 Nf5 Qxd8+ Kxd8"),
    ("Ruy Lopez: Classical Variation", "e4 e5 Nf3 Nc6 Bb5 Bc5"),
    ("Italian Game", "e4 e5 Nf3 Nc6 Bc4"),
    ("Italian Game: Giuoco Piano", "e4 e5 Nf3 Nc6 Bc4 Bc5"),
    ("Italian Game: Giuoco Piano, Main Line", "e4 e5 Nf3 Nc6 Bc4 Bc5 c3 Nf6 d4"),
    ("Italian Game: Giuoco Pianissimo", "e4 e5 Nf3 Nc6 Bc4 Bc5 d3"),
    ("Italian Game: Evans Gambit", "e4 e5 Nf3 Nc6 Bc4 Bc5 b4"),
    ("Italian Game: Two Knights Defense", "e4 e5 Nf3 Nc6 Bc4 Nf6"),
    ("Italian Game: Two Knights Defense, Knight Attack", "e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5"),
    ("Italian Game: Two Knights Defense, Main Line", "e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5 d5 exd5 Na5"),
    ("Italian Game: Fried Liver Attack", "e4 e5 Nf3 Nc6 Bc4 Nf6 Ng5 d5 exd5 Nxd5 Nxf7"),
    ("Italian Game: Two Knights Defense, Modern Bishop's Opening", "e4 e5 Nf3 Nc6 Bc4 Nf6 d3"),
    ("Italian Game: Hungarian Defense", "e4 e5 Nf3 Nc6 Bc4 Be7"),
    ("Scotch Game", "e4 e5 Nf3 Nc6 d4"),
    ("Scotch Game: Main Line", "e4 e5 Nf3 Nc6 d4 exd4 Nxd4"),
    ("Scotch Game: Classical Variation", "e4 e5 Nf3 Nc6 d4 exd4 Nxd4 Bc5"),
    ("Scotch Game: Schmidt Variation", "e4 e5 Nf3 Nc6 d4 exd4 Nxd4 Nf6"),
    ("Scotch Gambit", "e4 e5 Nf3 Nc6 d4 exd4 Bc4"),
    ("Three Knights Opening", "e4 e5 Nf3 Nc6 Nc3"),
    ("Four Knights Game", "e4 e5 Nf3 Nc6 Nc3 Nf6"),
    ("Four Knights Game: Spanish Variation", "e4 e5 Nf3 Nc6 Nc3 Nf6 Bb5"),
    ("Four Knights Game: Scotch Variation", "e4 e5 Nf3 Nc6 Nc3 Nf6 d4"),
    ("Four Knights Game: Italian Variation", "e4 e5 Nf3 Nc6 Nc3 Nf6 Bc4"),
    ("Ponziani Opening", "e4 e5 Nf3 Nc6 c3"),
    ("Petrov's Defense", "e4 e5 Nf3 Nf6"),
    ("Petrov's Defense: Classical Attack", "e4 e5 Nf3 Nf6 Nxe5 d6 Nf3 Nxe4 d4"),
    ("Petrov's Defense: Three Knights Game", "e4 e5 Nf3 Nf6 Nc3"),
    ("Philidor Defense", "e4 e5 Nf3 d6"),
    ("Philidor Defense: Exchange Variation", "e4 e5 Nf3 d6 d4 exd4"),
    ("Latvian Gambit", "e4 e5 Nf3 f5"),
    ("Elephant Gambit", "e4 e5 Nf3 d5"),
    ("Damiano Defense", "e4 e5 Nf3 f6"),
    ("King's Gambit", "e4 e5 f4"),
    ("King's Gambit Accepted", "e4 e5 f4 exf4"),
    ("King's Gambit Accepted: King's Knight Gambit", "e4 e5 f4 exf4 Nf3"),
    ("King's Gambit Declined: Classical Variation", "e4 e5 f4 Bc5"),
    ("King's Gambit: Falkbeer Countergambit", "e4 e5 f4 d5"),
    ("Vienna Game", "e4 e5 Nc3"),
    ("Vienna Game: Falkbeer Variation", "e4 e5 Nc3 Nf6"),
    ("Vienna Gambit", "e4 e5 Nc3 Nf6 f4"),
    ("Vienna Game: Max Lange Defense", "e4 e5 Nc3 Nc6"),
    ("Bishop's Opening", "e4 e5 Bc4"),
    ("Bishop's Opening: Berlin Defense", "e4 e5 Bc4 Nf6"),
    ("Center Game", "e4 e5 d4 exd4 Qxd4"),
    ("Danish Gambit", "e4 e5 d4 exd4 c3"),
    ("Wayward Queen Attack", "e4 e5 Qh5"),
    ("Portuguese Opening", "e4 e5 Bb5"),
    # ---------------------------------------------------------- Sicilian
    ("Sicilian Defense", "e4 c5"),
    ("Sicilian Defense: Open", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3"),
    ("Sicilian Defense: Najdorf Variation", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6"),
    ("Sicilian Defense: Najdorf, English Attack", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 a6 Be3 e5 Nb3 Be6 f3"),
    ("Sicilian Defense: Dragon Variation", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 g6"),
    ("Sicilian Defense: Dragon, Yugoslav Attack", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 g6 Be3 Bg7 f3 O-O Qd2 Nc6"),
    ("Sicilian Defense: Classical Variation", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 Nc6"),
    ("Sicilian Defense: Scheveningen Variation", "e4 c5 Nf3 d6 d4 cxd4 Nxd4 Nf6 Nc3 e6"),
    ("Sicilian Defense: Moscow Variation", "e4 c5 Nf3 d6 Bb5+"),
    ("Sicilian Defense: Old Sicilian", "e4 c5 Nf3 Nc6"),
    ("Sicilian Defense: Sveshnikov Variation", "e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 Nf6 Nc3 e5"),
    ("Sicilian Defense: Accelerated Dragon", "e4 c5 Nf3 Nc6 d4 cxd4 Nxd4 g6"),
    ("Sicilian Defense: Rossolimo Variation", "e4 c5 Nf3 Nc6 Bb5"),
    ("Sicilian Defense: French Variation", "e4 c5 Nf3 e6"),
    ("Sicilian Defense: Kan Variation", "e4 c5 Nf3 e6 d4 cxd4 Nxd4 a6"),
    ("Sicilian Defense: Taimanov Variation", "e4 c5 Nf3 e6 d4 cxd4 Nxd4 Nc6"),
    ("Sicilian Defense: Four Knights Variation", "e4 c5 Nf3 e6 d4 cxd4 Nxd4 Nf6 Nc3 Nc6"),
    ("Sicilian Defense: Hyperaccelerated Dragon", "e4 c5 Nf3 g6"),
    ("Sicilian Defense: Alapin Variation", "e4 c5 c3"),
    ("Sicilian Defense: Closed", "e4 c5 Nc3"),
    ("Sicilian Defense: Grand Prix Attack", "e4 c5 Nc3 Nc6 f4"),
    ("Sicilian Defense: Smith-Morra Gambit", "e4 c5 d4 cxd4 c3"),
    # ---------------------------------------------------------- French
    ("French Defense", "e4 e6"),
    ("French Defense: Normal Variation", "e4 e6 d4 d5"),
    ("French Defense: Advance Variation", "e4 e6 d4 d5 e5"),
    ("French Defense: Advance, Main Line", "e4 e6 d4 d5 e5 c5 c3 Nc6 Nf3"),
    ("French Defense: Winawer Variation", "e4 e6 d4 d5 Nc3 Bb4"),
    ("French Defense: Classical Variation", "e4 e6 d4 d5 Nc3 Nf6"),
    ("French Defense: Rubinstein Variation", "e4 e6 d4 d5 Nc3 dxe4"),
    ("French Defense: Tarrasch Variation", "e4 e6 d4 d5 Nd2"),
    ("French Defense: Exchange Variation", "e4 e6 d4 d5 exd5 exd5"),
    # ---------------------------------------------------------- Caro-Kann
    ("Caro-Kann Defense", "e4 c6"),
    ("Caro-Kann Defense: Advance Variation", "e4 c6 d4 d5 e5"),
    ("Caro-Kann Defense: Advance, Short Variation", "e4 c6 d4 d5 e5 Bf5 Nf3 e6 Be2"),
    ("Caro-Kann Defense: Classical Variation", "e4 c6 d4 d5 Nc3 dxe4 Nxe4 Bf5"),
    ("Caro-Kann Defense: Modern Variation", "e4 c6 d4 d5 Nc3 dxe4 Nxe4 Nd7"),
    ("Caro-Kann Defense: Exchange Variation", "e4 c6 d4 d5 exd5 cxd5"),
    ("Caro-Kann Defense: Panov Attack", "e4 c6 d4 d5 exd5 cxd5 c4"),
    ("Caro-Kann Defense: Two Knights Attack", "e4 c6 Nc3 d5 Nf3"),
    # ---------------------------------------------------------- other 1. e4
    ("Scandinavian Defense", "e4 d5"),
    ("Scandinavian Defense: Main Line", "e4 d5 exd5 Qxd5 Nc3 Qa5"),
    ("Scandinavian Defense: Modern Variation", "e4 d5 exd5 Nf6"),
    ("Pirc Defense", "e4 d6 d4 Nf6 Nc3 g6"),
    ("Pirc Defense: Austrian Attack", "e4 d6 d4 Nf6 Nc3 g6 f4"),
    ("Modern Defense", "e4 g6"),
    ("Alekhine Defense", "e4 Nf6"),
    ("Alekhine Defense: Four Pawns Attack", "e4 Nf6 e5 Nd5 d4 d6 c4 Nb6 f4"),
    ("Alekhine Defense: Modern Variation", "e4 Nf6 e5 Nd5 d4 d6 Nf3"),
    ("Owen's Defense", "e4 b6"),
    ("Nimzowitsch Defense", "e4 Nc6"),
    ("St. George Defense", "e4 a6"),
    # ---------------------------------------------------------- 1. d4 d5
    ("Queen's Pawn Opening", "d4"),
    ("Queen's Pawn Game", "d4 d5"),
    ("Queen's Gambit", "d4 d5 c4"),
    ("Queen's Gambit Accepted", "d4 d5 c4 dxc4"),
    ("Queen's Gambit Accepted: Main Line", "d4 d5 c4 dxc4 Nf3 Nf6 e3 e6 Bxc4 c5"),
    ("Queen's Gambit Declined", "d4 d5 c4 e6"),
    ("Queen's Gambit Declined: Three Knights Variation", "d4 d5 c4 e6 Nc3 Nf6 Nf3"),
    ("Queen's Gambit Declined: Orthodox Defense", "d4 d5 c4 e6 Nc3 Nf6 Bg5 Be7 e3 O-O Nf3 Nbd7"),
    ("Queen's Gambit Declined: Exchange Variation", "d4 d5 c4 e6 Nc3 Nf6 cxd5 exd5"),
    ("Queen's Gambit Declined: Tarrasch Defense", "d4 d5 c4 e6 Nc3 c5"),
    ("Slav Defense", "d4 d5 c4 c6"),
    ("Slav Defense: Main Line", "d4 d5 c4 c6 Nf3 Nf6 Nc3 dxc4"),
    ("Semi-Slav Defense", "d4 d5 c4 c6 Nf3 Nf6 Nc3 e6"),
    ("Slav Defense: Exchange Variation", "d4 d5 c4 c6 cxd5 cxd5"),
    ("Queen's Gambit: Chigorin Defense", "d4 d5 c4 Nc6"),
    ("Queen's Gambit: Albin Countergambit", "d4 d5 c4 e5"),
    ("London System", "d4 d5 Bf4"),
    ("London System: Main Line", "d4 d5 Nf3 Nf6 Bf4 e6 e3 c5 c3"),
    ("Queen's Pawn Game: Zukertort Variation", "d4 d5 Nf3"),
    ("Queen's Pawn Game: Colle System", "d4 d5 Nf3 Nf6 e3 e6 Bd3"),
    ("Blackmar-Diemer Gambit", "d4 d5 e4"),
    ("Richter-Veresov Attack", "d4 d5 Nc3 Nf6 Bg5"),
    # ---------------------------------------------------------- Indian
    ("Indian Defense", "d4 Nf6"),
    ("Indian Defense: Normal Variation", "d4 Nf6 c4"),
    ("Nimzo-Indian Defense", "d4 Nf6 c4 e6 Nc3 Bb4"),
    ("Nimzo-Indian Defense: Classical Variation", "d4 Nf6 c4 e6 Nc3 Bb4 Qc2"),
    ("Nimzo-Indian Defense: Rubinstein Variation", "d4 Nf6 c4 e6 Nc3 Bb4 e3"),
    ("Queen's Indian Defense", "d4 Nf6 c4 e6 Nf3 b6"),
    ("Bogo-Indian Defense", "d4 Nf6 c4 e6 Nf3 Bb4+"),
    ("Catalan Opening", "d4 Nf6 c4 e6 g3"),
    ("Catalan Opening: Closed", "d4 Nf6 c4 e6 g3 d5 Bg2 Be7 Nf3 O-O O-O"),
    ("King's Indian Defense", "d4 Nf6 c4 g6 Nc3 Bg7 e4 d6"),
    ("King's Indian Defense: Classical Variation", "d4 Nf6 c4 g6 Nc3 Bg7 e4 d6 Nf3 O-O Be2 e5"),
    ("King's Indian Defense: Samisch Variation", "d4 Nf6 c4 g6 Nc3 Bg7 e4 d6 f3"),
    ("King's Indian Defense: Fianchetto Variation", "d4 Nf6 c4 g6 Nf3 Bg7 g3 O-O Bg2 d6 O-O"),
    ("Grunfeld Defense", "d4 Nf6 c4 g6 Nc3 d5"),
    ("Grunfeld Defense: Exchange Variation", "d4 Nf6 c4 g6 Nc3 d5 cxd5 Nxd5 e4 Nxc3 bxc3"),
    ("Benoni Defense", "d4 Nf6 c4 c5 d5"),
    ("Benoni Defense: Modern Variation", "d4 Nf6 c4 c5 d5 e6 Nc3 exd5 cxd5 d6"),
    ("Benko Gambit", "d4 Nf6 c4 c5 d5 b5"),
    ("Budapest Gambit", "d4 Nf6 c4 e5"),
    ("Old Indian Defense", "d4 Nf6 c4 d6"),
    ("Trompowsky Attack", "d4 Nf6 Bg5"),
    ("Indian Defense: London System", "d4 Nf6 Nf3 g6 Bf4"),
    ("Torre Attack", "d4 Nf6 Nf3 e6 Bg5"),
    # ---------------------------------------------------------- other 1. d4
    ("Dutch Defense", "d4 f5"),
    ("Dutch Defense: Leningrad Variation", "d4 f5 g3 Nf6 Bg2 g6"),
    ("Dutch Defense: Stonewall Variation", "d4 f5 c4 Nf6 g3 e6 Bg2 d5"),
    ("Dutch Defense: Classical Variation", "d4 f5 c4 Nf6 g3 e6 Bg2 Be7"),
    ("Dutch Defense: Staunton Gambit", "d4 f5 e4"),
    ("Englund Gambit", "d4 e5"),
    ("Modern Defense: Queen Pawn Fianchetto", "d4 g6"),
    # ---------------------------------------------------------- flank openings
    ("English Opening", "c4"),
    ("English Opening: Reversed Sicilian", "c4 e5"),
    ("English Opening: Four Knights Variation", "c4 e5 Nc3 Nf6 Nf3 Nc6"),
    ("English Opening: Symmetrical Variation", "c4 c5"),
    ("English Opening: Anglo-Indian Defense", "c4 Nf6"),
    ("Zukertort Opening", "Nf3"),
    ("Reti Opening", "Nf3 d5 c4"),
    ("King's Indian Attack", "Nf3 d5 g3 Nf6 Bg2 c6 O-O Bg4 d3"),
    ("Bird's Opening", "f4"),
    ("Bird's Opening: From's Gambit", "f4 e5"),
    ("Hungarian Opening", "g3"),
    ("Nimzo-Larsen Attack", "b3"),
    ("Polish Opening", "b4"),
    ("Van Geet Opening", "Nc3"),
    ("Grob Opening", "g4"),
    ("Van't Kruijs Opening", "e3"),
    ("Mieses Opening", "d3"),
    ("Anderssen's Opening", "a3"),
)


def _build() -> tuple[dict[int, str], dict[int, dict[int, int]], int]:
    """Replay every line once and return (names by hash, weighted book moves by hash, start hash)."""

    names: dict[int, str] = {}
    book: dict[int, dict[int, int]] = {}
    start_hash = Position.from_fen(START_FEN).zobrist
    for name, line in OPENING_LINES:
        position = Position.from_fen(START_FEN)
        for san in line.split():
            # ``parse_san`` raises ValueError for a typo in the table, so a
            # broken line fails loudly at start-up (and in the tests).
            move = position.parse_san(san)
            # Count how many lines continue with each move from this
            # position: a move shared by many lines (like 1. e4) gets a bigger
            # weight, so the bot plays popular moves more often.
            continuations = book.setdefault(position.zobrist, {})
            continuations[move] = continuations.get(move, 0) + 1
            position.push(move)
        # The line's last position carries its name. ``setdefault`` keeps the
        # first name when two lines end in the same position.
        names.setdefault(position.zobrist, name)
    return names, book, start_hash


_NAMES, _BOOK, _START_HASH = _build()


def _from_standard_start(position: Position) -> bool:
    """True when ``position`` was reached from the normal starting position (only then is the book valid)."""

    return position.history[0] == _START_HASH


def opening_name(position: Position) -> str | None:
    """Return the name of the most recent book position in this game, or None if there is none.

    Leaving the book keeps the last name, the way a scoresheet would.
    """

    if not _from_standard_start(position):
        return None
    for value in reversed(position.history):
        name = _NAMES.get(value)
        if name is not None:
            return name
    return None


def book_moves(position: Position) -> dict[int, int]:
    """Return the book's moves for this position with their weights (empty when out of book)."""

    if not _from_standard_start(position):
        return {}
    return dict(_BOOK.get(position.zobrist, {}))


def pick_bot_move(position: Position, level: Level, rng: random.Random,
                  stop_event: threading.Event | None = None) -> int:
    """Return just the move of ``bot_thought``."""

    return bot_thought(position, level, rng, stop_event).move


def bot_thought(position: Position, level: Level, rng: random.Random,
                stop_event: threading.Event | None = None) -> engine.Thought:
    """Return the bot's move: a weighted book move early in the game, otherwise ``engine.think``.

    A book move comes without a score, because nothing was calculated. The level
    decides how many plies of the book the bot knows (``book_plies``).
    """

    moves = book_moves(position) if position.move_count < level.book_plies else {}
    if moves:
        choices = list(moves)
        return engine.Thought(rng.choices(choices, weights=[moves[move] for move in choices])[0], None)
    return engine.think(position, level, rng, stop_event)
