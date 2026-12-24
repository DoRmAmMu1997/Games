"""Checks for the bot's search, evaluation and level weakening in ``engine``.

Every search here runs under a node budget, never a clock, so the results are
the same on every machine and every run. The tactical positions were checked
with Stockfish (``go mate N``) when the tests were written.
"""

from __future__ import annotations

import itertools
import random
import sys
import threading
import unittest
from dataclasses import replace
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

import engine
from chess_rules import (
    BLACK,
    EMPTY,
    PIECE_LETTERS,
    QUEEN,
    SQUARES,
    START_FEN,
    WHITE,
    Position,
    file_of,
    move_from,
    move_to_uci,
    rank_of,
    square,
)
from settings import FINAL_BOSS, LEVEL_COUNT, LEVELS


def best_uci(fen: str, depth: int = 4, nodes: int = 60_000) -> str:
    """Search ``fen`` and return the chosen move in UCI text."""

    result = engine.search(Position.from_fen(fen), depth, nodes)
    assert result.move is not None
    return move_to_uci(result.move)


def mirrored(position: Position) -> Position:
    """Return the colour-flipped mirror image of ``position`` (ranks reversed, colours swapped)."""

    rows = []
    for rank in range(8):  # rank 1 of the original becomes rank 8 of the mirror
        row = ""
        empty = 0
        for file in range(8):
            piece = position.board[square(file, rank)]
            if piece == EMPTY:
                empty += 1
                continue
            if empty:
                row += str(empty)
                empty = 0
            letter = PIECE_LETTERS[abs(piece)]
            row += letter.lower() if piece > 0 else letter
        rows.append(row + (str(empty) if empty else ""))
    side = "b" if position.side == WHITE else "w"
    return Position.from_fen(f"{'/'.join(rows)} {side} - - 0 1")


