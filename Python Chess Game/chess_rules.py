"""UI-free chess rules: the board, legal moves, check, mate, draws and notation.

This module never imports pygame. The game window (``main.py``), the bot
(``engine.py``), the tests and the calibration script all drive the very same
``Position`` methods, so a rule is written exactly once.

Beginner note: the board is a "10x12 mailbox". Instead of an 8x8 grid it is a
flat list of 120 numbers: the 64 real squares sit in the middle, wrapped in a
border of ``OFF`` cells (two rows top and bottom, one column each side). A
knight jumping off the edge simply lands on an ``OFF`` cell, so move
generation never needs "is this still on the board?" arithmetic. Square
``a1`` is index 21, ``h1`` is 28, and each rank up adds 10, so ``a8`` is 91.

Pieces are small integers: 1 pawn, 2 knight, 3 bishop, 4 rook, 5 queen,
6 king. White pieces are positive and black pieces negative, so ``piece *
side`` is positive exactly when the piece belongs to the side ``side``.

Moves are packed into one int (see ``encode_move``) because the bot creates
millions of them and ints are the cheapest Python objects to make and compare.
"""

from __future__ import annotations

import random
from dataclasses import dataclass

WHITE = 1
BLACK = -1

EMPTY = 0
PAWN, KNIGHT, BISHOP, ROOK, QUEEN, KING = 1, 2, 3, 4, 5, 6
# Border cells of the mailbox. It is positive, so always test ``== OFF`` before
# asking whose piece a cell holds.
OFF = 7

START_FEN = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"

FILES = "abcdefgh"
PIECE_LETTERS = ".PNBRQK"
FEN_TO_PIECE = {letter: kind for kind, letter in enumerate(PIECE_LETTERS) if kind}

# Move flags stored in the top bits of a packed move.
FLAG_NONE = 0
FLAG_DOUBLE = 1  # a pawn's two-square first step
FLAG_EN_PASSANT = 2
FLAG_CASTLE = 3

# Castling-right bits, combined into one small int (0-15).
WHITE_KINGSIDE, WHITE_QUEENSIDE, BLACK_KINGSIDE, BLACK_QUEENSIDE = 1, 2, 4, 8
CASTLE_LETTERS = (("K", WHITE_KINGSIDE), ("Q", WHITE_QUEENSIDE), ("k", BLACK_KINGSIDE), ("q", BLACK_QUEENSIDE))

# How far each piece moves in mailbox indexes: +10 is one rank up and +1 one
# file to the right, so a knight's "two up, one right" is 21. Knights and kings
# take one such step; bishops, rooks and queens repeat a direction until they
# meet something.
KNIGHT_STEPS = (21, 19, 12, 8, -8, -12, -19, -21)
KING_STEPS = (10, -10, 1, -1, 11, 9, -9, -11)
BISHOP_DIRECTIONS = (11, 9, -9, -11)
ROOK_DIRECTIONS = (10, -10, 1, -1)
SLIDER_DIRECTIONS = {BISHOP: BISHOP_DIRECTIONS, ROOK: ROOK_DIRECTIONS, QUEEN: BISHOP_DIRECTIONS + ROOK_DIRECTIONS}
PROMOTION_PIECES = (QUEEN, ROOK, BISHOP, KNIGHT)


def square(file: int, rank: int) -> int:
    """Return the mailbox index of a square (file and rank both count from 0)."""

    return 21 + file + 10 * rank


def file_of(index: int) -> int:
    """Return the file (0 = a ... 7 = h) of a mailbox index."""

    return (index - 21) % 10


def rank_of(index: int) -> int:
    """Return the rank (0 = rank 1 ... 7 = rank 8) of a mailbox index."""

    return (index - 21) // 10


# The 64 real squares in a1, b1, ..., h8 order.
SQUARES = tuple(square(file, rank) for rank in range(8) for file in range(8))

E1, E8 = square(4, 0), square(4, 7)
# ``castling &= CASTLE_MASK[from] & CASTLE_MASK[to]`` after every move clears
# the rights a king move, a rook move or a rook capture destroys.
CASTLE_MASK = [15] * 120
CASTLE_MASK[E1] = 15 & ~(WHITE_KINGSIDE | WHITE_QUEENSIDE)
CASTLE_MASK[square(0, 0)] = 15 & ~WHITE_QUEENSIDE
CASTLE_MASK[square(7, 0)] = 15 & ~WHITE_KINGSIDE
CASTLE_MASK[E8] = 15 & ~(BLACK_KINGSIDE | BLACK_QUEENSIDE)
CASTLE_MASK[square(0, 7)] = 15 & ~BLACK_QUEENSIDE
CASTLE_MASK[square(7, 7)] = 15 & ~BLACK_KINGSIDE

