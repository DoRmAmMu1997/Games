"""Finished games kept for study: the record of a game, and stepping through it.

The window saves the last few games the player finished. This module turns a
finished ``ChessGame`` into saved data and back, and ``Review`` replays one
move by move. It never imports pygame.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from chess_rules import BLACK, WHITE, Position
from game import ChessGame
from settings import HISTORY_GAMES

_WINNER_TEXT = {WHITE: "w", BLACK: "b", None: None}


@dataclass
class GameRecord:
    """One finished game and the day it ended (``"2026-12-24"``)."""

    game: ChessGame
    finished: str

    def to_dict(self) -> dict:
        """Return the record as JSON-ready data.

        The result is stored next to the moves because the moves alone cannot
        show a resignation or an agreed draw.
        """

        outcome = self.game.outcome
        assert outcome is not None
        return {
            "finished": self.finished,
            "reason": outcome.reason,
            "winner": _WINNER_TEXT[outcome.winner],
            "game": self.game.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Any) -> GameRecord:
        """Rebuild a record, raising ValueError for anything a finished game could not have saved.

        ``ChessGame.from_dict`` replays and checks every move. If the board
        then shows no result, the stored one must be an ending the players
        chose themselves.
        """

        if not isinstance(data, dict):
            raise ValueError("a game record must be a JSON object")
        finished = data.get("finished")
        if not isinstance(finished, str):
            raise ValueError("a game record needs the day it finished")
        date.fromisoformat(finished)  # raises ValueError for anything that is not a day
        game = ChessGame.from_dict(data.get("game", {}))
        if game.human_colour is None:
            raise ValueError("a game record needs a human player")
        if game.outcome is None:
            reason, winner = data.get("reason"), data.get("winner")
            if reason == "resignation" and winner in ("w", "b"):
                game.resign(BLACK if winner == "w" else WHITE)
            elif reason == "agreement":
                game.draw_offer = game.human_colour
                game.accept_draw()
            else:
                raise ValueError(f"an unfinished game cannot have ended by {reason!r}")
        game.drain_events()
        return cls(game, finished)


def load_records(data: Any) -> tuple[list[GameRecord], list[Exception]]:
    """Read saved history data: the usable records, newest first, and what was wrong with the others."""

    entries = data.get("games") if isinstance(data, dict) else None
    records: list[GameRecord] = []
    problems: list[Exception] = []
    for entry in entries[:HISTORY_GAMES] if isinstance(entries, list) else ():
        try:
            records.append(GameRecord.from_dict(entry))
        except (TypeError, ValueError) as error:
            problems.append(error)
    return records, problems


def remember(records: Sequence[GameRecord], record: GameRecord) -> list[GameRecord]:
    """Return the history with ``record`` first; the oldest game drops out when it is full."""

    return [record, *records][:HISTORY_GAMES]


class Review:
    """A finished game being stepped through.

    ``ply`` counts the moves shown so far (0 is the starting position), and
    ``position`` is the board after them. The record itself is never changed.
    """

    def __init__(self, record: GameRecord) -> None:
        """Open ``record`` at its starting position."""

        self.record = record
        self.moves = record.game.moves
        self.position = Position.from_fen(record.game.start_fen)
        self.ply = 0

    @property
    def last_move(self) -> int | None:
        """The move that led to the position shown, or None at the start."""

        return self.position.last_move

    def go(self, ply: int) -> None:
        """Show the position after ``ply`` moves (numbers past either end stop there)."""

        self.ply = max(0, min(len(self.moves), ply))
        while self.position.move_count < self.ply:
            self.position.push(self.moves[self.position.move_count])
        while self.position.move_count > self.ply:
            self.position.pop()
