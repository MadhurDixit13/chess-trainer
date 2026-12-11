import sqlite3

from pydantic import BaseModel

from chess_trainer.play.game import Color, Ending, Result


class GameInProgressError(Exception):
    pass


class GameRecord(BaseModel):
    id: int
    engine: str
    engine_rating: int | None
    color: Color
    time_control: str | None
    started_at: int
    ended_at: int | None
    result: Result | None
    result_reason: str | None
    pgn: str
    # Null for the usual start.
    start_fen: str | None


def insert_game(
    connection: sqlite3.Connection,
    *,
    engine: str,
    engine_rating: int | None,
    color: Color,
    time_control: str | None,
    started_at: int,
    pgn: str,
    start_fen: str | None = None,
) -> int:
    try:
        with connection:
            cursor = connection.execute(
                """
                INSERT INTO bot_game (
                    engine, engine_rating, color, time_control, started_at, pgn,
                    start_fen
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    engine,
                    engine_rating,
                    color,
                    time_control,
                    started_at,
                    pgn,
                    start_fen,
                ),
            )
    except sqlite3.IntegrityError as error:
        if "bot_game_in_progress" in str(error):
            raise GameInProgressError from error
        raise
    assert cursor.lastrowid is not None
    return cursor.lastrowid


def load_game(connection: sqlite3.Connection, game_id: int) -> GameRecord | None:
    row = connection.execute(
        "SELECT * FROM bot_game WHERE id = ?", (game_id,)
    ).fetchone()
    return None if row is None else GameRecord.model_validate(dict(row))


def finished_games(connection: sqlite3.Connection, limit: int) -> list[GameRecord]:
    """The newest finished games first."""
    rows = connection.execute(
        """
        SELECT * FROM bot_game
        WHERE ended_at IS NOT NULL
        ORDER BY ended_at DESC, id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [GameRecord.model_validate(dict(row)) for row in rows]


def timed_results(
    connection: sqlite3.Connection, engine: str, limit: int
) -> list[tuple[int, Result]]:
    """The engine's rating and my result in my newest finished games with a
    clock. Without one I can think as long as I like. Games from a set position
    don't count, since the position can favor either side."""
    rows = connection.execute(
        """
        SELECT engine_rating, result FROM bot_game
        WHERE engine = ? AND ended_at IS NOT NULL AND time_control IS NOT NULL
            AND engine_rating IS NOT NULL AND start_fen IS NULL
        ORDER BY ended_at DESC, id DESC
        LIMIT ?
        """,
        (engine, limit),
    ).fetchall()
    return [(row["engine_rating"], row["result"]) for row in rows]


def game_in_progress(connection: sqlite3.Connection) -> GameRecord | None:
    row = connection.execute("SELECT * FROM bot_game WHERE ended_at IS NULL").fetchone()
    return None if row is None else GameRecord.model_validate(dict(row))


def save_game(
    connection: sqlite3.Connection,
    game_id: int,
    pgn: str,
    ending: Ending | None,
    saved_at: int,
) -> bool:
    """Saves a game in progress. False if it had already ended."""
    ended_at = saved_at if ending else None
    with connection:
        cursor = connection.execute(
            """
            UPDATE bot_game
            SET pgn = ?, ended_at = ?, result = ?, result_reason = ?
            WHERE id = ? AND ended_at IS NULL
            """,
            (
                pgn,
                ended_at,
                ending.result if ending else None,
                ending.reason if ending else None,
                game_id,
            ),
        )
    return cursor.rowcount == 1


def delete_game(connection: sqlite3.Connection, game_id: int) -> None:
    with connection:
        connection.execute("DELETE FROM bot_game WHERE id = ?", (game_id,))
