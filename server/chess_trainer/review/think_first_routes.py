"""Think-first review: I write my notes at a game's moments before Stockfish's
verdict shows. Stockfish picks the moments, but nothing here sends a grade,
a score or a best move until I reveal it."""

import sqlite3
import time
from typing import Annotated

import chess
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from chess_trainer.analysis.live import LineMove
from chess_trainer.play.game import COLORS
from chess_trainer.play.routes import engine_errors
from chess_trainer.puzzles import calculation
from chess_trainer.review import store, think_first
from chess_trainer.review.judge import terminal_score
from chess_trainer.review.labels import book_move_count, label_moves
from chess_trainer.review.moments import think_first_moments
from chess_trainer.review.routes import (
    Connection,
    GameInfo,
    Openings,
    ReviewStatus,
    Worker,
    find_finished_game,
    game_info,
    game_moves,
    read_boards,
    review_status,
)
from chess_trainer.review.store import GameKey, GameSource
from chess_trainer.review.worker import NODES

router = APIRouter(prefix="/review/games/{source}/{game_id}/think-first")

MAX_NOTE_LENGTH = 2000


def get_move_evaluator() -> calculation.Evaluate:
    return calculation.line_evaluator.evaluate


# Scores the move I'd play now, at the review's search size.
MoveEvaluator = Annotated[calculation.Evaluate, Depends(get_move_evaluator)]


class Moment(BaseModel):
    # The position after my move, as in a review's key moments.
    ply: int
    thinking: str
    # Null until I pick one.
    move_now: LineMove | None


class ThinkFirst(GameInfo):
    start_fen: str
    moves: list[LineMove]
    # True once I've asked for Stockfish's verdict. My notes are locked then.
    revealed: bool
    # Null until the review that picks the moments is queued.
    review_status: ReviewStatus | None
    review_error: str | None
    reviews_ahead: int
    positions_scored: int
    position_count: int
    # In game order. Empty until the review is done, and once I've revealed it.
    moments: list[Moment]


class NoteRequest(BaseModel):
    thinking: str = Field(max_length=MAX_NOTE_LENGTH)
    # As UCI. Null to leave it out.
    move_now: str | None = None


def think_first_state(
    connection: sqlite3.Connection,
    openings: sqlite3.Connection | None,
    key: GameKey,
    game: store.GameRecord,
) -> ThinkFirst:
    boards = read_boards(game)
    review = store.load_review(connection, key)
    revealed = think_first.is_revealed(connection, key)
    status: ReviewStatus | None = None
    reviews_ahead = 0
    scored = 0
    plies: list[int] = []
    if review is not None:
        stored = store.load_positions(connection, review.id)
        reviews_ahead = store.reviews_ahead(connection, review.id)
        status = review_status(review, reviews_ahead)
        scored = len(stored)
        if status == "done" and not revealed:
            labeled = label_moves(boards, stored, book_move_count(openings, boards))
            plies = think_first_moments(boards, stored, labeled, COLORS[game.color])

    notes = {note.ply: note for note in think_first.load_notes(connection, key)}
    moments: list[Moment] = []
    for ply in plies:
        note = notes.get(ply)
        move_now = None
        if note is not None and note.move_now is not None:
            move = chess.Move.from_uci(note.move_now)
            move_now = LineMove(uci=note.move_now, san=boards[ply - 1].san(move))
        moments.append(
            Moment(
                ply=ply,
                thinking="" if note is None else note.thinking,
                move_now=move_now,
            )
        )
    return ThinkFirst(
        **game_info(game),
        start_fen=boards[0].fen(),
        moves=game_moves(boards),
        revealed=revealed,
        review_status=status,
        review_error=None if review is None else review.error,
        reviews_ahead=reviews_ahead,
        positions_scored=scored,
        position_count=len(boards),
        moments=moments,
    )


def parse_move_now(board: chess.Board, uci: str | None) -> chess.Move | None:
    if uci is None:
        return None
    try:
        move = chess.Move.from_uci(uci)
    except ValueError:
        move = None
    if move is None or not board.is_legal(move):
        raise HTTPException(status_code=400, detail="That move isn't legal there.")
    return move


@router.get("")
def get_think_first(
    source: GameSource, game_id: str, connection: Connection, openings: Openings
) -> ThinkFirst:
    key, game = find_finished_game(connection, source, game_id)
    return think_first_state(connection, openings, key, game)


@router.post("")
def start_think_first(
    source: GameSource,
    game_id: str,
    connection: Connection,
    openings: Openings,
    worker: Worker,
) -> ThinkFirst:
    """Queues the review that picks the moments, unless the game has one. A
    failed review starts over."""
    key, game = find_finished_game(connection, source, game_id)
    # Refuses a game the worker couldn't read.
    read_boards(game)
    store.queue_review(connection, key, NODES, queued_at=int(time.time()))
    worker.wake()
    return think_first_state(connection, openings, key, game)


@router.put("/notes/{ply}")
def save_note(
    source: GameSource,
    game_id: str,
    ply: int,
    request: NoteRequest,
    connection: Connection,
    openings: Openings,
    evaluate: MoveEvaluator,
) -> ThinkFirst:
    """Saves my note at one moment. Stockfish scores the move I'd play now,
    but the score stays hidden until I reveal the game."""
    key, game = find_finished_game(connection, source, game_id)
    state = think_first_state(connection, openings, key, game)
    if state.revealed:
        raise HTTPException(
            status_code=409,
            detail="Stockfish's verdict is showing, so your notes are locked.",
        )
    if state.review_status != "done":
        raise HTTPException(
            status_code=409, detail="Stockfish is still choosing the moments."
        )
    if ply not in (moment.ply for moment in state.moments):
        raise HTTPException(
            status_code=404, detail="That move isn't one of this game's moments."
        )

    boards = read_boards(game)
    move = parse_move_now(boards[ply - 1], request.move_now)
    note = think_first.NoteRecord(
        ply=ply,
        thinking=request.thinking,
        move_now=None if move is None else move.uci(),
        move_now_centipawns=None,
        move_now_mate=None,
    )
    if move is not None and move != boards[ply].peek():
        after = boards[ply - 1].copy()
        after.push(move)
        if terminal_score(after) is None:
            with engine_errors("Stockfish"):
                score = evaluate(after).score
            note.move_now_centipawns = score.score()
            note.move_now_mate = score.mate()
    think_first.save_note(connection, key, note, written_at=int(time.time()))
    return think_first_state(connection, openings, key, game)


@router.post("/reveal")
def reveal(
    source: GameSource, game_id: str, connection: Connection, openings: Openings
) -> ThinkFirst:
    """Shows Stockfish's verdict on the game from now on."""
    key, game = find_finished_game(connection, source, game_id)
    think_first.reveal(connection, key, revealed_at=int(time.time()))
    return think_first_state(connection, openings, key, game)
