import asyncio
import logging
import os
from collections.abc import Awaitable, Callable
from contextlib import suppress
from dataclasses import dataclass
from typing import Annotated, Literal

import chess
import chess.engine
from fastapi import WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from chess_trainer import engines

logger = logging.getLogger(__name__)

LINE_COUNT = 3

EngineOpener = Callable[[], Awaitable[chess.engine.UciProtocol]]


@dataclass(frozen=True)
class LiveSettings:
    threads: int
    hash_mb: int
    # Analysis of one position stops at whichever limit comes first, so an
    # idle page doesn't keep every core busy.
    max_depth: int
    max_seconds: float


def default_settings() -> LiveSettings:
    # One core stays free, so the browser and server stay responsive.
    return LiveSettings(
        threads=max(1, (os.cpu_count() or 2) - 1),
        hash_mb=256,
        max_depth=30,
        max_seconds=30,
    )


class AnalyseRequest(BaseModel):
    type: Literal["analyse"]
    # Echoed in every reply, so the page can drop replies to older requests.
    id: int
    fen: str
    # UCI moves from `fen`. Stockfish sees the history, so it spots repetitions.
    moves: list[str] = []


class StopRequest(BaseModel):
    type: Literal["stop"]


ClientMessage = TypeAdapter(
    Annotated[AnalyseRequest | StopRequest, Field(discriminator="type")]
)


class Score(BaseModel):
    # From White's side. Exactly one of the two is set.
    centipawns: int | None
    mate: int | None


class LineMove(BaseModel):
    uci: str
    san: str


class Line(BaseModel):
    rank: int
    depth: int
    score: Score
    moves: list[LineMove]


class AnalysisUpdate(BaseModel):
    type: Literal["analysis"] = "analysis"
    id: int
    depth: int
    lines: list[Line]
    # True once a limit is reached, or at once in a finished game.
    done: bool


class AnalysisError(BaseModel):
    type: Literal["error"] = "error"
    id: int | None
    detail: str


class PositionError(ValueError):
    pass


def position_from_request(request: AnalyseRequest) -> chess.Board:
    try:
        board = chess.Board(request.fen)
    except ValueError:
        raise PositionError("That FEN isn't valid.") from None
    # Stockfish can crash on impossible positions, so check before sending one.
    if not board.is_valid():
        raise PositionError("That position can't arise in a game.")
    for uci in request.moves:
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            raise PositionError(f"{uci} isn't a move.") from None
        if not board.is_legal(move):
            raise PositionError(f"{uci} isn't legal in that position.")
        board.push(move)
    return board


def line_from_info(board: chess.Board, info: chess.engine.InfoDict) -> Line | None:
    score = info.get("score")
    pv = info.get("pv")
    # A bound is Stockfish's guess while it re-searches. A real score follows.
    if score is None or not pv or info.get("lowerbound") or info.get("upperbound"):
        return None
    moves: list[LineMove] = []
    replay = board.copy(stack=False)
    for move in pv:
        if not replay.is_legal(move):
            break
        moves.append(LineMove(uci=move.uci(), san=replay.san(move)))
        replay.push(move)
    white = score.white()
    return Line(
        rank=info.get("multipv", 1),
        depth=info.get("depth", 0),
        score=Score(centipawns=white.score(), mate=white.mate()),
        moves=moves,
    )


Send = Callable[[BaseModel], Awaitable[None]]


async def stream_analysis(
    engine: chess.engine.UciProtocol,
    board: chess.Board,
    request_id: int,
    settings: LiveSettings,
    send: Send,
) -> None:
    line_count = min(LINE_COUNT, board.legal_moves.count())
    lines: dict[int, Line] = {}

    def update(done: bool) -> AnalysisUpdate:
        ranked = sorted(lines.values(), key=lambda line: line.rank)
        depth = ranked[0].depth if ranked else 0
        return AnalysisUpdate(id=request_id, depth=depth, lines=ranked, done=done)

    if line_count > 0:
        limit = chess.engine.Limit(depth=settings.max_depth, time=settings.max_seconds)
        with await engine.analysis(board, limit, multipv=line_count) as analysis:
            async for info in analysis:
                line = line_from_info(board, info)
                if line is None:
                    continue
                lines[line.rank] = line
                # Stockfish reports each line in rank order once per depth.
                if line.rank == line_count:
                    await send(update(done=False))
    await send(update(done=True))


async def analyse(
    engine: chess.engine.UciProtocol,
    board: chess.Board,
    request_id: int,
    settings: LiveSettings,
    send: Send,
) -> None:
    try:
        await stream_analysis(engine, board, request_id, settings, send)
    except WebSocketDisconnect:
        # The page closed mid-analysis. The receive loop cleans up.
        pass
    except chess.engine.EngineError:
        logger.exception("Stockfish failed during analysis")
        await send(
            AnalysisError(
                id=request_id,
                detail="Stockfish stopped unexpectedly. Reload the page to restart it.",
            )
        )


async def cancel(task: asyncio.Task[None] | None) -> None:
    if task is None:
        return
    task.cancel()
    with suppress(asyncio.CancelledError):
        await task


async def serve(
    websocket: WebSocket, open_engine: EngineOpener, settings: LiveSettings
) -> None:
    """Analyzes each position the page sends, until the page goes away."""
    await websocket.accept()

    async def send(message: BaseModel) -> None:
        await websocket.send_text(message.model_dump_json())

    try:
        engine = await open_engine()
    except engines.EngineNotFoundError as error:
        await send(AnalysisError(id=None, detail=str(error)))
        await websocket.close()
        return

    running: asyncio.Task[None] | None = None
    try:
        await engine.configure({"Threads": settings.threads, "Hash": settings.hash_mb})
        while True:
            text = await websocket.receive_text()
            # Any new message replaces the analysis in progress.
            await cancel(running)
            running = None
            try:
                request = ClientMessage.validate_json(text)
            except ValidationError:
                await send(
                    AnalysisError(id=None, detail="The server didn't understand that.")
                )
                continue
            if isinstance(request, StopRequest):
                continue
            try:
                board = position_from_request(request)
            except PositionError as error:
                await send(AnalysisError(id=request.id, detail=str(error)))
                continue
            running = asyncio.create_task(
                analyse(engine, board, request.id, settings, send)
            )
    except WebSocketDisconnect:
        pass
    finally:
        try:
            await cancel(running)
            with suppress(chess.engine.EngineError):
                await engine.quit()
        finally:
            # Runs even when this task is cancelled, as on server shutdown, and
            # kills Stockfish if quit() never finished.
            if engine.transport is not None:
                engine.transport.close()
