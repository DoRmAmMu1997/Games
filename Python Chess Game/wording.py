"""The words the game uses for its levels and for how a game ended.

Several screens describe the same things, so the text lives here once.
"""

from __future__ import annotations

from game import ChessGame
from settings import FINAL_BOSS_BLURB, FINAL_BOSS_LEVEL, FINAL_BOSS_NAME, LEVEL_BLURBS

# How each ``Outcome.reason`` reads after "You win - " or in the game list.
OUTCOME_TEXT = {
    "checkmate": "by checkmate",
    "stalemate": "by stalemate",
    "insufficient_material": "insufficient material",
    "fifty_move": "fifty-move rule",
    "threefold_repetition": "threefold repetition",
    "resignation": "by resignation",
    "agreement": "by agreement",
}


def level_title(number: int) -> str:
    """Return the name shown for a level."""

    return FINAL_BOSS_NAME if number == FINAL_BOSS_LEVEL else f"Level {number}"


def level_blurb(number: int) -> str:
    """Return the one-line description of a level."""

    # Levels count from 1 and lists from 0, hence the ``- 1``.
    return FINAL_BOSS_BLURB if number == FINAL_BOSS_LEVEL else LEVEL_BLURBS[number - 1]


def outcome_text(game: ChessGame) -> str:
    """Return how a finished game ended, naming the bot when it was the bot that resigned."""

    assert game.outcome is not None
    if game.outcome.reason == "resignation" and game.result_for_human() == "win":
        return f"{level_title(game.level)} resigned"
    return OUTCOME_TEXT[game.outcome.reason]
