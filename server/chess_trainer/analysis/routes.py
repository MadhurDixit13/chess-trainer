from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, WebSocket
from pydantic import BaseModel, Field

from chess_trainer import engines
from chess_trainer.analysis import live
from chess_trainer.analysis.pgn import PgnError, PgnGame, parse_pgn

router = APIRouter(prefix="/analysis")


def get_engine_opener() -> live.EngineOpener:
    return engines.open_stockfish_async


def get_live_settings() -> live.LiveSettings:
    return live.default_settings()


class PgnRequest(BaseModel):
    pgn: str = Field(max_length=1_000_000)


@router.post("/pgn")
def read_pgn(request: PgnRequest) -> PgnGame:
    try:
        return parse_pgn(request.pgn)
    except PgnError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.websocket("/live")
async def live_analysis(
    websocket: WebSocket,
    open_engine: Annotated[live.EngineOpener, Depends(get_engine_opener)],
    settings: Annotated[live.LiveSettings, Depends(get_live_settings)],
) -> None:
    await live.serve(websocket, open_engine, settings)
