import sqlite3
import time
from typing import Annotated, Any, Literal, Protocol

import chess
import chess.engine
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from chess_trainer.analysis.live import LineMove, Score
from chess_trainer.chesscom.store import connected_username
from chess_trainer.db import get_connection
from chess_trainer.openings.lookup import get_openings_connection
from chess_trainer.play.game import COLORS, Color, Result
from chess_trainer.review import store, think_first
from chess_trainer.review.game import line_from, mainline_boards, stored_score
from chess_trainer.review.game_rating import (
    MIN_GAMES,
    RatingEstimate,
    estimate_rating,
    fit_ratings,
)
from chess_trainer.review.judge import (
    MateChange,
    mean_accuracy,
    weighted_moves,
    white_win_percent,
)
from chess_trainer.review.labels import (
    Label,
    LabeledMove,
    book_move_count,
    label_moves,
)
from chess_trainer.review.moments import key_moments
from chess_trainer.review.phases import PHASES, Phase, divide
from chess_trainer.review.store import GameKey, GameKind, GameSource
from chess_trainer.review.worker import NODES, review_worker

router = APIRouter(prefix="/review")

Connection = Annotated[sqlite3.Connection, Depends(get_connection)]

# None until make openings builds data/openings.db. Reviews then have no book.
Openings = Annotated[sqlite3.Connection | None, Depends(get_openings_connection)]

GAMES_PER_PAGE = 50


class Waker(Protocol):
    def wake(self) -> None: ...


def get_review_worker() -> Waker:
    return review_worker


Worker = Annotated[Waker, Depends(get_review_worker)]


class GameInfo(BaseModel):
    source: GameSource
    game_id: str
    # A Chess.com time class such as rapid, or maia.
    kind: str
    ended_at: int
    time_control: str | None
    # Mine, and the result from my side.
    color: Color
    result: Result
    result_reason: str
    my_rating: int | None
    opponent: str
    opponent_rating: int | None


class ListedGame(GameInfo):
    review_status: Literal["pending", "done", "failed"] | None
    # Null until I ask for Stockfish's verdict after thinking first.
    my_accuracy: float | None
    revealed: bool


class ReviewedPosition(BaseModel):
    ply: int
    # From White's side. Null where the game is over, as after checkmate.
    score: Score | None
    white_win_percent: float
    best_line: list[LineMove]


class ReviewedMove(BaseModel):
    # The position the move leads to. The first move leads to ply 1.
    ply: int
    label: Label
    # Set when the move allowed a forced mate or gave one up.
    mate: MateChange | None
    # How far the mover's win percent fell, out of 100. Negative when it rose.
    win_percent_drop: float


class PhaseAccuracy(BaseModel):
    phase: Phase
    # Null when that side made no move in this phase.
    my_accuracy: float | None
    opponent_accuracy: float | None


class PlayedLike(BaseModel):
    """The Chess.com rapid rating each side's play looks like, our own estimate
    from accuracy."""

    # Both null until enough games are reviewed.
    me: RatingEstimate | None
    opponent: RatingEstimate | None
    # My reviewed, rated rapid Chess.com games behind the estimate.
    games: int
    games_needed: int


ReviewStatus = Literal["waiting", "reviewing", "done", "failed"]


class Review(BaseModel):
    status: ReviewStatus
    error: str | None
    # Reviews the worker finishes before starting this one.
    reviews_ahead: int
    nodes: int
    # False for reviews from before great and brilliant moves were found.
    has_runner_ups: bool
    position_count: int
    # Only the positions scored so far.
    positions: list[ReviewedPosition]
    moves: list[ReviewedMove]
    my_accuracy: float | None
    opponent_accuracy: float | None
    # Each phase the game reached, in order. Empty until every position has
    # a score.
    phases: list[PhaseAccuracy]
    # Null until the review is done.
    played_like: PlayedLike | None
    # My costliest mistakes, misses and blunders, as plies in game order.
    key_moments: list[int]


class RevealedNote(BaseModel):
    """My think-first note at one moment, next to Stockfish's grade."""

    # The position after my move.
    ply: int
    thinking: str
    move_now: LineMove | None
    # Graded like a game move. Null without a move, or until the review is done.
    move_now_label: Label | None
    # How far it drops my win percent, out of 100.
    move_now_drop: float | None


