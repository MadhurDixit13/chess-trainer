"""Clients for Lichess's opening explorer and tablebase.

Every answer is saved in the cache. Asking again is then instant, and a saved
answer is still there when Lichess is down or has asked us to wait.
"""

import json
import logging
import math
import sqlite3
import threading
import time
from collections.abc import Callable, Sequence

import chess
import httpx2
from pydantic import BaseModel, Field

from chess_trainer.lichess import cache
from chess_trainer.lichess.cache import SavedReply
from chess_trainer.openings.build import position_key

EXPLORER_URL = "https://explorer.lichess.org/lichess"
TABLEBASE_URL = "https://tablebase.lichess.org/standard"
TOKEN_URL = "https://lichess.org/account/oauth/token"
# The same generic name the Chess.com client sends.
USER_AGENT = "chess-trainer/0.1"
# A group runs up to the next one, so 1400 means 1400 to 1599.
RATING_GROUPS = (0, 1000, 1200, 1400, 1600, 1800, 2000, 2200, 2500)
SPEEDS = ("ultraBullet", "bullet", "blitz", "rapid", "classical", "correspondence")
DEFAULT_RATINGS = (1400, 1600, 1800)
DEFAULT_SPEEDS = ("blitz", "rapid")
# Explorer numbers grow as Lichess adds games. Tablebase answers never change.
EXPLORER_MAX_AGE_SECONDS = 30 * 24 * 60 * 60
# After a 429, Lichess asks clients to wait a minute.
PAUSE_SECONDS = 60
MAX_TABLEBASE_PIECES = 7

logger = logging.getLogger(__name__)

# Lichess asks for one request at a time, even when two pages ask at once.
_request_lock = threading.Lock()


class LichessError(Exception):
    pass


class ExplorerOpening(BaseModel):
    eco: str
    name: str


class ExplorerMove(BaseModel):
    uci: str
    san: str
    average_rating: int = Field(validation_alias="averageRating")
    white: int
    draws: int
    black: int
    opening: ExplorerOpening | None = None


class ExplorerPosition(BaseModel):
    """How Lichess games from a position went, and what was played next."""

    opening: ExplorerOpening | None
    white: int
    draws: int
    black: int
    # Most played first.
    moves: list[ExplorerMove]
    fetched_at: int


class TablebaseMove(BaseModel):
    uci: str
    san: str
    # The result for the opponent after this move, so "loss" is best for us.
    category: str
    dtz: int | None = None
    dtm: int | None = None
    zeroing: bool = False
    checkmate: bool = False
    stalemate: bool = False
    insufficient_material: bool = False


class TablebasePosition(BaseModel):
    """Perfect play from a position with 7 or fewer pieces."""

    # The result for the side to move, such as "win", "draw" or "loss".
    # "cursed-win" and "blessed-loss" mean the 50-move rule saves the loser.
    category: str
    # Plies to the next capture or pawn move (dtz), and to mate (dtm).
    dtz: int | None = None
    dtm: int | None = None
    checkmate: bool = False
    stalemate: bool = False
    insufficient_material: bool = False
    # Best first.
    moves: list[TablebaseMove]
    fetched_at: int


def make_client(transport: httpx2.BaseTransport | None = None) -> httpx2.Client:
    return httpx2.Client(
        headers={"User-Agent": USER_AGENT}, timeout=10.0, transport=transport
    )


