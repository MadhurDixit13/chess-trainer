import sqlite3

from pydantic import BaseModel

from chess_trainer.chesscom.client import TIME_CLASSES, ChesscomAccount, Rating
from chess_trainer.chesscom.games import ChesscomGame, Month, is_month_complete


def save_account(connection: sqlite3.Connection, account: ChesscomAccount) -> None:
    with connection:
        # The app follows one account. Connecting another one replaces it.
        connection.execute(
            "DELETE FROM chesscom_profile WHERE username != ?", (account.username,)
        )
        # Update in place, so rows that point at this account survive a refresh.
        connection.execute(
            """
            INSERT INTO chesscom_profile (
                username, name, avatar_url, country_code, joined_at,
                puzzle_rating_highest, puzzle_rating_lowest, fetched_at
            )
            VALUES (
                :username, :name, :avatar_url, :country_code, :joined_at,
                :puzzle_rating_highest, :puzzle_rating_lowest, :fetched_at
            )
            ON CONFLICT (username) DO UPDATE SET
                name = excluded.name,
                avatar_url = excluded.avatar_url,
                country_code = excluded.country_code,
                joined_at = excluded.joined_at,
                puzzle_rating_highest = excluded.puzzle_rating_highest,
                puzzle_rating_lowest = excluded.puzzle_rating_lowest,
                fetched_at = excluded.fetched_at
            """,
            account.model_dump(exclude={"ratings"}),
        )
        connection.execute(
            "DELETE FROM chesscom_rating WHERE username = ?", (account.username,)
        )
        connection.executemany(
            """
            INSERT INTO chesscom_rating (
                username, time_class, rating, rating_deviation,
                best_rating, best_rating_at, wins, losses, draws
            )
            VALUES (
                :username, :time_class, :rating, :rating_deviation,
                :best_rating, :best_rating_at, :wins, :losses, :draws
            )
            """,
            [
                {"username": account.username, **rating.model_dump()}
                for rating in account.ratings
            ],
        )


def load_account(connection: sqlite3.Connection) -> ChesscomAccount | None:
    profile = connection.execute("SELECT * FROM chesscom_profile").fetchone()
    if profile is None:
        return None
    rows = connection.execute(
        "SELECT * FROM chesscom_rating WHERE username = ?", (profile["username"],)
    ).fetchall()
    ratings = [
        Rating.model_validate(
            {key: row[key] for key in row.keys() if key != "username"}
        )
        for row in rows
    ]
    ratings.sort(key=lambda rating: TIME_CLASSES.index(rating.time_class))
    return ChesscomAccount.model_validate({**dict(profile), "ratings": ratings})


class GameSummary(BaseModel):
    total: int
    by_time_class: dict[str, int]
    newest_end_time: int | None
    last_synced_at: int | None


# Built from the model's fields, so adding a field can't be forgotten here.
_GAME_COLUMNS = ["username", *ChesscomGame.model_fields]
_UPDATED_COLUMNS = [column for column in _GAME_COLUMNS if column != "uuid"]
_SAVE_GAME_SQL = f"""
    INSERT INTO chesscom_game ({", ".join(_GAME_COLUMNS)})
    VALUES ({", ".join(f":{column}" for column in _GAME_COLUMNS)})
    ON CONFLICT (uuid) DO UPDATE SET
        {", ".join(f"{column} = excluded.{column}" for column in _UPDATED_COLUMNS)}
"""


def connected_username(connection: sqlite3.Connection) -> str | None:
    row = connection.execute("SELECT username FROM chesscom_profile").fetchone()
    return None if row is None else str(row["username"])


def pending_months(
    connection: sqlite3.Connection, username: str, archive_months: list[Month]
) -> list[Month]:
    """The archive months that still need fetching, newest first."""
    fetched_at = {
        (row["year"], row["month"]): row["fetched_at"]
        for row in connection.execute(
            "SELECT year, month, fetched_at FROM chesscom_archive WHERE username = ?",
            (username,),
        )
    }
    pending = [
        month
        for month in archive_months
        if (month.year, month.month) not in fetched_at
        or not is_month_complete(month, fetched_at[(month.year, month.month)])
    ]
    return sorted(pending, key=lambda month: (month.year, month.month), reverse=True)


def save_month_games(
    connection: sqlite3.Connection,
    username: str,
    month: Month,
    games: list[ChesscomGame],
    fetched_at: int,
) -> int:
    """Save a month's games and when they were fetched. Returns how many are new."""
    with connection:
        before = _game_count(connection, username)
        # Games already saved get updated, since Chess.com can add accuracies later.
        connection.executemany(
            _SAVE_GAME_SQL,
            [{"username": username, **game.model_dump()} for game in games],
        )
        connection.execute(
            """
            INSERT INTO chesscom_archive (username, year, month, fetched_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (username, year, month) DO UPDATE SET
                fetched_at = excluded.fetched_at
            """,
            (username, month.year, month.month, fetched_at),
        )
        return _game_count(connection, username) - before


def game_summary(connection: sqlite3.Connection, username: str) -> GameSummary:
    rows = connection.execute(
        """
        SELECT time_class, COUNT(*) AS games FROM chesscom_game
        WHERE username = ? GROUP BY time_class
        """,
        (username,),
    ).fetchall()
    known = list(TIME_CLASSES)
    rows.sort(key=lambda row: known.index(row[0]) if row[0] in known else len(known))
    (newest_end_time,) = connection.execute(
        "SELECT MAX(end_time) FROM chesscom_game WHERE username = ?", (username,)
    ).fetchone()
    (last_synced_at,) = connection.execute(
        "SELECT MAX(fetched_at) FROM chesscom_archive WHERE username = ?", (username,)
    ).fetchone()
    by_time_class = {row["time_class"]: row["games"] for row in rows}
    return GameSummary(
        total=sum(by_time_class.values()),
        by_time_class=by_time_class,
        newest_end_time=newest_end_time,
        last_synced_at=last_synced_at,
    )


def _game_count(connection: sqlite3.Connection, username: str) -> int:
    (count,) = connection.execute(
        "SELECT COUNT(*) FROM chesscom_game WHERE username = ?", (username,)
    ).fetchone()
    return int(count)
