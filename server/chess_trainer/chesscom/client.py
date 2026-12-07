"""Client for Chess.com's free Published-Data API (PubAPI). No login needed."""

import re
import time

import httpx2
from pydantic import BaseModel, Field, ValidationError

BASE_URL = "https://api.chess.com/pub"
# Chess.com asks API clients to name themselves in the User-Agent.
USER_AGENT = "chess-trainer/0.1"
MAX_RETRIES = 3
MAX_RETRY_SECONDS = 30.0
# Rapid first: it's the rating this app trains for.
TIME_CLASSES = ("rapid", "blitz", "bullet", "daily")
USERNAME_PATTERN = re.compile(r"[a-z0-9_-]{1,50}")


class ChesscomError(Exception):
    pass


class PlayerNotFoundError(ChesscomError):
    pass


class Rating(BaseModel):
    time_class: str
    rating: int
    rating_deviation: int | None
    best_rating: int | None
    best_rating_at: int | None
    wins: int
    losses: int
    draws: int


class ChesscomAccount(BaseModel):
    username: str
    name: str | None
    avatar_url: str | None
    country_code: str | None
    joined_at: int
    puzzle_rating_highest: int | None
    puzzle_rating_lowest: int | None
    fetched_at: int
    ratings: list[Rating]


# The shapes below mirror Chess.com's JSON, keeping only the fields we read.


class _CurrentRating(BaseModel):
    rating: int
    rd: int | None = None


class _DatedRating(BaseModel):
    rating: int
    date: int


class _Record(BaseModel):
    win: int = 0
    loss: int = 0
    draw: int = 0


class _TimeClassStats(BaseModel):
    last: _CurrentRating
    best: _DatedRating | None = None
    record: _Record = Field(default_factory=_Record)


class _Tactics(BaseModel):
    highest: _DatedRating | None = None
    lowest: _DatedRating | None = None


class _Stats(BaseModel):
    chess_rapid: _TimeClassStats | None = None
    chess_blitz: _TimeClassStats | None = None
    chess_bullet: _TimeClassStats | None = None
    chess_daily: _TimeClassStats | None = None
    tactics: _Tactics | None = None


class _Profile(BaseModel):
    username: str
    name: str | None = None
    avatar: str | None = None
    # A link such as https://api.chess.com/pub/country/US.
    country: str | None = None
    joined: int


def normalize_username(raw: str) -> str:
    username = raw.strip().lower()
    if not USERNAME_PATTERN.fullmatch(username):
        raise ValueError(
            "A Chess.com username has only letters, numbers, hyphens and underscores."
        )
    return username


def make_client(transport: httpx2.BaseTransport | None = None) -> httpx2.Client:
    return httpx2.Client(
        base_url=BASE_URL,
        headers={"User-Agent": USER_AGENT},
        timeout=10.0,
        transport=transport,
    )


def fetch_account(username: str, client: httpx2.Client) -> ChesscomAccount:
    """Fetch a player's profile and ratings. The username must be normalized."""
    # One request at a time: Chess.com rate-limits parallel requests.
    profile_json = get_json(client, f"/player/{username}")
    stats_json = get_json(client, f"/player/{username}/stats")
    try:
        profile = _Profile.model_validate(profile_json)
        stats = _Stats.model_validate(stats_json)
    except ValidationError as error:
        raise ChesscomError(
            "Chess.com sent data in a shape we don't expect."
        ) from error
    return _build_account(profile, stats, fetched_at=int(time.time()))


def get_json(client: httpx2.Client, path: str) -> object:
    for attempt in range(MAX_RETRIES + 1):
        try:
            response = client.get(path)
        except httpx2.RequestError as error:
            raise ChesscomError(
                "Couldn't reach Chess.com. Check your internet connection."
            ) from error
        if response.status_code == 429 and attempt < MAX_RETRIES:
            time.sleep(_retry_delay(response, attempt))
            continue
        if response.status_code == 404:
            raise PlayerNotFoundError("No Chess.com player has that username.")
        if response.status_code == 429:
            raise ChesscomError(
                "Chess.com is limiting requests. Try again in a minute."
            )
        if response.status_code != 200:
            raise ChesscomError(f"Chess.com answered with HTTP {response.status_code}.")
        try:
            return response.json()
        except ValueError as error:
            raise ChesscomError("Chess.com sent a reply that isn't JSON.") from error
    raise AssertionError("The loop always returns or raises.")


def _retry_delay(response: httpx2.Response, attempt: int) -> float:
    retry_after = response.headers.get("Retry-After", "")
    seconds = float(retry_after) if retry_after.isdigit() else 2.0**attempt
    return min(seconds, MAX_RETRY_SECONDS)


def _build_account(
    profile: _Profile, stats: _Stats, fetched_at: int
) -> ChesscomAccount:
    ratings = []
    for time_class in TIME_CLASSES:
        entry: _TimeClassStats | None = getattr(stats, f"chess_{time_class}")
        if entry is None:
            continue
        ratings.append(
            Rating(
                time_class=time_class,
                rating=entry.last.rating,
                rating_deviation=entry.last.rd,
                best_rating=entry.best.rating if entry.best else None,
                best_rating_at=entry.best.date if entry.best else None,
                wins=entry.record.win,
                losses=entry.record.loss,
                draws=entry.record.draw,
            )
        )
    tactics = stats.tactics or _Tactics()
    return ChesscomAccount(
        username=profile.username,
        name=profile.name,
        avatar_url=profile.avatar,
        country_code=profile.country.rsplit("/", 1)[-1] if profile.country else None,
        joined_at=profile.joined,
        puzzle_rating_highest=tactics.highest.rating if tactics.highest else None,
        puzzle_rating_lowest=tactics.lowest.rating if tactics.lowest else None,
        fetched_at=fetched_at,
        ratings=ratings,
    )