class LichessClient:
    def __init__(
        self,
        http_client: httpx2.Client,
        cache_connection: sqlite3.Connection,
        token: str | None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.http_client = http_client
        self.cache_connection = cache_connection
        self.token = token
        self.clock = clock

    def explorer(
        self,
        board: chess.Board,
        ratings: Sequence[int] = DEFAULT_RATINGS,
        speeds: Sequence[str] = DEFAULT_SPEEDS,
    ) -> ExplorerPosition:
        """Lichess games from this position, by players in the rating groups."""
        _require_legal(board)
        if not ratings or not set(ratings) <= set(RATING_GROUPS):
            raise ValueError(f"Ratings must come from {RATING_GROUPS}.")
        if not speeds or not set(speeds) <= set(SPEEDS):
            raise ValueError(f"Speeds must come from {SPEEDS}.")
        # A fixed order, so the same question always has the same cache key.
        params = {
            "fen": position_key(board),
            "ratings": ",".join(str(rating) for rating in sorted(set(ratings))),
            "speeds": ",".join(speed for speed in SPEEDS if speed in speeds),
            "topGames": "0",
            "recentGames": "0",
        }
        return self._fetch(
            ExplorerPosition,
            EXPLORER_URL,
            params,
            max_age=EXPLORER_MAX_AGE_SECONDS,
            needs_token=True,
        )

    def tablebase(self, board: chess.Board) -> TablebasePosition:
        """Perfect play from this position. It ignores the 50-move counter."""
        _require_legal(board)
        if chess.popcount(board.occupied) > MAX_TABLEBASE_PIECES:
            raise ValueError(
                f"The tablebase covers only {MAX_TABLEBASE_PIECES} pieces or fewer."
            )
        return self._fetch(
            TablebasePosition,
            TABLEBASE_URL,
            # The move counters don't change the answer, so leave them out.
            {"fen": position_key(board)},
            max_age=None,
            needs_token=False,
        )

    def _fetch[Answer: BaseModel](
        self,
        model: type[Answer],
        url: str,
        params: dict[str, str],
        *,
        max_age: float | None,
        needs_token: bool,
    ) -> Answer:
        full_url = str(httpx2.URL(url, params=params))
        now = self.clock()
        saved = cache.load_reply(self.cache_connection, full_url)
        # A saved reply our models can no longer read counts as missing.
        saved_answer = _parse_or_none(model, saved)
        if saved_answer is not None and saved is not None:
            if max_age is None or now - saved.fetched_at < max_age:
                return saved_answer
        try:
            reply = SavedReply(self._request(full_url, needs_token, now), int(now))
            answer = _parse(model, reply)
        except LichessError as error:
            if saved_answer is None:
                raise
            logger.warning("Using a saved Lichess answer: %s", error)
            return saved_answer
        cache.save_reply(self.cache_connection, full_url, reply)
        return answer

    def _request(self, url: str, needs_token: bool, now: float) -> str:
        host = httpx2.URL(url).host
        paused_until = cache.paused_until(self.cache_connection, host)
        if now < paused_until:
            raise LichessError(
                "Lichess asked us to slow down. Try again in"
                f" {math.ceil(paused_until - now)} seconds."
            )
        headers = {}
        if needs_token:
            if not self.token:
                raise LichessError(
                    "The opening explorer needs a free Lichess token. Create one"
                    f" at {TOKEN_URL} with no scopes ticked, then add"
                    " LICHESS_TOKEN=<token> to .env in the project folder."
                )
            headers["Authorization"] = f"Bearer {self.token}"
        try:
            with _request_lock:
                response = self.http_client.get(url, headers=headers)
        except httpx2.RequestError as error:
            raise LichessError(
                "Couldn't reach Lichess. Check your internet connection."
            ) from error
        if response.status_code == 429:
            cache.pause(self.cache_connection, host, int(now) + PAUSE_SECONDS)
            raise LichessError("Lichess asked us to slow down. Try again in a minute.")
        if response.status_code == 401:
            raise LichessError(
                "Lichess turned down the token in .env."
                f" Create a new one at {TOKEN_URL}."
            )
        if response.status_code >= 500:
            raise LichessError("Lichess is having trouble. Try again later.")
        if response.status_code != 200:
            raise LichessError(
                f"Lichess couldn't answer (HTTP {response.status_code})."
            )
        return response.text


def _require_legal(board: chess.Board) -> None:
    if not board.is_valid():
        raise ValueError("That isn't a legal chess position.")


def _parse[Answer: BaseModel](model: type[Answer], reply: SavedReply) -> Answer:
    try:
        data = json.loads(reply.body)
        return model.model_validate({**data, "fetched_at": reply.fetched_at})
    # Bad JSON and pydantic's ValidationError are both ValueErrors. A reply
    # that isn't an object raises TypeError at the **.
    except (ValueError, TypeError) as error:
        raise LichessError("Lichess sent data in a shape we don't expect.") from error


def _parse_or_none[Answer: BaseModel](
    model: type[Answer], reply: SavedReply | None
) -> Answer | None:
    if reply is None:
        return None
    try:
        return _parse(model, reply)
    except LichessError:
        return None