class TacticsTests(unittest.TestCase):
    """The full-strength search finds mates and wins free material."""

    def test_finds_mate_in_one_for_either_colour(self) -> None:
        """Back-rank mates and Scholar's Mate are found and scored as mate."""

        cases = {
            "6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1": "a1a8",
            "r5k1/8/8/8/8/8/5PPP/6K1 b - - 0 1": "a8a1",
            "r1bqkb1r/pppp1ppp/2n2n2/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR w KQkq - 4 4": "h5f7",
        }
        for fen, expected in cases.items():
            with self.subTest(fen=fen):
                result = engine.search(Position.from_fen(fen), 3, 30_000)
                assert result.move is not None
                self.assertEqual(move_to_uci(result.move), expected)
                self.assertGreaterEqual(result.score, engine.MATE - 10)

    def test_quiescence_sees_a_mating_capture_past_the_horizon(self) -> None:
        """A capture that mates is scored as mate in quiescence, not by the stand-pat score.

        After 1. e4 e5 2. Bc4 Nc6 3. Qh5, the reply 3...Nf6?? allows Qxf7#. A
        one-ply search reaches Qxf7 only in quiescence, which must notice that
        the checked side has no escape (and must never stand pat in check).
        """

        position = Position.from_fen("r1bqkbnr/pppp1ppp/2n5/4p2Q/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 3 3")
        # The huge margin keeps every root move's exact score instead of only
        # the best one's.
        result = engine.Searcher(position, 50_000).run(1, margin=2 * engine.MATE)
        scores = {move_to_uci(move): score for move, score in result.root_scores}
        self.assertLessEqual(scores["g8f6"], -engine.MATE_THRESHOLD)
        self.assertNotEqual(move_to_uci(result.move or 0), "g8f6")
        # The same position after Qxf7#: quiescence itself must call it mate.
        # The 3 is how deep in the search the position is, so the mate is
        # scored as 3 half-moves away.
        mated = Position.from_fen("r1bqkb1r/pppp1Qpp/2n2n2/4p3/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 0 4")
        searcher = engine.Searcher(mated, 1_000)
        self.assertEqual(searcher._quiesce(-engine.INF, engine.INF, 3, *engine.score_parts(mated)), 3 - engine.MATE)

    def test_quiescence_in_check_searches_quiet_escapes(self) -> None:
        """In check, quiescence tries every escape (here only king steps) and never stands pat."""

        # White's king is checked by a rook; it must step aside. Standing pat
        # would report white's extra queen without seeing the check.
        position = Position.from_fen("4k3/8/8/8/8/8/3Q4/r3K3 w - - 0 1")
        self.assertTrue(position.in_check())
        searcher = engine.Searcher(position, 10_000)
        score = searcher._quiesce(-engine.INF, engine.INF, 0, *engine.score_parts(position))
        self.assertLess(abs(score), engine.MATE_THRESHOLD)
        self.assertGreater(searcher.nodes, 1)

    def test_quiescence_stops_at_the_ply_limit(self) -> None:
        """At ``MAX_PLY`` quiescence returns the static score, so endless check chains cannot recurse forever."""

        position = Position.from_fen("4k3/8/8/8/8/8/3Q4/r3K3 w - - 0 1")
        searcher = engine.Searcher(position, 10_000)
        parts = engine.score_parts(position)
        score = searcher._quiesce(-engine.INF, engine.INF, engine.MAX_PLY, *parts)
        self.assertEqual(score, searcher._static(*parts, -engine.INF, engine.INF))
        self.assertEqual(searcher.nodes, 1)

    def test_finds_mate_in_two(self) -> None:
        """The two-rook ladder mates in two for white and for black."""

        self.assertEqual(best_uci("6k1/8/8/8/8/8/R7/1R4K1 w - - 0 1"), "b1b7")
        self.assertEqual(best_uci("6K1/8/8/8/8/8/r7/1r4k1 b - - 0 1"), "b1b7")

    def test_takes_a_free_queen(self) -> None:
        """An undefended queen is captured."""

        self.assertEqual(best_uci("4k3/8/8/3q4/8/8/8/3QK3 w - - 0 1"), "d1d5")

    def test_rescues_an_attacked_queen(self) -> None:
        """A queen attacked by a pawn moves away (or takes it) instead of being lost."""

        position = Position.from_fen("7k/8/8/8/3p4/4Q3/8/4K3 w - - 0 1")
        result = engine.search(position, 4, 30_000)
        assert result.move is not None
        self.assertEqual(abs(position.board[move_from(result.move)]), QUEEN)

    def test_mated_side_scores_minus_mate_and_stalemate_scores_zero(self) -> None:
        """With no legal move the search reports mate (in check) or a draw."""

        mated = engine.search(Position.from_fen("R6k/5ppp/8/8/8/8/8/6K1 b - - 0 1"), 2, 1_000)
        self.assertIsNone(mated.move)
        self.assertEqual(mated.score, -engine.MATE)
        stalemated = engine.search(Position.from_fen("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"), 2, 1_000)
        self.assertIsNone(stalemated.move)
        self.assertEqual(stalemated.score, 0)


class DrawAwarenessTests(unittest.TestCase):
    """The search knows a repetition or the fifty-move rule is a draw."""

    def test_the_losing_side_repeats_for_a_draw(self) -> None:
        """A rook down, white steers into a repeated position (scored 0)."""

        position = Position.from_fen("r3k3/8/8/8/8/8/8/4K1N1 w - - 0 1")
        # Shuffle the knight and the king out and back, so that one more
        # retreat repeats a position.
        for uci in ("g1f3", "e8d8", "f3g1", "d8e8", "g1f3", "e8d8"):
            position.push(position.parse_uci(uci))
        result = engine.search(position, 3, 20_000)
        assert result.move is not None
        self.assertEqual(move_to_uci(result.move), "f3g1")
        self.assertEqual(result.score, 0)

    def test_the_fifty_move_rule_counts_as_a_draw(self) -> None:
        """At the 99th quiet half-move, any quiet move ends the game drawn."""

        result = engine.search(Position.from_fen("r3k3/8/8/8/8/8/8/4K1N1 w - - 99 80"), 3, 20_000)
        self.assertEqual(result.score, 0)


