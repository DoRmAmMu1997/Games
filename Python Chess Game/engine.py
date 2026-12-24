"""The bot: a pure-Python chess search with adjustable strength.

``search`` finds the best move it can within a node budget; ``think``
wraps it with the weakening a ``settings.Level`` asks for (random noise on move
scores, occasional blunders). The opening book lives in ``openings.py``, whose
``bot_thought`` tries the book first and then calls ``think``. ``judge`` gives an
honest opinion with no weakening, for draw offers and reviews.

Beginner note on how the search works:

- **Negamax alpha-beta.** The bot looks ahead move by move. "Negamax" means
  a position's score for one side is minus its score for the other, so one
  function serves both. "Alpha-beta" skips lines that cannot change the
  answer: once a move is shown to be worse than one already found, the bot
  stops examining it.
- **Iterative deepening.** It searches 1 ply deep, then 2, then 3, ... and
  keeps the best move of the deepest search it finished, so it always has an
  answer when its budget runs out.
- **Quiescence search.** At the end of the look-ahead it keeps following
  captures, so it never stops in the middle of a trade and misjudges it.
- **Transposition table.** Positions reached by different move orders are
  remembered by their Zobrist hash so they are not searched twice.
- **Move ordering.** Good moves first (the remembered best move, captures of
  big pieces by small ones, "killer" moves that refuted a sibling) makes
  alpha-beta skip far more.
- **Null-move pruning.** If the side to move could pass its turn and still
  be winning by a margin, the position is so good that searching it fully
  is a waste; a shallow "pass" search proves it cheaply.
- **Late-move reductions.** Quiet moves sorted late are usually poor, so
  they are first searched one ply shallower, and only searched again at full
  depth if they turn out better than expected.
- **Check extension.** A position in check is searched one ply deeper, so a
  forcing line is never cut off just before its point.
- **Scores and windows.** Scores are in centipawns (100 = one pawn) from the
  side to move's point of view. ``alpha`` is the score we are already sure
  of and ``beta`` the most the opponent will allow; a search only needs to
  be exact between them.

The evaluation is material plus piece-square tables (bonuses for good
squares). The tables start from the Chess Programming Wiki's "Simplified
Evaluation Function" by Tomasz Michniewski, with our own endgame pawn table,
and blend a middlegame and an endgame score by how many pieces remain. Pawn
structure and a few placement terms (``structure_parts``) are added on top.
"""

from __future__ import annotations

import random
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field

from chess_rules import (
    BISHOP,
    BLACK,
    FLAG_CASTLE,
    FLAG_EN_PASSANT,
    KING,
    KNIGHT,
    PAWN,
    QUEEN,
    ROOK,
    SQUARES,
    WHITE,
    Position,
    file_of,
    rank_of,
)
from settings import (
    BISHOP_PAIR,
    DELTA_MARGIN_CP,
    DOUBLED_PAWN,
    ISOLATED_PAWN,
    KING_SHIELD_FAR,
    KING_SHIELD_NEAR,
    LAZY_EVAL_MARGIN_CP,
    LMR_AFTER_MOVES,
    LMR_MIN_DEPTH,
    NULL_MOVE_MIN_DEPTH,
    NULL_MOVE_MIN_PHASE,
    NULL_MOVE_REDUCTION,
    PASSED_PAWN_EG,
    PASSED_PAWN_MG,
    ROOK_OPEN_FILE,
    ROOK_SEMI_OPEN_FILE,
    SEARCH_CHECK_EVERY,
    STRUCTURE_CACHE_MAX,
    TT_MAX_ENTRIES,
    Level,
)

# A mate is scored as MATE minus the plies needed, so a quicker mate scores
# higher. INF is larger than any real score.
MATE = 100_000
INF = 1_000_000
# Scores this close to MATE are mates, not material.
MATE_THRESHOLD = MATE - 1_000

PIECE_VALUES = (0, 100, 320, 330, 500, 900, 0)
# Game phase: 24 with every knight, bishop, rook and queen on the board, 0
# with none. The score slides from the middlegame tables to the endgame ones.
PHASE_WEIGHTS = (0, 0, 1, 1, 2, 4, 0)
MAX_PHASE = 24

