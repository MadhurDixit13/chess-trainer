import sqlite3
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

from chess_trainer.play.game import Color, Result

GameSource = Literal["chesscom", "bot"]

# Chess.com's time classes, plus "maia" for games played on the Play page,
# against Maia or Stockfish.
GameKind = Literal["rapid", "blitz", "bullet", "daily", "maia", "all"]


@dataclass(frozen=True)
class GameKey:
    source: GameSource
    # A Chess.com UUID, or a bot game's id written as text.
    id: str


class ReviewRecord(BaseModel):
    id: int
    chesscom_uuid: str | None
    bot_game_id: int | None
    nodes: int
    queued_at: int
    finished_at: int | None
    error: str | None
    white_accuracy: float | None
    black_accuracy: float | None
    has_runner_ups: bool


class PositionRecord(BaseModel):
    ply: int
    centipawns: int | None
    mate: int | None
    best_line: str
    runner_up_centipawns: int | None = None
    runner_up_mate: int | None = None


class GameRecord(BaseModel):
    """A game from either table, told from my side."""

    source: GameSource
    game_id: str
    kind: str
    ended_at: int | None
    time_control: str | None
    color: Color
    result: Result | None
    result_reason: str | None
    my_rating: int | None
    opponent: str
    opponent_rating: int | None
    # Chess.com's own figure, for games reviewed there.
    chesscom_accuracy: float | None
    pgn: str


class ListedGame(GameRecord):
    review_id: int | None
    review_finished_at: int | None
    review_error: str | None
    review_white_accuracy: float | None
    review_black_accuracy: float | None
    # When I asked for Stockfish's verdict after thinking first. Null before.
    revealed_at: int | None


_GAMES_SQL = """
    SELECT 'chesscom' AS source, game.uuid AS game_id, game.time_class AS kind,
        game.end_time AS ended_at, game.time_control, game.color, game.result,
        game.result_reason, game.rating AS my_rating,
        game.opponent_username AS opponent, game.opponent_rating,
        game.accuracy AS chesscom_accuracy, game.pgn,
        review.id AS review_id, review.finished_at AS review_finished_at,
        review.error AS review_error,
        review.white_accuracy AS review_white_accuracy,
        review.black_accuracy AS review_black_accuracy,
        think_first.revealed_at
    FROM chesscom_game AS game
    LEFT JOIN game_review AS review ON review.chesscom_uuid = game.uuid
    LEFT JOIN think_first ON think_first.chesscom_uuid = game.uuid
    -- Null for any account. Only the connected account's games are kept.
    WHERE :username IS NULL OR game.username = :username
    UNION ALL
    -- The engine names are play.routes.ENGINE_NAMES. The rest are Maia models.
    SELECT 'bot', CAST(game.id AS TEXT), 'maia', game.ended_at,
        game.time_control, game.color, game.result, game.result_reason, NULL,
        CASE game.engine WHEN 'stockfish' THEN 'Stockfish' ELSE 'Maia' END,
        game.engine_rating, NULL, game.pgn,
        review.id, review.finished_at, review.error, review.white_accuracy,
        review.black_accuracy, think_first.revealed_at
    FROM bot_game AS game
    LEFT JOIN game_review AS review ON review.bot_game_id = game.id
    LEFT JOIN think_first ON think_first.bot_game_id = game.id
"""


def list_games(
    connection: sqlite3.Connection,
    username: str | None,
    kind: GameKind,
    offset: int,
    limit: int,
) -> list[ListedGame]:
    """Finished games, newest first."""
    rows = connection.execute(
        f"""
        SELECT * FROM ({_GAMES_SQL})
        WHERE ended_at IS NOT NULL AND (:kind = 'all' OR kind = :kind)
        ORDER BY ended_at DESC, game_id DESC
        LIMIT :limit OFFSET :offset
        """,
        {"username": username, "kind": kind, "limit": limit, "offset": offset},
    ).fetchall()
    return [ListedGame.model_validate(dict(row)) for row in rows]


def load_game(connection: sqlite3.Connection, key: GameKey) -> GameRecord | None:
    row = connection.execute(
        f"""
        SELECT * FROM ({_GAMES_SQL})
        WHERE source = :source AND game_id = :game_id
        """,
        {"username": None, "source": key.source, "game_id": key.id},
    ).fetchone()
    return None if row is None else GameRecord.model_validate(dict(row))


def rated_rapid_accuracies(
    connection: sqlite3.Connection, username: str | None
) -> tuple[list[tuple[float, int]], int]:
    """Each player's accuracy and rating in my reviewed, rated rapid games on
    Chess.com, two for each game, and how many games they come from."""
    rows = connection.execute(
        """
        SELECT game.color, game.rating, game.opponent_rating,
            review.white_accuracy, review.black_accuracy
        FROM chesscom_game AS game
        JOIN game_review AS review ON review.chesscom_uuid = game.uuid
        WHERE game.time_class = 'rapid' AND game.rated = 1
            AND review.finished_at IS NOT NULL
            AND review.white_accuracy IS NOT NULL
            AND review.black_accuracy IS NOT NULL
            AND (:username IS NULL OR game.username = :username)
        """,
        {"username": username},
    ).fetchall()
    points: list[tuple[float, int]] = []
    for row in rows:
        mine, theirs = row["white_accuracy"], row["black_accuracy"]
        if row["color"] == "black":
            mine, theirs = theirs, mine
        points += [(mine, row["rating"]), (theirs, row["opponent_rating"])]
    return points, len(rows)


