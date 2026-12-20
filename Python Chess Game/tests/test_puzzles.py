"""Checks for the tactic puzzles: the data is sound and ``PuzzleRun`` plays them correctly."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import puzzles
from chess_rules import Position, move_to_uci

# A two-rook ladder: 1. Rb7 (Kf8) 2. Ra8# - checked with Stockfish's "go mate 2".
LADDER = puzzles.Puzzle("test-ladder", "Mate in 2", "6k1/8/8/8/8/8/R7/1R4K1 w - - 0 1", ("b1b7", "g8f8", "a2a8"), 2)
# Back-rank mate in one; Ra8# is the only mate.
BACK_RANK = puzzles.Puzzle("test-back-rank", "Mate in 1", "6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", ("a1a8",), 1)


class PuzzleDataTests(unittest.TestCase):
    """Every shipped puzzle replays legally and ends the way its title says."""

    def test_there_are_plenty_of_puzzles_with_unique_keys(self) -> None:
        """At least 30 puzzles, each key used once, difficulties 1 to 3."""

        self.assertGreaterEqual(len(puzzles.PUZZLES), 30)
        self.assertEqual(len({puzzle.key for puzzle in puzzles.PUZZLES}), len(puzzles.PUZZLES))
        self.assertTrue(all(puzzle.difficulty in (1, 2, 3) for puzzle in puzzles.PUZZLES))

    def test_every_solution_is_legal_and_mates_end_in_mate(self) -> None:
        """Each solution replays move by move; "Mate in N" puzzles end in checkmate after N solver moves."""

        for puzzle in puzzles.PUZZLES:
            with self.subTest(puzzle=puzzle.key):
                position = Position.from_fen(puzzle.fen)
                self.assertIsNone(position.outcome())
                self.assertEqual(len(puzzle.solution) % 2, 1)  # it always ends on the solver's move
                for text in puzzle.solution:
                    position.push(position.parse_uci(text))
                if puzzle.title.startswith("Mate in"):
                    self.assertEqual(int(puzzle.title.split()[-1]), (len(puzzle.solution) + 1) // 2)
                    outcome = position.outcome()
                    assert outcome is not None
                    self.assertEqual(outcome.reason, "checkmate")

    def test_puzzles_are_sorted_easiest_first(self) -> None:
        """Difficulty never drops as the list goes on."""

        levels = [puzzle.difficulty for puzzle in puzzles.PUZZLES]
        self.assertEqual(levels, sorted(levels))


class PuzzleRunTests(unittest.TestCase):
    """Playing through a puzzle: right moves advance, wrong ones do not, mates always count."""

    def test_the_right_moves_solve_it_with_replies_played_for_you(self) -> None:
        """Each correct move plays the reply too, until the puzzle is solved."""

        run = puzzles.PuzzleRun(LADDER)
        self.assertEqual(run.solver, run.position.side)
        self.assertEqual(run.try_move(run.position.parse_uci("b1b7")), "correct")
        self.assertEqual(move_to_uci(run.position.last_move or 0), "g8f8")
        self.assertEqual(run.try_move(run.position.parse_uci("a2a8")), "solved")
        self.assertTrue(run.solved)

    def test_a_wrong_move_changes_nothing(self) -> None:
        """A legal but wrong move is refused and the position stays put."""

        run = puzzles.PuzzleRun(LADDER)
        before = run.position.fen()
        self.assertEqual(run.try_move(run.position.parse_uci("a2a7")), "wrong")
        self.assertEqual(run.position.fen(), before)
        self.assertEqual(run.mistakes, 1)

    def test_any_checkmate_counts(self) -> None:
        """A different mating move still solves the puzzle."""

        puzzle = puzzles.Puzzle("test-two-mates", "Mate in 1", "7k/4Q3/6K1/8/8/8/8/8 w - - 0 1", ("e7e8",), 1)
        run = puzzles.PuzzleRun(puzzle)
        self.assertEqual(run.try_move(run.position.parse_uci("e7h7")), "solved")

    def test_hint_points_at_the_piece_to_move(self) -> None:
        """The hint is the square the next solution move starts from."""

        run = puzzles.PuzzleRun(BACK_RANK)
        self.assertEqual(run.hint_square(), run.position.parse_uci("a1a8") & 127)
        run.try_move(run.position.parse_uci("a1a8"))
        self.assertIsNone(run.hint_square())

    def test_no_moves_after_solving(self) -> None:
        """Once solved, further moves are refused."""

        run = puzzles.PuzzleRun(BACK_RANK)
        run.try_move(run.position.parse_uci("a1a8"))
        self.assertEqual(run.try_move(0), "done")

    def test_puzzle_by_key(self) -> None:
        """Puzzles can be looked up by key (for the saved "solved" list)."""

        first = puzzles.PUZZLES[0]
        self.assertIs(puzzles.by_key(first.key), first)
        self.assertIsNone(puzzles.by_key("no-such-puzzle"))


if __name__ == "__main__":
    unittest.main()
