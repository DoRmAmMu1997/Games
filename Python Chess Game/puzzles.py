"""Tactic puzzles: find the winning move (or the mate) and the game plays the replies.

Most positions come from games the bot played against itself, and nine
classic patterns were set up by hand, so the puzzles are original. Each was
checked with Stockfish using two "principal variations" (its best two
moves): a position became a puzzle only when one move was clearly best,
either a forced mate in one to three moves (every solver move before the
last being the only quickest mate), or a capture or check winning at least
2.5 pawns from a position that was otherwise level.

A ``Puzzle``'s ``solution`` lists moves in UCI text: the solver's move, the
opponent's best reply, the solver's next move, and so on, always ending with
the solver's move. ``PuzzleRun`` plays through one puzzle: it accepts the right
move (any checkmate counts, even a different one), answers with the reply,
and refuses wrong moves without changing anything. It never imports pygame.
"""

from __future__ import annotations

from dataclasses import dataclass

from chess_rules import Position, move_from


@dataclass(frozen=True)
class Puzzle:
    """One puzzle.

    ``key`` identifies it in the saved stats, so a published key must never be
    reused for another puzzle. ``title`` says what to look for ("Mate in 2").
    ``fen`` is the start position, with the solver to move. ``solution`` holds
    UCI moves (see the module docstring), and ``difficulty`` runs from 1 to 3.
    """

    key: str
    title: str
    fen: str
    solution: tuple[str, ...]
    difficulty: int


class PuzzleRun:
    """The state of one attempt at a puzzle.

    ``position`` is where the attempt stands, ``solver`` the colour solving
    it, ``mistakes`` how many wrong moves were tried, and ``solved`` turns
    True once the last solution move (or any checkmate) is played.
    """

    def __init__(self, puzzle: Puzzle) -> None:
        """Set up the puzzle's start position."""

        self.puzzle = puzzle
        self.position = Position.from_fen(puzzle.fen)
        self.solver = self.position.side
        # ``step`` is the index of the next move in ``solution``. The
        # opponent's replies count too, so it is even whenever the solver is to
        # move.
        self.step = 0
        self.mistakes = 0
        self.solved = False

    def _expected(self) -> int | None:
        """Return the next solution move, or None when there is none left."""

        if self.solved or self.step >= len(self.puzzle.solution):
            return None
        return self.position.parse_uci(self.puzzle.solution[self.step])

    def try_move(self, move: int) -> str:
        """Try the solver's ``move`` and return ``"correct"``, ``"solved"``, ``"wrong"`` or ``"done"``.

        A correct move is played together with the opponent's reply (read it
        from ``position.last_move``); a wrong one is refused and counted.
        """

        if self.solved:
            return "done"
        expected = self._expected()
        if move in self.position.legal_moves():
            # Try the move to see whether it mates: any checkmate solves a
            # puzzle, even one that differs from the stored solution.
            self.position.push(move)
            outcome = self.position.outcome()
            mated = outcome is not None and outcome.reason == "checkmate"
            if move == expected or mated:
                self.step += 1
                if mated or self.step >= len(self.puzzle.solution):
                    self.solved = True
                    return "solved"
                # The solution alternates solver, opponent, solver, ...: play
                # the opponent's scripted reply straight away.
                self.position.push(self.position.parse_uci(self.puzzle.solution[self.step]))
                self.step += 1
                return "correct"
            self.position.pop()  # not the move we wanted: take it back
        self.mistakes += 1
        return "wrong"

    def hint_square(self) -> int | None:
        """Return the square of the piece the solver should move next (None once solved)."""

        expected = self._expected()
        return None if expected is None else move_from(expected)


def by_key(key: str) -> Puzzle | None:
    """Return the puzzle with ``key``, or None."""

    return next((puzzle for puzzle in PUZZLES if puzzle.key == key), None)


