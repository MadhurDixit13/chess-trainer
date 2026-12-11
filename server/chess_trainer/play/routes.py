import logging
import random
import sqlite3
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Annotated, Literal

import chess
import chess.engine
import chess.pgn
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from chess_trainer import engines
from chess_trainer.db import get_connection
from chess_trainer.play import store
from chess_trainer.play.calibration import (
    HIGHEST_SETTING,
    LOWEST_SETTING,
    TRAINING_MARGIN,
    estimate_level,
    nearest_setting,
)
from chess_trainer.play.game import (
    COLORS,
    TIME_CONTROL_PATTERN,
    Color,
    Ending,
    Result,
    TimeControl,
    add_move,
    clock_after_move,
    has_moved,
    is_usual_start,
    new_game,
    parse_time_control,
    read_pgn,
    remaining_clocks,
    result_header,
    rules_ending,
    start_board,
    timeout_ending,
)
from chess_trainer.play.players import MoveChooser, maia_player, stockfish_player

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/play")

Connection = Annotated[sqlite3.Connection, Depends(get_connection)]


Opponent = Literal["maia", "stockfish"]

OPPONENT_NAMES: dict[Opponent, str] = {"maia": "Maia", "stockfish": "Stockfish"}

# How bot_game's engine column names each opponent. Review's game list reads
# these names too.
ENGINE_NAMES: dict[Opponent, str] = {
    "maia": engines.MAIA_MODEL,
    "stockfish": "stockfish",
}


def get_players() -> Mapping[Opponent, MoveChooser]:
    return {"maia": maia_player, "stockfish": stockfish_player}


Players = Annotated[Mapping[Opponent, MoveChooser], Depends(get_players)]


class StartRequest(BaseModel):
    opponent: Opponent = "maia"
    # On the Lichess scale. Maia needs one. Stockfish always plays its best.
    rating: int | None = Field(default=None, ge=LOWEST_SETTING, le=HIGHEST_SETTING)
    color: Literal["white", "black", "random"]
    # Such as 600 or 900+10. Null for no clock.
    time_control: str | None = Field(default=None, pattern=f"^{TIME_CONTROL_PATTERN}$")
    # The position to start from. Null for the usual start.
    fen: str | None = None


class MoveRequest(BaseModel):
    uci: str
    # My time left as I moved. Needed when the game has a clock.
    clock_ms: int | None = Field(default=None, gt=0)


class EndRequest(BaseModel):
    reason: Literal["resigned", "timeout"]


class BotMove(BaseModel):
    uci: str
    san: str
    # Time left after the move, increment included. Null without a clock.
    clock_ms: int | None


class Clocks(BaseModel):
    white_ms: int
    black_ms: int


class BotGame(BaseModel):
    id: int
    engine: str
    engine_rating: int | None
    # Such as "Maia 1500" or "Stockfish".
    opponent: str
    color: Color
    time_control: str | None
    start_fen: str
    fen: str
    moves: list[BotMove]
    # Each side's time left now. Null without a clock.
    clocks: Clocks | None
    result: Result | None
    result_reason: str | None
    started_at: int
    ended_at: int | None
    pgn: str


# A finished game without its moves, for the list of past games.
class FinishedGame(BaseModel):
    id: int
    engine: str
    engine_rating: int | None
    opponent: str
    # True when the game started from a set position.
    from_position: bool
    color: Color
    time_control: str | None
    started_at: int
    ended_at: int
    result: Result
    result_reason: str


# Enough to find a recent game. A longer history can page later.
FINISHED_GAME_LIMIT = 50

# My level comes from this many of my newest timed games, so it follows me as
# I improve.
LEVEL_GAME_LIMIT = 30


class MaiaLevel(BaseModel):
    # My level on Maia's scale. Close to the starting guess until I've played a
    # few timed games.
    rating: int
    # My real level is usually within this many points.
    uncertainty: int
    # Timed games it comes from.
    games: int
    # Maia settings, as the Play page offers them.
    even_rating: int
    training_rating: int


def opponent_of(record: store.GameRecord) -> Opponent:
    # Every other engine name is a Maia model.
    return "stockfish" if record.engine == ENGINE_NAMES["stockfish"] else "maia"


def opponent_label(record: store.GameRecord) -> str:
    name = OPPONENT_NAMES[opponent_of(record)]
    return name if record.engine_rating is None else f"{name} {record.engine_rating}"


