"""The Learn screen's lessons: from how the pieces move to rook endgames.

Each ``Lesson`` is a few ``Page``s. A page is a short text plus a board
diagram: a FEN position, squares to highlight, and arrows to draw. The window
(``main.py``) shows one page at a time; nothing here imports pygame, so the
tests can check every diagram is a legal position and every square is real.

Beginner note: squares are named by file (column, a to h, left to right from
White's side) and rank (row, 1 to 8, from White's side), so "e4" is the e-file
on the fourth rank. Arrows are written as (from, to) square pairs.
"""

from __future__ import annotations

from dataclasses import dataclass

from chess_rules import START_FEN

TIERS = ("Beginner", "Intermediate", "Advanced")


@dataclass(frozen=True)
class Page:
    """One screen of a lesson: its text and the diagram shown beside it.

    ``fen`` is the position on the board. ``highlights`` are the squares to ring,
    and ``arrows`` the (from, to) pairs to draw, all as names such as ``"e4"``.
    """

    text: str
    fen: str
    highlights: tuple[str, ...] = ()
    arrows: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Lesson:
    """A titled lesson in one of the ``TIERS``, made of one or more pages.

    ``key`` is never shown. It names the lesson in the saved stats, so it must
    stay the same even if the title is reworded.
    """

    key: str
    title: str
    tier: str
    pages: tuple[Page, ...]


