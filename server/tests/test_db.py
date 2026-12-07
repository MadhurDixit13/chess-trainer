import sqlite3
from pathlib import Path

import pytest

from chess_trainer import db


def test_migrate_brings_a_new_database_to_the_latest_version(tmp_path: Path) -> None:
    connection = db.connect(tmp_path / "new.db")

    db.migrate(connection)

    (version,) = connection.execute("PRAGMA user_version").fetchone()
    assert version == len(db.MIGRATIONS)


def test_migrate_twice_changes_nothing(connection: sqlite3.Connection) -> None:
    db.migrate(connection)

    (version,) = connection.execute("PRAGMA user_version").fetchone()
    assert version == len(db.MIGRATIONS)


def test_strict_tables_reject_the_wrong_type(connection: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO chesscom_profile (username, joined_at, fetched_at)"
            " VALUES ('someone', 'not a number', 0)"
        )


def test_migration_3_removes_voided_games_saved_earlier(tmp_path: Path) -> None:
    connection = db.connect(tmp_path / "old.db")
    for script in db.MIGRATIONS[:2]:
        connection.executescript(script)
    connection.execute("PRAGMA user_version = 2")
    connection.execute(
        "INSERT INTO chesscom_profile (username, joined_at, fetched_at)"
        " VALUES ('me_player', 0, 0)"
    )
    for uuid, reason in [("voided", "aborted"), ("real", "agreed")]:
        connection.execute(
            """
            INSERT INTO chesscom_game VALUES (
                ?, 'me_player', 'url', 0, 'rapid', '600', 1, 'white', 'draw', ?,
                1400, 'rival', 1400, NULL, NULL, NULL, NULL, 'pgn'
            )
            """,
            (uuid, reason),
        )
    connection.commit()

    db.migrate(connection)

    uuids = [row[0] for row in connection.execute("SELECT uuid FROM chesscom_game")]
    assert uuids == ["real"]
