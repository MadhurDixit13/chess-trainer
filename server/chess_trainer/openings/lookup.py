"""Name the opening of a game or position from data/openings.db."""

import sqlite3

import chess

from chess_trainer.openings.build import Opening, position_key


def find_opening(connection: sqlite3.Connection, board: chess.Board) -> Opening | None:
    """The last named position on the way to this board, or None.

    The board's move stack is the line, and its current position is the end.
    Checking every position on the line keeps the name after the game leaves
    the known moves. Checking by position names a line that got there in an
    unusual move order.
    """
    replay = board.root()
    keys = [position_key(replay)]
    for move in board.move_stack:
        replay.push(move)
        keys.append(position_key(replay))
    placeholders = ", ".join(["?"] * len(keys))
    rows = connection.execute(
        f"SELECT epd, eco, name, pgn, uci FROM opening WHERE epd IN ({placeholders})",
        keys,
    ).fetchall()
    named = {row[0]: Opening(*row) for row in rows}
    for key in reversed(keys):
        if key in named:
            return named[key]
    return None
