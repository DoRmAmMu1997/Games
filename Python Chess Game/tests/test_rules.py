"""Rule-by-rule checks for the UI-free chess rules in ``chess_rules``."""

from __future__ import annotations

import random
import sys
import unittest
from pathlib import Path

GAME_DIR = Path(__file__).resolve().parents[1]
if str(GAME_DIR) not in sys.path:
    sys.path.insert(0, str(GAME_DIR))

from chess_rules import (
    BLACK,
    START_FEN,
    WHITE,
    Position,
    move_to_uci,
    parse_square,
    square_name,
)


def play(position: Position, *sans: str) -> Position:
    """Push each SAN move in turn and return the same position for chaining."""

    for san in sans:
        position.push(position.parse_san(san))
    return position


def legal_ucis(position: Position) -> set[str]:
    """Return the legal moves of ``position`` in UCI text form."""

    return {move_to_uci(move) for move in position.legal_moves()}


class FenTests(unittest.TestCase):
    """FEN text is read, validated and written back faithfully."""

    def test_round_trip_keeps_every_field(self) -> None:
        """Reading a FEN and writing it again gives the same text."""

        for fen in (
            START_FEN,
            "r3k2r/p1ppqpb1/bn2pnp1/3PN3/1p2P3/2N2Q1p/PPPBBPPP/R3K2R w KQkq - 0 1",
            "rnbq1k1r/pp1Pbppp/2p5/8/2B5/8/PPP1NnPP/RNBQK2R w KQ - 1 8",
            "rnbqkbnr/ppp1p1pp/8/3pPp2/8/8/PPPP1PPP/RNBQKBNR w KQkq f6 0 3",
        ):
            with self.subTest(fen=fen):
                self.assertEqual(Position.from_fen(fen).fen(), fen)

    def test_missing_move_counters_default_to_zero_and_one(self) -> None:
        """Four-field FENs (no counters) are accepted, as many books print them."""

        self.assertEqual(Position.from_fen("8/8/8/4k3/8/8/8/4K3 w - -").fen(), "8/8/8/4k3/8/8/8/4K3 w - - 0 1")

    def test_an_en_passant_square_nobody_can_use_is_dropped(self) -> None:
        """After 1. e4 no black pawn can capture on e3, so the FEN shows "-"."""

        position = play(Position.start(), "e4")
        self.assertEqual(position.fen(), "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1")

    def test_damaged_fens_are_rejected(self) -> None:
        """Every kind of impossible or malformed FEN raises ValueError."""

        # Each FEN has one thing wrong with it, named by its label.
        bad = {
            "empty": "",
            "too few ranks": "8/8/8/8/8/8/4K2k w - - 0 1",
            "rank too long": "9/8/8/8/8/8/8/4K2k w - - 0 1",
            "rank too short": "7/8/8/8/8/8/8/4K2k w - - 0 1",
            "unknown piece": "8/8/8/8/8/8/8/4K2x w - - 0 1",
            "no black king": "8/8/8/8/8/8/8/4K3 w - - 0 1",
            "two white kings": "8/8/8/8/8/8/8/K3K2k w - - 0 1",
            "pawn on the last rank": "P7/8/8/8/8/8/8/4K2k w - - 0 1",
            "bad side": "8/8/8/8/8/8/8/4K2k x - - 0 1",
            "castling without a rook": "8/8/8/8/8/8/8/4K2k w K - 0 1",
            "castling letters repeated": "r3k2r/8/8/8/8/8/8/R3K2R w KK - 0 1",
            "en passant on the wrong rank": "8/8/8/8/4P3/8/8/4K2k w - e3 0 1",
            "en passant with no pawn behind it": "8/8/8/8/8/8/8/4K2k w - e6 0 1",
            "negative halfmove clock": "8/8/8/8/8/8/8/4K2k w - - -1 1",
            "fullmove zero": "8/8/8/8/8/8/8/4K2k w - - 0 0",
            "side not to move is in check": "4k3/8/8/8/8/8/8/4R1K1 w - - 0 1",
            "counter not a number": "8/8/8/8/8/8/8/4K2k w - - x 1",
        }
        for label, fen in bad.items():
            with self.subTest(label), self.assertRaises(ValueError):
                Position.from_fen(fen)


