"""A few facts about each of my Chess.com games, kept in data/game_facts.db.

Reading a game's PGN takes a few milliseconds, which adds up to many seconds
over thousands of games. A finished game never changes, so its facts are
worked out once and saved. They all come from data/app.db and
data/openings.db, so deleting the file is always safe.
"""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

from pydantic import BaseModel

from chess_trainer import db
from chess_trainer.openings.lookup import find_opening
from chess_trainer.play.game import COLORS, Color, Result, parse_time_control, read_pgn

FACTS_PATH = db.DATA_DIR / "game_facts.db"

# Bump this when a column changes, or the way a fact is worked out. A file
# from another version is emptied, and the next visit fills it again.
FACTS_VERSION = 1

SCHEMA = """
CREATE TABLE game_fact (
    uuid TEXT PRIMARY KEY,
    -- These seven are copied from the game, so the report reads one file.
    username TEXT NOT NULL,
    end_time INTEGER NOT NULL,
    time_class TEXT NOT NULL,
    rated INTEGER NOT NULL,
    color TEXT NOT NULL,
    result TEXT NOT NULL,
    result_reason TEXT NOT NULL,
    -- The opening's name, such as "Italian Game: Two Knights Defense", and
    -- its family, the part before the colon. Both null for a game that
    -- reaches no named position.
    opening_name TEXT,
    opening_family TEXT,
    -- My lowest clock after a move of mine, as a share of the starting time.
    -- Null without clock times.
    lowest_clock REAL
) STRICT
"""


class GameFact(BaseModel):
    uuid: str
    username: str
    end_time: int
    time_class: str
    rated: bool
    color: Color
    result: Result
    result_reason: str
    opening_name: str | None
    opening_family: str | None
    lowest_clock: float | None


class Progress(BaseModel):
    # Games whose facts are saved, and all my games.
    done: int
    total: int


def connect_facts(path: Path = FACTS_PATH) -> sqlite3.Connection:
    connection = db.connect(path)
    (version,) = connection.execute("PRAGMA user_version").fetchone()
    if version != FACTS_VERSION:
        _start_over(connection)
    return connection


def _start_over(connection: sqlite3.Connection) -> None:
    # Takes the write lock first, so two requests don't both rebuild the file.
    connection.execute("BEGIN IMMEDIATE")
    try:
        (version,) = connection.execute("PRAGMA user_version").fetchone()
        if version != FACTS_VERSION:
            connection.execute("DROP TABLE IF EXISTS game_fact")
            connection.execute(SCHEMA)
            connection.execute(f"PRAGMA user_version = {FACTS_VERSION}")
        connection.commit()
    except sqlite3.Error:
        connection.rollback()
        raise


def get_facts_connection() -> Iterator[sqlite3.Connection]:
    connection = connect_facts()
    try:
        yield connection
    finally:
        connection.close()


def opening_family(name: str) -> str:
    """ "Italian Game: Two Knights Defense" belongs to "Italian Game"."""
    return name.split(":")[0].strip()


def longest_named_line(openings: sqlite3.Connection) -> int:
    """How many moves the longest named line has. Moves after that can't
    change a game's name."""
    (moves,) = openings.execute(
        "SELECT max(length(uci) - length(replace(uci, ' ', '')) + 1) FROM opening"
    ).fetchone()
    return moves or 0


def game_fact(
    game: sqlite3.Row, openings: sqlite3.Connection, named_moves: int
) -> GameFact:
    """The facts of one `chesscom_game` row. A game whose PGN can't be read
    gets no opening and no clock."""
    opening_name = None
    lowest_clock = None
    try:
        pgn = read_pgn(game["pgn"])
    except ValueError:
        pgn = None
    if pgn is not None:
        board = pgn.board()
        i_move_first = board.turn == COLORS[game["color"]]
        my_clocks: list[float] = []
        for index, node in enumerate(pgn.mainline()):
            if index < named_moves:
                board.push(node.move)
            clock = node.clock()
            if clock is not None and (index % 2 == 0) == i_move_first:
                my_clocks.append(clock)
        opening = find_opening(openings, board)
        opening_name = None if opening is None else opening.name
        start = start_seconds(game["time_control"])
        if my_clocks and start is not None:
            lowest_clock = min(my_clocks) / start
    return GameFact(
        uuid=game["uuid"],
        username=game["username"],
        end_time=game["end_time"],
        time_class=game["time_class"],
        rated=game["rated"],
        color=game["color"],
        result=game["result"],
        result_reason=game["result_reason"],
        opening_name=opening_name,
        opening_family=None if opening_name is None else opening_family(opening_name),
        lowest_clock=lowest_clock,
    )


def start_seconds(time_control: str) -> float | None:
    """The clock's starting time. None for a daily game, which has no such
    clock."""
    try:
        return parse_time_control(time_control).initial_ms / 1000
    except ValueError:
        return None


def fill_facts(
    connection: sqlite3.Connection,
    facts: sqlite3.Connection,
    openings: sqlite3.Connection,
    username: str,
    limit: int,
) -> Progress:
    """Works out the facts of up to `limit` games that have none, newest
    first, and says how far along the whole job is.

    Safe when two requests fill at once: a game's facts are saved once.
    """
    total, missing = _missing_games(connection, facts, username)
    batch = missing[:limit]
    if batch:
        placeholders = ", ".join(["?"] * len(batch))
        games = connection.execute(
            f"SELECT * FROM chesscom_game WHERE uuid IN ({placeholders})", batch
        ).fetchall()
        named_moves = longest_named_line(openings)
        new = [game_fact(game, openings, named_moves) for game in games]
        with facts:
            facts.executemany(
                """
                INSERT INTO game_fact VALUES (
                    :uuid, :username, :end_time, :time_class, :rated, :color,
                    :result, :result_reason, :opening_name, :opening_family,
                    :lowest_clock
                )
                ON CONFLICT (uuid) DO NOTHING
                """,
                [fact.model_dump() for fact in new],
            )
    return Progress(done=total - len(missing) + len(batch), total=total)


def count_missing(
    connection: sqlite3.Connection, facts: sqlite3.Connection, username: str
) -> int:
    """How many of my games have no facts yet."""
    _, missing = _missing_games(connection, facts, username)
    return len(missing)


def _missing_games(
    connection: sqlite3.Connection, facts: sqlite3.Connection, username: str
) -> tuple[int, list[str]]:
    """How many games I have, and those without facts, newest first.

    The two tables are in different files, so SQL can't compare them.
    """
    known = {
        row["uuid"]
        for row in facts.execute(
            "SELECT uuid FROM game_fact WHERE username = ?", (username,)
        )
    }
    uuids = [
        row["uuid"]
        for row in connection.execute(
            """
            SELECT uuid FROM chesscom_game WHERE username = ?
            ORDER BY end_time DESC, uuid
            """,
            (username,),
        )
    ]
    return len(uuids), [uuid for uuid in uuids if uuid not in known]