# Easiest first. Nine classic patterns (smothered, Arabian and back-rank mates, a royal
# fork, a skewer, a discovered attack and a two-rook ladder) were set up by hand; the rest
# come from the bot's games. All were checked as the module docstring describes.
PUZZLES: tuple[Puzzle, ...] = (
    Puzzle("01", "Mate in 1", "6rk/6pp/8/6N1/8/8/8/6K1 w - - 0 1", ('g5f7',), 1),
    Puzzle("02", "Mate in 1", "6k1/5ppp/8/8/8/8/5PPP/3Q2K1 w - - 0 1", ('d1d8',), 1),
    Puzzle("03", "Mate in 1", "7k/R7/5N2/8/8/8/8/6K1 w - - 0 1", ('a7h7',), 1),
    Puzzle("04", "Mate in 1", "r5k1/8/8/8/8/8/5PPP/6K1 b - - 0 1", ('a8a1',), 1),
    Puzzle("05", "Mate in 1", "6k1/8/8/8/6n1/8/6PP/6RK b - - 0 1", ('g4f2',), 1),
    Puzzle("06", "Mate in 1", "2b1r3/3p1k1p/8/1p1P4/p2K2P1/5P2/8/4q3 b - - 7 42", ('e1e3',), 1),
    Puzzle("07", "Mate in 1", "5k1r/1p2p2p/6p1/p4p2/8/8/PP1rN2q/1R2K3 b - - 1 31", ('h2e2',), 1),
    Puzzle("08", "Mate in 1", "rnbq1bnr/pp1k1pp1/2p5/3PQ2p/5P2/3B1N2/PPPP2PP/RNB1K2R w KQ - 0 8", ('d3f5',), 1),
    Puzzle("09", "Win material", "2bk1N2/1rp3p1/pp4Bq/n3p3/P4P1P/1P1P2P1/2P4K/4RR2 w - - 7 29", ('e1e5',), 1),
    Puzzle("10", "Win material", "2r1k2r/1p3ppp/8/p1B1n3/5Q2/1PN5/P1P2PBq/1R3K2 b - - 1 33", ('h2f4',), 1),
    Puzzle("11", "Win material", "3qkb1r/Q1p1npp1/p1n1b2p/4B3/3p3P/5N2/PP2PPP1/RN2KB1R b KQk - 0 11", ('c6a7',), 1),
    Puzzle("12", "Win material", "6k1/ppp3p1/5p1N/2P2n1p/P2n1P2/1P2r2P/1R1K4/5R2 b - - 8 43", ('g7h6',), 1),
    Puzzle("13", "Win material", "8/5p2/1pR5/5k1p/1p3P2/5r1p/rB3P1K/1R6 b - - 17 50", ('f3f2',), 1),
    Puzzle("14", "Win material", "r1b4r/1p1pk1p1/p7/3q3p/P5n1/6P1/1P1QPP1P/2R1KBR1 w - - 0 21", ('d2d5',), 1),
    Puzzle("15", "Win material", "r2q1kr1/1p2bppp/5n2/p1p5/4p3/2N2BPb/PPP1NP2/1RB1QRK1 b - - 0 16", ('e4f3',), 1),
    Puzzle("16", "Win material", "r2r2k1/5q2/p6p/2bPp3/1Pp1P3/5NPp/1P1K4/1R1Q3R w - - 0 34", ('b4c5',), 1),
    Puzzle("17", "Win material", "r4bnr/pppq1k1p/2n2pp1/1Q2P3/2b1N2P/4PN2/PP2KPP1/R1B4R w - - 0 17", ('b5c4',), 1),
    Puzzle("18", "Win material", "rn2kb1r/p1q1ppp1/2p1b2p/1p2N2n/2pP4/4P3/PP1NBPPP/R1BQ1K1R w kq - 6 12", ('e2h5',), 1),
    Puzzle("19", "Win material", "2q3k1/5ppp/8/3N4/8/8/5PPP/6K1 w - - 0 1", ('d5e7',), 2),
    Puzzle("20", "Win material", "8/8/8/8/3k3q/8/8/R5K1 w - - 0 1", ('a1a4',), 2),
    Puzzle("21", "Win material", "4k3/3q4/8/3N4/8/8/8/3RK3 w - - 0 1", ('d5f6',), 2),
    Puzzle("22", "Win material", "3r2k1/2r5/q6p/p2PpN2/Qbp1P3/6Pp/1P3R1R/5K2 b - - 13 42", ('c4c3',), 2),
    Puzzle("23", "Win material", "3rq3/1pp3p1/p1p2p1p/2P1kn2/8/P5P1/P2P1P1P/R1BQ2K1 w - - 1 20", ('c1b2',), 2),
    Puzzle("24", "Win material", "5Q2/3b4/2p5/6k1/1K2P1q1/8/3N4/8 w - - 3 58", ('d2f3',), 2),
    Puzzle("25", "Win material", "8/ppp1r1pk/2n2p2/5n1p/P1P2P2/1P1K1N1P/1R6/R7 b - - 0 35", ('e7e3',), 2),
    Puzzle("26", "Mate in 2", "6k1/8/8/8/8/8/R7/1R4K1 w - - 0 1", ('b1b7', 'g8h8', 'a2a8'), 2),
    Puzzle("27", "Mate in 2", "5rk1/7r/2Q3q1/p2PpN2/4P3/6PR/3b2K1/5R2 w - - 8 52", ('c6g6', 'h7g7', 'g6g7'), 2),
    Puzzle("28", "Mate in 2", "8/1k6/1pN3P1/p2Q4/P7/6P1/2P4K/1R6 w - - 1 51", ('d5d7', 'b7a8', 'd7a7'), 2),
    Puzzle("29", "Mate in 2", "Bn4nr/p3b2p/1k2bpp1/4B3/7P/2N2Q2/PPP1NPP1/R3K2R w KQ - 1 14",
           ('f3b7', 'b6a5', 'e5c7'), 2),
    Puzzle("30", "Mate in 2", "k7/2P5/P5R1/8/8/8/1P4p1/6K1 w - - 3 58", ('c7c8q', 'a8a7', 'c8b7'), 2),
    Puzzle("31", "Mate in 3", "2r5/8/p1k3p1/P7/1Q5p/1KN2P1P/1P6/R7 w - - 0 47",
           ('a1d1', 'c8b8', 'b4b8', 'g6g5', 'b8b6'), 3),
    Puzzle("32", "Mate in 3", "3R4/4n3/1Nk3r1/2P3Pp/2K3pP/8/5P1R/5B2 w - - 0 43",
           ('f1g2', 'e7d5', 'g2d5', 'c6c7', 'd8c8'), 3),
    Puzzle("33", "Mate in 3", "3rkbr1/ppp1nppp/2n5/4P3/2P3b1/1P2Kp2/P4PPP/RNB2B1R b - - 1 10",
           ('e7f5', 'e3f4', 'd8d4', 'f4g5', 'f8e7'), 3),
    Puzzle("34", "Mate in 3", "5b1r/1pN1pp1p/4B1p1/n3k3/4P1n1/8/PpP2PPP/R2Q1KR1 w - - 0 22",
           ('d1d5', 'e5f4', 'g2g3', 'f4f3', 'e4e5'), 3),
    Puzzle("35", "Mate in 3", "r3k2r/1p1n1ppp/p1p5/6q1/8/2P2n1P/PPK1BP2/R1b4R b kq - 1 20",
           ('g5d2', 'c2b3', 'd2b2', 'b3a4', 'b2a3'), 3),
)