# Piece-square tables, drawn as the board is printed (rank 8 at the top) from
# white's point of view. Black uses the same tables flipped top to bottom.
_PAWN_MG = (
    0, 0, 0, 0, 0, 0, 0, 0,
    50, 50, 50, 50, 50, 50, 50, 50,
    10, 10, 20, 30, 30, 20, 10, 10,
    5, 5, 10, 25, 25, 10, 5, 5,
    0, 0, 0, 20, 20, 0, 0, 0,
    5, -5, -10, 0, 0, -10, -5, 5,
    5, 10, 10, -20, -20, 10, 10, 5,
    0, 0, 0, 0, 0, 0, 0, 0,
)
# Our endgame pawn table: a pawn is worth more the closer it is to promoting.
_PAWN_EG = (
    0, 0, 0, 0, 0, 0, 0, 0,
    80, 80, 80, 80, 80, 80, 80, 80,
    50, 50, 50, 50, 50, 50, 50, 50,
    30, 30, 30, 30, 30, 30, 30, 30,
    15, 15, 15, 15, 15, 15, 15, 15,
    5, 5, 5, 5, 5, 5, 5, 5,
    0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 0, 0,
)
_KNIGHT = (
    -50, -40, -30, -30, -30, -30, -40, -50,
    -40, -20, 0, 0, 0, 0, -20, -40,
    -30, 0, 10, 15, 15, 10, 0, -30,
    -30, 5, 15, 20, 20, 15, 5, -30,
    -30, 0, 15, 20, 20, 15, 0, -30,
    -30, 5, 10, 15, 15, 10, 5, -30,
    -40, -20, 0, 5, 5, 0, -20, -40,
    -50, -40, -30, -30, -30, -30, -40, -50,
)
_BISHOP = (
    -20, -10, -10, -10, -10, -10, -10, -20,
    -10, 0, 0, 0, 0, 0, 0, -10,
    -10, 0, 5, 10, 10, 5, 0, -10,
    -10, 5, 5, 10, 10, 5, 5, -10,
    -10, 0, 10, 10, 10, 10, 0, -10,
    -10, 10, 10, 10, 10, 10, 10, -10,
    -10, 5, 0, 0, 0, 0, 5, -10,
    -20, -10, -10, -10, -10, -10, -10, -20,
)
_ROOK = (
    0, 0, 0, 0, 0, 0, 0, 0,
    5, 10, 10, 10, 10, 10, 10, 5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    -5, 0, 0, 0, 0, 0, 0, -5,
    0, 0, 0, 5, 5, 0, 0, 0,
)
_QUEEN = (
    -20, -10, -10, -5, -5, -10, -10, -20,
    -10, 0, 0, 0, 0, 0, 0, -10,
    -10, 0, 5, 5, 5, 5, 0, -10,
    -5, 0, 5, 5, 5, 5, 0, -5,
    0, 0, 5, 5, 5, 5, 0, -5,
    -10, 5, 5, 5, 5, 5, 0, -10,
    -10, 0, 5, 0, 0, 0, 0, -10,
    -20, -10, -10, -5, -5, -10, -10, -20,
)
_KING_MG = (
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -30, -40, -40, -50, -50, -40, -40, -30,
    -20, -30, -30, -40, -40, -30, -30, -20,
    -10, -20, -20, -20, -20, -20, -20, -10,
    20, 20, 0, 0, 0, 0, 20, 20,
    20, 30, 10, 0, 0, 10, 30, 20,
)
_KING_EG = (
    -50, -40, -30, -20, -20, -30, -40, -50,
    -30, -20, -10, 0, 0, -10, -20, -30,
    -30, -10, 20, 30, 30, 20, -10, -30,
    -30, -10, 30, 40, 40, 30, -10, -30,
    -30, -10, 30, 40, 40, 30, -10, -30,
    -30, -10, 20, 30, 30, 20, -10, -30,
    -30, -30, 0, 0, 0, 0, -30, -30,
    -50, -30, -30, -30, -30, -30, -30, -50,
)
_MG_TABLES = {PAWN: _PAWN_MG, KNIGHT: _KNIGHT, BISHOP: _BISHOP, ROOK: _ROOK, QUEEN: _QUEEN, KING: _KING_MG}
_EG_TABLES = {PAWN: _PAWN_EG, KNIGHT: _KNIGHT, BISHOP: _BISHOP, ROOK: _ROOK, QUEEN: _QUEEN, KING: _KING_EG}


def _mailbox_tables(tables: Mapping[int, tuple[int, ...]]) -> list[list[int]]:
    """Expand 8x8 tables into ``[piece + 6][mailbox index]`` signed scores (material included).

    White's entries are positive and black's negative, so a position's score
    from white's point of view is just the sum over its pieces.
    """

    expanded = [[0] * 120 for _ in range(13)]
    for kind, table in tables.items():
        for index in SQUARES:
            file, rank = file_of(index), rank_of(index)
            # The tables are printed with rank 8 first, so white reads row 7 -
            # rank. Black sees the board from the other side and reads row
            # ``rank``.
            white_value = PIECE_VALUES[kind] + table[(7 - rank) * 8 + file]
            black_value = PIECE_VALUES[kind] + table[rank * 8 + file]
            expanded[kind + 6][index] = white_value
            expanded[-kind + 6][index] = -black_value
    return expanded