class SpecialMoveTests(unittest.TestCase):
    """Castling, en passant and promotion follow the full rules."""

    def test_castling_both_ways_moves_king_and_rook(self) -> None:
        """O-O and O-O-O put the king and rook on their castled squares."""

        short = play(Position.from_fen("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1"), "O-O")
        self.assertEqual(short.fen(), "r3k2r/8/8/8/8/8/8/R4RK1 b kq - 1 1")
        long = play(Position.from_fen("r3k2r/8/8/8/8/8/8/R3K2R b KQkq - 0 1"), "O-O-O")
        self.assertEqual(long.fen(), "2kr3r/8/8/8/8/8/8/R3K2R w KQ - 1 2")

    def test_no_castling_out_of_through_or_into_check(self) -> None:
        """The king may not castle while attacked or across an attacked square."""

        cases = {
            "out of check": "4r1k1/8/8/8/8/8/8/R3K2R w KQ - 0 1",
            "through check": "5rk1/8/8/8/8/8/8/R3K2R w KQ - 0 1",
            "into check": "1k4r1/8/8/8/8/8/8/R3K2R w KQ - 0 1",
        }
        for label, fen in cases.items():
            with self.subTest(label):
                self.assertNotIn("e1g1", legal_ucis(Position.from_fen(fen)))
        # Queenside only needs b1 empty, not safe: a rook eyeing b1 does not stop O-O-O.
        self.assertIn("e1c1", legal_ucis(Position.from_fen("1r4k1/8/8/8/8/8/8/R3K2R w KQ - 0 1")))

    def test_castling_rights_are_lost_by_king_rook_and_capture(self) -> None:
        """Moving the king or a rook, or losing a rook, removes that right."""

        start = "r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1"
        self.assertIn(" kq ", play(Position.from_fen(start), "Ke2").fen())
        self.assertIn(" Kkq ", play(Position.from_fen(start), "Ra2").fen())
        self.assertIn(" Qkq ", play(Position.from_fen(start), "Rh2").fen())
        captured = play(Position.from_fen("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1"), "Rxh8+")
        self.assertIn(" Qq ", captured.fen())

    def test_en_passant_is_offered_once_and_removes_the_pawn(self) -> None:
        """A double step can be taken in passing on the very next move only."""

        position = play(Position.start(), "e4", "a6", "e5", "d5")
        self.assertIn("e5d6", legal_ucis(position))
        play(position, "exd6")
        self.assertEqual(position.piece_at(parse_square("d5")), 0)
        late = play(Position.start(), "e4", "a6", "e5", "d5", "h3", "h6")
        self.assertNotIn("e5d6", legal_ucis(late))

    def test_en_passant_that_exposes_the_king_is_illegal(self) -> None:
        """Taking in passing may not uncover a rook check along the rank."""

        position = Position.from_fen("8/8/8/KPp4r/8/8/8/7k w - c6 0 1")
        self.assertNotIn("b5c6", legal_ucis(position))

    def test_a_pinned_pawn_gives_no_en_passant_right(self) -> None:
        """A double step next to a pinned pawn is not an en-passant chance, in the FEN or the hash.

        FIDE counts positions as repeated when the same moves are possible, so a
        capture that would be illegal must not make two equal positions differ.
        """

        position = Position.from_fen("kn2r3/3p4/8/4P3/8/8/8/4K1N1 b - - 0 1")
        play(position, "d5")
        self.assertEqual(position.en_passant, 0)
        self.assertEqual(position.fen().split()[3], "-")
        self.assertEqual(position.zobrist, position.compute_hash())
        # Two laps of knight moves bring the position back twice more: three
        # times in all, but only if the first time counts as equal.
        for _lap in range(2):
            play(position, "Nf3", "Nc6", "Ng1", "Nb8")
        self.assertEqual(position.repetition_count(), 3)
        outcome = position.outcome()
        assert outcome is not None
        self.assertEqual(outcome.reason, "threefold_repetition")
        loaded = Position.from_fen("kn2r3/8/8/3pP3/8/8/8/4K1N1 w - d6 0 2")
        self.assertEqual((loaded.en_passant, loaded.fen().split()[3]), (0, "-"))
        # An unpinned pawn beside it still may take, from a move or from a FEN.
        free = play(Position.from_fen("kn5r/3p4/8/4P3/8/8/8/4K1N1 b - - 0 1"), "d5")
        self.assertEqual(square_name(free.en_passant), "d6")
        self.assertIn("e5d6", legal_ucis(free))
        self.assertEqual(Position.from_fen(free.fen()).fen(), free.fen())

    def test_promotion_offers_all_four_pieces(self) -> None:
        """A pawn reaching the last rank may become a queen, rook, bishop or knight."""

        position = Position.from_fen("8/4P3/8/8/8/8/8/k3K3 w - - 0 1")
        self.assertEqual({u for u in legal_ucis(position) if u.startswith("e7")}, {"e7e8q", "e7e8r", "e7e8b", "e7e8n"})
        play(position, "e8=N")
        self.assertEqual(position.fen(), "4N3/8/8/8/8/8/8/k3K3 b - - 0 1")