class GameReview(GameInfo):
    # Chess.com's own accuracy for me, for games reviewed there.
    chesscom_accuracy: float | None
    start_fen: str
    moves: list[LineMove]
    review: Review | None
    # My think-first notes, in game order.
    notes: list[RevealedNote]


def game_info(game: store.GameRecord) -> dict[str, Any]:
    return GameInfo.model_validate(game.model_dump()).model_dump()


def find_finished_game(
    connection: sqlite3.Connection, source: GameSource, game_id: str
) -> tuple[GameKey, store.GameRecord]:
    key = GameKey(source, game_id)
    game = None
    if source == "chesscom" or game_id.isdigit():
        game = store.load_game(connection, key)
    if game is None:
        raise HTTPException(status_code=404, detail="That game doesn't exist.")
    if game.ended_at is None:
        raise HTTPException(status_code=409, detail="That game is still being played.")
    return key, game


def read_boards(game: store.GameRecord) -> list[chess.Board]:
    try:
        return mainline_boards(game.pgn)
    except ValueError as error:
        raise HTTPException(
            status_code=500, detail="That game's moves couldn't be read."
        ) from error


def line_moves(board: chess.Board, uci_line: str) -> list[LineMove]:
    moves: list[LineMove] = []
    replay = board.copy(stack=False)
    for move in line_from(board, uci_line):
        moves.append(LineMove(uci=move.uci(), san=replay.san(move)))
        replay.push(move)
    return moves


def review_status(review: store.ReviewRecord, reviews_ahead: int) -> ReviewStatus:
    if review.error is not None:
        return "failed"
    if review.finished_at is not None:
        return "done"
    return "waiting" if reviews_ahead > 0 else "reviewing"


def phase_accuracies(
    boards: list[chess.Board], white_win_percents: list[float], my_color: chess.Color
) -> list[PhaseAccuracy]:
    moves = weighted_moves(white_win_percents, boards[0].turn)
    division = divide(boards)
    phases: list[PhaseAccuracy] = []
    for phase in PHASES:
        # A move belongs to the phase of the position it was played in.
        in_phase = [move for move in moves if division.phase_at(move.ply - 1) == phase]
        if not in_phase:
            continue
        mine = [move for move in in_phase if move.mover == my_color]
        theirs = [move for move in in_phase if move.mover != my_color]
        phases.append(
            PhaseAccuracy(
                phase=phase,
                my_accuracy=mean_accuracy(mine),
                opponent_accuracy=mean_accuracy(theirs),
            )
        )
    return phases


def played_like(
    connection: sqlite3.Connection, my_accuracy: float, opponent_accuracy: float
) -> PlayedLike:
    points, games = store.rated_rapid_accuracies(
        connection, connected_username(connection)
    )
    fit = fit_ratings(points, games)
    return PlayedLike(
        me=None if fit is None else estimate_rating(fit, my_accuracy),
        opponent=None if fit is None else estimate_rating(fit, opponent_accuracy),
        games=games,
        games_needed=MIN_GAMES,
    )


def game_moves(boards: list[chess.Board]) -> list[LineMove]:
    return [
        LineMove(uci=move.uci(), san=boards[index].san(move))
        for index, move in enumerate(boards[-1].move_stack)
    ]


def build_review(
    connection: sqlite3.Connection,
    game: store.GameRecord,
    boards: list[chess.Board],
    review: store.ReviewRecord,
    stored: list[store.PositionRecord],
    labeled: list[LabeledMove],
) -> Review:
    scores = {
        position.ply: stored_score(position, boards[position.ply])
        for position in stored
    }
    positions = [
        ReviewedPosition(
            ply=position.ply,
            score=None
            if position.centipawns is None and position.mate is None
            else Score(centipawns=position.centipawns, mate=position.mate),
            white_win_percent=white_win_percent(scores[position.ply]),
            best_line=line_moves(boards[position.ply], position.best_line),
        )
        for position in stored
    ]

    moves = [
        ReviewedMove(
            ply=move.ply,
            label=move.label,
            mate=move.mate,
            win_percent_drop=move.win_percent_drop,
        )
        for move in labeled
    ]

    my_color = COLORS[game.color]

    accuracies = {
        chess.WHITE: review.white_accuracy,
        chess.BLACK: review.black_accuracy,
    }
    my_accuracy = accuracies[my_color]
    opponent_accuracy = accuracies[not my_color]
    phases: list[PhaseAccuracy] = []
    if len(stored) == len(boards):
        win_percents = [white_win_percent(scores[ply]) for ply in range(len(boards))]
        phases = phase_accuracies(boards, win_percents, my_color)
    reviews_ahead = store.reviews_ahead(connection, review.id)
    return Review(
        status=review_status(review, reviews_ahead),
        error=review.error,
        reviews_ahead=reviews_ahead,
        nodes=review.nodes,
        has_runner_ups=review.has_runner_ups,
        position_count=len(boards),
        positions=positions,
        moves=moves,
        my_accuracy=my_accuracy,
        opponent_accuracy=opponent_accuracy,
        phases=phases,
        played_like=None
        if my_accuracy is None or opponent_accuracy is None
        else played_like(connection, my_accuracy, opponent_accuracy),
        key_moments=key_moments(boards, labeled, my_color),
    )