MG = _mailbox_tables(_MG_TABLES)
EG = _mailbox_tables(_EG_TABLES)
# File and rank of every mailbox index, looked up instead of computed in hot loops.
_FILE = [file_of(index) for index in range(120)]
_RANK = [rank_of(index) for index in range(120)]

# Transposition-table entry kinds: the stored score is exact, a lower bound
# (the move was good enough to cut off) or an upper bound (nothing beat alpha).
EXACT, LOWER, UPPER = 0, 1, 2
MAX_PLY = 128


def score_parts(position: Position) -> tuple[int, int, int]:
    """Return (middlegame score, endgame score, phase) from scratch, white's point of view."""

    middlegame = endgame = phase = 0
    board = position.board
    for index in SQUARES:
        piece = board[index]
        if piece:
            middlegame += MG[piece + 6][index]
            endgame += EG[piece + 6][index]
            phase += PHASE_WEIGHTS[abs(piece)]
    return middlegame, endgame, phase


def move_delta(position: Position, move: int) -> tuple[int, int, int]:
    """Return how ``move`` (not yet played) changes ``score_parts``.

    The search adds these deltas as it goes instead of re-scoring every
    position from scratch, which is several times faster.
    """

    board = position.board
    origin, target = move & 127, (move >> 7) & 127
    promotion, flag = (move >> 14) & 7, move >> 17
    piece = board[origin]
    slot = piece + 6
    # The moving piece trades its old square's value for its new square's.
    middlegame = MG[slot][target] - MG[slot][origin]
    endgame = EG[slot][target] - EG[slot][origin]
    phase = 0
    victim = board[target]
    if flag == FLAG_EN_PASSANT:
        # The pawn taken in passing stands behind the target square.
        taken = target - (10 if piece > 0 else -10)
        victim_slot = board[taken] + 6
        middlegame -= MG[victim_slot][taken]
        endgame -= EG[victim_slot][taken]
    elif victim:
        # A captured piece's value (material plus square bonus) leaves the
        # board. The tables are signed, so subtracting an enemy piece's
        # negative value correctly raises our score.
        middlegame -= MG[victim + 6][target]
        endgame -= EG[victim + 6][target]
        phase -= PHASE_WEIGHTS[abs(victim)]
    if promotion:
        # Swap the pawn that arrived on the last rank for the new piece.
        new_slot = (promotion if piece > 0 else -promotion) + 6
        middlegame += MG[new_slot][target] - MG[slot][target]
        endgame += EG[new_slot][target] - EG[slot][target]
        phase += PHASE_WEIGHTS[promotion]
    elif flag == FLAG_CASTLE:
        # The king's part is counted above; add the rook's hop as well.
        rook_from, rook_to = (origin + 3, origin + 1) if target > origin else (origin - 4, origin - 1)
        rook_slot = board[rook_from] + 6
        middlegame += MG[rook_slot][rook_to] - MG[rook_slot][rook_from]
        endgame += EG[rook_slot][rook_to] - EG[rook_slot][rook_from]
    return middlegame, endgame, phase


def _blend(middlegame: int, endgame: int, phase: int, side: int) -> int:
    """Blend the two scores by game phase and return it for the side to move.

    Beginner note: this is a "tapered" evaluation. ``phase`` counts the
    pieces left (queens weigh most, pawns nothing). With everything on the
    board the middlegame score counts fully; as pieces come off, the endgame
    score takes over, so the king steps from hiding to centre stage smoothly
    instead of all at once.
    """

    weight = min(phase, MAX_PHASE)
    # Multiply by the side before dividing, so a position and its colour-swapped
    # mirror round the same way.
    return (middlegame * weight + endgame * (MAX_PHASE - weight)) * side // MAX_PHASE