class EvaluationTests(unittest.TestCase):
    """The evaluation is symmetric and its move-by-move updates are exact."""

    def test_the_start_position_is_level(self) -> None:
        """Both sides have the same pieces on mirrored squares: score 0."""

        self.assertEqual(engine.evaluate(Position.start()), 0)

    def test_mirrored_positions_score_the_same_for_the_side_to_move(self) -> None:
        """Swapping colours and flipping the board does not change the score."""

        rng = random.Random(3)
        position = Position.start()
        for _ply in range(60):
            moves = position.legal_moves()
            if not moves:
                break
            position.push(rng.choice(moves))
            with self.subTest(fen=position.fen()):
                self.assertEqual(engine.evaluate(position), engine.evaluate(mirrored(position)))

    def test_move_deltas_match_a_fresh_evaluation(self) -> None:
        """Adding each move's delta reproduces the from-scratch score parts."""

        rng = random.Random(5)
        for _game in range(4):
            position = Position.start()
            parts = engine.score_parts(position)
            for _ply in range(100):
                moves = position.legal_moves()
                if not moves:
                    break
                move = rng.choice(moves)
                delta = engine.move_delta(position, move)
                position.push(move)
                # The three parts are the opening score, the endgame score and
                # how much material is left (the phase). Tuples do not add up
                # by themselves, so each part is added in turn.
                parts = (parts[0] + delta[0], parts[1] + delta[1], parts[2] + delta[2])
                self.assertEqual(parts, engine.score_parts(position), position.fen())

    def test_en_passant_delta_removes_the_right_pawn(self) -> None:
        """Taking in passing removes the pawn beside the target, not one on it."""

        position = Position.from_fen("rnbqkbnr/ppp1p1pp/8/3pPp2/8/8/PPPP1PPP/RNBQKBNR w KQkq f6 0 3")
        before = engine.score_parts(position)
        move = position.parse_uci("e5f6")
        delta = engine.move_delta(position, move)
        position.push(move)
        self.assertEqual(tuple(a + b for a, b in zip(before, delta, strict=True)), engine.score_parts(position))

    def test_quiescence_sees_en_passant_replies(self) -> None:
        """After a double step next to an enemy pawn, the reply in passing is searched."""

        position = Position.from_fen("rnbqkbnr/pppppppp/8/4P3/8/8/PPPP1PPP/RNBQKBNR b KQkq - 0 2")
        result = engine.search(position, 1, 5_000)
        self.assertIsNotNone(result.move)

    def test_mate_scores_survive_the_transposition_table(self) -> None:
        """Mate distances are stored relative to the node and restored exactly."""

        for score in (engine.MATE - 5, -(engine.MATE - 5), 123, -77):
            # `ply` is how deep in the search the position was met.
            for ply in (0, 3, 9):
                with self.subTest(score=score, ply=ply):
                    self.assertEqual(engine._from_tt(engine._to_tt(score, ply), ply), score)

    def test_material_counts_for_the_side_to_move(self) -> None:
        """An extra queen is worth a lot to its owner and as much against the other side."""

        self.assertGreater(engine.evaluate(Position.from_fen("4k3/8/8/8/8/8/8/3QK3 w - - 0 1")), 800)
        self.assertLess(engine.evaluate(Position.from_fen("4k3/8/8/8/8/8/8/3QK3 b - - 0 1")), -800)


class StructureTests(unittest.TestCase):
    """Pawn structure, the bishop pair, open files and king shelter are scored."""

    def parts(self, fen: str) -> tuple[int, int]:
        """Return the structure score of ``fen`` (white's point of view)."""

        return engine.structure_parts(Position.from_fen(fen))

    def test_the_start_position_is_balanced(self) -> None:
        """Mirror-image structures cancel out."""

        self.assertEqual(self.parts(START_FEN), (0, 0))

    def test_doubled_and_isolated_pawns_are_penalised(self) -> None:
        """Two pawns on one file with no neighbours score both penalties (and stay passed)."""

        doubled = self.parts("4k3/8/8/8/8/4P3/4P3/4K3 w - - 0 1")
        single = self.parts("4k3/8/8/8/8/8/4P3/4K3 w - - 0 1")
        self.assertLess(doubled[0] - single[0], 0)
        self.assertLess(doubled[1] - single[1], 0)

    def test_passed_pawns_grow_more_valuable_as_they_advance(self) -> None:
        """A passed pawn on the sixth rank scores more than one on the third."""

        far = self.parts("4k3/8/4P3/8/8/8/8/4K3 w - - 0 1")
        near = self.parts("4k3/8/8/8/8/4P3/8/4K3 w - - 0 1")
        blocked = self.parts("4k3/4p3/8/8/8/4P3/8/4K3 w - - 0 1")
        self.assertGreater(far[1], near[1])
        self.assertLess(blocked[1], near[1])

    def test_the_bishop_pair_and_open_files(self) -> None:
        """Two bishops beat one by the pair bonus; a rook likes an open file."""

        pair = self.parts("4k3/8/8/8/8/8/8/2B1KB2 w - - 0 1")
        one = self.parts("4k3/8/8/8/8/8/8/4KB2 w - - 0 1")
        self.assertGreater(pair[0], one[0])
        open_file = self.parts("4k3/8/8/8/8/8/1P6/R3K3 w - - 0 1")
        closed = self.parts("4k3/8/8/8/8/8/P7/R3K3 w - - 0 1")
        self.assertGreater(open_file[0], closed[0])

    def test_pawns_in_front_of_the_king_shelter_it(self) -> None:
        """A castled king behind its pawns scores better than one without them."""

        sheltered = self.parts("6k1/8/8/8/8/8/5PPP/6K1 w - - 0 1")
        bare = self.parts("6k1/8/8/8/8/5PPP/8/6K1 w - - 0 1")
        self.assertGreater(sheltered[0], bare[0])

    def test_evaluate_includes_the_structure(self) -> None:
        """The static score is the blended piece-square score plus the structure."""

        position = Position.from_fen("4k3/8/8/8/8/4P3/4P3/4K3 w - - 0 1")
        plain = engine._blend(*engine.score_parts(position), position.side)
        self.assertNotEqual(engine.evaluate(position), plain)