def game_response(record: store.GameRecord) -> BotGame:
    game = read_pgn(record.pgn)
    board = game.board()
    start_fen = board.fen()
    moves: list[BotMove] = []
    for node in game.mainline():
        clock = node.clock()
        moves.append(
            BotMove(
                uci=node.move.uci(),
                san=board.san(node.move),
                clock_ms=None if clock is None else round(clock * 1000),
            )
        )
        board.push(node.move)
    clocks = None
    if record.time_control is not None:
        remaining = remaining_clocks(game, parse_time_control(record.time_control))
        clocks = Clocks(
            white_ms=remaining[chess.WHITE], black_ms=remaining[chess.BLACK]
        )
    return BotGame(
        # The record's start_fen is null for the usual start. The page always
        # gets the FEN.
        **record.model_dump(exclude={"start_fen"}),
        opponent=opponent_label(record),
        start_fen=start_fen,
        fen=board.fen(),
        moves=moves,
        clocks=clocks,
    )


def find_game(connection: sqlite3.Connection, game_id: int) -> store.GameRecord:
    record = store.load_game(connection, game_id)
    if record is None:
        raise HTTPException(status_code=404, detail="That game doesn't exist.")
    return record


def find_game_in_progress(
    connection: sqlite3.Connection, game_id: int
) -> store.GameRecord:
    record = find_game(connection, game_id)
    if record.ended_at is not None:
        raise HTTPException(status_code=409, detail="That game is over.")
    return record


def time_control_of(record: store.GameRecord) -> TimeControl | None:
    if record.time_control is None:
        return None
    return parse_time_control(record.time_control)


@contextmanager
def engine_errors(name: str) -> Iterator[None]:
    """Turn engine failures into HTTP errors the web app can show."""
    try:
        yield
    except engines.EngineNotFoundError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except chess.engine.EngineError as error:
        logger.exception("%s failed to move", name)
        raise HTTPException(
            status_code=503, detail=f"{name} stopped unexpectedly. Try again."
        ) from error


def play_engine_move(
    player: MoveChooser,
    name: str,
    game: chess.pgn.Game,
    board: chess.Board,
    rating: int | None,
    time_control: TimeControl | None,
) -> None:
    started = time.monotonic()
    with engine_errors(name):
        move = player.choose_move(board, rating)
    used_ms = round((time.monotonic() - started) * 1000)
    clock_ms = None
    if time_control is not None:
        before_ms = remaining_clocks(game, time_control)[board.turn]
        clock_ms = clock_after_move(before_ms, used_ms, time_control.increment_ms)
    add_move(game, move, clock_ms)
    board.push(move)


def save(
    connection: sqlite3.Connection,
    game_id: int,
    game: chess.pgn.Game,
    ending: Ending | None,
    my_color: chess.Color,
) -> BotGame:
    if ending is not None:
        game.headers["Result"] = result_header(ending, my_color)
    if not store.save_game(connection, game_id, str(game), ending, int(time.time())):
        raise HTTPException(status_code=409, detail="That game is over.")
    return game_response(find_game(connection, game_id))


@router.get("/games")
def list_finished_games(connection: Connection) -> list[FinishedGame]:
    return [
        FinishedGame(
            **record.model_dump(exclude={"pgn", "start_fen"}),
            opponent=opponent_label(record),
            from_position=record.start_fen is not None,
        )
        for record in store.finished_games(connection, FINISHED_GAME_LIMIT)
    ]


# Before /games/{game_id}, which would otherwise catch "current".
@router.get("/maia-level")
def get_maia_level(connection: Connection) -> MaiaLevel:
    results = store.timed_results(connection, engines.MAIA_MODEL, LEVEL_GAME_LIMIT)
    level = estimate_level(results)
    return MaiaLevel(
        rating=round(level.rating),
        uncertainty=round(level.uncertainty),
        games=level.games,
        even_rating=nearest_setting(level.rating),
        training_rating=nearest_setting(level.rating + TRAINING_MARGIN),
    )


@router.get("/games/current")
def get_current_game(connection: Connection) -> BotGame | None:
    record = store.game_in_progress(connection)
    return None if record is None else game_response(record)


@router.get("/games/{game_id}")
def get_game(game_id: int, connection: Connection) -> BotGame:
    return game_response(find_game(connection, game_id))


