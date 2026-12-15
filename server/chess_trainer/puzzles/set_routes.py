import sqlite3
import time

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from chess_trainer.analysis.live import LineMove
from chess_trainer.puzzles import sets, store
from chess_trainer.puzzles.routes import (
    Connection,
    MoveVerdict,
    Puzzles,
    PuzzleToSolve,
    puzzle_details,
    puzzle_to_solve,
    require_puzzles,
    solution_moves,
)
from chess_trainer.puzzles.solve import IllegalMoveError, check_moves

router = APIRouter(prefix="/puzzle-sets")

# A set's puzzles come from this far below my rating up to it. The point is
# speed on patterns I can already solve.
RATING_SPAN = 300

# How often to draw random puzzles while building a set, before giving up.
DRAWS = 3


class NewSetRequest(BaseModel):
    # The page offers 50, 100 or 200.
    size: int = Field(ge=1, le=500)


class SetMovesRequest(BaseModel):
    # Every move I've played in this puzzle, as UCI, in order.
    moves: list[str] = Field(min_length=1)
    # Time since the puzzle appeared. A cycle's time adds these up.
    milliseconds: int = Field(ge=0)


class SetGiveUpRequest(BaseModel):
    milliseconds: int = Field(ge=0)


def find_set(connection: sqlite3.Connection, set_id: int) -> sets.PuzzleSet:
    puzzle_set = sets.load_set(connection, set_id)
    if puzzle_set is None:
        raise HTTPException(status_code=404, detail="That set doesn't exist.")
    return puzzle_set


def open_cycle(puzzle_set: sets.PuzzleSet) -> sets.Cycle:
    cycle = puzzle_set.cycles[-1]
    if cycle.finished_at is not None:
        raise HTTPException(
            status_code=409, detail="This cycle is finished. Start the next one."
        )
    return cycle


def find_set_puzzle(
    connection: sqlite3.Connection,
    puzzles: sqlite3.Connection | None,
    set_id: int,
    puzzle_id: str,
) -> store.PuzzleRecord:
    puzzle = None
    if sets.contains(connection, set_id, puzzle_id):
        puzzle = store.load_puzzle(require_puzzles(puzzles), puzzle_id)
    if puzzle is None:
        raise HTTPException(status_code=404, detail="That puzzle isn't in this set.")
    return puzzle


def choose_set_puzzles(
    connection: sqlite3.Connection,
    puzzles: sqlite3.Connection,
    low: int,
    high: int,
    size: int,
) -> list[str]:
    """Up to `size` random puzzles rated `low` to `high` that I haven't used in
    any trainer or set."""
    chosen: list[str] = []
    for _ in range(DRAWS):
        candidates = store.random_puzzles(puzzles, low, high, size * 2)
        ids = [candidate.id for candidate in candidates if candidate.id not in chosen]
        if not ids:
            break
        used = store.already_used(connection, ids)
        chosen += [puzzle_id for puzzle_id in ids if puzzle_id not in used]
        if len(chosen) >= size:
            return chosen[:size]
    return chosen


@router.get("/current")
def get_current_set(connection: Connection) -> sets.PuzzleSet | None:
    """The newest set, or null before I've built one."""
    set_id = sets.current_set_id(connection)
    return None if set_id is None else sets.load_set(connection, set_id)


@router.post("")
def build_set(
    request: NewSetRequest, connection: Connection, puzzles: Puzzles
) -> sets.PuzzleSet:
    """Builds a set from new puzzles a little below my rating, and starts its
    first cycle. It becomes my current set."""
    puzzles = require_puzzles(puzzles)
    rating, _ = store.current_rating(connection)
    high = round(rating.rating)
    low = high - RATING_SPAN
    chosen = choose_set_puzzles(connection, puzzles, low, high, request.size)
    if len(chosen) < request.size:
        raise HTTPException(
            status_code=404,
            detail=f"Only {len(chosen)} new puzzles are rated {low} to {high},"
            f" too few for a set of {request.size}.",
        )
    set_id = sets.create_set(
        connection,
        chosen,
        low_rating=low,
        high_rating=high,
        created_at=int(time.time()),
    )
    return find_set(connection, set_id)


@router.post("/{set_id}/cycles")
def start_cycle(set_id: int, connection: Connection) -> sets.PuzzleSet:
    """Starts the next cycle, once the current one is finished."""
    find_set(connection, set_id)
    if not sets.start_next_cycle(connection, set_id, int(time.time())):
        raise HTTPException(
            status_code=409, detail="Finish this cycle before starting the next."
        )
    return find_set(connection, set_id)


@router.get("/{set_id}/next")
def next_set_puzzle(
    set_id: int, connection: Connection, puzzles: Puzzles
) -> PuzzleToSolve | None:
    """A puzzle of the current cycle I haven't tried yet. Null once the cycle
    is finished."""
    puzzles = require_puzzles(puzzles)
    cycle = find_set(connection, set_id).cycles[-1]
    if cycle.finished_at is not None:
        return None
    for puzzle_id in sets.puzzles_left(connection, set_id, cycle.number):
        puzzle = store.load_puzzle(puzzles, puzzle_id)
        if puzzle is not None:
            return puzzle_to_solve(puzzle)
    # Every puzzle left is gone from puzzles.db, so no attempt can finish the
    # cycle. Finish it here instead.
    sets.finish_cycle_if_done(
        connection, set_id, cycle.number, lambda puzzle_id: False, int(time.time())
    )
    return None


@router.post("/{set_id}/puzzles/{puzzle_id}/moves")
def play_set_moves(
    set_id: int,
    puzzle_id: str,
    request: SetMovesRequest,
    connection: Connection,
    puzzles: Puzzles,
) -> MoveVerdict:
    """Judges my moves so far. A wrong move or the last right one ends the
    puzzle for this cycle."""
    cycle = open_cycle(find_set(connection, set_id))
    puzzle = find_set_puzzle(connection, puzzles, set_id, puzzle_id)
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
    return finish(connection, puzzles, set_id, cycle, puzzle, solved, request)


@router.post("/{set_id}/puzzles/{puzzle_id}/give-up")
def give_up_set_puzzle(
    set_id: int,
    puzzle_id: str,
    request: SetGiveUpRequest,
    connection: Connection,
    puzzles: Puzzles,
) -> MoveVerdict:
    """Shows the solution. It counts as a miss."""
    cycle = open_cycle(find_set(connection, set_id))
    puzzle = find_set_puzzle(connection, puzzles, set_id, puzzle_id)
    return finish(connection, puzzles, set_id, cycle, puzzle, False, request)


def finish(
    connection: sqlite3.Connection,
    puzzles: sqlite3.Connection | None,
    set_id: int,
    cycle: sets.Cycle,
    puzzle: store.PuzzleRecord,
    solved: bool,
    request: SetMovesRequest | SetGiveUpRequest,
) -> MoveVerdict:
    """Saves the cycle's attempt, finishes the cycle after its last puzzle, and
    shows the answer. My puzzle rating stays as it is."""
    now = int(time.time())
    sets.save_attempt(
        connection,
        set_id,
        cycle.number,
        puzzle.id,
        solved=solved,
        milliseconds=request.milliseconds,
        finished_at=now,
    )
    puzzles = require_puzzles(puzzles)
    sets.finish_cycle_if_done(
        connection,
        set_id,
        cycle.number,
        lambda puzzle_id: store.load_puzzle(puzzles, puzzle_id) is not None,
        now,
    )
    return MoveVerdict(
        status="solved" if solved else "failed",
        solution=solution_moves(puzzle),
        puzzle=puzzle_details(puzzle),
    )