def structure_parts(position: Position) -> tuple[int, int]:
    """Return the (middlegame, endgame) score of pawn structure and piece placement, white's view.

    These terms depend on several pieces at once, so unlike the piece-square
    score they cannot be updated move by move; the search caches them per
    position instead. They are: doubled, isolated and passed pawns, the
    bishop pair, rooks on open or half-open files, and the pawns sheltering
    each king.

    Beginner note: a *passed* pawn has no enemy pawn in front of it on its
    own file or the files next to it, so only pieces can stop it promoting.
    An *isolated* pawn has no friendly pawn on a neighbouring file to
    protect it, and *doubled* pawns stand on the same file, getting in each
    other's way.
    """

    board = position.board
    # First pass: note where every pawn stands (the ranks of each colour's
    # pawns, file by file), count bishops, and list the rooks.
    files: dict[int, list[list[int]]] = {WHITE: [[] for _ in range(8)], BLACK: [[] for _ in range(8)]}
    bishops = {WHITE: 0, BLACK: 0}
    rooks: list[tuple[int, int]] = []
    for index in SQUARES:
        piece = board[index]
        if not piece or piece == KING or piece == -KING:
            continue
        kind = piece if piece > 0 else -piece
        colour = WHITE if piece > 0 else BLACK
        if kind == PAWN:
            files[colour][_FILE[index]].append(_RANK[index])
        elif kind == BISHOP:
            bishops[colour] += 1
        elif kind == ROOK:
            rooks.append((colour, _FILE[index]))
    # Second pass: score each colour. Every term is multiplied by ``colour``
    # (+1 or -1), so black's bonuses lower the white-point-of-view total.
    middlegame = endgame = 0
    for colour in (WHITE, BLACK):
        own, enemy = files[colour], files[-colour]
        for file, ranks in enumerate(own):
            if not ranks:
                continue
            extra = len(ranks) - 1  # two pawns on a file = one "extra" (doubled) pawn
            middlegame += colour * DOUBLED_PAWN[0] * extra
            endgame += colour * DOUBLED_PAWN[1] * extra
            if (file == 0 or not own[file - 1]) and (file == 7 or not own[file + 1]):
                middlegame += colour * ISOLATED_PAWN[0] * len(ranks)
                endgame += colour * ISOLATED_PAWN[1] * len(ranks)
            # Only the most advanced pawn of a file can be passed.
            front = max(ranks) if colour == WHITE else min(ranks)
            blockers = [rank for near in range(max(0, file - 1), min(7, file + 1) + 1) for rank in enemy[near]]
            if all(rank < front if colour == WHITE else rank > front for rank in blockers):
                advanced = front if colour == WHITE else 7 - front
                middlegame += colour * PASSED_PAWN_MG[advanced]
                endgame += colour * PASSED_PAWN_EG[advanced]
        if bishops[colour] >= 2:
            middlegame += colour * BISHOP_PAIR[0]
            endgame += colour * BISHOP_PAIR[1]
        # King shelter: while the king is still on its first two ranks, reward
        # its own pawns standing one or two squares in front of it.
        king = position.kings[0 if colour == WHITE else 1]
        king_file, king_rank = file_of(king), rank_of(king)
        home = 0 if colour == WHITE else 7
        if abs(king_rank - home) <= 1:
            for file in range(max(0, king_file - 1), min(7, king_file + 1) + 1):
                for rank in own[file]:
                    ahead = (rank - king_rank) * colour
                    if ahead == 1:
                        middlegame += colour * KING_SHIELD_NEAR
                    elif ahead == 2:
                        middlegame += colour * KING_SHIELD_FAR
    # Rooks like files they can use: no pawns at all ("open"), or only enemy
    # pawns to attack ("half-open").
    for colour, file in rooks:
        if not files[WHITE][file] and not files[BLACK][file]:
            middlegame += colour * ROOK_OPEN_FILE[0]
            endgame += colour * ROOK_OPEN_FILE[1]
        elif not files[colour][file]:
            middlegame += colour * ROOK_SEMI_OPEN_FILE[0]
            endgame += colour * ROOK_SEMI_OPEN_FILE[1]
    return middlegame, endgame


def evaluate(position: Position) -> int:
    """Return the static score of ``position`` in centipawns for the side to move."""

    middlegame, endgame, phase = score_parts(position)
    structure = structure_parts(position)
    return _blend(middlegame + structure[0], endgame + structure[1], phase, position.side)


class SearchAborted(Exception):
    """Raised inside the search when the node budget or the stop flag ends it early."""


@dataclass
class SearchResult:
    """What a search found.

    ``move`` is None only when the side to move has no legal move (then
    ``score`` is ``-MATE`` for checkmate or 0 for stalemate). ``root_scores``
    pairs each root move with its score at ``depth``; moves far below the best
    (outside the noise margin) only carry an upper bound.
    """

    move: int | None
    score: int
    depth: int
    nodes: int
    root_scores: list[tuple[int, int]] = field(default_factory=list)


@dataclass(frozen=True)
class Thought:
    """A chosen move and what the chooser thinks of its position.

    ``score`` is in centipawns for the side to move (negative: it is losing;
    near ``MATE``: a forced mate). It is None when nothing was calculated: a
    move from the opening book, the only legal move, or a random blunder.
    """

    move: int
    score: int | None


