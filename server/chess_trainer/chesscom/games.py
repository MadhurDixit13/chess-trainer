"""Download a player's games from Chess.com's monthly archives."""

import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Literal

import httpx2
from pydantic import BaseModel, ValidationError

from chess_trainer.chesscom.client import ChesscomError, get_json

logger = logging.getLogger(__name__)

ARCHIVE_URL_PATTERN = re.compile(r"/games/(\d{4})/(\d{2})$")
ECO_HEADER_PATTERN = re.compile(r'^\[ECO "([^"]+)"\]$', re.MULTILINE)


class Month(BaseModel):
    year: int
    month: int


class ChesscomGame(BaseModel):
    """One game, seen from the connected player's side of the board."""

    uuid: str
    url: str
    end_time: int
    time_class: str
    time_control: str
    rated: bool
    color: Literal["white", "black"]
    result: Literal["win", "loss", "draw"]
    # Chess.com's word for how it ended, such as resigned, timeout or agreed.
    result_reason: str
    rating: int
    opponent_username: str
    opponent_rating: int
    eco: str | None
    opening_url: str | None
    accuracy: float | None
    opponent_accuracy: float | None
    # Includes the clock time after each move, as {[%clk 0:09:52.8]}.
    pgn: str


# The shapes below mirror Chess.com's JSON, keeping only the fields we read.


class _Player(BaseModel):
    username: str
    rating: int
    result: str


class _Accuracies(BaseModel):
    white: float
    black: float


class _Game(BaseModel):
    uuid: str
    url: str
    pgn: str
    time_control: str
    end_time: int
    rated: bool
    time_class: str
    rules: str
    white: _Player
    black: _Player
    eco: str | None = None
    accuracies: _Accuracies | None = None


def is_month_complete(month: Month, fetched_at: int) -> bool:
    """A month can't gain games once a fetch happened after it ended."""
    next_month = datetime(
        month.year + month.month // 12, month.month % 12 + 1, 1, tzinfo=UTC
    )
    # A day of slack in case Chess.com files games by a time zone other than UTC.
    complete_from = next_month + timedelta(days=1)
    return fetched_at >= complete_from.timestamp()


def fetch_archive_months(username: str, client: httpx2.Client) -> list[Month]:
    """The months in which the player has games, oldest first."""
    body = get_json(client, f"/player/{username}/games/archives")
    archives = body.get("archives") if isinstance(body, dict) else None
    if not isinstance(archives, list):
        raise ChesscomError("Chess.com sent data in a shape we don't expect.")
    months = []
    for url in archives:
        match = ARCHIVE_URL_PATTERN.search(str(url))
        if match:
            months.append(Month(year=int(match[1]), month=int(match[2])))
    return months


def fetch_month_games(
    username: str, month: Month, client: httpx2.Client
) -> list[ChesscomGame]:
    """The month's standard-chess games. Variants such as Chess960 are skipped."""
    path = f"/player/{username}/games/{month.year}/{month.month:02d}"
    body = get_json(client, path)
    raw_games = body.get("games") if isinstance(body, dict) else None
    if not isinstance(raw_games, list):
        raise ChesscomError("Chess.com sent data in a shape we don't expect.")
    games = []
    for raw_game in raw_games:
        game = parse_game(raw_game, username)
        if game is not None:
            games.append(game)
    return games


def parse_game(raw_game: object, username: str) -> ChesscomGame | None:
    """Turn one archive entry into a ChesscomGame, or None if we can't use it."""
    try:
        game = _Game.model_validate(raw_game)
    except ValidationError:
        # One odd game shouldn't block the rest of the month from importing.
        logger.warning("Skipped a Chess.com game in an unexpected shape.")
        return None
    if game.rules != "chess":
        return None
    # Voided games, such as double forfeits. Chess.com leaves them out of records.
    if "aborted" in (game.white.result, game.black.result):
        return None

    if game.white.username.lower() == username:
        color: Literal["white", "black"] = "white"
        player, opponent = game.white, game.black
    elif game.black.username.lower() == username:
        color = "black"
        player, opponent = game.black, game.white
    else:
        logger.warning("Skipped a Chess.com game that %s didn't play.", username)
        return None

    # The winner's code is "win" and the loser's says how they lost.
    # In a draw, both codes give the reason, such as "agreed" or "stalemate".
    if player.result == "win":
        result: Literal["win", "loss", "draw"] = "win"
        reason = opponent.result
    elif opponent.result == "win":
        result = "loss"
        reason = player.result
    else:
        result = "draw"
        reason = player.result

    eco_match = ECO_HEADER_PATTERN.search(game.pgn)
    accuracies = game.accuracies
    return ChesscomGame(
        uuid=game.uuid,
        url=game.url,
        end_time=game.end_time,
        time_class=game.time_class,
        time_control=game.time_control,
        rated=game.rated,
        color=color,
        result=result,
        result_reason=reason,
        rating=player.rating,
        opponent_username=opponent.username,
        opponent_rating=opponent.rating,
        eco=eco_match[1] if eco_match else None,
        opening_url=game.eco,
        accuracy=getattr(accuracies, color) if accuracies else None,
        opponent_accuracy=(
            getattr(accuracies, "black" if color == "white" else "white")
            if accuracies
            else None
        ),
        pgn=game.pgn,
    )