class OutcomeTests(unittest.TestCase):
    """Checkmate, stalemate and every automatic draw end the game."""

    def test_fools_mate_is_checkmate_for_black(self) -> None:
        """1. f3 e5 2. g4 Qh4# ends the game 0-1."""

        position = play(Position.start(), "f3", "e5", "g4")
        mate = position.parse_san("Qh4")
        self.assertEqual(position.san(mate), "Qh4#")
        position.push(mate)
        outcome = position.outcome()
        assert outcome is not None
        self.assertEqual((outcome.result, outcome.reason, outcome.winner), ("0-1", "checkmate", BLACK))

    def test_stalemate_is_a_draw(self) -> None:
        """A side with no legal move and no check is stalemated."""

        outcome = Position.from_fen("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1").outcome()
        assert outcome is not None
        self.assertEqual((outcome.result, outcome.reason, outcome.winner), ("1/2-1/2", "stalemate", None))

    def test_insufficient_material(self) -> None:
        """Bare kings, a lone minor piece, or same-coloured bishops cannot mate."""

        # Bare kings, king and knight, king and bishop, and one bishop each on
        # squares of the same colour.
        drawn = [
            "8/8/8/4k3/8/8/8/4K3 w - - 0 1",
            "8/8/8/4k3/8/8/8/4KN2 w - - 0 1",
            "8/8/8/4k3/8/8/8/4KB2 w - - 0 1",
            "8/8/4b3/4k3/8/8/8/4KB2 w - - 0 1",
        ]
        for fen in drawn:
            with self.subTest(fen=fen):
                outcome = Position.from_fen(fen).outcome()
                assert outcome is not None
                self.assertEqual(outcome.reason, "insufficient_material")
        # Bishops on opposite colours, two knights, and a pawn: mate is still
        # possible, however unlikely, so the game goes on.
        playable = ("8/8/3b4/4k3/8/8/8/4KB2 w - - 0 1", "8/8/8/4k3/8/8/8/3NKN2 w - - 0 1",
                    "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1")
        for fen in playable:
            with self.subTest(fen=fen):
                self.assertIsNone(Position.from_fen(fen).outcome())

    def test_fifty_move_rule(self) -> None:
        """A hundred half-moves without a capture or pawn move draw the game."""

        position = Position.from_fen("8/8/8/4k3/8/8/4P3/R3K3 w - - 99 80")
        play(position, "Ra2")
        outcome = position.outcome()
        assert outcome is not None
        self.assertEqual(outcome.reason, "fifty_move")
        pawn_move = Position.from_fen("8/8/8/4k3/8/8/4P3/R3K3 w - - 99 80")
        play(pawn_move, "e3")
        self.assertIsNone(pawn_move.outcome())

    def test_threefold_repetition(self) -> None:
        """The same position three times with the same side to move is a draw."""

        position = Position.start()
        play(position, "Nf3", "Nf6", "Ng1", "Ng8", "Nf3", "Nf6", "Ng1")
        self.assertIsNone(position.outcome())
        play(position, "Ng8")
        outcome = position.outcome()
        assert outcome is not None
        self.assertEqual(outcome.reason, "threefold_repetition")
        self.assertEqual(position.repetition_count(), 3)