def game_columns(key: GameKey) -> tuple[str | None, int | None]:
    if key.source == "chesscom":
        return key.id, None
    return None, int(key.id)


def load_review(connection: sqlite3.Connection, key: GameKey) -> ReviewRecord | None:
    chesscom_uuid, bot_game_id = game_columns(key)
    row = connection.execute(
        "SELECT * FROM game_review WHERE chesscom_uuid = ? OR bot_game_id = ?",
        (chesscom_uuid, bot_game_id),
    ).fetchone()
    return None if row is None else ReviewRecord.model_validate(dict(row))


def queue_review(
    connection: sqlite3.Connection,
    key: GameKey,
    nodes: int,
    queued_at: int,
    again: bool = False,
) -> ReviewRecord:
    """Queues a review, unless the game has one. A failed one starts over, and
    so does a finished one when `again` is set. One still running carries on.

    Safe when two requests for the same game arrive at once: the insert skips
    a game that already has a review, instead of checking first.
    """
    chesscom_uuid, bot_game_id = game_columns(key)
    columns = {
        "chesscom_uuid": chesscom_uuid,
        "bot_game_id": bot_game_id,
        "nodes": nodes,
        "queued_at": queued_at,
        "again": again,
    }
    with connection:
        connection.execute(
            """
            INSERT INTO game_review
                (chesscom_uuid, bot_game_id, nodes, queued_at, has_runner_ups)
            VALUES (:chesscom_uuid, :bot_game_id, :nodes, :queued_at, 1)
            ON CONFLICT DO NOTHING
            """,
            columns,
        )
        restart = """
            SELECT id FROM game_review
            WHERE (chesscom_uuid = :chesscom_uuid OR bot_game_id = :bot_game_id)
                AND (error IS NOT NULL OR (:again AND finished_at IS NOT NULL))
        """
        connection.execute(
            f"DELETE FROM review_position WHERE review_id IN ({restart})", columns
        )
        connection.execute(
            f"""
            UPDATE game_review
            SET error = NULL, finished_at = NULL, white_accuracy = NULL,
                black_accuracy = NULL, nodes = :nodes, queued_at = :queued_at,
                has_runner_ups = 1
            WHERE id IN ({restart})
            """,
            columns,
        )
    review = load_review(connection, key)
    assert review is not None
    return review


# The worker takes reviews in this order.
_PENDING_SQL = """
    SELECT * FROM game_review
    WHERE finished_at IS NULL AND error IS NULL
    ORDER BY queued_at, id
"""


def next_pending_review(connection: sqlite3.Connection) -> ReviewRecord | None:
    row = connection.execute(f"{_PENDING_SQL} LIMIT 1").fetchone()
    return None if row is None else ReviewRecord.model_validate(dict(row))


def reviews_ahead(connection: sqlite3.Connection, review_id: int) -> int:
    """How many pending reviews the worker takes before this one."""
    ids = [row["id"] for row in connection.execute(_PENDING_SQL)]
    return ids.index(review_id) if review_id in ids else 0


def game_key(review: ReviewRecord) -> GameKey:
    if review.chesscom_uuid is not None:
        return GameKey("chesscom", review.chesscom_uuid)
    return GameKey("bot", str(review.bot_game_id))


def load_positions(
    connection: sqlite3.Connection, review_id: int
) -> list[PositionRecord]:
    rows = connection.execute(
        "SELECT * FROM review_position WHERE review_id = ? ORDER BY ply",
        (review_id,),
    ).fetchall()
    return [PositionRecord.model_validate(dict(row)) for row in rows]


def save_position(
    connection: sqlite3.Connection, review_id: int, position: PositionRecord
) -> None:
    with connection:
        connection.execute(
            """
            INSERT INTO review_position (
                review_id, ply, centipawns, mate, best_line,
                runner_up_centipawns, runner_up_mate
            )
            VALUES (
                :review_id, :ply, :centipawns, :mate, :best_line,
                :runner_up_centipawns, :runner_up_mate
            )
            ON CONFLICT (review_id, ply) DO UPDATE SET
                centipawns = excluded.centipawns,
                mate = excluded.mate,
                best_line = excluded.best_line,
                runner_up_centipawns = excluded.runner_up_centipawns,
                runner_up_mate = excluded.runner_up_mate
            """,
            {"review_id": review_id, **position.model_dump()},
        )


def finish_review(
    connection: sqlite3.Connection,
    review_id: int,
    finished_at: int,
    white_accuracy: float | None,
    black_accuracy: float | None,
) -> None:
    with connection:
        connection.execute(
            """
            UPDATE game_review
            SET finished_at = ?, white_accuracy = ?, black_accuracy = ?
            WHERE id = ?
            """,
            (finished_at, white_accuracy, black_accuracy, review_id),
        )


def fail_review(connection: sqlite3.Connection, review_id: int, error: str) -> None:
    with connection:
        connection.execute(
            "UPDATE game_review SET error = ? WHERE id = ?", (error, review_id)
        )
