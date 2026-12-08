from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, closing
from typing import Literal

from fastapi import APIRouter, FastAPI
from pydantic import BaseModel

from chess_trainer import db
from chess_trainer.analysis.routes import router as analysis_router
from chess_trainer.chesscom.routes import router as chesscom_router


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # Bring the database schema up to date once, before serving requests.
    with closing(db.connect()) as connection:
        db.migrate(connection)
    yield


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

# include_router copies the routes that exist now, so it must come after them.
app.include_router(api)
