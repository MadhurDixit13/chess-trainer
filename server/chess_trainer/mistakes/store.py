"""The mistake bank's cards and my answers to them, in data/app.db."""

import sqlite3
from dataclasses import dataclass

import chess.engine
from pydantic import BaseModel

from chess_trainer.review.labels import Label
from chess_trainer.review.store import GameKey, ReviewRecord
from chess_trainer.scheduling import Rating, Schedule


class NewCard(BaseModel):
    """One of my mistakes, as a position to play again."""

    # The position after my move in the game, as in a review's key moments.
    ply: int
    # The position before my move.
    fen: str
    # The opponent's move that led there, as UCI. None when the game started
    # there.
    opponent_move: str | None
    # The move I played in the game, as UCI, and Stockfish's verdict on it.
    played: str
    label: Label
    win_percent_drop: float
    # Stockfish's best line from the position, as UCI moves split by spaces,
    # and its score from White's side. Exactly one of the two is set.
    best_line: str
    centipawns: int | None
    mate: int | None


class CardRecord(NewCard):
    id: int
    chesscom_uuid: str | None
    bot_game_id: int | None
    created_at: int
    removed_at: int | None
    due: int
    stability: float | None
    difficulty: float | None
    last_review: int | None


@dataclass(frozen=True)
class CardCounts:
    # Every card in the bank.
    total: int
    # Cards I've answered before that are due.
    due: int
    # Cards I've never answered.
    new: int
    # When the next answered card comes due after those. None without one.
    next_due: int | None


def game_key(card: CardRecord) -> GameKey:
    if card.chesscom_uuid is not None:
        return GameKey("chesscom", card.chesscom_uuid)
    return GameKey("bot", str(card.bot_game_id))


def schedule_of(card: CardRecord) -> Schedule:
    return Schedule(
        due=card.due,
        stability=card.stability,
        difficulty=card.difficulty,
        last_review=card.last_review,
    )


def position_score(card: CardRecord) -> chess.engine.Score:
    """Stockfish's score for the card's position, from White's side."""
    if card.mate is not None:
        return chess.engine.Mate(card.mate)
    assert card.centipawns is not None
    return chess.engine.Cp(card.centipawns)


def unbanked_reviews(connection: sqlite3.Connection) -> list[ReviewRecord]:
    """Finished reviews whose verdict I've seen, and whose mistakes aren't in
    the bank yet, oldest first."""
    rows = connection.execute(
        """
        SELECT review.* FROM game_review AS review
        JOIN think_first
            ON think_first.chesscom_uuid = review.chesscom_uuid
            OR think_first.bot_game_id = review.bot_game_id
        WHERE review.finished_at IS NOT NULL
            AND review.banked_at IS NULL
            AND think_first.revealed_at IS NOT NULL
        ORDER BY review.id
        """
    ).fetchall()
    return [ReviewRecord.model_validate(dict(row)) for row in rows]


def bank_review(
    connection: sqlite3.Connection,
    review: ReviewRecord,
    cards: list[NewCard],
    banked_at: int,
) -> None:
    """Saves a review's mistakes as cards, due at once, and marks the review
    as banked.

    Safe when two requests bank the same review at once: a card that's
    already there is left as it is.
    """
    with connection:
        connection.executemany(
            """
            INSERT INTO mistake_card (
                chesscom_uuid, bot_game_id, ply, fen, opponent_move, played,
                label, win_percent_drop, best_line, centipawns, mate,
                created_at, due
            )
            VALUES (
                :chesscom_uuid, :bot_game_id, :ply, :fen, :opponent_move,
                :played, :label, :win_percent_drop, :best_line, :centipawns,
                :mate, :banked_at, :banked_at
            )
            ON CONFLICT DO NOTHING
            """,
            [
                {
                    "chesscom_uuid": review.chesscom_uuid,
                    "bot_game_id": review.bot_game_id,
                    "banked_at": banked_at,
                    **card.model_dump(),
                }
                for card in cards
            ],
        )
        connection.execute(
            "UPDATE game_review SET banked_at = ? WHERE id = ? AND banked_at IS NULL",
            (banked_at, review.id),
        )


def load_card(connection: sqlite3.Connection, card_id: int) -> CardRecord | None:
    """A card still in the bank. None for one I removed."""
    row = connection.execute(
        "SELECT * FROM mistake_card WHERE id = ? AND removed_at IS NULL", (card_id,)
    ).fetchone()
    return None if row is None else CardRecord.model_validate(dict(row))


def next_due_card(connection: sqlite3.Connection, before: int) -> CardRecord | None:
    """Of the cards I've answered that are due before `before`, the one
    that's waited longest."""
    row = connection.execute(
        """
        SELECT * FROM mistake_card
        WHERE removed_at IS NULL AND last_review IS NOT NULL AND due < ?
        ORDER BY due, id
        LIMIT 1
        """,
        (before,),
    ).fetchone()
    return None if row is None else CardRecord.model_validate(dict(row))


