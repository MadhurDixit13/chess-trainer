"""Timed sprints: as many short puzzles as I can solve before the clock runs
out, each a little harder than the last.

The page keeps the clock. The server picks the puzzles, judges the moves and
keeps the score. Sprints leave my puzzle rating alone.
"""

import sqlite3

from pydantic import BaseModel

from chess_trainer.puzzles.build import PuzzleFilter

# The first puzzle is this far below my rating, so a sprint starts fast.
START_BELOW = 600

# Each puzzle is rated this much above the one before.
STEP = 25

# make puzzles keeps nothing harder, so the ladder stops here. Past it, no
# window would find a puzzle.
TOP_RATING = PuzzleFilter().max_rating


class Sprint(BaseModel):
    id: int
    started_at: int
    # The clock's starting time.
    seconds: int
    # My puzzle rating at the start. The puzzles climb from below it.
    rating: int
    # Null until the clock runs out.
    finished_at: int | None
    solved: int
    missed: int
    # The highest rated puzzle I solved. Null before the first.
    top_rating: int | None


class BestScore(BaseModel):
    seconds: int
    solved: int


class Attempt(BaseModel):
    puzzle_id: str
    puzzle_rating: int
    solved: bool
    milliseconds: int


def ladder_rating(rating: int, position: int) -> int:
    """The rating of a sprint's puzzle at `position`, counted from 0, when the
    sprint started at `rating`."""
    return min(rating - START_BELOW + STEP * position, TOP_RATING)


def create_sprint(
    connection: sqlite3.Connection, *, seconds: int, rating: int, started_at: int
) -> int:
    """Saves a new sprint. Returns its id."""
    with connection:
        cursor = connection.execute(
            "INSERT INTO puzzle_sprint (started_at, seconds, rating) VALUES (?, ?, ?)",
            (started_at, seconds, rating),
        )
    sprint_id = cursor.lastrowid
    assert sprint_id is not None
    return sprint_id


# Every sprint with its score. Callers add a WHERE clause before GROUP BY.
_SPRINTS = """
    SELECT sprint.id, sprint.started_at, sprint.seconds, sprint.rating,
        sprint.finished_at,
        coalesce(sum(attempt.solved), 0) AS solved,
        count(attempt.id) - coalesce(sum(attempt.solved), 0) AS missed,
        max(CASE WHEN attempt.solved = 1 THEN attempt.puzzle_rating END)
            AS top_rating
    FROM puzzle_sprint AS sprint
    LEFT JOIN puzzle_sprint_attempt AS attempt ON attempt.sprint_id = sprint.id
"""


def load_sprint(connection: sqlite3.Connection, sprint_id: int) -> Sprint | None:
    row = connection.execute(
        f"{_SPRINTS} WHERE sprint.id = ? GROUP BY sprint.id", (sprint_id,)
    ).fetchone()
    return None if row is None else Sprint(**dict(row))


def recent_sprints(connection: sqlite3.Connection, limit: int) -> list[Sprint]:
    """The newest finished sprints, newest first."""
    rows = connection.execute(
        f"""
        {_SPRINTS}
        WHERE sprint.finished_at IS NOT NULL
        GROUP BY sprint.id
        ORDER BY sprint.id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [Sprint(**dict(row)) for row in rows]


def best_scores(
    connection: sqlite3.Connection, before_id: int | None = None
) -> list[BestScore]:
    """The most I've solved in a finished sprint, for each clock time. With
    `before_id`, only sprints that started before that one count."""
    rows = connection.execute(
        f"""
        SELECT seconds, max(solved) AS solved FROM (
            {_SPRINTS}
            WHERE sprint.finished_at IS NOT NULL
                AND (:before_id IS NULL OR sprint.id < :before_id)
            GROUP BY sprint.id
        )
        GROUP BY seconds
        ORDER BY seconds
        """,
        {"before_id": before_id},
    ).fetchall()
    return [BestScore(**dict(row)) for row in rows]


def attempt_count(connection: sqlite3.Connection, sprint_id: int) -> int:
    row = connection.execute(
        "SELECT count(*) AS attempts FROM puzzle_sprint_attempt WHERE sprint_id = ?",
        (sprint_id,),
    ).fetchone()
    attempts: int = row["attempts"]
    return attempts


def load_attempts(connection: sqlite3.Connection, sprint_id: int) -> list[Attempt]:
    """The sprint's puzzles in the order I met them."""
    rows = connection.execute(
        """
        SELECT puzzle_id, puzzle_rating, solved, milliseconds
        FROM puzzle_sprint_attempt
        WHERE sprint_id = ?
        ORDER BY id
        """,
        (sprint_id,),
    ).fetchall()
    return [Attempt(**dict(row)) for row in rows]


def save_attempt(
    connection: sqlite3.Connection,
    sprint_id: int,
    puzzle_id: str,
    *,
    puzzle_rating: int,
    solved: bool,
    milliseconds: int,
    finished_at: int,
) -> bool:
    """Saves my first try at a puzzle in a sprint. False if I'd already tried
    it in this sprint, which saves nothing."""
    with connection:
        cursor = connection.execute(
            """
            INSERT INTO puzzle_sprint_attempt
                (sprint_id, puzzle_id, puzzle_rating, solved, milliseconds,
                    finished_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT DO NOTHING
            """,
            (
                sprint_id,
                puzzle_id,
                puzzle_rating,
                int(solved),
                milliseconds,
                finished_at,
            ),
        )
    return cursor.rowcount == 1


def finish_sprint(
    connection: sqlite3.Connection, sprint_id: int, finished_at: int
) -> None:
    """Ends the sprint. Ending it again keeps the first time."""
    with connection:
        connection.execute(
            "UPDATE puzzle_sprint SET finished_at = ?"
            " WHERE id = ? AND finished_at IS NULL",
            (finished_at, sprint_id),
        )
