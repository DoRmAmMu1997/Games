"""Tactic puzzles: find the winning move (or the mate) and the game plays the replies.

Every position comes from games the bot played against itself, so the puzzles
are original. Each was then checked with Stockfish using two "principal
variations" (its best two moves): a position became a puzzle only when one
move was clearly best, either a forced mate in one to three moves, or a
material win of at least 2.5 pawns from a position that was otherwise level.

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
    """One puzzle: a start position, its solution (UCI moves), a title and a difficulty from 1 to 3."""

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
            self.position.push(move)
            outcome = self.position.outcome()
            mated = outcome is not None and outcome.reason == "checkmate"
            if move == expected or mated:
                self.step += 1
                if mated or self.step >= len(self.puzzle.solution):
                    self.solved = True
                    return "solved"
                self.position.push(self.position.parse_uci(self.puzzle.solution[self.step]))
                self.step += 1
                return "correct"
            self.position.pop()
        self.mistakes += 1
        return "wrong"

    def hint_square(self) -> int | None:
        """Return the square of the piece the solver should move next (None once solved)."""

        expected = self._expected()
        return None if expected is None else move_from(expected)


def by_key(key: str) -> Puzzle | None:
    """Return the puzzle with ``key``, or None."""

    return next((puzzle for puzzle in PUZZLES if puzzle.key == key), None)


# Easiest first. Generated and checked as the module docstring describes.
PUZZLES: tuple[Puzzle, ...] = (
    Puzzle("p01", "Mate in 1", "5k1r/1p2p2p/6p1/p4p2/8/8/PP1rN2q/1R2K3 b - - 1 31", ('h2e2',), 1),
    Puzzle("p02", "Mate in 1", "rnbq1bnr/pp1k1pp1/2p5/3PQ2p/5P2/3B1N2/PPPP2PP/RNB1K2R w KQ - 0 8", ('d3f5',), 1),
    Puzzle("p03", "Win material", "6k1/ppp3p1/5p1N/2P2n1p/P2n1P2/1P2r2P/1R1K4/5R2 b - - 8 43", ('g7h6',), 1),
    Puzzle("p04", "Win material", "8/5p2/1pR5/5k1p/1p3P2/5r1p/rB3P1K/1R6 b - - 17 50", ('f3f2',), 1),
    Puzzle("p05", "Win material", "r1b4r/1p1pk1p1/p7/3q3p/P5n1/6P1/1P1QPP1P/2R1KBR1 w - - 0 21", ('d2d5',), 1),
    Puzzle("p06", "Win material", "3rq3/1pp3p1/p1p2p1p/2P1kn2/8/P5P1/P2P1P1P/R1BQ2K1 w - - 1 20", ('c1b2',), 2),
    Puzzle("p07", "Win material", "8/ppp1r1pk/2n2p2/5n1p/P1P2P2/1P1K1N1P/1R6/R7 b - - 0 35", ('e7e3',), 2),
)
