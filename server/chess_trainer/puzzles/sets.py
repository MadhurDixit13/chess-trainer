"""Repetition sets, after the Woodpecker method: a fixed set of puzzles,
solved again in cycles, each aiming for about half the previous one's time.

Sets live in data/app.db and name puzzles by id only, since make puzzles
rebuilds puzzles.db. A puzzle that a rebuild drops is skipped.
"""

import sqlite3
from collections.abc import Callable

from pydantic import BaseModel

# Each cycle aims for this share of the previous cycle's time. It's the usual
# Woodpecker guideline, not a hard rule.
TIME_FACTOR = 0.5


class Cycle(BaseModel):
    # Counts from 1.
    number: int
    started_at: int
    # Null until no puzzle in the set is left to try.
    finished_at: int | None
    attempted: int
    solved: int
    # Time spent on this cycle's puzzles, added up.
    milliseconds: int
    # A share of the previous cycle's time. Null for the first cycle.
    target_milliseconds: int | None


class PuzzleSet(BaseModel):
    id: int
    created_at: int
    size: int
    # The puzzle ratings it was built from.
    low_rating: int
    high_rating: int
    # Oldest first. The last is the current one.
    cycles: list[Cycle]
    # The next cycle's target, once the current one is finished.
    next_target_milliseconds: int | None


def create_set(
    connection: sqlite3.Connection,
    puzzle_ids: list[str],
    *,
    low_rating: int,
    high_rating: int,
    created_at: int,
) -> int:
    """Saves a new set and starts its first cycle. Returns its id."""
    with connection:
        cursor = connection.execute(
            "INSERT INTO puzzle_set (created_at, low_rating, high_rating)"
            " VALUES (?, ?, ?)",
            (created_at, low_rating, high_rating),
        )
        set_id = cursor.lastrowid
        assert set_id is not None
        connection.executemany(
            "INSERT INTO puzzle_set_puzzle (set_id, puzzle_id) VALUES (?, ?)",
            [(set_id, puzzle_id) for puzzle_id in puzzle_ids],
        )
        connection.execute(
            "INSERT INTO puzzle_set_cycle (set_id, number, started_at)"
            " VALUES (?, 1, ?)",
            (set_id, created_at),
        )
    return set_id


def current_set_id(connection: sqlite3.Connection) -> int | None:
    """The newest set. Building a set makes it the current one."""
    row = connection.execute("SELECT max(id) AS id FROM puzzle_set").fetchone()
    set_id: int | None = row["id"]
    return set_id


def load_set(connection: sqlite3.Connection, set_id: int) -> PuzzleSet | None:
    row = connection.execute(
        """
        SELECT id, created_at, low_rating, high_rating,
            (SELECT count(*) FROM puzzle_set_puzzle WHERE set_id = puzzle_set.id)
                AS size
        FROM puzzle_set
        WHERE id = ?
        """,
        (set_id,),
    ).fetchone()
    if row is None:
        return None
    cycle_rows = connection.execute(
        """
        SELECT cycle.number, cycle.started_at, cycle.finished_at,
            count(attempt.puzzle_id) AS attempted,
            coalesce(sum(attempt.solved), 0) AS solved,
            coalesce(sum(attempt.milliseconds), 0) AS milliseconds
        FROM puzzle_set_cycle AS cycle
        LEFT JOIN puzzle_set_attempt AS attempt
            ON attempt.set_id = cycle.set_id AND attempt.cycle = cycle.number
        WHERE cycle.set_id = ?
        GROUP BY cycle.number
        ORDER BY cycle.number
        """,
        (set_id,),
    ).fetchall()
    cycles: list[Cycle] = []
    for cycle_row in cycle_rows:
        target = target_after(cycles[-1]) if cycles else None
        cycles.append(Cycle(**dict(cycle_row), target_milliseconds=target))
    last = cycles[-1] if cycles else None
    next_target = target_after(last) if last and last.finished_at else None
    return PuzzleSet(**dict(row), cycles=cycles, next_target_milliseconds=next_target)


def target_after(cycle: Cycle) -> int:
    return round(cycle.milliseconds * TIME_FACTOR)


def contains(connection: sqlite3.Connection, set_id: int, puzzle_id: str) -> bool:
    row = connection.execute(
        "SELECT 1 FROM puzzle_set_puzzle WHERE set_id = ? AND puzzle_id = ?",
        (set_id, puzzle_id),
    ).fetchone()
    return row is not None


def puzzles_left(connection: sqlite3.Connection, set_id: int, cycle: int) -> list[str]:
    """The set's puzzles with no attempt in `cycle`, in a new random order each
    time, so I can't learn the set's order instead of its patterns."""
    rows = connection.execute(
        """
        SELECT puzzle_id FROM puzzle_set_puzzle
        WHERE set_id = ? AND puzzle_id NOT IN (
            SELECT puzzle_id FROM puzzle_set_attempt WHERE set_id = ? AND cycle = ?
        )
        ORDER BY random()
        """,
        (set_id, set_id, cycle),
    ).fetchall()
    return [row["puzzle_id"] for row in rows]


def save_attempt(
    connection: sqlite3.Connection,
    set_id: int,
    cycle: int,
    puzzle_id: str,
    *,
    solved: bool,
    milliseconds: int,
    finished_at: int,
) -> bool:
    """Saves my first try at a puzzle in a cycle. False if I'd already tried
    it in this cycle, which saves nothing."""
    with connection:
        cursor = connection.execute(
            """
            INSERT INTO puzzle_set_attempt
                (set_id, cycle, puzzle_id, solved, milliseconds, finished_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT DO NOTHING
            """,
            (set_id, cycle, puzzle_id, int(solved), milliseconds, finished_at),
        )
    return cursor.rowcount == 1


def finish_cycle_if_done(
    connection: sqlite3.Connection,
    set_id: int,
    cycle: int,
    exists: Callable[[str], bool],
    finished_at: int,
) -> bool:
    """Finishes the cycle once none of its puzzles left still exist. True if
    it's finished."""
    if any(exists(puzzle_id) for puzzle_id in puzzles_left(connection, set_id, cycle)):
        return False
    with connection:
        connection.execute(
            """
            UPDATE puzzle_set_cycle SET finished_at = ?
            WHERE set_id = ? AND number = ? AND finished_at IS NULL
            """,
            (finished_at, set_id, cycle),
        )
    return True


def start_next_cycle(
    connection: sqlite3.Connection, set_id: int, started_at: int
) -> bool:
    """Starts the cycle after the current one. False while the current one
    is still going."""
    with connection:
        row = connection.execute(
            """
            SELECT number, finished_at FROM puzzle_set_cycle
            WHERE set_id = ? ORDER BY number DESC LIMIT 1
            """,
            (set_id,),
        ).fetchone()
        if row is None or row["finished_at"] is None:
            return False
        connection.execute(
            "INSERT INTO puzzle_set_cycle (set_id, number, started_at)"
            " VALUES (?, ?, ?)",
            (set_id, row["number"] + 1, started_at),
        )
    return True