class Searcher:
    """One search over a private copy of a position (see the module docstring)."""

    def __init__(self, position: Position, node_budget: int, stop_event: threading.Event | None = None) -> None:
        """Prepare a search of ``position`` limited to roughly ``node_budget`` nodes."""

        # A private copy: the search pushes and pops thousands of moves, and
        # the real game (perhaps on another thread) must never see them.
        self.position = position.copy()
        self.node_budget = node_budget
        self.stop_event = stop_event
        self.nodes = 0  # positions visited so far (each call to _tick)
        self.can_abort = False
        # Transposition table: zobrist hash -> (depth, score, EXACT/LOWER/UPPER, best move).
        self.tt: dict[int, tuple[int, int, int, int]] = {}
        self.tt_limit = TT_MAX_ENTRIES
        # Two "killer" moves per ply: quiet moves that recently caused a cutoff there.
        self.killers = [[0, 0] for _ in range(MAX_PLY + 2)]
        # History heuristic: (from, to) bits -> how useful that quiet move has been.
        self.history: dict[int, int] = {}
        self.structure_cache: dict[int, tuple[int, int]] = {}
        self.structure_limit = STRUCTURE_CACHE_MAX

    # ------------------------------------------------------------ driver
    def run(self, max_depth: int, margin: int) -> SearchResult:
        """Deepen from 1 ply to ``max_depth`` and return the deepest finished result.

        ``margin`` > 0 asks for exact scores of every root move within that many
        centipawns of the best (the level noise needs them); 0 is a plain search.
        Depth 1 always finishes, even when the budget or stop flag says stop.
        """

        position = self.position
        root_moves = position.legal_moves()
        if not root_moves:
            return SearchResult(None, -MATE if position.in_check() else 0, 0, 0)
        parts = score_parts(position)
        # A fallback answer in case not even depth 1 can be recorded.
        result = SearchResult(root_moves[0], 0, 0, 0)
        for depth in range(1, max_depth + 1):
            if depth > 1 and self.stop_event is not None and self.stop_event.is_set():
                break
            # Depth 1 is cheap and is never aborted, so there is always a real
            # move to play. Deeper searches may be cut off part-way; their
            # half-finished results are thrown away (see ``except`` below).
            self.can_abort = depth > 1
            try:
                move, score, scores = self._root(root_moves, depth, margin, parts)
            except SearchAborted:
                break
            result = SearchResult(move, score, depth, self.nodes, scores)
            # Search the best move first next time.
            root_moves.remove(move)
            root_moves.insert(0, move)
            if abs(score) >= MATE_THRESHOLD or self.nodes >= self.node_budget:
                break
        result.nodes = self.nodes
        return result

    def _root(self, moves: list[int], depth: int, margin: int,
              parts: tuple[int, int, int]) -> tuple[int, int, list[tuple[int, int]]]:
        """Search every root move to ``depth`` and return (best move, best score, all scores).

        Beginner note: normally a move only has to be proved worse than the best
        one so far, which is cheap. A noisy level needs more: it may play any
        move whose score is near the best, so those scores must be exact. So
        each move is searched with a window that starts ``margin`` centipawns
        below the best score found so far (the "floor"). Moves above the floor
        get exact scores; moves below it only get an upper bound. A wider
        margin costs more nodes, which is why noise lowers a level's strength
        more than you might expect.
        """

        position = self.position
        middlegame, endgame, phase = parts
        best_move, best = moves[0], -INF
        scores = []
        for move in moves:
            delta = move_delta(position, move)
            floor = best - margin if best > -INF else -INF
            # The child searches from the opponent's side, so our window
            # (floor, +INF) becomes (-INF, -floor) for it: negamax flips signs.
            position.push(move)
            try:
                score = -self._negamax(depth - 1, -INF, -floor, 1, middlegame + delta[0], endgame + delta[1],
                                       phase + delta[2], True)
            finally:
                position.pop()
            scores.append((move, score))
            if score > best:
                best_move, best = move, score
        return best_move, best, scores

    def _static(self, middlegame: int, endgame: int, phase: int, alpha: int, beta: int) -> int:
        """Return the static score for the side to move: piece-square parts plus the (cached) structure.

        When the piece-square score is already far outside (alpha, beta), the
        structure cannot change what the search does with it, so it is
        skipped ("lazy evaluation").
        """

        position = self.position
        quick = _blend(middlegame, endgame, phase, position.side)
        if quick - LAZY_EVAL_MARGIN_CP >= beta or quick + LAZY_EVAL_MARGIN_CP <= alpha:
            return quick
        key = position.zobrist
        structure = self.structure_cache.get(key)
        if structure is None:
            if len(self.structure_cache) >= self.structure_limit:
                self.structure_cache.clear()
            structure = self.structure_cache[key] = structure_parts(position)
        return _blend(middlegame + structure[0], endgame + structure[1], phase, position.side)

    def _tick(self) -> None:
        """Count a node and abort when the budget is spent or a stop was requested."""

        self.nodes += 1
        if self.can_abort and self.nodes % SEARCH_CHECK_EVERY == 0 and (
                self.nodes >= self.node_budget or (self.stop_event is not None and self.stop_event.is_set())):
            raise SearchAborted

    def _is_draw(self) -> bool:
        """True when the position repeats an earlier one or the fifty-move rule has run out.

        Inside the search a single repetition already counts as a draw: if a
        position can be repeated once, it can be repeated again.
        """

        position = self.position
        if position.halfmove >= 100:
            return True
        # A position needs at least four plies (two moves each) to come back,
        # and none can come back across a capture or pawn move, which reset
        # the clock; so only the last ``halfmove`` plies are worth scanning.
        if position.halfmove < 4:
            return False
        return position.zobrist in position.history[-(position.halfmove + 1):-1]

    # ------------------------------------------------------------ search
    def _negamax(self, depth: int, alpha: int, beta: int, ply: int, middlegame: int, endgame: int, phase: int,
                 null_ok: bool) -> int:
        """Return the score of the current position for the side to move, searched ``depth`` plies.

        ``alpha`` and ``beta`` are the window (see the module docstring). ``ply`` is
        the distance from the root, so mates can be scored by how soon they come.
        ``middlegame``, ``endgame`` and ``phase`` are the running ``score_parts`` of
        this position. ``null_ok`` is False right after a null move, because two
        passes in a row would only bring the same position back.
        """

        self._tick()
        position = self.position
        if self._is_draw():
            return 0
        side = position.side
        in_check = position.in_check()
        if in_check:
            depth += 1  # never stop the look-ahead while in check
        if depth <= 0 or ply >= MAX_PLY:
            return self._quiesce(alpha, beta, ply, middlegame, endgame, phase)
        # 1. Transposition table: maybe this position was already searched
        # (reached by another move order). An entry at least as deep can
        # answer at once: an exact score always, a bound only when it already
        # falls outside our window. Even a shallower entry still tells us
        # which move to try first.
        key = position.zobrist
        entry = self.tt.get(key)
        tt_move = 0
        if entry is not None:
            entry_depth, entry_score, entry_kind, tt_move = entry
            if entry_depth >= depth:
                score = _from_tt(entry_score, ply)
                if entry_kind == EXACT or (entry_kind == LOWER and score >= beta) or (
                        entry_kind == UPPER and score <= alpha):
                    return score
        # 2. Null-move pruning: if we already look good enough to beat beta,
        # pretend to pass and let the opponent move twice in a row, searched
        # shallower. If we *still* beat beta, a real move would do at least as
        # well, so stop here. It is unsafe in check (passing is illegal), in
        # near-pawn-only endings (where passing can really be best, called
        # zugzwang) and near mate scores, hence the conditions.
        if (null_ok and not in_check and depth >= NULL_MOVE_MIN_DEPTH and phase >= NULL_MOVE_MIN_PHASE
                and beta < MATE_THRESHOLD and self._static(middlegame, endgame, phase, beta - 1, beta) >= beta):
            position.push_null()
            try:
                score = -self._negamax(depth - 1 - NULL_MOVE_REDUCTION, -beta, -beta + 1, ply + 1, middlegame,
                                       endgame, phase, False)
            finally:
                position.pop_null()
            if score >= beta:
                return beta
        # 3. Search the moves, best-looking first.
        original_alpha = alpha
        best, best_move = -INF, 0
        legal = 0
        slot = 0 if side == WHITE else 1
        board = position.board
        # Pseudo-legal moves are filtered after ``push`` (below), which is
        # cheaper than calling ``legal_moves`` and then pushing every move again.
        for move in self._ordered(position.pseudo_moves(), tt_move, ply):
            delta = move_delta(position, move)
            # "Quiet" = no capture and no promotion. Only quiet moves are
            # reduced, and only quiet moves become killers and history.
            quiet = board[(move >> 7) & 127] == 0 and not (move >> 14) & 7 and (move >> 17) != FLAG_EN_PASSANT
            position.push(move)
            if position.is_attacked(position.kings[slot], -side):
                position.pop()
                continue  # illegal: it leaves our own king in check
            legal += 1
            child = (middlegame + delta[0], endgame + delta[1], phase + delta[2])
            try:
                if legal == 1:
                    # The first (best-ordered) move gets the full window.
                    score = -self._negamax(depth - 1, -beta, -alpha, ply + 1, *child, True)
                else:
                    # Every later move is first tested with a "null window"
                    # (alpha, alpha + 1), which only answers "better than
                    # alpha or not?" and is much cheaper. Late quiet moves are
                    # also searched one ply shallower (late-move reduction).
                    reduction = 1 if (quiet and not in_check and depth >= LMR_MIN_DEPTH
                                      and legal > LMR_AFTER_MOVES and not position.in_check()) else 0
                    score = -self._negamax(depth - 1 - reduction, -alpha - 1, -alpha, ply + 1, *child, True)
                    # If the cheap test says "better", search it again properly.
                    if alpha < score < beta or (reduction and score > alpha):
                        score = -self._negamax(depth - 1, -beta, -alpha, ply + 1, *child, True)
            finally:
                position.pop()
            if score > best:
                best, best_move = score, move
            if score > alpha:
                alpha = score
            if alpha >= beta:
                # Beta cutoff: this move is so good the opponent will never
                # allow this position, so the other moves need no search.
                # Remember the quiet move that did it ("killer" for this ply,
                # plus a history bonus) so it is tried early elsewhere too.
                if quiet:
                    killers = self.killers[ply]
                    if killers[0] != move:
                        killers[1], killers[0] = killers[0], move
                    key_ft = move & 0x3FFF  # just the from and to squares
                    self.history[key_ft] = self.history.get(key_ft, 0) + depth * depth
                break
        if legal == 0:
            # No legal move: mated (minus ``ply``, so nearer mates score
            # higher for the winner) or stalemated (a draw).
            return -MATE + ply if in_check else 0
        # 4. Store the result for later. A score that never rose above the old
        # alpha is only an upper bound; one at or above beta is a lower bound.
        kind = UPPER if best <= original_alpha else LOWER if best >= beta else EXACT
        if len(self.tt) >= self.tt_limit:
            self.tt.clear()  # crude, but keeps memory bounded in long games
        self.tt[key] = (depth, _to_tt(best, ply), kind, best_move)
        return best

    def _quiesce(self, alpha: int, beta: int, ply: int, middlegame: int, endgame: int, phase: int) -> int:
        """Follow captures until the position is quiet, then return the static score.

        Beginner note: "standing pat" means taking the static score when no
        capture looks better. That is only fair when the side to move could
        make a quiet move instead, so in check there is no standing pat: every
        escape (quiet ones too) is searched, and having none is checkmate.
        """

        self._tick()
        position = self.position
        side = position.side
        in_check = position.in_check()
        if ply >= MAX_PLY:
            return self._static(middlegame, endgame, phase, alpha, beta)
        if in_check:
            stand_pat = -INF
            moves = position.pseudo_moves()
        else:
            stand_pat = self._static(middlegame, endgame, phase, alpha, beta)
            if stand_pat >= beta:
                return stand_pat
            if stand_pat > alpha:
                alpha = stand_pat
            moves = position.pseudo_moves(captures_only=True)
        board = position.board
        slot = 0 if side == WHITE else 1
        legal = 0
        for move in self._ordered(moves, 0, MAX_PLY + 1):
            if not in_check:
                # Delta pruning: skip a capture that could not lift us to
                # alpha even if we won the piece for free (plus a margin for
                # the positional swing). Taking a pawn when a rook down is
                # not worth searching.
                victim = abs(board[(move >> 7) & 127])
                gain = PIECE_VALUES[victim] + (PIECE_VALUES[QUEEN] if (move >> 14) & 7 else 0)
                if (move >> 17) == FLAG_EN_PASSANT:
                    gain = PIECE_VALUES[PAWN]  # the target square is empty in passing
                if stand_pat + gain + DELTA_MARGIN_CP < alpha:
                    continue
            delta = move_delta(position, move)
            position.push(move)
            if position.is_attacked(position.kings[slot], -side):
                position.pop()
                continue
            legal += 1
            try:
                score = -self._quiesce(-beta, -alpha, ply + 1, middlegame + delta[0], endgame + delta[1],
                                       phase + delta[2])
            finally:
                position.pop()
            if score >= beta:
                return score
            if score > alpha:
                alpha = score
        if in_check and legal == 0:
            return -MATE + ply
        return alpha

    def _ordered(self, moves: list[int], tt_move: int, ply: int) -> list[int]:
        """Sort moves best-first: the remembered move, then captures (MVV-LVA), killers, history.

        Beginner note: alpha-beta skips the most when the best move is tried
        first, so a good guess at the order is worth a lot. The tiers are
        spaced far apart (10,000,000 / 1,000,000 / 900,000 / 800,000 / history)
        so a move from a higher tier always sorts before any lower one.
        """

        board = self.position.board
        killers = self.killers[ply] if ply <= MAX_PLY else (0, 0)
        history = self.history

        def priority(move: int) -> int:
            """Return the sort key of one move (bigger is searched earlier)."""

            if move == tt_move:
                return 10_000_000
            victim = board[(move >> 7) & 127]
            if victim or (move >> 17) == FLAG_EN_PASSANT or (move >> 14) & 7:
                # MVV-LVA, "most valuable victim, least valuable attacker":
                # pawn takes queen first, queen takes pawn last. Promotions
                # get an extra boost by the new piece's type.
                return (1_000_000 + 10 * PIECE_VALUES[abs(victim)] - PIECE_VALUES[abs(board[move & 127])]
                        + ((move >> 14) & 7) * 1_000)
            # Quiet moves that caused a cutoff at this same ply elsewhere.
            if move == killers[0]:
                return 900_000
            if move == killers[1]:
                return 800_000
            # Every other quiet move: how often it has cut off anywhere, weighted by depth.
            return history.get(move & 0x3FFF, 0)

        return sorted(moves, key=priority, reverse=True)


