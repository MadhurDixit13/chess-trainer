"""Think-first review: my notes at a game's moments, written before
Stockfish's verdict shows, and the grade for the move I'd play now."""

import sqlite3
from collections.abc import Mapping, Sequence

import chess
import chess.engine
from pydantic import BaseModel

from chess_trainer.review.game import line_from, stored_score
from chess_trainer.review.judge import judge_mate, terminal_score
from chess_trainer.review.labels import (
    Label,
    LabeledMove,
    drop_label,
    mover_win_percent,
    worse,
)
from chess_trainer.review.store import GameKey, PositionRecord, game_columns


class NoteRecord(BaseModel):
    # The position after my move, as in a review's key moments.
    ply: int
    thinking: str
    # As UCI.
    move_now: str | None
    # From White's side. Both null for the move I played, or one that ends
    # the game.
    move_now_centipawns: int | None
    move_now_mate: int | None


def is_revealed(connection: sqlite3.Connection, key: GameKey) -> bool:
    chesscom_uuid, bot_game_id = game_columns(key)
    row = connection.execute(
        """
        SELECT 1 FROM think_first
        WHERE (chesscom_uuid = ? OR bot_game_id = ?) AND revealed_at IS NOT NULL
        """,
        (chesscom_uuid, bot_game_id),
    ).fetchone()
    return row is not None


def load_notes(connection: sqlite3.Connection, key: GameKey) -> list[NoteRecord]:
    chesscom_uuid, bot_game_id = game_columns(key)
    rows = connection.execute(
        """
        SELECT note.* FROM think_first_note AS note
        JOIN think_first ON think_first.id = note.think_first_id
        WHERE think_first.chesscom_uuid = ? OR think_first.bot_game_id = ?
        ORDER BY note.ply
        """,
        (chesscom_uuid, bot_game_id),
    ).fetchall()
    return [NoteRecord.model_validate(dict(row)) for row in rows]


def save_note(
    connection: sqlite3.Connection, key: GameKey, note: NoteRecord, written_at: int
) -> None:
    """Saves or replaces my note at one moment. An empty note is removed.
    Nothing changes once the game is revealed."""
    chesscom_uuid, bot_game_id = game_columns(key)
    columns = {
        "chesscom_uuid": chesscom_uuid,
        "bot_game_id": bot_game_id,
        "written_at": written_at,
        **note.model_dump(),
    }
    unrevealed = """
        (chesscom_uuid = :chesscom_uuid OR bot_game_id = :bot_game_id)
        AND revealed_at IS NULL
    """
    with connection:
        connection.execute(
            """
            INSERT INTO think_first (chesscom_uuid, bot_game_id)
            VALUES (:chesscom_uuid, :bot_game_id)
            ON CONFLICT DO NOTHING
            """,
            columns,
        )
        if not note.thinking and note.move_now is None:
            connection.execute(
                f"""
                DELETE FROM think_first_note
                WHERE ply = :ply AND think_first_id IN (
                    SELECT id FROM think_first WHERE {unrevealed}
                )
                """,
                columns,
            )
            return
        connection.execute(
            f"""
            INSERT INTO think_first_note (
                think_first_id, ply, thinking, move_now, move_now_centipawns,
                move_now_mate, written_at
            )
            SELECT id, :ply, :thinking, :move_now, :move_now_centipawns,
                :move_now_mate, :written_at
            FROM think_first
            WHERE {unrevealed}
            ON CONFLICT (think_first_id, ply) DO UPDATE SET
                thinking = excluded.thinking,
                move_now = excluded.move_now,
                move_now_centipawns = excluded.move_now_centipawns,
                move_now_mate = excluded.move_now_mate,
                written_at = excluded.written_at
            """,
            columns,
        )


def reveal(connection: sqlite3.Connection, key: GameKey, revealed_at: int) -> None:
    """Shows Stockfish's verdict from now on. Revealing twice keeps the first
    time."""
    chesscom_uuid, bot_game_id = game_columns(key)
    columns = {
        "chesscom_uuid": chesscom_uuid,
        "bot_game_id": bot_game_id,
        "revealed_at": revealed_at,
    }
    with connection:
        connection.execute(
            """
            INSERT INTO think_first (chesscom_uuid, bot_game_id, revealed_at)
            VALUES (:chesscom_uuid, :bot_game_id, :revealed_at)
            ON CONFLICT DO NOTHING
            """,
            columns,
        )
        connection.execute(
            """
            UPDATE think_first SET revealed_at = :revealed_at
            WHERE (chesscom_uuid = :chesscom_uuid OR bot_game_id = :bot_game_id)
                AND revealed_at IS NULL
            """,
            columns,
        )


def move_now_score(note: NoteRecord) -> chess.engine.Score | None:
    if note.move_now_mate is not None:
        return chess.engine.Mate(note.move_now_mate)
    if note.move_now_centipawns is not None:
        return chess.engine.Cp(note.move_now_centipawns)
    return None


def grade_move_now(
    boards: Sequence[chess.Board],
    positions: Mapping[int, PositionRecord],
    moves: Mapping[int, LabeledMove],
    note: NoteRecord,
) -> tuple[Label, float] | None:
    """The label for the move I'd play now, and how far it drops my win
    percent. None without a move, or until the review scores the moment.

    The move I played keeps its own label. Any other move is judged like a
    game move, but it can't be great or brilliant: those need searches that
    only the review makes.
    """
    before_position = positions.get(note.ply - 1)
    if note.move_now is None or before_position is None:
        return None
    before_board = boards[note.ply - 1]
    move = chess.Move.from_uci(note.move_now)
    if move == boards[note.ply].peek():
        played = moves.get(note.ply)
        return None if played is None else (played.label, played.win_percent_drop)

    after_board = before_board.copy()
    after_board.push(move)
    after = move_now_score(note)
    if after is None:
        after = terminal_score(after_board)
    if after is None:
        return None
    mover = before_board.turn
    before = stored_score(before_position, before_board)
    drop = round(mover_win_percent(before, mover) - mover_win_percent(after, mover), 1)
    best_line = line_from(before_board, before_position.best_line)
    # Any mate is best, even where Stockfish's line has another.
    if after_board.is_checkmate() or best_line[:1] == [move]:
        return "best", drop
    return worse(drop_label(drop), judge_mate(before, after, mover)), drop
