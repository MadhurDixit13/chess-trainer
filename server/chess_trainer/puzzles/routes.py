import sqlite3
import time
from typing import Annotated, Literal

import chess
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from chess_trainer.analysis.live import LineMove
from chess_trainer.db import get_connection
from chess_trainer.play.game import Color
from chess_trainer.play.routes import engine_errors
from chess_trainer.puzzles import calculation, glicko, store
from chess_trainer.puzzles.solve import IllegalMoveError, check_moves, start_position

router = APIRouter(prefix="/puzzles")

Connection = Annotated[sqlite3.Connection, Depends(get_connection)]

# None until make puzzles builds data/puzzles.db.
Puzzles = Annotated[sqlite3.Connection | None, Depends(store.get_puzzles_connection)]


def get_line_evaluator() -> calculation.Evaluate:
    return calculation.line_evaluator.evaluate


LineEvaluator = Annotated[calculation.Evaluate, Depends(get_line_evaluator)]

# Puzzles come from this far below my rating to this far above, so most are
# at or a little above my level.
WINDOW_BELOW = 50
WINDOW_ABOVE = 150

# Random puzzles drawn at a time. Some may be ones I've already tried.
CANDIDATES = 50

# How often the window doubles before giving up.
WIDENINGS = 5

# The deviation never drops below this, so my rating keeps following me as I
# improve instead of settling for good.
MIN_DEVIATION = 50

# Above this deviation the rating is still a rough guess.
PROVISIONAL_DEVIATION = 110


class PuzzleToSolve(BaseModel):
    id: str
    # The position before the opponent's first move.
    fen: str
    # The opponent's move, which the page plays before I start.
    first_move: LineMove
    # The side I play.
    color: Color
    # How many moves of mine the solution has.
    moves_to_find: int


class MovesRequest(BaseModel):
    # Every move I've played in this puzzle, as UCI, in order.
    moves: list[str] = Field(min_length=1)
    # Time since the puzzle appeared, as the page measured it.
    milliseconds: int | None = Field(default=None, ge=0)
    # Calculation mode sends its whole line to /line instead.
    mode: Literal["rated", "themes"] = "rated"


class LineRequest(BaseModel):
    # My whole line as UCI, both sides' moves, from the opponent's first move on.
    moves: list[str] = Field(min_length=1)
    milliseconds: int | None = Field(default=None, ge=0)


class GiveUpRequest(BaseModel):
    milliseconds: int | None = Field(default=None, ge=0)
    mode: store.PuzzleMode = "rated"


class PuzzleRating(BaseModel):
    rating: int
    deviation: int
    # Puzzles it comes from.
    attempts: int
    # True while the rating is still a rough guess.
    provisional: bool


class RatingChange(BaseModel):
    before: int
    after: int
    # False for practice, or for a puzzle I'd tried before. Either leaves my
    # rating alone.
    rated: bool


class PuzzleDetails(BaseModel):
    rating: int
    themes: list[str]
    game_url: str


class MoveVerdict(BaseModel):
    status: Literal["correct", "solved", "failed"]
    # The opponent's answer to a correct move. Null otherwise.
    reply: LineMove | None = None
    # The rest are set once the puzzle ends. The solution starts after the
    # opponent's first move.
    solution: list[LineMove] | None = None
    puzzle: PuzzleDetails | None = None
    rating: RatingChange | None = None


class LineMistake(BaseModel):
    # Its place in my line, counted from 0.
    ply: int
    # "move" is one of my moves, "defense" a reply I expected.
    kind: calculation.MistakeKind
    # What to play there instead. Null when no move there saves the line.
    better: LineMove | None


class LineVerdict(MoveVerdict):
    mistake: LineMistake | None
    # Where my line left Lichess's with a reply that defends as well. Stockfish
    # judged the rest. Null if it never did.
    left_solution_at: int | None


def require_puzzles(puzzles: sqlite3.Connection | None) -> sqlite3.Connection:
    if puzzles is None:
        raise HTTPException(
            status_code=503, detail="Puzzles aren't built yet. Run: make puzzles"
        )
    return puzzles


def find_puzzle(
    puzzles: sqlite3.Connection | None, puzzle_id: str
) -> store.PuzzleRecord:
    puzzle = store.load_puzzle(require_puzzles(puzzles), puzzle_id)
    if puzzle is None:
        raise HTTPException(status_code=404, detail="That puzzle doesn't exist.")
    return puzzle


def rating_response(rating: glicko.Rating, attempts: int) -> PuzzleRating:
    return PuzzleRating(
        rating=round(rating.rating),
        deviation=round(rating.deviation),
        attempts=attempts,
        provisional=rating.deviation > PROVISIONAL_DEVIATION,
    )


def choose_puzzle(
    connection: sqlite3.Connection,
    puzzles: sqlite3.Connection,
    rating: float,
    themes: list[str],
    below: int = WINDOW_BELOW,
    above: int = WINDOW_ABOVE,
) -> store.PuzzleRecord | None:
    """A random puzzle rated from `below` under `rating` to `above` over it,
    that no trainer has used, with one of `themes` if there are any. The
    window widens when it runs out, as it can past the highest or lowest
    puzzle ratings, or for a rare theme."""
    center = round(rating)
    for _ in range(WIDENINGS):
        candidates = store.random_puzzles(
            puzzles, center - below, center + above, CANDIDATES, themes
        )
        if candidates:
            ids = [candidate.id for candidate in candidates]
            used = store.already_used(connection, ids)
            for puzzle in candidates:
                if puzzle.id not in used:
                    return puzzle
        below, above = below * 2, above * 2
    return None


