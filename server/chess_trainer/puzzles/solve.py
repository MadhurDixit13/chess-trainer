"""Checks my moves against a Lichess puzzle's solution.

A puzzle's FEN is the position before the opponent's move. Its first move is
the opponent's and plays automatically, so the solution starts at the second.
My moves and the opponent's replies then take turns, ending with mine.
"""

from dataclasses import dataclass
from typing import Literal

import chess

Status = Literal["correct", "solved", "wrong"]


class IllegalMoveError(ValueError):
    pass


@dataclass(frozen=True)
class Verdict:
    status: Status
    # The opponent's answer to a correct move that doesn't end the puzzle.
    reply: chess.Move | None = None
    reply_san: str | None = None


def start_position(fen: str, solution: list[str]) -> chess.Board:
    """The position I solve from, after the opponent's first move."""
    board = chess.Board(fen)
    board.push_uci(solution[0])
    return board


def check_moves(fen: str, solution: list[str], played: list[str]) -> Verdict:
    """Judges every move I've played so far. `solution` is the puzzle's moves
    as UCI, the opponent's first move included.

    Raises IllegalMoveError for a move that isn't legal where it was played.
    """
    if not played:
        raise ValueError("Send at least one move.")
    board = start_position(fen, solution)
    expected = solution[1:]
    for index, uci in enumerate(played):
        try:
            move = board.parse_uci(uci)
        except ValueError:
            raise IllegalMoveError(f"{uci} isn't legal here.") from None
        # My moves sit at even places in the rest of the solution.
        position = index * 2
        if position >= len(expected):
            raise IllegalMoveError("The puzzle ended before that move.")
        if move != board.parse_uci(expected[position]):
            board.push(move)
            # Lichess counts any mate as solving the puzzle.
            return Verdict("solved" if board.is_checkmate() else "wrong")
        board.push(move)
        reply_position = position + 1
        if reply_position >= len(expected):
            # That was the solution's last move.
            if index + 1 < len(played):
                raise IllegalMoveError("The puzzle ended before that move.")
            return Verdict("solved")
        reply = board.parse_uci(expected[reply_position])
        if index + 1 == len(played):
            return Verdict("correct", reply, board.san(reply))
        board.push(reply)
    # Every move was played above, so the loop always returns.
    raise AssertionError("unreachable")