def _to_tt(score: int, ply: int) -> int:
    """Store mate scores relative to the stored node, so they stay right when reached by another path.

    Beginner note: a mate score depends on how far away the mate is from the
    *root* ("mate in 5 from here"). The same position can be met at different
    distances from the root, so the table stores "mate in N from this node"
    instead, and ``_from_tt`` converts it back for wherever it is found.
    """

    if score >= MATE_THRESHOLD:
        return score + ply
    if score <= -MATE_THRESHOLD:
        return score - ply
    return score


def _from_tt(score: int, ply: int) -> int:
    """Undo ``_to_tt`` for a node ``ply`` plies from the root."""

    if score >= MATE_THRESHOLD:
        return score - ply
    if score <= -MATE_THRESHOLD:
        return score + ply
    return score


def search(position: Position, depth: int, nodes: int, stop_event: threading.Event | None = None,
           margin: int = 0) -> SearchResult:
    """Search ``position`` up to ``depth`` plies within about ``nodes`` nodes (see ``Searcher.run``)."""

    return Searcher(position, nodes, stop_event).run(depth, margin)


def choose_move(position: Position, level: Level, rng: random.Random,
                stop_event: threading.Event | None = None) -> int:
    """Return just the move of ``think``."""

    return think(position, level, rng, stop_event).move