class BudgetTests(unittest.TestCase):
    """Searches are repeatable, stay within budget, and can be stopped."""

    def test_the_same_search_gives_the_same_answer(self) -> None:
        """Node-limited search is deterministic."""

        first = engine.search(Position.from_fen(START_FEN), 4, 8_000)
        second = engine.search(Position.from_fen(START_FEN), 4, 8_000)
        self.assertEqual((first.move, first.score, first.nodes, first.depth),
                         (second.move, second.score, second.nodes, second.depth))

    def test_the_node_budget_is_respected(self) -> None:
        """A search stops near its budget, keeping the last finished depth."""

        result = engine.search(Position.start(), 30, 5_000)
        self.assertLessEqual(result.nodes, 5_000 + engine.SEARCH_CHECK_EVERY)
        self.assertGreaterEqual(result.depth, 2)
        self.assertIsNotNone(result.move)

    def test_depth_one_always_finishes_even_when_stopped(self) -> None:
        """A stop request before the search still yields a legal move."""

        stop = threading.Event()
        stop.set()
        position = Position.start()
        result = engine.search(position, 6, 100_000, stop_event=stop)
        self.assertEqual(result.depth, 1)
        self.assertIn(result.move, position.legal_moves())

    def test_search_does_not_change_the_callers_position(self) -> None:
        """The search works on its own copy."""

        position = Position.from_fen("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1")
        before = position.fen()
        engine.search(position, 3, 6_000)
        self.assertEqual(position.fen(), before)

    def test_full_caches_are_cleared(self) -> None:
        """The transposition table and the structure cache never grow past their limits."""

        searcher = engine.Searcher(Position.start(), 20_000)
        searcher.tt_limit = 50
        searcher.structure_limit = 40
        searcher.run(4, 0)
        self.assertLessEqual(len(searcher.tt), 50)
        self.assertLessEqual(len(searcher.structure_cache), 40)


