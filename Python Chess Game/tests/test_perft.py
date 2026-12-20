"""Move-generation correctness checks using perft node counts.

Beginner note: "perft" (performance test) walks every legal move sequence to a
fixed depth and counts the positions it reaches. Chess programmers publish the
exact counts for a few tricky positions, so if our numbers match, castling,
en passant, promotion, pins and checks are all being generated correctly. The
expected numbers below were also confirmed with Stockfish's ``go perft``.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from chess_rules import START_FEN, Position, perft

# (name, FEN, node counts for depth 1, 2, 3, ...). The depths kept here run in a
# few seconds; deeper counts are checked by a scratch script, not in CI.
PERFT_CASES = [
    ("start", START_FEN, [20, 400, 8902]),
    ("kiwipete", "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1", [48, 2039]),
    ("position 3", "8/2p5/3p4/KP5r/1R3p1k/8/4P1P1/8 w - - 0 1", [14, 191, 2812]),
    ("position 4", "r3k2r/Pppp1ppp/1b3nbN/nP6/BBP1P3/q4N2/Pp1P2PP/R2Q1RK1 w kq - 0 1", [6, 264, 9467]),
    ("position 5", "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8", [44, 1486]),
    ("position 6", "r4rk1/1pp1qppp/p1np1n2/2b1p1B1/2B1P1b1/P1NP1N2/1PP1QPPP/R4RK1 w - - 0 10", [46, 2079]),
]


class PerftTests(unittest.TestCase):
    """Legal move generation reaches the published node counts."""

    def test_perft_counts_match_the_published_values(self) -> None:
        """Every case matches at every depth it lists."""

        for name, fen, counts in PERFT_CASES:
            position = Position.from_fen(fen)
            for depth, expected in enumerate(counts, start=1):
                with self.subTest(position=name, depth=depth):
                    self.assertEqual(perft(position, depth), expected)

    def test_perft_leaves_the_position_unchanged(self) -> None:
        """Walking the tree pushes and pops every move, so the FEN is restored."""

        fen = PERFT_CASES[1][1]
        position = Position.from_fen(fen)
        perft(position, 2)
        self.assertEqual(position.fen(), fen)

    def test_depth_zero_counts_the_root(self) -> None:
        """Depth 0 is the position itself: exactly one node."""

        self.assertEqual(perft(Position.start(), 0), 1)


if __name__ == "__main__":
    unittest.main()