class NotationTests(unittest.TestCase):
    """SAN and UCI notation are produced and read correctly."""

    def test_san_disambiguation_by_file_rank_or_both(self) -> None:
        """Two pieces reaching one square name their file, rank, or both."""

        knights = Position.from_fen("4k3/8/8/8/8/5N2/8/1N2K3 w - - 0 1")
        to_d2 = {knights.san(m) for m in knights.legal_moves() if move_to_uci(m)[2:] == "d2"}
        self.assertEqual(sorted(san for san in to_d2 if san.startswith("N")), ["Nbd2", "Nfd2"])
        rooks = Position.from_fen("4k3/8/8/R7/8/8/8/R3K3 w - - 0 1")
        self.assertEqual(sorted(rooks.san(m) for m in rooks.legal_moves() if move_to_uci(m)[2:] == "a3"),
                         ["R1a3", "R5a3"])
        queens = Position.from_fen("4k3/8/8/8/8/Q7/8/Q1Q1K3 w - - 0 1")
        self.assertIn("Qa1b2", {queens.san(m) for m in queens.legal_moves()})

    def test_san_for_captures_checks_and_castling(self) -> None:
        """Pawn captures name the file; checks get "+"; castling is O-O."""

        position = play(Position.start(), "e4", "d5")
        self.assertEqual(position.san(position.parse_uci("e4d5")), "exd5")
        check = Position.from_fen("4k3/8/8/8/8/8/8/R3K3 w Q - 0 1")
        self.assertEqual(check.san(check.parse_uci("a1a8")), "Ra8+")
        self.assertEqual(check.san(check.parse_uci("e1c1")), "O-O-O")

    def test_parse_san_accepts_common_variants(self) -> None:
        """Check marks, zeros for castling and a missing "=" are all understood."""

        position = Position.from_fen("r3k2r/1P6/8/8/8/8/8/R3K2R w KQkq - 0 1")
        self.assertEqual(move_to_uci(position.parse_san("0-0")), "e1g1")
        self.assertEqual(move_to_uci(position.parse_san("O-O-O+")), "e1c1")
        self.assertEqual(move_to_uci(position.parse_san("b8Q+")), "b7b8q")
        self.assertEqual(move_to_uci(position.parse_san("b8=N")), "b7b8n")

    def test_parse_rejects_illegal_and_ambiguous_moves(self) -> None:
        """A move that is not legal, or needs disambiguation, raises ValueError."""

        knights = Position.from_fen("4k3/8/8/8/8/5N2/8/1N2K3 w - - 0 1")
        for text in ("Nd2", "Qh5", "e5", "", "zz"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                knights.parse_san(text)
        for text in ("e2e4", "b1b3", "a", "e7e8x"):
            with self.subTest(text=text), self.assertRaises(ValueError):
                knights.parse_uci(text)

    def test_square_names_round_trip(self) -> None:
        """Every square name converts to an index and back."""

        for name in ("a1", "h1", "e4", "a8", "h8"):
            self.assertEqual(square_name(parse_square(name)), name)
        for bad in ("i1", "a9", "", "e44"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                parse_square(bad)


class StateIntegrityTests(unittest.TestCase):
    """Pushing and popping moves never corrupts the position."""

    def test_random_games_pop_back_to_the_start_and_keep_the_hash_honest(self) -> None:
        """After every push the incremental hash equals a fresh hash of the FEN."""

        rng = random.Random(7)
        for _game in range(6):
            position = Position.start()
            fens = [position.fen()]
            for _ply in range(120):
                moves = position.legal_moves()
                if not moves or position.outcome() is not None:
                    break
                position.push(rng.choice(moves))
                fens.append(position.fen())
                # Beginner note: the hash is one number that stands for the
                # whole position. It is updated a little with every move, which
                # is fast but easy to get wrong, so it is compared with a hash
                # worked out from nothing.
                self.assertEqual(position.zobrist, Position.from_fen(position.fen()).zobrist)
            # Now undo the whole game, one move at a time.
            while len(fens) > 1:
                fens.pop()
                position.pop()
                self.assertEqual(position.fen(), fens[-1])

    def test_side_to_move_and_check_flags(self) -> None:
        """``side`` flips each move and ``in_check`` sees the attacked king."""

        position = Position.start()
        self.assertEqual(position.side, WHITE)
        play(position, "e4")
        self.assertEqual(position.side, BLACK)
        self.assertTrue(Position.from_fen("4k3/8/8/8/8/8/8/4R1K1 b - - 0 1").in_check())

    def test_null_move_passes_the_turn_and_pops_back(self) -> None:
        """A null move flips the side, clears en passant, and pops back exactly."""

        position = play(Position.start(), "e4", "a6", "e5", "d5")
        before = (position.fen(), position.zobrist, position.move_count)
        position.push_null()
        self.assertEqual(position.side, BLACK)
        self.assertEqual(position.en_passant, 0)
        self.assertEqual(position.zobrist, position.compute_hash())
        self.assertEqual(position.repetition_count(), 1)
        position.pop_null()
        self.assertEqual((position.fen(), position.zobrist, position.move_count), before)

    def test_pop_with_nothing_to_undo_raises(self) -> None:
        """Popping past the starting position is a programming error."""

        with self.assertRaises(IndexError):
            Position.start().pop()

    def test_copy_is_independent(self) -> None:
        """A copy can be played on without touching the original."""

        original = play(Position.start(), "e4")
        clone = original.copy()
        play(clone, "e5")
        self.assertEqual(original.fen(), "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1")
        clone.pop()
        self.assertEqual(clone.fen(), original.fen())


if __name__ == "__main__":
    unittest.main()
