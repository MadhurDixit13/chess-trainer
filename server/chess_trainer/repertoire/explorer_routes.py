"""What players around my level play in a position, and how good each move is.

The two are separate requests, so the page can show the moves at once and
fill in Stockfish's scores a second later.
"""

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from typing import Annotated

import chess
import chess.engine
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from chess_trainer import engines, settings
from chess_trainer.lichess.cache import connect_cache
from chess_trainer.lichess.client import (
    ExplorerPosition,
    LichessClient,
    LichessError,
    make_client,
)
from chess_trainer.repertoire.scoring import (
    MoveScorer,
    Scores,
    get_scores_connection,
    move_scorer,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/explorer")


def get_lichess() -> Iterator[LichessClient]:
    with make_client() as http_client, closing(connect_cache()) as cache_connection:
        yield LichessClient(http_client, cache_connection, settings.lichess_token())


def get_move_scorer() -> MoveScorer:
    return move_scorer


Lichess = Annotated[LichessClient, Depends(get_lichess)]
ScoresConnection = Annotated[sqlite3.Connection, Depends(get_scores_connection)]
Scorer = Annotated[MoveScorer, Depends(get_move_scorer)]


class PlayedMove(BaseModel):
    uci: str
    san: str
    # Games with this move, by result.
    white: int
    draws: int
    black: int


class PlayedMoves(BaseModel):
    # Games that reached the position, by result.
    white: int
    draws: int
    black: int
    # Most played first. Lichess leaves out the rarest.
    moves: list[PlayedMove]
    # When Lichess sent these numbers.
    fetched_at: int


class MoveScores(BaseModel):
    # Keyed by UCI.
    scores: Scores


def board_from_fen(fen: str) -> chess.Board:
    try:
        board = chess.Board(fen)
    except ValueError:
        raise HTTPException(status_code=400, detail="That FEN isn't valid.") from None
    # Stockfish can crash on impossible positions, so check before sending one.
    if not board.is_valid():
        raise HTTPException(
            status_code=400, detail="That position can't arise in a game."
        )
    return board


def ask_explorer(lichess: LichessClient, board: chess.Board) -> ExplorerPosition:
    try:
        return lichess.explorer(board)
    except LichessError as error:
        raise HTTPException(status_code=502, detail=str(error)) from error


def played_moves(board: chess.Board, position: ExplorerPosition) -> list[PlayedMove]:
    """Lichess's moves, each checked and written our way."""
    moves: list[PlayedMove] = []
    for played in position.moves:
        try:
            # Also reads castling written as the king taking its rook.
            move = board.parse_uci(played.uci)
        except ValueError:
            move = chess.Move.null()
        if not move:
            logger.warning("Lichess sent %s, which isn't legal", played.uci)
            continue
        moves.append(
            PlayedMove(
                uci=move.uci(),
                san=board.san(move),
                white=played.white,
                draws=played.draws,
                black=played.black,
            )
        )
    return moves


@router.get("/moves")
def get_moves(fen: str, lichess: Lichess) -> PlayedMoves:
    """Blitz and rapid games on Lichess by players rated 1400 to 1999."""
    board = board_from_fen(fen)
    position = ask_explorer(lichess, board)
    return PlayedMoves(
        white=position.white,
        draws=position.draws,
        black=position.black,
        moves=played_moves(board, position),
        fetched_at=position.fetched_at,
    )


@router.get("/scores")
def get_scores(
    fen: str, lichess: Lichess, connection: ScoresConnection, scorer: Scorer
) -> MoveScores:
    """Stockfish's score for each of those moves. It can take a second or two
    the first time."""
    board = board_from_fen(fen)
    # The page has just asked for the moves, so this comes from the cache.
    played = played_moves(board, ask_explorer(lichess, board))
    moves = [chess.Move.from_uci(move.uci) for move in played]
    try:
        return MoveScores(scores=scorer.scores(connection, board, moves))
    except engines.EngineNotFoundError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except chess.engine.EngineError as error:
        logger.exception("Stockfish failed to score moves")
        raise HTTPException(
            status_code=503, detail="Stockfish stopped unexpectedly. Try again."
        ) from error