# Zobrist hashing. Beginner note: every (piece, square) pair, the side to move,
# each castling-rights combination and each en-passant file gets a fixed random
# 64-bit number. A position's hash is the XOR of the numbers for everything in
# it, so a move can update the hash by XOR-ing a handful of numbers in and out.
# Equal positions get equal hashes, which is how repetitions are spotted. The
# generator is seeded so every run (and every saved game) agrees on the hashes.
_ZOBRIST_RNG = random.Random(20261220)
ZOBRIST_PIECE = [[_ZOBRIST_RNG.getrandbits(64) for _ in range(120)] for _ in range(13)]
ZOBRIST_BLACK_TO_MOVE = _ZOBRIST_RNG.getrandbits(64)
ZOBRIST_CASTLING = [_ZOBRIST_RNG.getrandbits(64) for _ in range(16)]
ZOBRIST_EN_PASSANT = [_ZOBRIST_RNG.getrandbits(64) for _ in range(8)]


def encode_move(from_square: int, to_square: int, promotion: int = 0, flag: int = FLAG_NONE) -> int:
    """Pack a move into one int: 7 bits from, 7 bits to, 3 bits promotion, then the flag."""

    return from_square | (to_square << 7) | (promotion << 14) | (flag << 17)


def move_from(move: int) -> int:
    """Return the square a packed move starts on."""

    return move & 127


def move_to(move: int) -> int:
    """Return the square a packed move ends on."""

    return (move >> 7) & 127


def move_promotion(move: int) -> int:
    """Return the promotion piece type of a packed move (0 when it is not a promotion)."""

    return (move >> 14) & 7


def move_flag(move: int) -> int:
    """Return the special-move flag of a packed move (``FLAG_*``)."""

    return move >> 17


def square_name(index: int) -> str:
    """Return the algebraic name (``"e4"``) of a mailbox index."""

    return FILES[file_of(index)] + str(rank_of(index) + 1)


def parse_square(name: str) -> int:
    """Return the mailbox index of an algebraic square name, raising ValueError if it is not one."""

    if len(name) != 2 or name[0] not in FILES or name[1] not in "12345678":
        raise ValueError(f"not a square: {name!r}")
    return square(FILES.index(name[0]), int(name[1]) - 1)


def move_to_uci(move: int) -> str:
    """Return a move in UCI text (``"e2e4"``, ``"e7e8q"``), the format chess engines exchange."""

    promotion = move_promotion(move)
    suffix = PIECE_LETTERS[promotion].lower() if promotion else ""
    return square_name(move_from(move)) + square_name(move_to(move)) + suffix


def square_colour(index: int) -> int:
    """Return 0 for a dark square and 1 for a light one (a1 is dark)."""

    return (file_of(index) + rank_of(index)) % 2


@dataclass(frozen=True)
class Outcome:
    """How a finished game ended.

    ``result`` is the scoresheet text (``"1-0"``, ``"0-1"`` or ``"1/2-1/2"``),
    ``reason`` names the rule (``checkmate``, ``stalemate``,
    ``insufficient_material``, ``fifty_move`` or ``threefold_repetition``) and
    ``winner`` is ``WHITE``, ``BLACK`` or ``None`` for a draw.

    ``Position.outcome`` only finds results the board shows. The two that the
    players choose themselves, ``resignation`` and ``agreement``, are created
    by ``game.ChessGame``.
    """

    result: str
    reason: str
    winner: int | None


def _king_slot(side: int) -> int:
    """Return the index into ``Position.kings`` for ``side`` (white 0, black 1)."""

    return 0 if side == WHITE else 1


