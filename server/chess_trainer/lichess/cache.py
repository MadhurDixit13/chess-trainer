"""Saved Lichess answers, in data/lichess_cache.db.

Everything here can be fetched again, so deleting the file is always safe. That
is also how to change the schema: there are no migrations.
"""

import sqlite3
from pathlib import Path
from typing import NamedTuple

from chess_trainer import db

CACHE_PATH = db.DATA_DIR / "lichess_cache.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS reply (
    -- The request's URL with its query, which identifies the question.
    url TEXT PRIMARY KEY,
    -- The JSON Lichess sent.
    body TEXT NOT NULL,
    fetched_at INTEGER NOT NULL
) STRICT;

-- After a 429, Lichess asks clients to wait before they send anything more.
CREATE TABLE IF NOT EXISTS pause (
    host TEXT PRIMARY KEY,
    until INTEGER NOT NULL
) STRICT;
"""


class SavedReply(NamedTuple):
    body: str
    fetched_at: int


def connect_cache(path: Path = CACHE_PATH) -> sqlite3.Connection:
    connection = db.connect(path)
    connection.executescript(SCHEMA)
    return connection


def load_reply(connection: sqlite3.Connection, url: str) -> SavedReply | None:
    row = connection.execute(
        "SELECT body, fetched_at FROM reply WHERE url = ?", (url,)
    ).fetchone()
    return None if row is None else SavedReply(row["body"], row["fetched_at"])


def save_reply(connection: sqlite3.Connection, url: str, reply: SavedReply) -> None:
    with connection:
        connection.execute(
            "INSERT INTO reply VALUES (?, ?, ?) ON CONFLICT (url) DO UPDATE"
            " SET body = excluded.body, fetched_at = excluded.fetched_at",
            (url, reply.body, reply.fetched_at),
        )


def paused_until(connection: sqlite3.Connection, host: str) -> int:
    row = connection.execute(
        "SELECT until FROM pause WHERE host = ?", (host,)
    ).fetchone()
    return 0 if row is None else int(row["until"])


def pause(connection: sqlite3.Connection, host: str, until: int) -> None:
    with connection:
        connection.execute(
            "INSERT INTO pause VALUES (?, ?)"
            " ON CONFLICT (host) DO UPDATE SET until = excluded.until",
            (host, until),
        )