LESSONS: tuple[Lesson, ...] = (
    # ------------------------------------------------------------ Beginner
    Lesson("board", "The board and the pieces", "Beginner", (
        Page("Chess is played on 64 squares. Each side starts with 16 pieces: eight pawns, two rooks, two knights, "
             "two bishops, a queen and a king. White always moves first, then the players take turns.",
             START_FEN),
        Page("Set the board with a light square in each player's bottom-right corner. The queens start on their own "
             "colour: the white queen on the light d1 square, the black queen on the dark d8 square.",
             START_FEN, highlights=("h1", "d1", "d8")),
        Page("Every square has a name: its file (a to h, the columns) and its rank (1 to 8, the rows), both "
             "counted from White's side. The highlighted squares are e4 and d5. Move lists use these names.",
             START_FEN, highlights=("e4", "d5")),
    )),
    Lesson("long_range", "Rooks, bishops and the queen", "Beginner", (
        Page("A rook moves any number of squares along a file or a rank, as long as nothing is in the way. It "
             "cannot jump over pieces.",
             "7k/8/8/8/3R4/8/8/K7 w - - 0 1", arrows=(("d4", "d8"), ("d4", "d1"), ("d4", "a4"), ("d4", "h4"))),
        Page("A bishop moves any number of squares diagonally. It stays on squares of one colour for the whole game, "
             "so each side has a light-squared and a dark-squared bishop.",
             "8/7k/8/8/3B4/8/8/K7 w - - 0 1", arrows=(("d4", "g7"), ("d4", "a7"), ("d4", "b2"), ("d4", "g1"))),
        Page("The queen combines the two: any number of squares along a file, a rank or a diagonal. It is the most "
             "powerful piece, so keep it safe from attack by cheaper pieces.",
             "8/7k/8/8/3Q4/8/8/K7 w - - 0 1",
             arrows=(("d4", "d8"), ("d4", "h4"), ("d4", "d1"), ("d4", "a4"), ("d4", "g7"), ("d4", "a7"),
                     ("d4", "b2"), ("d4", "g1"))),
    )),
    Lesson("knight_king", "Knights and the king", "Beginner", (
        Page("The knight moves in an L: two squares in one direction, then one square to the side. It is the only "
             "piece that can jump over others. A knight in the centre reaches eight squares.",
             "7k/8/8/8/3N4/8/8/K7 w - - 0 1", highlights=("b3", "b5", "c2", "c6", "e2", "e6", "f3", "f5")),
        Page("The king moves one square in any direction. It may never move into check, that is, onto a square an "
             "enemy piece attacks. Protecting your king matters more than anything else.",
             "7k/8/8/8/3K4/8/8/8 w - - 0 1", highlights=("c3", "c4", "c5", "d3", "d5", "e3", "e4", "e5")),
    )),
    Lesson("pawns", "Pawns", "Beginner", (
        Page("A pawn moves straight forward one square, or two squares from its starting square. It captures "
             "differently: one square diagonally forward. A pawn can never move backwards.",
             "7k/8/8/3p4/4P3/8/2P5/K7 w - - 0 1", arrows=(("c2", "c4"), ("e4", "d5"))),
        Page("A pawn blocked by a piece straight in front of it cannot move forward at all, even if the blocker is "
             "an enemy piece. Here the e5 pawn blocks the e4 pawn, but it can still capture on d5.",
             "7k/8/8/3pp3/4P3/8/8/K7 w - - 0 1", highlights=("e5",), arrows=(("e4", "d5"),)),
    )),
    Lesson("check_mate", "Check, checkmate and stalemate", "Beginner", (
        Page("A king that is attacked is in check. You must get out of check at once: move the king, block the "
             "attack, or capture the attacker. Here the rook on a8 gives check along the back rank.",
             "R3k3/8/8/8/8/8/8/4K3 b - - 0 1", highlights=("e8",), arrows=(("a8", "e8"),)),
        Page("Checkmate is check with no way out, and it ends the game: the side that delivers it wins. Black's own "
             "pawns trap the king on g8, and the rook covers the whole back rank.",
             "R5k1/5ppp/8/8/8/8/8/6K1 b - - 0 1", highlights=("g8",), arrows=(("a8", "g8"),)),
        Page("Stalemate is when the side to move is NOT in check but has no legal move. It is a draw! Here Black's "
             "king has no safe square, but it is not attacked: careless winners stalemate like this all the time.",
             "7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", highlights=("h8", "g8", "h7", "g7")),
    )),
    Lesson("castling", "Castling", "Beginner", (
        Page("Castling moves the king two squares towards a rook, and the rook jumps to the king's other side. It "
             "tucks the king away and brings the rook towards the centre, all in one move.",
             "r3k2r/pppppppp/8/8/8/8/PPPPPPPP/R3K2R w KQkq - 0 1", arrows=(("e1", "g1"), ("h1", "f1"))),
        Page("You may castle only if neither the king nor that rook has moved, the squares between them are empty, "
             "and the king is not in check, does not pass through an attacked square, and does not land in check.",
             "r3k2r/pppppppp/8/8/8/8/PPPPPPPP/R4RK1 b kq - 1 1", highlights=("g1", "f1")),
    )),
    Lesson("special_pawn", "En passant and promotion", "Beginner", (
        Page("En passant: if a pawn makes its two-square first step and lands beside an enemy pawn, that pawn may "
             "capture it as if it had moved only one square. Only on the very next move! Here exd6 removes d5.",
             "4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1", highlights=("d5",), arrows=(("e5", "d6"),)),
        Page("A pawn that reaches the last rank promotes: it becomes a queen, rook, bishop or knight of your choice. "
             "Almost always choose a queen, but a knight can sometimes give a surprise check.",
             "4k3/1P6/8/8/8/8/8/4K3 w - - 0 1", arrows=(("b7", "b8"),)),
    )),
    Lesson("draws", "Draws", "Beginner", (
        Page("A game is drawn by stalemate, by agreement, when neither side has enough pieces left to mate (two "
             "bare kings, or a king and one knight or bishop against a king), or by the next two rules.",
             "8/8/4k3/8/8/2KB4/8/8 w - - 0 1", highlights=("d3",)),
        Page("Threefold repetition: the same position with the same player to move, three times. The fifty-move "
             "rule: fifty moves by each side with no capture and no pawn move. This game draws both automatically.",
             START_FEN),
    )),
    # -------------------------------------------------------- Intermediate
    Lesson("opening", "Opening principles", "Intermediate", (
        Page("In the opening, fight for the centre with pawns (e4, d4), bring out knights and bishops before the "
             "queen, and castle early. Move each piece once rather than one piece many times.",
             "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQ1RK1 w kq - 6 5",
             highlights=("e4", "e5", "d4", "d5")),
        Page("Develop with a purpose: knights to f3 and c3 control the centre, bishops aim at it. Avoid pawn moves "
             "in front of your castled king, and do not grab pawns while your pieces are still at home.",
             "r1bqk2r/pppp1ppp/2n2n2/2b1p3/2B1P3/5N2/PPPP1PPP/RNBQ1RK1 w kq - 6 5",
             arrows=(("b1", "c3"), ("d2", "d3"))),
    )),
    Lesson("values", "Piece values and trades", "Intermediate", (
        Page("A rough guide to the pieces' worth: pawn 1, knight 3, bishop 3, rook 5, queen 9. The king is "
             "priceless. Before you capture or trade, add up what you give and what you get.",
             START_FEN),
        Page("A cheap piece attacking a dear one is a threat. Here Black's d6 pawn (1) attacks the knight on e5 (3): "
             "move the knight to a safe square, because leaving it there gives two points away.",
             "r3k2r/ppp2ppp/3p4/4N3/8/8/PPP2PPP/R3K2R w KQkq - 0 1",
             highlights=("e5",), arrows=(("d6", "e5"), ("e5", "d3"))),
    )),
    Lesson("fork", "The fork", "Intermediate", (
        Page("A fork is one piece attacking two at once. Knights are the best forkers because nothing can block "
             "them. Nc7+ checks the king and attacks the rook: Black must move the king, and White takes the rook.",
             "r3k3/7p/8/1N6/8/8/7P/4K3 w - - 0 1", highlights=("e8", "a8"), arrows=(("b5", "c7"),)),
        Page("Pawns fork too. Here e5 attacks the knight and the bishop at the same time, and one of them will fall. "
             "Look for forks whenever two enemy pieces stand a knight's jump or a pawn's step apart.",
             "4k3/8/3n1b2/8/4P3/8/8/4K3 w - - 0 1", highlights=("d6", "f6"), arrows=(("e4", "e5"),)),
    )),
    Lesson("pin", "The pin", "Intermediate", (
        Page("A pin holds a piece in place because moving it would expose something more valuable behind it. The "
             "bishop on b5 pins the knight to the king: the knight is not allowed to move at all.",
             "4k3/1p4pp/2n5/1B6/8/8/6PP/4K3 w - - 0 1", highlights=("c6", "e8"), arrows=(("b5", "e8"),)),
        Page("Attack a pinned piece again, because it cannot run away. Here d5 attacks the pinned knight, and Black "
             "cannot save it.",
             "4k3/1p4pp/2n5/1B6/3P4/8/6PP/4K3 w - - 0 1", highlights=("c6",), arrows=(("d4", "d5"), ("b5", "e8"))),
    )),
    Lesson("skewer", "The skewer", "Intermediate", (
        Page("A skewer is a pin in reverse: the more valuable piece is in front. Bb2+ checks the king, which must "
             "step aside, and then the bishop captures the rook behind it on g7.",
             "8/6r1/8/8/3k4/8/6P1/2B1K3 w - - 0 1", highlights=("d4", "g7"), arrows=(("c1", "b2"), ("b2", "g7"))),
    )),
    Lesson("discovered", "Discovered attacks", "Intermediate", (
        Page("When a piece moves out of the way, it can uncover an attack by the piece behind it. Nd6+ uncovers "
             "the rook's check on e8 and checks with the knight too: a double check, so the king must move. Then "
             "the knight takes the queen on b7.",
             "4k3/1q6/8/8/4N3/8/8/4R1K1 w - - 0 1", highlights=("e8", "b7"), arrows=(("e4", "d6"), ("e1", "e8"))),
    )),
    Lesson("back_rank", "The back-rank mate", "Intermediate", (
        Page("A king behind its own unmoved pawns can be mated on its back rank by a rook or queen. Ra8# here is "
             "checkmate. Give your king an escape square (a pawn move like h3) once the game calms down.",
             "6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1", highlights=("g8",), arrows=(("a1", "a8"),)),
    )),
    Lesson("basic_mates", "Mating with queen or rook", "Intermediate", (
        Page("King and queen against a king: use the queen to shrink the enemy king's box, a knight's move away, "
             "then bring your own king up. Qe8# finishes it here, with the king guarding the escape squares.",
             "7k/4Q3/6K1/8/8/8/8/8 w - - 0 1", arrows=(("e7", "e8"),)),
        Page("King and rook against a king is the same idea, slower: push the king to the edge rank by rank, "
             "using your king to face it. Ra8# mates here because the white king covers g7 and h7.",
             "7k/8/6K1/8/8/8/8/R7 w - - 0 1", arrows=(("a1", "a8"),)),
    )),
    # ------------------------------------------------------------ Advanced
    Lesson("structure", "Pawn structure", "Advanced", (
        Page("Doubled pawns (c2, c3) block each other. An isolated pawn (a2) has no friendly pawns beside it to "
             "defend it. A passed pawn (d5) has no enemy pawns in front of it on its own or the next files.",
             "4k3/pp3ppp/8/3P4/8/2P5/P1P2PPP/4K3 w - - 0 1", highlights=("c2", "c3", "a2", "d5")),
        Page("Passed pawns must be pushed: each step makes them more dangerous, and the defender has to tie a piece "
             "down to stop them. Blockade an enemy passed pawn with a piece directly in front of it.",
             "4k3/pp3ppp/8/3P4/8/2P5/P1P2PPP/4K3 w - - 0 1", arrows=(("d5", "d8"),)),
    )),
    Lesson("outposts", "Outposts", "Advanced", (
        Page("An outpost is a square that no enemy pawn can ever attack. A knight on d5, defended by the e4 pawn "
             "and unreachable by Black's pawns, can sit there all game and dominate the board.",
             "r1r2bk1/pp3ppp/3p4/3N4/2P1P3/8/1P3PPP/R4RK1 w - - 0 1", highlights=("d5",)),
    )),
    Lesson("bishops", "Good and bad bishops", "Advanced", (
        Page("A bishop blocked by its own pawns on its colour is \"bad\": White's pawns on d4 and e5 sit on dark "
             "squares, so the dark-squared bishop on c1 has little to do. Put pawns on the other colour.",
             "4k3/pp3ppp/4p3/3pP3/3P4/8/PP3PPP/2B1K3 w - - 0 1", highlights=("c1", "d4", "e5")),
        Page("Two bishops together, the bishop pair, cover squares of both colours and are strong in open positions. "
             "Give one up for a knight only when you gain something concrete.",
             "4k3/pp3ppp/8/8/8/8/PP3PPP/2B1KB2 w - - 0 1", highlights=("c1", "f1")),
    )),
    Lesson("rooks", "Active rooks", "Advanced", (
        Page("Rooks belong on open files, where no pawns block them. A rook on the seventh rank attacks the enemy "
             "pawns from the side and traps the king on the back rank.",
             "3r2k1/pR3ppp/8/8/8/8/P4PPP/6K1 w - - 0 1", highlights=("a7", "f7", "g7", "h7"),
             arrows=(("b7", "a7"),)),
    )),
    Lesson("opposition", "King activity and the opposition", "Advanced", (
        Page("In the endgame the king becomes a fighting piece: bring it to the centre. When two kings face each "
             "other with one square between, the side NOT to move has the opposition and wins the standoff.",
             "8/8/8/4k3/8/4K3/4P3/8 b - - 0 1", highlights=("e4",)),
        Page("With Black to move, the black king must give way and the white king walks forward. With the "
             "opposition, the attacking king leads its pawn to promotion.",
             "8/8/8/4k3/8/4K3/4P3/8 b - - 0 1", arrows=(("e3", "d4"),)),
    )),
    Lesson("square", "The square of the pawn", "Advanced", (
        Page("Can a king catch a passed pawn? Draw a square from the pawn to its promotion rank. If the king can "
             "step into that square, it catches the pawn. Here the square runs a5, a1, e1, e5.",
             "7k/8/8/p7/8/8/8/5K2 w - - 0 1", highlights=("a5", "a1", "e1", "e5")),
        Page("White to move: Ke2 steps inside the square and catches the pawn in time. If it were Black's move, "
             "a4 would shrink the square to a4-d1, out of the king's reach, and the pawn would run home.",
             "7k/8/8/p7/8/8/8/5K2 w - - 0 1", arrows=(("f1", "e2"), ("a5", "a1"))),
    )),
    Lesson("lucena", "The Lucena position", "Advanced", (
        Page("Rook and pawn against rook. White's pawn is one step from queening, but the king blocks it and the "
             "black rook keeps checking. The winning plan is called building a bridge.",
             "1K6/1P2k3/8/8/8/8/r7/3R4 w - - 0 1", highlights=("b7", "b8")),
        Page("1. Rd4! Then the king walks out (Kc7, Kb6, Kc6, Kb5). When the checks come, Rb4 blocks them with "
             "the rook, protected by the king: the bridge. The pawn then queens.",
             "1K6/1P2k3/8/8/3R4/8/r7/8 b - - 1 1", arrows=(("d1", "d4"), ("d4", "b4"))),
    )),
    Lesson("philidor", "The Philidor position", "Advanced", (
        Page("The defence: keep your king in front of the pawn and your rook on your third rank (here the sixth), "
             "so the white king cannot come forward.",
             "4k3/8/r7/4PK2/8/8/8/1R6 b - - 0 1", highlights=("a6",)),
        Page("Once the pawn steps to e6, it can no longer shelter its king from behind, so the rook drops to the "
             "first rank and checks from far away. White cannot escape the checks: a draw.",
             "4k3/7R/4P3/5K2/8/8/8/r7 w - - 0 2", arrows=(("a6", "a1"),)),
    )),
)


def lessons_in(tier: str) -> list[Lesson]:
    """Return the lessons of one tier, in teaching order."""

    return [lesson for lesson in LESSONS if lesson.tier == tier]
