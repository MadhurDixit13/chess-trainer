import sqlite3
from collections.abc import Iterator
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
DATABASE_PATH = DATA_DIR / "app.db"

# Each entry moves the schema up one version. Only ever append to this list:
# a database that already ran an entry never runs it again.
MIGRATIONS = [
    """
    CREATE TABLE chesscom_profile (
        username TEXT PRIMARY KEY,
        name TEXT,
        avatar_url TEXT,
        country_code TEXT,
        joined_at INTEGER NOT NULL,
        puzzle_rating_highest INTEGER,
        puzzle_rating_lowest INTEGER,
        fetched_at INTEGER NOT NULL
    ) STRICT;

    CREATE TABLE chesscom_rating (
        username TEXT NOT NULL
            REFERENCES chesscom_profile (username) ON DELETE CASCADE,
        time_class TEXT NOT NULL,
        rating INTEGER NOT NULL,
        rating_deviation INTEGER,
        best_rating INTEGER,
        best_rating_at INTEGER,
        wins INTEGER NOT NULL,
        losses INTEGER NOT NULL,
        draws INTEGER NOT NULL,
        PRIMARY KEY (username, time_class)
    ) STRICT;
    """,
    """
    CREATE TABLE chesscom_archive (
        username TEXT NOT NULL
            REFERENCES chesscom_profile (username) ON DELETE CASCADE,
        year INTEGER NOT NULL,
        month INTEGER NOT NULL,
        fetched_at INTEGER NOT NULL,
        PRIMARY KEY (username, year, month)
    ) STRICT;

    CREATE TABLE chesscom_game (
        uuid TEXT PRIMARY KEY,
        username TEXT NOT NULL
            REFERENCES chesscom_profile (username) ON DELETE CASCADE,
        url TEXT NOT NULL,
        end_time INTEGER NOT NULL,
        time_class TEXT NOT NULL,
        time_control TEXT NOT NULL,
        rated INTEGER NOT NULL,
        color TEXT NOT NULL,
        result TEXT NOT NULL,
        result_reason TEXT NOT NULL,
        rating INTEGER NOT NULL,
        opponent_username TEXT NOT NULL,
        opponent_rating INTEGER NOT NULL,
        eco TEXT,
        opening_url TEXT,
        accuracy REAL,
        opponent_accuracy REAL,
        pgn TEXT NOT NULL
    ) STRICT;

    CREATE INDEX chesscom_game_by_end_time ON chesscom_game (username, end_time);
    """,
    # Voided games were first saved as draws. Imports skip them now.
    """
    DELETE FROM chesscom_game WHERE result_reason = 'aborted';
    """,
    # Games played in the app against its own engines, such as Maia.
    """
    CREATE TABLE bot_game (
        id INTEGER PRIMARY KEY,
        engine TEXT NOT NULL,
        -- The rating the engine played at, for engines that take one.
        engine_rating INTEGER,
        -- My color.
        color TEXT NOT NULL,
        -- Chess.com's format, such as 600 or 900+10. Null for no clock.
        time_control TEXT,
        started_at INTEGER NOT NULL,
        -- These three stay null while the game is in progress.
        ended_at INTEGER,
        result TEXT,
        result_reason TEXT,
        -- Rewritten after every move, so a game in progress survives a reload.
        pgn TEXT NOT NULL
    ) STRICT;

    -- Every unfinished game has the same key here, so only one can exist.
    CREATE UNIQUE INDEX bot_game_in_progress ON bot_game (ended_at IS NULL)
        WHERE ended_at IS NULL;
    """,
]


def connect(path: Path = DATABASE_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    # FastAPI can run a request's dependency and endpoint on different threads.
    # Each request gets its own connection, so sharing it across threads is safe.
    connection = sqlite3.connect(path, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def migrate(connection: sqlite3.Connection) -> None:
    # SQLite keeps this number in the file header for apps to use as they like.
    (version,) = connection.execute("PRAGMA user_version").fetchone()
    for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
        try:
            connection.executescript(
                f"BEGIN;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;"
            )
        except sqlite3.Error:
            connection.rollback()
            raise


def get_connection() -> Iterator[sqlite3.Connection]:
    connection = connect()
    try:
        yield connection
    finally:
        connection.close()