def game_review(
    connection: sqlite3.Connection,
    openings: sqlite3.Connection | None,
    key: GameKey,
    game: store.GameRecord,
) -> GameReview:
    boards = read_boards(game)
    review = store.load_review(connection, key)
    stored = [] if review is None else store.load_positions(connection, review.id)
    labeled = (
        label_moves(boards, stored, book_move_count(openings, boards)) if stored else []
    )
    return GameReview(
        **game_info(game),
        chesscom_accuracy=game.chesscom_accuracy,
        start_fen=boards[0].fen(),
        moves=game_moves(boards),
        review=None
        if review is None
        else build_review(connection, game, boards, review, stored, labeled),
        notes=revealed_notes(connection, key, boards, stored, labeled),
    )


def revealed_notes(
    connection: sqlite3.Connection,
    key: GameKey,
    boards: list[chess.Board],
    stored: list[store.PositionRecord],
    labeled: list[LabeledMove],
) -> list[RevealedNote]:
    positions = {position.ply: position for position in stored}
    moves = {move.ply: move for move in labeled}
    notes: list[RevealedNote] = []
    for note in think_first.load_notes(connection, key):
        grade = think_first.grade_move_now(boards, positions, moves, note)
        move_now = None
        if note.move_now is not None:
            move = chess.Move.from_uci(note.move_now)
            move_now = LineMove(uci=note.move_now, san=boards[note.ply - 1].san(move))
        notes.append(
            RevealedNote(
                ply=note.ply,
                thinking=note.thinking,
                move_now=move_now,
                move_now_label=None if grade is None else grade[0],
                move_now_drop=None if grade is None else grade[1],
            )
        )
    return notes


@router.get("/games")
def list_games(
    connection: Connection,
    kind: GameKind = "rapid",
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[ListedGame]:
    """Finished games, newest first, a page at a time."""
    username = connected_username(connection)
    if username is None and kind not in ("maia", "all"):
        raise HTTPException(
            status_code=409, detail="Connect a Chess.com account in Settings first."
        )
    listed: list[ListedGame] = []
    for game in store.list_games(connection, username, kind, offset, GAMES_PER_PAGE):
        status: Literal["pending", "done", "failed"] | None = None
        if game.review_error is not None:
            status = "failed"
        elif game.review_finished_at is not None:
            status = "done"
        elif game.review_id is not None:
            status = "pending"
        revealed = game.revealed_at is not None
        my_accuracy = (
            game.review_white_accuracy
            if game.color == "white"
            else game.review_black_accuracy
        )
        listed.append(
            ListedGame(
                **game_info(game),
                review_status=status,
                my_accuracy=my_accuracy if revealed else None,
                revealed=revealed,
            )
        )
    return listed


@router.get("/games/{source}/{game_id}")
def get_game_review(
    source: GameSource, game_id: str, connection: Connection, openings: Openings
) -> GameReview:
    key, game = find_finished_game(connection, source, game_id)
    return game_review(connection, openings, key, game)


@router.post("/games/{source}/{game_id}/review")
def request_review(
    source: GameSource,
    game_id: str,
    connection: Connection,
    openings: Openings,
    worker: Worker,
    again: bool = False,
) -> GameReview:
    """Queues a review, unless the game has one. A failed review starts over,
    and so does a finished one when `again` is set."""
    key, game = find_finished_game(connection, source, game_id)
    # Refuses a game the worker couldn't read.
    read_boards(game)
    store.queue_review(connection, key, NODES, queued_at=int(time.time()), again=again)
    worker.wake()
    return game_review(connection, openings, key, game)
