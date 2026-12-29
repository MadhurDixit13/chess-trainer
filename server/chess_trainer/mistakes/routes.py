"""The mistake bank: I play each card's position again, Stockfish judges the
move, and FSRS decides when the card comes back."""

import sqlite3
import time
from typing import Annotated, Literal

import chess
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from chess_trainer import scheduling
from chess_trainer.analysis.live import LineMove
from chess_trainer.mistakes import store
from chess_trainer.mistakes.bank import RIGHT_LABELS, bank_new_games, grade_answer
from chess_trainer.mistakes.store import CardRecord
from chess_trainer.play.game import Color
from chess_trainer.play.routes import engine_errors
from chess_trainer.review import store as review_store
from chess_trainer.review.labels import Label
from chess_trainer.review.routes import Connection, GameInfo, Openings, line_moves
from chess_trainer.review.think_first_routes import MoveEvaluator, parse_move_now

router = APIRouter(prefix="/mistakes")

# The most new cards I start in a day, so a backlog doesn't land at once.
NEW_CARDS_PER_DAY = 10

# What I can rate a right answer. A wrong one is always "again".
RightRating = Literal["hard", "good", "easy"]
RIGHT_RATINGS: tuple[RightRating, ...] = ("hard", "good", "easy")


def get_now() -> int:
    return int(time.time())


# The time, as Unix seconds. Tests set it to move through the days.
Now = Annotated[int, Depends(get_now)]


class Summary(BaseModel):
    # Cards I've answered before that are due today.
    due: int
    # New cards I can still start today.
    new: int
    # New cards that wait for another day.
    new_later: int
    # Every card in the bank.
    total: int
    # When the next card I've answered comes due after today. Null without
    # one.
    next_due: int | None


class Card(BaseModel):
    id: int
    game: GameInfo
    # The position after my move in that game, for a link to its review.
    ply: int
    # The position before my move.
    fen: str
    # The side I play.
    color: Color
    # The opponent's move that led there, as UCI, for the board to highlight.
    # Null when the game started there.
    opponent_move: str | None
    # True until my first rated answer.
    new: bool


class GradedMove(BaseModel):
    move: LineMove
    label: Label
    # How far it drops my win percent, out of 100.
    win_percent_drop: float


class RatingChoice(BaseModel):
    rating: RightRating
    # When the card would come back.
    due: int


class Verdict(BaseModel):
    right: bool
    # Graded like a game move. Null when I asked to see the answer.
    answer: GradedMove | None
    # The move I played in the game.
    played: GradedMove
    # Stockfish's line from the position.
    best_line: list[LineMove]
    # When the card comes back. Null for a right answer, which waits for my
    # rating.
    due: int | None
    # What each rating would do to a right answer. Empty for a wrong one.
    choices: list[RatingChoice]
    summary: Summary


class Rated(BaseModel):
    # When the card comes back.
    due: int
    summary: Summary


class AnswerRequest(BaseModel):
    # As UCI. Null to see the answer, which counts as a wrong one.
    move: str | None = None


class RatingRequest(BaseModel):
    rating: RightRating


def new_cards_left(connection: sqlite3.Connection, now: int) -> int:
    """How many more new cards I can start today."""
    started = store.new_cards_started(connection, scheduling.start_of_day(now))
    return max(0, NEW_CARDS_PER_DAY - started)


def bank_summary(connection: sqlite3.Connection, now: int) -> Summary:
    counts = store.count_cards(connection, scheduling.end_of_day(now))
    new = min(counts.new, new_cards_left(connection, now))
    return Summary(
        due=counts.due,
        new=new,
        new_later=counts.new - new,
        total=counts.total,
        next_due=counts.next_due,
    )


def find_card(connection: sqlite3.Connection, card_id: int) -> CardRecord:
    card = store.load_card(connection, card_id)
    if card is None:
        raise HTTPException(status_code=404, detail="That card isn't in the bank.")
    return card


