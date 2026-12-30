import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, closing
from typing import Literal

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from chess_trainer import db
from chess_trainer.analysis.routes import router as analysis_router
from chess_trainer.chesscom.routes import router as chesscom_router
from chess_trainer.mistakes.routes import router as mistakes_router
from chess_trainer.play.players import maia_player, stockfish_player
from chess_trainer.play.routes import router as play_router
from chess_trainer.puzzles.calculation import line_evaluator
from chess_trainer.puzzles.routes import router as puzzles_router
from chess_trainer.puzzles.set_routes import router as puzzle_sets_router
from chess_trainer.puzzles.sprint_routes import router as puzzle_sprints_router
from chess_trainer.repertoire.explorer_routes import router as explorer_router
from chess_trainer.repertoire.routes import router as repertoire_router
from chess_trainer.repertoire.scoring import move_scorer
from chess_trainer.review.routes import router as review_router
from chess_trainer.review.think_first_routes import router as think_first_router
from chess_trainer.review.worker import review_worker
from chess_trainer.weaknesses.routes import router as weaknesses_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Bring the database schema up to date once, before serving requests.
    with closing(db.connect()) as connection:
        db.migrate(connection)
    # Picks up any review a restart interrupted.
    review_worker.start()
    yield
    # Waiting for engines to quit blocks, so it happens off the event loop.
    # The other engines run only if something started them.
    await asyncio.to_thread(review_worker.stop)
    await asyncio.to_thread(maia_player.close)
    await asyncio.to_thread(stockfish_player.close)
    await asyncio.to_thread(line_evaluator.close)
    await asyncio.to_thread(move_scorer.close)


app = FastAPI(title="Chess Trainer", lifespan=lifespan)

# Every route lives under /api, so the web dev server can forward just that prefix.
api = APIRouter(prefix="/api")


class Health(BaseModel):
    status: Literal["ok"]


@api.get("/health")
def health() -> Health:
    return Health(status="ok")


api.include_router(analysis_router)
api.include_router(chesscom_router)
api.include_router(explorer_router)
api.include_router(mistakes_router)
api.include_router(play_router)
api.include_router(puzzles_router)
api.include_router(puzzle_sets_router)
api.include_router(puzzle_sprints_router)
api.include_router(repertoire_router)
api.include_router(review_router)
api.include_router(think_first_router)
api.include_router(weaknesses_router)

# include_router copies the routes that exist now, so it must come after them.
app.include_router(api)