@router.post("/games")
def start_game(
    request: StartRequest, connection: Connection, players: Players
) -> BotGame:
    in_progress = "Finish or resign the game in progress first."
    if store.game_in_progress(connection) is not None:
        raise HTTPException(status_code=409, detail=in_progress)
    rating = request.rating if request.opponent == "maia" else None
    if request.opponent == "maia" and rating is None:
        raise HTTPException(status_code=400, detail="Pick a rating for Maia.")
    try:
        start = start_board(request.fen)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from None
    color = random.choice(list(COLORS)) if request.color == "random" else request.color
    my_color = COLORS[color]
    started_at = int(time.time())
    name = OPPONENT_NAMES[request.opponent]
    game = new_game(start, my_color, name, rating, request.time_control, started_at)
    board = game.board()
    ending = None
    if board.turn != my_color:
        time_control = None
        if request.time_control is not None:
            time_control = parse_time_control(request.time_control)
        player = players[request.opponent]
        play_engine_move(player, name, game, board, rating, time_control)
        # From a set position, the opponent's first move can end the game.
        ending = rules_ending(board, my_color)
    try:
        game_id = store.insert_game(
            connection,
            engine=ENGINE_NAMES[request.opponent],
            engine_rating=rating,
            color=color,
            time_control=request.time_control,
            started_at=started_at,
            pgn=str(game),
            start_fen=None if is_usual_start(start) else start.fen(),
        )
    except store.GameInProgressError as error:
        raise HTTPException(status_code=409, detail=in_progress) from error
    if ending is not None:
        return save(connection, game_id, game, ending, my_color)
    return game_response(find_game(connection, game_id))


@router.post("/games/{game_id}/moves")
def play_move(
    game_id: int, request: MoveRequest, connection: Connection, players: Players
) -> BotGame:
    """Plays my move and the engine's reply. Nothing is saved unless both work."""
    record = find_game_in_progress(connection, game_id)
    game = read_pgn(record.pgn)
    board = game.end().board()
    my_color = COLORS[record.color]
    opponent = opponent_of(record)
    name = OPPONENT_NAMES[opponent]
    if board.turn != my_color:
        raise HTTPException(status_code=409, detail=f"It's {name}'s turn.")
    try:
        move = chess.Move.from_uci(request.uci)
    except ValueError:
        raise HTTPException(
            status_code=400, detail=f"{request.uci} isn't a move."
        ) from None
    if not board.is_legal(move):
        raise HTTPException(
            status_code=400, detail=f"{request.uci} isn't legal in this position."
        )

    time_control = time_control_of(record)
    clock_ms = None
    if time_control is not None:
        if request.clock_ms is None:
            raise HTTPException(
                status_code=400, detail="Send your clock time with each move."
            )
        before_ms = remaining_clocks(game, time_control)[my_color]
        # The page times my moves. It can't hand me more time than I had.
        used_ms = before_ms - min(request.clock_ms, before_ms)
        clock_ms = clock_after_move(before_ms, used_ms, time_control.increment_ms)
    add_move(game, move, clock_ms)
    board.push(move)

    ending = rules_ending(board, my_color)
    if ending is None:
        player = players[opponent]
        play_engine_move(player, name, game, board, record.engine_rating, time_control)
        ending = rules_ending(board, my_color)
    return save(connection, record.id, game, ending, my_color)


@router.post("/games/{game_id}/end")
def end_game(game_id: int, request: EndRequest, connection: Connection) -> BotGame:
    """Ends the game by my resignation or my clock running out."""
    record = find_game_in_progress(connection, game_id)
    game = read_pgn(record.pgn)
    my_color = COLORS[record.color]
    if request.reason == "resigned":
        ending = Ending("loss", "resigned")
    else:
        if record.time_control is None:
            raise HTTPException(status_code=400, detail="This game has no clock.")
        board = game.end().board()
        if board.turn != my_color:
            raise HTTPException(
                status_code=409, detail="Your clock only runs on your turn."
            )
        ending = timeout_ending(board, my_color)
    return save(connection, record.id, game, ending, my_color)


@router.delete("/games/{game_id}", status_code=204)
def abort_game(game_id: int, connection: Connection) -> None:
    """Throws away a game I haven't moved in yet, such as one started by mistake."""
    record = find_game_in_progress(connection, game_id)
    if has_moved(read_pgn(record.pgn), COLORS[record.color]):
        raise HTTPException(
            status_code=409, detail="You've already moved, so resign instead."
        )
    store.delete_game(connection, game_id)