def card_to_solve(connection: sqlite3.Connection, card: CardRecord) -> Card:
    game = review_store.load_game(connection, store.game_key(card))
    # A game's cards are deleted with it.
    assert game is not None
    return Card(
        id=card.id,
        game=GameInfo.model_validate(game.model_dump()),
        ply=card.ply,
        fen=card.fen,
        color=game.color,
        opponent_move=card.opponent_move,
        new=card.last_review is None,
    )


@router.get("")
def get_summary(connection: Connection, openings: Openings, now: Now) -> Summary:
    """How many cards wait for me today. Any game I've revealed since the
    last visit is banked first."""
    bank_new_games(connection, openings, now)
    return bank_summary(connection, now)


@router.get("/next")
def next_card(connection: Connection, openings: Openings, now: Now) -> Card | None:
    """The next card for today: those I've answered before come first, then
    new ones up to the day's limit. Null once I'm done for the day."""
    bank_new_games(connection, openings, now)
    card = store.next_due_card(connection, scheduling.end_of_day(now))
    if card is None and new_cards_left(connection, now) > 0:
        card = store.next_new_card(connection)
    return None if card is None else card_to_solve(connection, card)


@router.post("/cards/{card_id}/answer")
def answer_card(
    card_id: int,
    request: AnswerRequest,
    connection: Connection,
    evaluate: MoveEvaluator,
    now: Now,
) -> Verdict:
    """Judges the move I'd play now. A wrong one counts as "again" at once.
    A right one waits for me to rate it."""
    card = find_card(connection, card_id)
    if card.due >= scheduling.end_of_day(now):
        raise HTTPException(status_code=409, detail="This card isn't due yet.")
    board = chess.Board(card.fen)
    move = parse_move_now(board, request.move)
    answer = None
    if move is not None:
        with engine_errors("Stockfish"):
            label, drop = grade_answer(card, move, evaluate)
        answer = GradedMove(
            move=LineMove(uci=move.uci(), san=board.san(move)),
            label=label,
            win_percent_drop=drop,
        )

    schedule = store.schedule_of(card)
    right = answer is not None and answer.label in RIGHT_LABELS
    due = None
    choices: list[RatingChoice] = []
    if answer is not None and right:
        store.save_right_answer(connection, card.id, answer.move.uci, answered_at=now)
        choices = [
            RatingChoice(
                rating=rating, due=scheduling.review(schedule, rating, now).due
            )
            for rating in RIGHT_RATINGS
        ]
    else:
        again = scheduling.review(schedule, "again", now)
        store.save_wrong_answer(
            connection,
            card.id,
            None if answer is None else answer.move.uci,
            again,
            answered_at=now,
        )
        due = again.due

    played = chess.Move.from_uci(card.played)
    return Verdict(
        right=right,
        answer=answer,
        played=GradedMove(
            move=LineMove(uci=card.played, san=board.san(played)),
            label=card.label,
            win_percent_drop=card.win_percent_drop,
        ),
        best_line=line_moves(board, card.best_line),
        due=due,
        choices=choices,
        summary=bank_summary(connection, now),
    )


@router.post("/cards/{card_id}/rating")
def rate_card(
    card_id: int, request: RatingRequest, connection: Connection, now: Now
) -> Rated:
    """Rates my right answer, which sets when the card comes back."""
    card = find_card(connection, card_id)
    schedule = scheduling.review(store.schedule_of(card), request.rating, now)
    if not store.rate_answer(connection, card.id, request.rating, schedule):
        raise HTTPException(
            status_code=409, detail="Answer this card before rating it."
        )
    return Rated(due=schedule.due, summary=bank_summary(connection, now))


@router.delete("/cards/{card_id}")
def remove_card(card_id: int, connection: Connection, now: Now) -> Summary:
    """Takes a card out of the bank for good."""
    card = find_card(connection, card_id)
    store.remove_card(connection, card.id, removed_at=now)
    return bank_summary(connection, now)