def next_new_card(connection: sqlite3.Connection) -> CardRecord | None:
    """A card I've never answered: from my newest game, its earliest
    mistake."""
    row = connection.execute(
        """
        SELECT card.* FROM mistake_card AS card
        LEFT JOIN chesscom_game ON chesscom_game.uuid = card.chesscom_uuid
        LEFT JOIN bot_game ON bot_game.id = card.bot_game_id
        WHERE card.removed_at IS NULL AND card.last_review IS NULL
        -- A game's cards are saved together in game order, so their ids are.
        ORDER BY coalesce(chesscom_game.end_time, bot_game.ended_at) DESC, card.id
        LIMIT 1
        """
    ).fetchone()
    return None if row is None else CardRecord.model_validate(dict(row))


def count_cards(connection: sqlite3.Connection, due_before: int) -> CardCounts:
    row = connection.execute(
        """
        SELECT count(*) AS total,
            coalesce(sum(last_review IS NOT NULL AND due < :before), 0) AS due,
            coalesce(sum(last_review IS NULL), 0) AS new,
            min(CASE WHEN last_review IS NOT NULL AND due >= :before THEN due END)
                AS next_due
        FROM mistake_card
        WHERE removed_at IS NULL
        """,
        {"before": due_before},
    ).fetchone()
    return CardCounts(**dict(row))


def new_cards_started(connection: sqlite3.Connection, since: int) -> int:
    """How many cards got their first rated answer at or after `since`."""
    row = connection.execute(
        """
        SELECT count(*) AS started FROM (
            SELECT card_id FROM mistake_answer
            WHERE rating IS NOT NULL
            GROUP BY card_id
            HAVING min(answered_at) >= ?
        )
        """,
        (since,),
    ).fetchone()
    started: int = row["started"]
    return started


def save_right_answer(
    connection: sqlite3.Connection, card_id: int, move: str, answered_at: int
) -> None:
    """Saves a right answer, which waits for my rating. The card's schedule
    stays as it is until then."""
    with connection:
        _drop_unrated_answers(connection, card_id)
        connection.execute(
            "INSERT INTO mistake_answer (card_id, move, answered_at) VALUES (?, ?, ?)",
            (card_id, move, answered_at),
        )


def save_wrong_answer(
    connection: sqlite3.Connection,
    card_id: int,
    move: str | None,
    schedule: Schedule,
    answered_at: int,
) -> None:
    """Saves a wrong answer, or a look at the answer when `move` is None. It
    counts as "again" at once, and `schedule` is the card's schedule after
    it."""
    with connection:
        _drop_unrated_answers(connection, card_id)
        connection.execute(
            """
            INSERT INTO mistake_answer (card_id, move, rating, answered_at)
            VALUES (?, ?, 'again', ?)
            """,
            (card_id, move, answered_at),
        )
        _save_schedule(connection, card_id, schedule)


def rate_answer(
    connection: sqlite3.Connection, card_id: int, rating: Rating, schedule: Schedule
) -> bool:
    """Rates the card's right answer that's waiting, and saves `schedule`, the
    card's schedule after it. False when no answer is waiting, which changes
    nothing."""
    with connection:
        cursor = connection.execute(
            "UPDATE mistake_answer SET rating = ? WHERE card_id = ? AND rating IS NULL",
            (rating, card_id),
        )
        if cursor.rowcount == 0:
            return False
        _save_schedule(connection, card_id, schedule)
    return True


def remove_card(connection: sqlite3.Connection, card_id: int, removed_at: int) -> None:
    """Takes a card out of the bank for good. Removing it again keeps the
    first time."""
    with connection:
        connection.execute(
            """
            UPDATE mistake_card SET removed_at = ?
            WHERE id = ? AND removed_at IS NULL
            """,
            (removed_at, card_id),
        )


def _drop_unrated_answers(connection: sqlite3.Connection, card_id: int) -> None:
    # A right answer I never rated, as when I closed the page. The new answer
    # replaces it.
    connection.execute(
        "DELETE FROM mistake_answer WHERE card_id = ? AND rating IS NULL", (card_id,)
    )


def _save_schedule(
    connection: sqlite3.Connection, card_id: int, schedule: Schedule
) -> None:
    connection.execute(
        """
        UPDATE mistake_card
        SET due = ?, stability = ?, difficulty = ?, last_review = ?
        WHERE id = ?
        """,
        (
            schedule.due,
            schedule.stability,
            schedule.difficulty,
            schedule.last_review,
            card_id,
        ),
    )
