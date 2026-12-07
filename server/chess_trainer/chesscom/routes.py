import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated

import httpx2
from fastapi import APIRouter, Depends, HTTPException, Path
from pydantic import BaseModel

from chess_trainer.chesscom import client, games, store
from chess_trainer.chesscom.client import ChesscomAccount
from chess_trainer.chesscom.games import Month
from chess_trainer.chesscom.store import GameSummary
from chess_trainer.db import get_connection

router = APIRouter(prefix="/chesscom")

Connection = Annotated[sqlite3.Connection, Depends(get_connection)]


def get_http_client() -> Iterator[httpx2.Client]:
    with client.make_client() as http_client:
        yield http_client


HttpClient = Annotated[httpx2.Client, Depends(get_http_client)]


class ConnectRequest(BaseModel):
    username: str


class MonthImport(BaseModel):
    year: int
    month: int
    games_added: int
    games_in_month: int


@contextmanager
def chesscom_errors() -> Iterator[None]:
    """Turn Chess.com failures into HTTP errors the web app can show."""
    try:
        yield
    except client.PlayerNotFoundError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    except client.ChesscomError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


def require_username(connection: sqlite3.Connection) -> str:
    username = store.connected_username(connection)
    if username is None:
        raise HTTPException(
            status_code=409, detail="Connect a Chess.com account in Settings first."
        )
    return username


@router.get("/account")
def get_account(connection: Connection) -> ChesscomAccount | None:
    return store.load_account(connection)


@router.put("/account")
def connect_account(
    request: ConnectRequest, connection: Connection, http_client: HttpClient
) -> ChesscomAccount:
    try:
        username = client.normalize_username(request.username)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    with chesscom_errors():
        account = client.fetch_account(username, http_client)
    store.save_account(connection, account)
    return account


@router.get("/games/summary")
def get_game_summary(connection: Connection) -> GameSummary:
    return store.game_summary(connection, require_username(connection))


@router.get("/games/pending-months")
def get_pending_months(connection: Connection, http_client: HttpClient) -> list[Month]:
    username = require_username(connection)
    with chesscom_errors():
        archive_months = games.fetch_archive_months(username, http_client)
    return store.pending_months(connection, username, archive_months)


@router.post("/games/{year}/{month}")
def import_month(
    year: Annotated[int, Path(ge=2000, le=2100)],
    month: Annotated[int, Path(ge=1, le=12)],
    connection: Connection,
    http_client: HttpClient,
) -> MonthImport:
    username = require_username(connection)
    archive_month = Month(year=year, month=month)
    with chesscom_errors():
        month_games = games.fetch_month_games(username, archive_month, http_client)
    added = store.save_month_games(
        connection, username, archive_month, month_games, fetched_at=int(time.time())
    )
    return MonthImport(
        year=year, month=month, games_added=added, games_in_month=len(month_games)
    )
