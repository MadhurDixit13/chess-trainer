"""My repertoire's three PGNs, in data/app.db."""

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass

import chess.pgn

from chess_trainer.repertoire.tree import Name, read_game, write_game


@dataclass(frozen=True)
class Saved:
    game: chess.pgn.Game
    # When it last changed. None for a repertoire I never changed.
    updated_at: int | None


def load(connection: sqlite3.Connection, name: Name) -> Saved:
    """The repertoire's game. An empty one until it's first saved."""
    pgn, updated_at = _load_row(connection, name)
    return Saved(read_game(name, pgn), updated_at)


def _load_row(
    connection: sqlite3.Connection, name: Name
) -> tuple[str | None, int | None]:
    row = connection.execute(
        "SELECT pgn, updated_at FROM repertoire WHERE name = ?", (name,)
    ).fetchone()
    return (None, None) if row is None else (row["pgn"], row["updated_at"])


def change[T](
    connection: sqlite3.Connection,
    name: Name,
    now: int,
    edit: Callable[[chess.pgn.Game], T],
) -> tuple[Saved, T]:
    """Runs `edit` on the repertoire's game and saves the result. Returns the
    saved repertoire and what `edit` returned. Nothing is saved if it raises,
    or if it changed nothing.

    The write lock is taken before reading, so two changes at once can't
    each start from the same game and lose one of them.
    """
    connection.execute("BEGIN IMMEDIATE")
    try:
        pgn, updated_at = _load_row(connection, name)
        game = read_game(name, pgn)
        before = write_game(game)
        result = edit(game)
        after = write_game(game)
        if after != before:
            updated_at = now
            connection.execute(
                """
                INSERT INTO repertoire (name, pgn, updated_at) VALUES (?, ?, ?)
                ON CONFLICT (name) DO UPDATE SET
                    pgn = excluded.pgn, updated_at = excluded.updated_at
                """,
                (name, after, now),
            )
        connection.commit()
    except BaseException:
        connection.rollback()
        raise
    return Saved(game, updated_at), result