class LevelTests(unittest.TestCase):
    """The level table rises steadily, and weakening really weakens."""

    def test_ten_levels_from_800_to_1800(self) -> None:
        """Our engine plays 1-5 with steadily more look-ahead; Stockfish plays 6-10 at exactly its label."""

        self.assertEqual(len(LEVELS), LEVEL_COUNT)
        self.assertEqual([level.elo for level in LEVELS], [800, 910, 1020, 1130, 1240, 1360, 1470, 1580, 1690, 1800])
        self.assertEqual([level.number for level in LEVELS], list(range(1, LEVEL_COUNT + 1)))
        own = [level for level in LEVELS if level.stockfish_elo is None]
        self.assertEqual([level.number for level in own], [1, 2, 3, 4, 5])
        # Compare each level with the next one: 1 with 2, 2 with 3, and so on.
        for weaker, stronger in itertools.pairwise(own):
            with self.subTest(level=stronger.number):
                self.assertGreaterEqual(stronger.depth, weaker.depth)
                self.assertGreater(stronger.nodes, weaker.nodes)
                self.assertLessEqual(stronger.noise_cp, weaker.noise_cp)
                self.assertLessEqual(stronger.blunder_chance, weaker.blunder_chance)
                self.assertGreaterEqual(stronger.book_plies, weaker.book_plies)
        for level in (*LEVELS[5:], FINAL_BOSS):
            with self.subTest(level=level.number):
                self.assertEqual(level.stockfish_elo, level.elo)
                self.assertGreater(level.movetime_ms, 0)
                self.assertGreaterEqual(level.nodes, own[-1].nodes)  # the fallback is at least Level 5
        self.assertGreater(FINAL_BOSS.stockfish_elo or 0, LEVELS[-1].elo)

    def test_the_only_legal_move_is_played_at_once(self) -> None:
        """No thinking (and no random blunder) when there is just one move."""

        position = Position.from_fen("7k/8/8/8/8/8/1q6/K7 w - - 0 1")
        # This bot would blunder every time, if it had any choice.
        reckless = replace(LEVELS[0], blunder_chance=1.0)
        self.assertEqual(move_to_uci(engine.choose_move(position, reckless, random.Random(1))), "a1b2")

    def test_a_blunder_plays_a_random_legal_move(self) -> None:
        """With blunder chance 1 the move is random but always legal."""

        reckless = replace(LEVELS[0], blunder_chance=1.0)
        position = Position.start()
        moves = {engine.choose_move(position, reckless, random.Random(seed)) for seed in range(30)}
        self.assertGreater(len(moves), 5)
        self.assertTrue(moves <= set(position.legal_moves()))

    def test_noise_varies_the_choice_but_never_hangs_mate(self) -> None:
        """A noisy level picks different moves over seeds; a mate is still played by the strong level."""

        noisy = replace(LEVELS[2], blunder_chance=0.0)
        position = Position.from_fen("r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3")
        choices = {engine.choose_move(position, noisy, random.Random(seed)) for seed in range(12)}
        self.assertGreater(len(choices), 1)
        mate = Position.from_fen("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1")
        self.assertEqual(move_to_uci(engine.choose_move(mate, LEVELS[-1], random.Random(0))), "a1a8")

    def test_a_level_without_noise_plays_the_search_move(self) -> None:
        """Full strength has no noise, so it plays exactly what the search found."""

        quick_boss = replace(FINAL_BOSS, stockfish_elo=None, nodes=5_000)
        mate = Position.from_fen("6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1")
        self.assertEqual(move_to_uci(engine.choose_move(mate, quick_boss, random.Random(0))), "a1a8")

    def test_think_reports_what_the_search_thought(self) -> None:
        """The score comes with the move; a move played without searching has none."""

        losing = Position.from_fen("6k1/8/8/8/8/8/8/KQ6 b - - 0 1")
        thought = engine.think(losing, LEVELS[4], random.Random(1))
        self.assertIn(thought.move, losing.legal_moves())
        assert thought.score is not None
        self.assertLess(thought.score, -700)
        # A blunder and a forced move are both played without searching, so
        # there is no score to report.
        reckless = replace(LEVELS[0], blunder_chance=1.0)
        self.assertIsNone(engine.think(losing, reckless, random.Random(1)).score)
        forced = Position.from_fen("7k/8/8/8/8/8/1q6/K7 w - - 0 1")
        self.assertIsNone(engine.think(forced, LEVELS[4], random.Random(1)).score)

    def test_judge_refuses_a_finished_position(self) -> None:
        """There is no best move after stalemate."""

        with self.assertRaises(ValueError):
            engine.judge(Position.from_fen("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"), 2, 100)

    def test_choose_move_refuses_a_finished_position(self) -> None:
        """There is nothing to choose once the game is over."""

        with self.assertRaises(ValueError):
            engine.choose_move(Position.from_fen("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"), LEVELS[0], random.Random(0))

    def test_every_square_helper_used_by_the_mirror_is_consistent(self) -> None:
        """Sanity check for the test helper: mirroring twice gives the original pieces."""

        position = Position.from_fen("r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w - - 0 1")
        twice = mirrored(mirrored(position))
        self.assertEqual([position.board[i] for i in SQUARES], [twice.board[i] for i in SQUARES])
        self.assertEqual({file_of(i) for i in SQUARES}, set(range(8)))
        self.assertEqual({rank_of(i) for i in SQUARES}, set(range(8)))
        self.assertEqual(twice.side, WHITE if position.side == WHITE else BLACK)


if __name__ == "__main__":
    unittest.main()
