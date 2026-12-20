"""Puzzles from data/puzzles.db, and my attempts at them in data/app.db."""

import sqlite3
from collections.abc import Iterator, Sequence
from typing import Literal

from pydantic import BaseModel

from chess_trainer.puzzles.build import PUZZLE_DATABASE_PATH
from chess_trainer.puzzles.glicko import Rating

# Where a new player starts, as in Glickman's paper.
STARTING_RATING = Rating(rating=1500, deviation=350, volatility=0.06)

# The trainer an attempt came from. Only rated puzzles change my rating.
PuzzleMode = Literal["rated", "themes", "calculation"]


class PuzzleRecord(BaseModel):
    id: str
    fen: str
    # UCI moves separated by spaces. The first is the opponent's.
    moves: str
    rating: int
    rating_deviation: int
    themes: str
    game_url: str


def get_puzzles_connection() -> Iterator[sqlite3.Connection | None]:
    """Opens data/puzzles.db to read. None until make puzzles builds it."""
    if not PUZZLE_DATABASE_PATH.exists():
        yield None
        return
    # A request's dependency and endpoint can run on different threads.
    connection = sqlite3.connect(
        f"{PUZZLE_DATABASE_PATH.as_uri()}?mode=ro",
        uri=True,
        check_same_thread=False,
    )
    connection.row_factory = sqlite3.Row
    try:
        yield connection
    finally:
        connection.close()


_PUZZLE_COLUMNS = "id, fen, moves, rating, rating_deviation, themes, game_url"


def load_puzzle(connection: sqlite3.Connection, puzzle_id: str) -> PuzzleRecord | None:
    row = connection.execute(
        f"SELECT {_PUZZLE_COLUMNS} FROM puzzle WHERE id = ?", (puzzle_id,)
    ).fetchone()
    return None if row is None else PuzzleRecord.model_validate(dict(row))


def random_puzzles(
    connection: sqlite3.Connection,
    low: int,
    high: int,
    limit: int,
    themes: Sequence[str] = (),
) -> list[PuzzleRecord]:
    """Up to `limit` puzzles rated from `low` to `high`, in random order. With
    `themes`, only puzzles that have at least one of them."""
    if not themes:
        rows = connection.execute(
            f"""
            SELECT {_PUZZLE_COLUMNS} FROM puzzle
            WHERE rating BETWEEN ? AND ?
            ORDER BY random()
            LIMIT ?
            """,
            (low, high, limit),
        ).fetchall()
        return [PuzzleRecord.model_validate(dict(row)) for row in rows]
    # puzzle_theme is sorted by theme, then rating, so this reads only the
    # matching rows. GROUP BY keeps a puzzle with two of the themes once.
    rows = connection.execute(
        f"""
        SELECT {_PUZZLE_COLUMNS} FROM puzzle
        WHERE id IN (
            SELECT puzzle_id FROM puzzle_theme
            WHERE theme IN ({_placeholders(themes)}) AND rating BETWEEN ? AND ?
            GROUP BY puzzle_id
            ORDER BY random()
            LIMIT ?
        )
        ORDER BY random()
        """,
        (*themes, low, high, limit),
    ).fetchall()
    return [PuzzleRecord.model_validate(dict(row)) for row in rows]


def unknown_themes(connection: sqlite3.Connection, themes: Sequence[str]) -> list[str]:
    """The ones among `themes` that no puzzle has."""
    return [
        theme
        for theme in themes
        if connection.execute(
            "SELECT 1 FROM puzzle_theme WHERE theme = ? LIMIT 1", (theme,)
        ).fetchone()
        is None
    ]


def already_used(connection: sqlite3.Connection, puzzle_ids: list[str]) -> set[str]:
    """The ones among `puzzle_ids` I've tried in any trainer or sprint, or that
    sit in a repetition set."""
    placeholders = _placeholders(puzzle_ids)
    rows = connection.execute(
        f"""
        SELECT puzzle_id FROM puzzle_attempt WHERE puzzle_id IN ({placeholders})
        UNION
        SELECT puzzle_id FROM puzzle_set_puzzle WHERE puzzle_id IN ({placeholders})
        UNION
        SELECT puzzle_id FROM puzzle_sprint_attempt
        WHERE puzzle_id IN ({placeholders})
        """,
        [*puzzle_ids, *puzzle_ids, *puzzle_ids],
    ).fetchall()
    return {row["puzzle_id"] for row in rows}


def _placeholders(values: Sequence[object]) -> str:
    return ", ".join(["?"] * len(values))


def current_rating(connection: sqlite3.Connection) -> tuple[Rating, int]:
    """My puzzle rating now, and how many rated puzzles it comes from."""
    row = connection.execute(
        """
        SELECT rating, deviation, volatility,
            (SELECT count(*) FROM puzzle_attempt WHERE rated = 1) AS attempts
        FROM puzzle_attempt
        WHERE rated = 1
        ORDER BY id DESC
        LIMIT 1
        """
    ).fetchone()
    if row is None:
        return STARTING_RATING, 0
    rating = Rating(row["rating"], row["deviation"], row["volatility"])
    return rating, row["attempts"]


def save_attempt(
    connection: sqlite3.Connection,
    puzzle: PuzzleRecord,
    *,
    solved: bool,
    milliseconds: int | None,
    finished_at: int,
    rating: Rating,
    mode: PuzzleMode,
) -> bool:
    """Saves my first try at a puzzle, with my rating after it. False if I'd
    already tried it, which saves nothing."""
    with connection:
        cursor = connection.execute(
            """
            INSERT INTO puzzle_attempt (
                puzzle_id, puzzle_rating, puzzle_deviation, solved, milliseconds,
                finished_at, rating, deviation, volatility, rated, mode
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (puzzle_id) DO NOTHING
            """,
            (
                puzzle.id,
                puzzle.rating,
                puzzle.rating_deviation,
                int(solved),
                milliseconds,
                finished_at,
                rating.rating,
                rating.deviation,
                rating.volatility,
                int(mode == "rated"),
                mode,
            ),
        )
    return cursor.rowcount == 1
