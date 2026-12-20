import sqlite3
import time
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from chess_trainer.analysis.live import LineMove
from chess_trainer.puzzles import sprints, store
from chess_trainer.puzzles.routes import (
    Connection,
    MoveVerdict,
    Puzzles,
    PuzzleToSolve,
    choose_puzzle,
    find_puzzle,
    puzzle_details,
    puzzle_to_solve,
    require_puzzles,
    solution_moves,
)
from chess_trainer.puzzles.solve import IllegalMoveError, check_moves

router = APIRouter(prefix="/puzzle-sprints")

# Puzzles that need one or two of my moves. A sprint trains speed, and
# calculation mode has the long ones.
SPRINT_THEMES = ["oneMove", "short"]

# Each puzzle comes from this far either side of its step up the ladder.
LADDER_SPREAD = 25

# Finished sprints the start page lists.
RECENT_SPRINTS = 5


class NewSprintRequest(BaseModel):
    # Three or five minutes, as the page offers.
    seconds: Literal[180, 300]


class SprintMovesRequest(BaseModel):
    # Every move I've played in this puzzle, as UCI, in order.
    moves: list[str] = Field(min_length=1)
    # Time since the puzzle appeared.
    milliseconds: int = Field(ge=0)


class SprintHistory(BaseModel):
    # One for each clock time I've finished a sprint at.
    best: list[sprints.BestScore]
    # Newest first.
    recent: list[sprints.Sprint]


class SprintPuzzle(BaseModel):
    """A puzzle I finished in a sprint, with its solution to step through."""

    puzzle: PuzzleToSolve
    rating: int
    solved: bool
    milliseconds: int
    # Starts after the opponent's first move.
    solution: list[LineMove]


class SprintResult(BaseModel):
    sprint: sprints.Sprint
    # The most I'd solved at this clock time before this sprint. Null for my
    # first.
    previous_best: int | None
    # In the order I met them. A puzzle that a rebuild dropped is left out.
    puzzles: list[SprintPuzzle]


def find_sprint(connection: sqlite3.Connection, sprint_id: int) -> sprints.Sprint:
    sprint = sprints.load_sprint(connection, sprint_id)
    if sprint is None:
        raise HTTPException(status_code=404, detail="That sprint doesn't exist.")
    return sprint


def open_sprint(connection: sqlite3.Connection, sprint_id: int) -> sprints.Sprint:
    sprint = find_sprint(connection, sprint_id)
    if sprint.finished_at is not None:
        raise HTTPException(status_code=409, detail="This sprint is over.")
    return sprint


@router.get("")
def get_history(connection: Connection) -> SprintHistory:
    """My best scores and latest sprints, for the start page."""
    return SprintHistory(
        best=sprints.best_scores(connection),
        recent=sprints.recent_sprints(connection, RECENT_SPRINTS),
    )


@router.post("")
def start_sprint(
    request: NewSprintRequest, connection: Connection, puzzles: Puzzles
) -> sprints.Sprint:
    """Starts a sprint from my puzzle rating now. The page starts the clock."""
    require_puzzles(puzzles)
    rating, _ = store.current_rating(connection)
    sprint_id = sprints.create_sprint(
        connection,
        seconds=request.seconds,
        rating=round(rating.rating),
        started_at=int(time.time()),
    )
    return find_sprint(connection, sprint_id)


@router.get("/{sprint_id}/next")
def next_sprint_puzzle(
    sprint_id: int, connection: Connection, puzzles: Puzzles
) -> PuzzleToSolve:
    """A new short puzzle, a step harder for each puzzle I've finished."""
    puzzles = require_puzzles(puzzles)
    sprint = open_sprint(connection, sprint_id)
    position = sprints.attempt_count(connection, sprint_id)
    rating = sprints.ladder_rating(sprint.rating, position)
    puzzle = choose_puzzle(
        connection,
        puzzles,
        rating,
        SPRINT_THEMES,
        below=LADDER_SPREAD,
        above=LADDER_SPREAD,
    )
    if puzzle is None:
        raise HTTPException(
            status_code=404, detail=f"No new short puzzles are left near {rating}."
        )
    return puzzle_to_solve(puzzle)


@router.post("/{sprint_id}/puzzles/{puzzle_id}/moves")
def play_sprint_moves(
    sprint_id: int,
    puzzle_id: str,
    request: SprintMovesRequest,
    connection: Connection,
    puzzles: Puzzles,
) -> MoveVerdict:
    """Judges my moves so far. A wrong move or the last right one ends the
    puzzle, and only my first try at it counts."""
    open_sprint(connection, sprint_id)
    puzzle = find_puzzle(puzzles, puzzle_id)
    try:
        verdict = check_moves(puzzle.fen, puzzle.moves.split(), request.moves)
    except IllegalMoveError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    if verdict.status == "correct":
        assert verdict.reply is not None and verdict.reply_san is not None
        return MoveVerdict(
            status="correct",
            reply=LineMove(uci=verdict.reply.uci(), san=verdict.reply_san),
        )
    solved = verdict.status == "solved"
    sprints.save_attempt(
        connection,
        sprint_id,
        puzzle.id,
        puzzle_rating=puzzle.rating,
        solved=solved,
        milliseconds=request.milliseconds,
        finished_at=int(time.time()),
    )
    return MoveVerdict(
        status="solved" if solved else "failed",
        solution=solution_moves(puzzle),
        puzzle=puzzle_details(puzzle),
    )


@router.post("/{sprint_id}/finish")
def finish_sprint(
    sprint_id: int, connection: Connection, puzzles: Puzzles
) -> SprintResult:
    """Ends the sprint once the clock runs out, and shows how it went. The
    puzzle on the board then doesn't count."""
    puzzles = require_puzzles(puzzles)
    find_sprint(connection, sprint_id)
    sprints.finish_sprint(connection, sprint_id, int(time.time()))
    sprint = find_sprint(connection, sprint_id)
    best_before = sprints.best_scores(connection, before_id=sprint_id)
    previous_best = next(
        (best.solved for best in best_before if best.seconds == sprint.seconds), None
    )
    finished: list[SprintPuzzle] = []
    for attempt in sprints.load_attempts(connection, sprint_id):
        puzzle = store.load_puzzle(puzzles, attempt.puzzle_id)
        if puzzle is None:
            continue
        finished.append(
            SprintPuzzle(
                puzzle=puzzle_to_solve(puzzle),
                rating=attempt.puzzle_rating,
                solved=attempt.solved,
                milliseconds=attempt.milliseconds,
                solution=solution_moves(puzzle),
            )
        )
    return SprintResult(sprint=sprint, previous_best=previous_best, puzzles=finished)