def solution_moves(puzzle: store.PuzzleRecord) -> list[LineMove]:
    solution = puzzle.moves.split()
    board = start_position(puzzle.fen, solution)
    moves: list[LineMove] = []
    for uci in solution[1:]:
        move = board.parse_uci(uci)
        moves.append(LineMove(uci=uci, san=board.san(move)))
        board.push(move)
    return moves


def finish(
    connection: sqlite3.Connection,
    puzzle: store.PuzzleRecord,
    solved: bool,
    milliseconds: int | None,
    mode: store.PuzzleMode,
) -> MoveVerdict:
    """Saves the attempt, rates it if it's my first try at a rated puzzle, and
    shows the answer."""
    before, _ = store.current_rating(connection)
    after = rate(before, puzzle, solved) if mode == "rated" else before
    saved = store.save_attempt(
        connection,
        puzzle,
        solved=solved,
        milliseconds=milliseconds,
        finished_at=int(time.time()),
        rating=after,
        mode=mode,
    )
    rated = saved and mode == "rated"
    return MoveVerdict(
        status="solved" if solved else "failed",
        solution=solution_moves(puzzle),
        puzzle=puzzle_details(puzzle),
        rating=RatingChange(
            before=round(before.rating),
            after=round((after if rated else before).rating),
            rated=rated,
        ),
    )


def puzzle_details(puzzle: store.PuzzleRecord) -> PuzzleDetails:
    return PuzzleDetails(
        rating=puzzle.rating, themes=puzzle.themes.split(), game_url=puzzle.game_url
    )


def puzzle_to_solve(puzzle: store.PuzzleRecord) -> PuzzleToSolve:
    board = chess.Board(puzzle.fen)
    moves = puzzle.moves.split()
    first_move = board.parse_uci(moves[0])
    first_san = board.san(first_move)
    board.push(first_move)
    return PuzzleToSolve(
        id=puzzle.id,
        fen=puzzle.fen,
        first_move=LineMove(uci=first_move.uci(), san=first_san),
        color="white" if board.turn == chess.WHITE else "black",
        # The opponent's first move, then mine and theirs in turn, ending with mine.
        moves_to_find=len(moves) // 2,
    )


def rate(
    before: glicko.Rating, puzzle: store.PuzzleRecord, solved: bool
) -> glicko.Rating:
    result = glicko.Result(
        opponent_rating=puzzle.rating,
        opponent_deviation=puzzle.rating_deviation,
        score=1.0 if solved else 0.0,
    )
    updated = glicko.update(before, [result])
    return glicko.Rating(
        updated.rating, max(MIN_DEVIATION, updated.deviation), updated.volatility
    )


@router.get("/rating")
def get_rating(connection: Connection) -> PuzzleRating:
    return rating_response(*store.current_rating(connection))


@router.get("/next")
def next_puzzle(
    connection: Connection,
    puzzles: Puzzles,
    themes: Annotated[list[str] | None, Query()] = None,
) -> PuzzleToSolve:
    """A puzzle near my rating. With themes, one that has at least one of them."""
    puzzles = require_puzzles(puzzles)
    themes = themes or []
    unknown = store.unknown_themes(puzzles, themes)
    if unknown:
        raise HTTPException(
            status_code=400, detail=f"No puzzle has the theme {unknown[0]}."
        )
    rating, _ = store.current_rating(connection)
    puzzle = choose_puzzle(connection, puzzles, rating.rating, themes)
    if puzzle is None:
        which = "with those themes " if themes else ""
        raise HTTPException(
            status_code=404, detail=f"No new puzzles {which}are left near your rating."
        )
    return puzzle_to_solve(puzzle)


@router.post("/{puzzle_id}/moves")
def play_moves(
    puzzle_id: str, request: MovesRequest, connection: Connection, puzzles: Puzzles
) -> MoveVerdict:
    """Judges my moves so far. A wrong move or the last right one ends the
    puzzle."""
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
    return finish(connection, puzzle, solved, request.milliseconds, request.mode)


@router.post("/{puzzle_id}/line")
def check_line(
    puzzle_id: str,
    request: LineRequest,
    connection: Connection,
    puzzles: Puzzles,
    evaluate: LineEvaluator,
) -> LineVerdict:
    """Judges the whole line I calculated, for calculation mode. It's practice,
    so my rating stays as it is."""
    puzzle = find_puzzle(puzzles, puzzle_id)
    try:
        with engine_errors("Stockfish"):
            judged = calculation.judge_line(
                puzzle.fen, puzzle.moves.split(), request.moves, evaluate
            )
    except IllegalMoveError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    verdict = finish(
        connection, puzzle, judged.solved, request.milliseconds, "calculation"
    )
    return LineVerdict(
        **verdict.model_dump(),
        mistake=line_mistake(puzzle, request.moves, judged.mistake),
        left_solution_at=judged.left_solution_at,
    )


def line_mistake(
    puzzle: store.PuzzleRecord,
    line: list[str],
    mistake: calculation.Mistake | None,
) -> LineMistake | None:
    if mistake is None:
        return None
    better = None
    if mistake.better is not None:
        board = start_position(puzzle.fen, puzzle.moves.split())
        for uci in line[: mistake.ply]:
            board.push_uci(uci)
        better = LineMove(uci=mistake.better.uci(), san=board.san(mistake.better))
    return LineMistake(ply=mistake.ply, kind=mistake.kind, better=better)


@router.post("/{puzzle_id}/give-up")
def give_up(
    puzzle_id: str, request: GiveUpRequest, connection: Connection, puzzles: Puzzles
) -> MoveVerdict:
    """Shows the solution. It counts as a miss."""
    puzzle = find_puzzle(puzzles, puzzle_id)
    return finish(connection, puzzle, False, request.milliseconds, request.mode)