class Position:
    """A chess position that can play moves forward (``push``) and take them back (``pop``).

    Build one with ``Position.start()`` or ``Position.from_fen(text)``. The
    attributes are public for speed (the bot reads them in its inner loop) but
    only this class should change them.

    - ``board``: the 120-cell mailbox described in the module docstring.
    - ``side``: ``WHITE`` or ``BLACK``, the side to move.
    - ``castling``: castling-right bits still available.
    - ``en_passant``: the square a pawn could capture onto in passing, or 0.
      It is only set when an enemy pawn can really, legally take there (not
      when that pawn is pinned), so equal positions always compare (and hash)
      equal and threefold repetition is counted the way FIDE counts it.
    - ``halfmove``: plies since the last capture or pawn move (fifty-move rule).
    - ``fullmove``: the move number, rising after each black move.
    - ``zobrist``: the hash of the position (see ``ZOBRIST_PIECE``).
    """

    __slots__ = ("_null_undo", "_undo", "board", "castling", "en_passant", "fullmove", "halfmove", "history", "kings",
                 "side", "zobrist")

    def __init__(self) -> None:
        """Create an empty, unusable shell; use ``start`` or ``from_fen`` instead."""

        self.board = [OFF] * 120
        for index in SQUARES:
            self.board[index] = EMPTY
        self.side = WHITE
        self.castling = 0
        self.en_passant = 0
        self.halfmove = 0
        self.fullmove = 1
        self.kings = [0, 0]
        self.zobrist = 0
        # One tuple per pushed move, holding what ``pop`` needs to undo it.
        self._undo: list[tuple[int, int, int, int, int, int]] = []
        # The same for ``push_null`` (en passant, halfmove clock, hash).
        self._null_undo: list[tuple[int, int, int]] = []
        # The hash of every position so far (this one last), for repetitions.
        self.history: list[int] = []

    # ------------------------------------------------------------------ setup
    @classmethod
    def start(cls) -> Position:
        """Return the standard starting position."""

        return cls.from_fen(START_FEN)

    @classmethod
    def from_fen(cls, fen: str) -> Position:
        """Read a position from FEN text, raising ValueError for anything malformed or impossible.

        Beginner note: FEN (Forsyth-Edwards Notation) describes a position in one
        line: the pieces rank by rank from rank 8 down (digits count empty
        squares), whose move it is, the castling rights, the en-passant square,
        and two counters. The two counters may be left off, as many books do.
        For example, the starting position is
        ``rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1``: capital
        letters are white, ``8`` is a whole empty rank, ``w`` means white to
        move and ``KQkq`` means both sides may still castle both ways.

        Saved games and lessons come through here, so it refuses anything a
        real game could never reach rather than trusting the text.
        """

        fields = fen.split()
        if len(fields) not in (4, 6):
            raise ValueError("a FEN needs 4 or 6 fields")
        placement, side, castling, en_passant = fields[:4]
        halfmove, fullmove = (fields[4], fields[5]) if len(fields) == 6 else ("0", "1")
        position = cls()
        position._read_placement(placement)
        if side not in ("w", "b"):
            raise ValueError("the side to move must be w or b")
        position.side = WHITE if side == "w" else BLACK
        position._read_castling(castling)
        position._read_en_passant(en_passant)
        if not (halfmove.isdigit() and fullmove.isdigit()) or int(fullmove) < 1:
            raise ValueError("the move counters must be whole numbers (fullmove from 1)")
        position.halfmove, position.fullmove = int(halfmove), int(fullmove)
        # If the side that just moved were still in check, its last move would
        # have been illegal, so no real game can reach such a position.
        if position.is_attacked(position.kings[_king_slot(-position.side)], position.side):
            raise ValueError("the side not to move is in check")
        position.zobrist = position.compute_hash()
        position.history = [position.zobrist]
        return position

    def _read_placement(self, placement: str) -> None:
        """Fill the board from the FEN piece field, checking ranks, kings and pawns."""

        ranks = placement.split("/")
        if len(ranks) != 8:
            raise ValueError("a FEN board needs 8 ranks")
        king_counts = {WHITE: 0, BLACK: 0}
        # FEN lists rank 8 first, so row 0 of the text is rank index 7.
        for row, text in enumerate(ranks):
            rank = 7 - row
            file = 0
            for char in text:
                if char in "12345678":
                    file += int(char)  # a digit skips that many empty squares
                    continue
                kind = FEN_TO_PIECE.get(char.upper())
                if kind is None or file > 7:
                    raise ValueError(f"bad FEN rank {text!r}")
                colour = WHITE if char.isupper() else BLACK
                if kind == PAWN and rank in (0, 7):
                    raise ValueError("pawns cannot stand on the first or last rank")
                index = square(file, rank)
                self.board[index] = kind * colour
                if kind == KING:
                    king_counts[colour] += 1
                    self.kings[_king_slot(colour)] = index
                file += 1
            if file != 8:
                raise ValueError(f"FEN rank {text!r} does not cover 8 files")
        if king_counts != {WHITE: 1, BLACK: 1}:
            raise ValueError("each side needs exactly one king")

    def _read_castling(self, text: str) -> None:
        """Read the castling field: ``-``, or any of ``K``, ``Q``, ``k`` and ``q``.

        A right only makes sense while its king and rook stand on their home
        squares, so ValueError is raised when either is missing, and also for an
        unknown or repeated letter.
        """

        if text == "-":
            return
        # What must stand where for each right: (square, piece) for the king
        # and for the rook. Black's pieces are negative.
        needs = {
            WHITE_KINGSIDE: ((E1, KING), (square(7, 0), ROOK)),
            WHITE_QUEENSIDE: ((E1, KING), (square(0, 0), ROOK)),
            BLACK_KINGSIDE: ((E8, -KING), (square(7, 7), -ROOK)),
            BLACK_QUEENSIDE: ((E8, -KING), (square(0, 7), -ROOK)),
        }
        letters = dict(CASTLE_LETTERS)
        for char in text:
            bit = letters.get(char)
            if bit is None or self.castling & bit:
                raise ValueError(f"bad castling field {text!r}")
            if any(self.board[index] != piece for index, piece in needs[bit]):
                raise ValueError(f"castling right {char} needs its king and rook at home")
            self.castling |= bit

    def _read_en_passant(self, text: str) -> None:
        """Read the en-passant field; keep it only when a pawn can legally capture there."""

        if text == "-":
            return
        target = parse_square(text)
        mover = -self.side  # the side that just made the double step
        if rank_of(target) != (5 if self.side == WHITE else 2):
            raise ValueError("the en-passant square is on the wrong rank")
        # The pawn stepped from one square behind the target to one square past it.
        pawn_square, start_square = target + 10 * mover, target - 10 * mover
        if (self.board[target] != EMPTY or self.board[start_square] != EMPTY
                or self.board[pawn_square] != PAWN * mover):
            raise ValueError("the en-passant square does not follow a pawn's double step")
        if self._can_take_in_passing(target, self.side):
            self.en_passant = target

    def compute_hash(self) -> int:
        """Return the Zobrist hash computed from scratch (``push`` keeps it updated incrementally)."""

        value = 0
        for index in SQUARES:
            piece = self.board[index]
            if piece:
                value ^= ZOBRIST_PIECE[piece + 6][index]
        if self.side == BLACK:
            value ^= ZOBRIST_BLACK_TO_MOVE
        value ^= ZOBRIST_CASTLING[self.castling]
        if self.en_passant:
            value ^= ZOBRIST_EN_PASSANT[file_of(self.en_passant)]
        return value

    def _can_take_in_passing(self, passed: int, taker: int) -> bool:
        """Return True when a ``taker`` pawn may legally capture onto ``passed`` in passing.

        ``passed`` is the square the enemy pawn just skipped over. The capture is
        tried on the board and undone at once: it is legal unless it leaves the
        taker's own king attacked (a pinned pawn, or a rank opened by removing
        both pawns). Only called just after a double step lands beside a pawn,
        which is rare, so the search stays fast.
        """

        board = self.board
        victim = passed - 10 * taker  # the pawn that made the double step
        pawn = PAWN * taker
        king = self.kings[_king_slot(taker)]
        for origin in (victim - 1, victim + 1):
            if board[origin] != pawn:
                continue
            board[origin], board[victim], board[passed] = EMPTY, EMPTY, pawn
            safe = not self.is_attacked(king, -taker)
            board[origin], board[victim], board[passed] = pawn, -pawn, EMPTY
            if safe:
                return True
        return False

    def copy(self) -> Position:
        """Return an independent copy, including the history ``pop`` and repetitions need.

        The bot thinks on a copy, so the game on screen never sees its trial moves.
        """

        # ``__new__`` makes the object without running ``__init__``, whose
        # empty board would only be thrown away. Every list is copied with
        # ``[:]``; sharing one would let a change in the copy reach the
        # original.
        clone = Position.__new__(Position)
        clone.board = self.board[:]
        clone.side = self.side
        clone.castling = self.castling
        clone.en_passant = self.en_passant
        clone.halfmove = self.halfmove
        clone.fullmove = self.fullmove
        clone.kings = self.kings[:]
        clone.zobrist = self.zobrist
        clone._undo = self._undo[:]
        clone._null_undo = self._null_undo[:]
        clone.history = self.history[:]
        return clone

    # ---------------------------------------------------------------- reading
    def fen(self) -> str:
        """Return the position as FEN text (see ``from_fen`` for the format).

        ``from_fen`` reads it back to the same position, but not the moves that led
        here, so saved games store the start position plus the moves instead.
        """

        rows = []
        # FEN starts at rank 8. Runs of empty squares are written as one digit,
        # so count them until a piece (or the end of the rank) comes along.
        for rank in range(7, -1, -1):
            row = ""
            empty = 0
            for file in range(8):
                piece = self.board[square(file, rank)]
                if piece == EMPTY:
                    empty += 1
                    continue
                if empty:
                    row += str(empty)
                    empty = 0
                letter = PIECE_LETTERS[abs(piece)]
                row += letter if piece > 0 else letter.lower()
            rows.append(row + (str(empty) if empty else ""))
        castling = "".join(char for char, bit in CASTLE_LETTERS if self.castling & bit) or "-"
        en_passant = square_name(self.en_passant) if self.en_passant else "-"
        side = "w" if self.side == WHITE else "b"
        return f"{'/'.join(rows)} {side} {castling} {en_passant} {self.halfmove} {self.fullmove}"

    def piece_at(self, index: int) -> int:
        """Return the piece on a mailbox square (0 when it is empty)."""

        return self.board[index]

    def is_attacked(self, index: int, by: int) -> bool:
        """Return True when any piece of side ``by`` attacks square ``index``."""

        board = self.board
        pawn = PAWN * by
        # A white pawn attacks the two squares diagonally above it, so a square
        # is hit by white pawns standing 9 or 11 cells below it (and the
        # reverse for black).
        if by == WHITE:
            if board[index - 9] == pawn or board[index - 11] == pawn:
                return True
        elif board[index + 9] == pawn or board[index + 11] == pawn:
            return True
        knight = KNIGHT * by
        for step in KNIGHT_STEPS:
            if board[index + step] == knight:
                return True
        king = KING * by
        for step in KING_STEPS:
            if board[index + step] == king:
                return True
        bishop, rook, queen = BISHOP * by, ROOK * by, QUEEN * by
        for step in BISHOP_DIRECTIONS:
            target = index + step
            while board[target] == EMPTY:
                target += step
            if board[target] == bishop or board[target] == queen:
                return True
        for step in ROOK_DIRECTIONS:
            target = index + step
            while board[target] == EMPTY:
                target += step
            if board[target] == rook or board[target] == queen:
                return True
        return False

    def in_check(self) -> bool:
        """Return True when the side to move is in check."""

        return self.is_attacked(self.kings[_king_slot(self.side)], -self.side)

    # ------------------------------------------------------------ move making
    def pseudo_moves(self, captures_only: bool = False) -> list[int]:
        """Return moves that obey piece movement but may leave the own king in check.

        ``captures_only`` keeps captures and queen promotions, which is what the
        bot's quiescence search looks at. Use ``legal_moves`` for real play.
        """

        board = self.board
        side = self.side
        moves: list[int] = []
        # Looking up ``moves.append`` once and calling the local name is a
        # small but real speed-up in a loop the bot runs millions of times.
        add = moves.append
        # Pawns walk "up" the board for white (+10 per rank) and "down" for black.
        forward = 10 * side
        start_rank = 1 if side == WHITE else 6
        last_rank = 7 if side == WHITE else 0
        for origin in SQUARES:
            # Multiplying by ``side`` turns our pieces positive and the enemy's
            # negative, so one set of tests below works for both colours.
            piece = board[origin] * side
            if piece <= 0:
                continue  # empty, or an enemy piece
            if piece == PAWN:
                target = origin + forward
                promotes = rank_of(target) == last_rank
                # Pawns move straight ahead only onto an empty square...
                if board[target] == EMPTY:
                    if promotes:
                        # The quiescence search only follows the queen promotion:
                        # under-promotions almost never matter there.
                        for promo in (PROMOTION_PIECES[:1] if captures_only else PROMOTION_PIECES):
                            add(encode_move(origin, target, promo))
                    elif not captures_only:
                        add(encode_move(origin, target))
                        # ...and two squares from their starting rank, when both are empty.
                        if rank_of(origin) == start_rank and board[target + forward] == EMPTY:
                            add(encode_move(origin, target + forward, 0, FLAG_DOUBLE))
                # ...but capture one square diagonally forward, left or right.
                for target in (origin + forward - 1, origin + forward + 1):
                    victim = board[target]
                    if victim != OFF and victim * side < 0:
                        if promotes:
                            for promo in (PROMOTION_PIECES[:1] if captures_only else PROMOTION_PIECES):
                                add(encode_move(origin, target, promo))
                        else:
                            add(encode_move(origin, target))
                    # The en-passant square is empty, so it needs its own test
                    # (``and target`` skips the 0 that means "no en passant").
                    elif target == self.en_passant and target:
                        add(encode_move(origin, target, 0, FLAG_EN_PASSANT))
            elif piece in (KNIGHT, KING):
                # Knights and kings jump: try each fixed step once.
                for step in (KNIGHT_STEPS if piece == KNIGHT else KING_STEPS):
                    target = origin + step
                    victim = board[target]
                    if victim == OFF:
                        continue  # fell off the board into the mailbox border
                    if victim == EMPTY:
                        if not captures_only:
                            add(encode_move(origin, target))
                    elif victim * side < 0:
                        add(encode_move(origin, target))  # an enemy piece: a capture
            else:
                # Bishops, rooks and queens slide: keep stepping in each
                # direction over empty squares, then stop at the first piece
                # (capturing it if it is an enemy) or at the border.
                for step in SLIDER_DIRECTIONS[piece]:
                    target = origin + step
                    while board[target] == EMPTY:
                        if not captures_only:
                            add(encode_move(origin, target))
                        target += step
                    victim = board[target]
                    if victim != OFF and victim * side < 0:
                        add(encode_move(origin, target))
        if not captures_only and self.castling:
            self._add_castling(add)
        return moves

    def _add_castling(self, add) -> None:
        """Append the castling moves that are allowed right now (``add`` is ``list.append``)."""

        board = self.board
        side = self.side
        enemy = -side
        if side == WHITE:
            king, kingside, queenside = E1, WHITE_KINGSIDE, WHITE_QUEENSIDE
        else:
            king, kingside, queenside = E8, BLACK_KINGSIDE, BLACK_QUEENSIDE
        # The rules: no castling out of check, and the king may not pass over
        # or land on an attacked square. The squares between king and rook
        # must be empty. (The right itself already proves that the king and
        # that rook have never moved; see ``CASTLE_MASK``.)
        if self.is_attacked(king, enemy):
            return
        # Kingside (O-O): f- and g-file empty and safe; the king goes two right.
        if (self.castling & kingside and board[king + 1] == EMPTY and board[king + 2] == EMPTY
                and not self.is_attacked(king + 1, enemy) and not self.is_attacked(king + 2, enemy)):
            add(encode_move(king, king + 2, 0, FLAG_CASTLE))
        # Queenside (O-O-O): d-, c- and b-file empty, but only d and c must be
        # safe, because the king never crosses b (only the rook does).
        if (self.castling & queenside and board[king - 1] == EMPTY and board[king - 2] == EMPTY
                and board[king - 3] == EMPTY
                and not self.is_attacked(king - 1, enemy) and not self.is_attacked(king - 2, enemy)):
            add(encode_move(king, king - 2, 0, FLAG_CASTLE))

    def legal_moves(self) -> list[int]:
        """Return every legal move for the side to move.

        Beginner note: this is the simple "try it and see" approach. Each
        pseudo-legal move is played, and it is kept only if our own king is
        not attacked afterwards (moving into check, or ignoring a check, is
        illegal). It is slower than tracking pins, but it is hard to get wrong.
        """

        side = self.side
        slot = _king_slot(side)
        legal = []
        for move in self.pseudo_moves():
            self.push(move)
            # After ``push`` it is the opponent's turn, so check whether
            # *they* attack the king of the side that just moved.
            if not self.is_attacked(self.kings[slot], -side):
                legal.append(move)
            self.pop()
        return legal

    def push(self, move: int) -> None:
        """Play a move (it must come from ``pseudo_moves`` or ``legal_moves``).

        Beginner note: ``push`` and ``pop`` are "make" and "unmake". Rather than
        copying the whole position for every move the bot considers, it
        changes this one position in place and remembers just enough in
        ``_undo`` to put everything back. The hash is updated the same way:
        XOR out what left a square, XOR in what arrived (see the Zobrist note
        at the top of the module).
        """

        board = self.board
        side = self.side
        # Unpack the move (the same bit layout as ``encode_move``, written out
        # inline because function calls are slow in this hot path).
        origin, target = move & 127, (move >> 7) & 127
        promotion, flag = (move >> 14) & 7, move >> 17
        piece = board[origin]
        captured = board[target]
        value = self.zobrist
        # Everything ``pop`` cannot work out from the move itself: what was
        # captured, and the old castling rights, en-passant square, clock and hash.
        self._undo.append((move, captured, self.castling, self.en_passant, self.halfmove, value))
        # Take the old en-passant file and castling rights out of the hash;
        # their new values are XOR-ed back in below.
        if self.en_passant:
            value ^= ZOBRIST_EN_PASSANT[file_of(self.en_passant)]
        value ^= ZOBRIST_CASTLING[self.castling]
        # Lift the piece off its square (``+ 6`` turns -6..6 into a list index).
        value ^= ZOBRIST_PIECE[piece + 6][origin]
        board[origin] = EMPTY
        if flag == FLAG_EN_PASSANT:
            # In passing, the captured pawn is not on the target square but
            # beside the start square, one rank behind the target.
            taken_square = target - 10 * side
            value ^= ZOBRIST_PIECE[board[taken_square] + 6][taken_square]
            board[taken_square] = EMPTY
        elif captured:
            value ^= ZOBRIST_PIECE[captured + 6][target]
        # Put the piece down (a promoting pawn becomes the chosen piece).
        placed = promotion * side if promotion else piece
        board[target] = placed
        value ^= ZOBRIST_PIECE[placed + 6][target]
        if flag == FLAG_CASTLE:
            # The king has already moved two squares; now hop the rook over it
            # (h-file rook to the f-file, or a-file rook to the d-file).
            rook_from, rook_to = (origin + 3, origin + 1) if target > origin else (origin - 4, origin - 1)
            rook = board[rook_from]
            board[rook_from] = EMPTY
            board[rook_to] = rook
            value ^= ZOBRIST_PIECE[rook + 6][rook_from] ^ ZOBRIST_PIECE[rook + 6][rook_to]
        if piece == KING * side:
            self.kings[_king_slot(side)] = target  # kings are tracked for fast check tests
        # Moving from (or capturing on) a king or rook home square loses those rights.
        self.castling &= CASTLE_MASK[origin] & CASTLE_MASK[target]
        value ^= ZOBRIST_CASTLING[self.castling]
        self.en_passant = 0
        # A double step makes an en-passant chance, but only when an enemy pawn
        # stands beside the landing square and could legally take.
        if flag == FLAG_DOUBLE and (board[target - 1] == -side or board[target + 1] == -side):
            passed = (origin + target) // 2  # the square the pawn skipped over
            if self._can_take_in_passing(passed, -side):
                self.en_passant = passed
                value ^= ZOBRIST_EN_PASSANT[file_of(passed)]
        # The fifty-move clock restarts on any pawn move or capture.
        self.halfmove = 0 if piece == PAWN * side or captured else self.halfmove + 1
        if side == BLACK:
            self.fullmove += 1  # the move number rises after black's move
        self.side = -side
        value ^= ZOBRIST_BLACK_TO_MOVE
        self.zobrist = value
        self.history.append(value)

    def pop(self) -> int:
        """Take back the last move and return it. Raises IndexError when there is none."""

        move, captured, castling, en_passant, halfmove, value = self._undo.pop()
        self.history.pop()
        board = self.board
        side = -self.side  # the side that made the move
        origin, target = move & 127, (move >> 7) & 127
        flag = move >> 17
        # A promoted piece goes back as the pawn it was.
        piece = PAWN * side if (move >> 14) & 7 else board[target]
        board[origin] = piece
        board[target] = captured  # EMPTY when nothing was captured there
        if flag == FLAG_EN_PASSANT:
            # Put the pawn taken in passing back beside the start square.
            board[target - 10 * side] = -PAWN * side
        elif flag == FLAG_CASTLE:
            rook_from, rook_to = (origin + 3, origin + 1) if target > origin else (origin - 4, origin - 1)
            board[rook_from] = board[rook_to]
            board[rook_to] = EMPTY
        if piece == KING * side:
            self.kings[_king_slot(side)] = origin
        self.side = side
        # Restore what the move cannot tell us, straight from the undo record
        # (including the hash, so it never needs recomputing).
        self.castling, self.en_passant, self.halfmove, self.zobrist = castling, en_passant, halfmove, value
        if side == BLACK:
            self.fullmove -= 1
        return move

    def push_null(self) -> None:
        """Pass the turn without moving (only the bot's search uses this; it is not a legal chess move).

        Beginner note: the "null-move" trick asks "if I could skip my turn and
        my opponent still cannot hurt me, this position is probably very good
        for me". The halfmove clock is reset so a repetition is never counted
        across a pass. ``pop_null`` must undo it before any real ``pop``.
        """

        self._null_undo.append((self.en_passant, self.halfmove, self.zobrist))
        value = self.zobrist ^ ZOBRIST_BLACK_TO_MOVE
        if self.en_passant:
            value ^= ZOBRIST_EN_PASSANT[file_of(self.en_passant)]
        self.en_passant = 0
        self.halfmove = 0
        self.side = -self.side
        self.zobrist = value
        self.history.append(value)

    def pop_null(self) -> None:
        """Undo the most recent ``push_null``."""

        self.en_passant, self.halfmove, self.zobrist = self._null_undo.pop()
        self.history.pop()
        self.side = -self.side

    @property
    def move_count(self) -> int:
        """How many moves have been pushed (and could be popped)."""

        return len(self._undo)

    @property
    def played_moves(self) -> list[int]:
        """Every pushed move, oldest first (a new list each time)."""

        return [entry[0] for entry in self._undo]

    @property
    def last_move(self) -> int | None:
        """The most recently pushed move, or None when nothing has been pushed."""

        return self._undo[-1][0] if self._undo else None

    # ------------------------------------------------------------ game over
    def repetition_count(self) -> int:
        """Return how many times the current position has occurred (1 = first time).

        Only positions since the last capture or pawn move can repeat, so just
        that tail of the history is scanned.
        """

        # ``history`` holds the hash after every move. A hash also encodes
        # whose turn it is, castling rights and en passant, so equal hashes
        # mean "the same position" in the FIDE sense.
        recent = self.history[-(self.halfmove + 1):]
        return recent.count(self.zobrist)

    def is_insufficient_material(self) -> bool:
        """Return True when neither side can ever checkmate (FIDE "dead position" cases).

        Those are: bare kings; king and one bishop or knight against a bare
        king; and positions where every remaining piece is a bishop on squares
        of one colour.
        """

        others = [(abs(self.board[index]), index) for index in SQUARES
                  if self.board[index] not in (EMPTY, KING, -KING)]
        if not others:
            return True
        if len(others) == 1 and others[0][0] in (KNIGHT, BISHOP):
            return True
        if all(kind == BISHOP for kind, _ in others):
            return len({square_colour(index) for _, index in others}) == 1
        return False

    def outcome(self) -> Outcome | None:
        """Return how the game ended, or None while it goes on.

        Checkmate and stalemate come first (a mating move wins even if it was
        also the hundredth quiet half-move). The fifty-move rule and threefold
        repetition end the game automatically here, without a claim.
        """

        if not self.legal_moves():
            # No legal move: in check that is checkmate (the other side wins),
            # otherwise it is stalemate, which is a draw.
            if self.in_check():
                winner = -self.side
                return Outcome("1-0" if winner == WHITE else "0-1", "checkmate", winner)
            return Outcome("1/2-1/2", "stalemate", None)
        if self.is_insufficient_material():
            return Outcome("1/2-1/2", "insufficient_material", None)
        # Fifty moves by each side (100 plies) with no capture and no pawn move.
        if self.halfmove >= 100:
            return Outcome("1/2-1/2", "fifty_move", None)
        if self.repetition_count() >= 3:
            return Outcome("1/2-1/2", "threefold_repetition", None)
        return None

    # --------------------------------------------------------------- notation
    def san(self, move: int) -> str:
        """Return a legal move in Standard Algebraic Notation (``"Nbd2"``, ``"exd5"``, ``"O-O"``, ``"Qh4#"``)."""

        origin, target = move_from(move), move_to(move)
        piece = self.board[origin]
        kind = abs(piece)
        flag = move_flag(move)
        if flag == FLAG_CASTLE:
            text = "O-O" if target > origin else "O-O-O"
        else:
            capture = self.board[target] != EMPTY or flag == FLAG_EN_PASSANT
            if kind == PAWN:
                # Pawn moves have no piece letter; a capture names the file it
                # came from ("exd5"), and a promotion adds the new piece ("e8=Q").
                text = (FILES[file_of(origin)] + "x" if capture else "") + square_name(target)
                if move_promotion(move):
                    text += "=" + PIECE_LETTERS[move_promotion(move)]
            else:
                # Disambiguation: when another piece of the same kind could also
                # reach the target, add just enough to tell them apart. Use the
                # file if that is unique ("Nbd2"), else the rank ("R1a3"), else
                # the whole square ("Qh4e1", rare, with three or more queens).
                rivals = [move_from(other) for other in self.legal_moves()
                          if move_to(other) == target and move_from(other) != origin
                          and self.board[move_from(other)] == piece]
                hint = ""
                if rivals:
                    if all(file_of(rival) != file_of(origin) for rival in rivals):
                        hint = FILES[file_of(origin)]
                    elif all(rank_of(rival) != rank_of(origin) for rival in rivals):
                        hint = str(rank_of(origin) + 1)
                    else:
                        hint = square_name(origin)
                text = PIECE_LETTERS[kind] + hint + ("x" if capture else "") + square_name(target)
        # Play the move to see whether it checks ("+") or mates ("#"), then undo it.
        self.push(move)
        if self.in_check():
            text += "#" if not self.legal_moves() else "+"
        self.pop()
        return text

    def parse_san(self, text: str) -> int:
        """Return the legal move written as ``text`` in SAN, raising ValueError if there is none.

        Check marks and "!"/"?" comments are ignored, ``0-0`` works like
        ``O-O``, and the "=" before a promotion piece may be left out.
        """

        wanted = _plain_san(text)
        if not wanted:
            raise ValueError("empty move")
        candidates = self.legal_moves()
        # Writing out SAN is slow (it checks for rivals and for check), so first
        # keep only the moves that land on the square the text names.
        if wanted.startswith("O-O"):
            candidates = [move for move in candidates if move_flag(move) == FLAG_CASTLE]
        else:
            squares = [wanted[i:i + 2] for i in range(len(wanted) - 1)
                       if wanted[i] in FILES and wanted[i + 1] in "12345678"]
            if not squares:
                raise ValueError(f"{text!r} names no square")
            target = parse_square(squares[-1])
            candidates = [move for move in candidates if move_to(move) == target]
        matches = [move for move in candidates if _plain_san(self.san(move)) == wanted]
        if len(matches) != 1:
            raise ValueError(f"{text!r} is not a legal move here")
        return matches[0]

    def parse_uci(self, text: str) -> int:
        """Return the legal move written in UCI text (``"e2e4"``), raising ValueError if there is none."""

        # Compare with the legal moves rather than decoding the text: a move
        # that is not in the list cannot slip through.
        for move in self.legal_moves():
            if move_to_uci(move) == text:
                return move
        raise ValueError(f"{text!r} is not a legal move here")


def _plain_san(text: str) -> str:
    """Normalise SAN for comparison: drop check marks, comments and "=", read zeros as O."""

    cleaned = text.strip().rstrip("+#!?").replace("=", "")
    return cleaned.replace("0", "O") if cleaned.startswith("0") else cleaned


def perft(position: Position, depth: int) -> int:
    """Count the leaf positions reached by every legal move sequence of ``depth`` plies.

    Beginner note: "perft" (performance test) is how chess programmers check a
    move generator. From the starting position there are exactly 20 moves,
    400 two-move sequences, 8,902 three-move ones and so on. These numbers
    are published for many tricky positions, so if ours match, castling, en
    passant, promotion and pins are all handled correctly. A "ply" is one
    move by one side.
    """

    if depth == 0:
        return 1
    moves = position.legal_moves()
    if depth == 1:
        return len(moves)
    total = 0
    for move in moves:
        position.push(move)
        total += perft(position, depth - 1)
        position.pop()
    return total
