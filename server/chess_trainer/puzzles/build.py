"""Build data/puzzles.db from rows of Lichess's puzzle CSV.

The file holds only downloaded puzzles, never the user's own data, so it is
rebuilt from scratch rather than migrated.
"""

import sqlite3
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from itertools import batched
from pathlib import Path
from typing import NamedTuple

from chess_trainer.db import DATA_DIR

PUZZLE_DATABASE_PATH = DATA_DIR / "puzzles.db"
BATCH_SIZE = 10_000

SCHEMA = """
CREATE TABLE puzzle (
    id TEXT PRIMARY KEY,
    -- The position before the opponent's move. Play the first move in moves
    -- automatically; the solution starts at the second.
    fen TEXT NOT NULL,
    -- UCI moves separated by spaces, such as "f2g3 e6e7".
    moves TEXT NOT NULL,
    rating INTEGER NOT NULL,
    rating_deviation INTEGER NOT NULL,
    popularity INTEGER NOT NULL,
    play_count INTEGER NOT NULL,
    -- Lichess theme names separated by spaces, such as "fork middlegame short".
    themes TEXT NOT NULL,
    game_url TEXT NOT NULL,
    opening_tags TEXT NOT NULL
) STRICT;

-- The key's order is the lookup order, such as "fork puzzles rated 1400 to 1600".
-- WITHOUT ROWID makes the table itself that index, instead of storing it twice.
CREATE TABLE puzzle_theme (
    theme TEXT NOT NULL,
    rating INTEGER NOT NULL,
    puzzle_id TEXT NOT NULL,
    PRIMARY KEY (theme, rating, puzzle_id)
) STRICT, WITHOUT ROWID;
"""

# Building indexes once at the end is faster than updating them on every insert.
INDEXES = """
CREATE INDEX puzzle_by_rating ON puzzle (rating);
"""


@dataclass(frozen=True)
class PuzzleFilter:
    min_rating: int = 1000
    max_rating: int = 2600
    # Popularity is Lichess's -100 to 100 score from players' votes.
    min_popularity: int = 90
    # More plays mean a more settled rating.
    min_plays: int = 2000


class Puzzle(NamedTuple):
    id: str
    fen: str
    moves: str
    rating: int
    rating_deviation: int
    popularity: int
    play_count: int
    themes: str
    game_url: str
    opening_tags: str


def parse_row(row: Mapping[str, str], puzzle_filter: PuzzleFilter) -> Puzzle | None:
    """Turn one CSV row into a Puzzle, or None if the filter drops it."""
    try:
        rating = int(row["Rating"])
        popularity = int(row["Popularity"])
        play_count = int(row["NbPlays"])
        puzzle = Puzzle(
            id=row["PuzzleId"],
            fen=row["FEN"],
            moves=row["Moves"],
            rating=rating,
            rating_deviation=int(row["RatingDeviation"]),
            popularity=popularity,
            play_count=play_count,
            themes=row["Themes"],
            game_url=row["GameUrl"],
            opening_tags=row["OpeningTags"],
        )
    except (KeyError, ValueError):
        return None
    if not puzzle_filter.min_rating <= rating <= puzzle_filter.max_rating:
        return None
    if popularity < puzzle_filter.min_popularity:
        return None
    if play_count < puzzle_filter.min_plays:
        return None
    return puzzle


def build_puzzle_database(path: Path, puzzles: Iterable[Puzzle]) -> int:
    """Write the puzzles to a new file, then swap it in. Returns how many."""
    partial = path.with_name(path.name + ".part")
    partial.unlink(missing_ok=True)
    try:
        count = _write(partial, puzzles)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    # Renaming is atomic, so readers see the old file or the whole new one.
    partial.replace(path)
    return count


def _write(path: Path, puzzles: Iterable[Puzzle]) -> int:
    connection = sqlite3.connect(path)
    try:
        # A crash only loses the .part file, so skip the journal and disk syncs.
        connection.execute("PRAGMA journal_mode = OFF")
        connection.execute("PRAGMA synchronous = OFF")
        # Themes arrive in no particular order. A big cache keeps those inserts fast.
        connection.execute("PRAGMA cache_size = -200000")
        connection.executescript(SCHEMA)
        count = 0
        with connection:
            for batch in batched(puzzles, BATCH_SIZE):
                connection.executemany(
                    "INSERT INTO puzzle VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", batch
                )
                connection.executemany(
                    "INSERT INTO puzzle_theme VALUES (?, ?, ?)",
                    [
                        (theme, puzzle.rating, puzzle.id)
                        for puzzle in batch
                        for theme in set(puzzle.themes.split())
                    ],
                )
                count += len(batch)
        connection.executescript(INDEXES)
        return count
    finally:
        connection.close()