def judge(position: Position, depth: int, nodes: int, stop_event: threading.Event | None = None) -> Thought:
    """Return the best move and an honest score for any unfinished position: no noise, no blunders, no shortcut."""

    result = search(position, depth, nodes, stop_event)
    if result.move is None:
        raise ValueError("there is nothing to judge in a finished position")
    return Thought(result.move, result.score)


def think(position: Position, level: Level, rng: random.Random,
          stop_event: threading.Event | None = None) -> Thought:
    """Return the move the bot plays at ``level``, with its score (no opening book; see ``openings.bot_thought``).

    The only legal move is played at once. Otherwise, with chance
    ``blunder_chance`` a random legal move is played; else every root move's
    score gets Gaussian noise of ``noise_cp`` centipawns and the best noisy
    score wins. ``rng`` makes the choice repeatable.
    """

    legal = position.legal_moves()
    if not legal:
        raise ValueError("there is no move to choose in a finished position")
    if len(legal) == 1:
        return Thought(legal[0], None)
    if level.blunder_chance and rng.random() < level.blunder_chance:
        return Thought(rng.choice(legal), None)  # a "blunder": no thinking at all this move
    # Ask for exact scores within three standard deviations of the noise: a
    # move further below the best than that almost never wins the noisy pick.
    result = search(position, level.depth, level.nodes, stop_event, margin=3 * level.noise_cp)
    assert result.move is not None
    if not level.noise_cp:
        return Thought(result.move, result.score)
    # Add random noise to every root move's score and play the highest. With
    # noise 15, of two moves 10 centipawns apart the worse one still wins
    # about a third of the time, but a move a whole pawn worse almost never does.
    noisy = [(score + rng.gauss(0.0, level.noise_cp), index) for index, (_move, score) in enumerate(result.root_scores)]
    # The score stays the honest one: the noise changes what the bot plays,
    # not what it believes about its position.
    return Thought(result.root_scores[max(noisy)[1]][0], result.score)
