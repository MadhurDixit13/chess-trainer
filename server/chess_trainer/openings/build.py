"""Build data/openings.db from rows of Lichess's chess-openings TSV files.

The file holds only downloaded opening names, never the user's own data, so it
is rebuilt from scratch rather than migrated.
"""

import re
import sqlite3
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import NamedTuple

import chess

from chess_trainer.db import DATA_DIR

OPENINGS_DATABASE_PATH = DATA_DIR / "openings.db"
ECO_PATTERN = re.compile(r"[A-E][0-9]{2}")

SCHEMA = """
CREATE TABLE opening (
    -- The position the moves reach, written by position_key().
    epd TEXT PRIMARY KEY,
    -- The Encyclopaedia of Chess Openings code, A00 to E99.
    eco TEXT NOT NULL,
    -- Such as "Sicilian Defense: Najdorf Variation".
    name TEXT NOT NULL,
    -- SAN moves with move numbers, such as "1. e4 c5".
    pgn TEXT NOT NULL,
    -- The same moves in UCI, separated by spaces, such as "e2e4 c7c5".
    uci TEXT NOT NULL
) STRICT, WITHOUT ROWID;
"""


class Opening(NamedTuple):
    epd: str
    eco: str
    name: str
    pgn: str
    uci: str


def position_key(board: chess.Board) -> str:
    """The position as a FEN without the move counters, also called an EPD.

    It names the en passant square only when a capture there is legal, as
    chess-openings does. Otherwise 1. e4 e6 2. d4 and 1. d4 e6 2. e4 would
    be two positions, since the last pawn moved two squares in each.
    """
    return board.epd(en_passant="legal")


def parse_row(row: Mapping[str, str | None]) -> Opening | None:
    """Turn one TSV row into an Opening, or None if it can't be read."""
    eco = row.get("eco") or ""
    name = row.get("name") or ""
    pgn = row.get("pgn") or ""
    if not ECO_PATTERN.fullmatch(eco) or not name:
        return None
    board = chess.Board()
    try:
        for token in pgn.split():
            # Move numbers such as "1." aren't moves.
            if not token.endswith("."):
                board.push_san(token)
    except ValueError:
        return None
    if not board.move_stack:
        return None
    return Opening(
        epd=position_key(board),
        eco=eco,
        name=name,
        pgn=pgn,
        uci=" ".join(move.uci() for move in board.move_stack),
    )


def build_openings_database(path: Path, openings: Iterable[Opening]) -> int:
    """Write the openings to a new file, then swap it in. Returns how many."""
    partial = path.with_name(path.name + ".part")
    partial.unlink(missing_ok=True)
    try:
        count = _write(partial, openings)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    # Renaming is atomic, so readers see the old file or the whole new one.
    partial.replace(path)
    return count


def _write(path: Path, openings: Iterable[Opening]) -> int:
    connection = sqlite3.connect(path)
    try:
        connection.executescript(SCHEMA)
        with connection:
            # chess-openings rejects a position listed twice. If one slips
            # through anyway, the first name wins.
            cursor = connection.executemany(
                "INSERT INTO opening VALUES (?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
                openings,
            )
        return cursor.rowcount
    finally:
        connection.close()
