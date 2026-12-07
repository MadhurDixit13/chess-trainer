import sqlite3
from collections.abc import Iterator
from pathlib import Path

import chess
import pytest

from chess_trainer.lichess.cache import connect_cache
from chess_trainer.lichess.client import (
    EXPLORER_MAX_AGE_SECONDS,
    PAUSE_SECONDS,
    TOKEN_URL,
    LichessClient,
    LichessError,
)
from chess_trainer.openings.build import position_key
from tests.fakes import FakeLichess

# A king and pawn ending from Lichess's API docs.
ENDING_FEN = "4k3/6KP/8/8/8/8/7p/8 w - - 0 1"


class FakeClock:
    def __init__(self) -> None:
        self.now = 1_800_000_000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def cache_connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect_cache(tmp_path / "lichess_cache.db")
    yield connection
    connection.close()


@pytest.fixture
def fake_lichess() -> FakeLichess:
    return FakeLichess()


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def lichess(
    fake_lichess: FakeLichess, cache_connection: sqlite3.Connection, clock: FakeClock
) -> LichessClient:
    return LichessClient(fake_lichess.client(), cache_connection, "test-token", clock)


def test_explorer_sends_the_token_and_the_question(
    lichess: LichessClient, fake_lichess: FakeLichess
) -> None:
    board = chess.Board()

    position = lichess.explorer(board)

    (request,) = fake_lichess.requests
    assert request.headers["Authorization"] == "Bearer test-token"
    assert dict(request.url.params) == {
        "fen": position_key(board),
        "ratings": "1400,1600,1800",
        "speeds": "blitz,rapid",
        "topGames": "0",
        "recentGames": "0",
    }
    assert [move.san for move in position.moves] == ["e4", "d4"]
    assert position.moves[0].average_rating == 1650
    assert position.fetched_at == 1_800_000_000


def test_the_same_question_in_another_order_is_answered_from_the_cache(
    lichess: LichessClient, fake_lichess: FakeLichess
) -> None:
    first = lichess.explorer(chess.Board(), (1400, 1600), ("blitz", "rapid"))

    second = lichess.explorer(chess.Board(), (1600, 1400), ("rapid", "blitz"))

    assert len(fake_lichess.requests) == 1
    assert second == first


def test_explorer_asks_again_once_the_saved_answer_is_old(
    lichess: LichessClient, fake_lichess: FakeLichess, clock: FakeClock
) -> None:
    lichess.explorer(chess.Board())
    clock.now += EXPLORER_MAX_AGE_SECONDS + 1

    position = lichess.explorer(chess.Board())

    assert len(fake_lichess.requests) == 2
    assert position.fetched_at == int(clock.now)


def test_an_old_answer_is_used_while_lichess_is_unreachable(
    lichess: LichessClient, fake_lichess: FakeLichess, clock: FakeClock
) -> None:
    lichess.explorer(chess.Board())
    clock.now += EXPLORER_MAX_AGE_SECONDS + 1
    fake_lichess.unreachable = True

    position = lichess.explorer(chess.Board())

    assert position.fetched_at == 1_800_000_000


def test_an_unreachable_lichess_with_nothing_saved_is_an_error(
    lichess: LichessClient, fake_lichess: FakeLichess
) -> None:
    fake_lichess.unreachable = True

    with pytest.raises(LichessError, match="Couldn't reach Lichess"):
        lichess.explorer(chess.Board())


def test_a_429_stops_all_requests_to_that_host_for_a_minute(
    lichess: LichessClient, fake_lichess: FakeLichess, clock: FakeClock
) -> None:
    fake_lichess.status_code = 429
    with pytest.raises(LichessError, match="slow down"):
        lichess.explorer(chess.Board())
    fake_lichess.status_code = 200
    clock.now += PAUSE_SECONDS - 1

    with pytest.raises(LichessError, match="Try again in 1 seconds"):
        lichess.explorer(chess.Board())
    assert len(fake_lichess.requests) == 1

    clock.now += 1
    lichess.explorer(chess.Board())
    assert len(fake_lichess.requests) == 2


def test_a_429_from_the_explorer_leaves_the_tablebase_alone(
    lichess: LichessClient, fake_lichess: FakeLichess
) -> None:
    fake_lichess.status_code = 429
    with pytest.raises(LichessError):
        lichess.explorer(chess.Board())
    fake_lichess.status_code = 200

    position = lichess.tablebase(chess.Board(ENDING_FEN))

    assert position.category == "win"


def test_explorer_without_a_token_says_how_to_get_one(
    fake_lichess: FakeLichess, cache_connection: sqlite3.Connection
) -> None:
    lichess = LichessClient(fake_lichess.client(), cache_connection, None)

    with pytest.raises(LichessError, match=TOKEN_URL):
        lichess.explorer(chess.Board())
    assert fake_lichess.requests == []


def test_a_token_lichess_turns_down_is_an_error(
    fake_lichess: FakeLichess, cache_connection: sqlite3.Connection
) -> None:
    fake_lichess.status_code = 401
    lichess = LichessClient(fake_lichess.client(), cache_connection, "revoked")

    with pytest.raises(LichessError, match="turned down the token"):
        lichess.explorer(chess.Board())


def test_a_reply_in_an_unexpected_shape_is_an_error_and_is_not_saved(
    lichess: LichessClient, fake_lichess: FakeLichess
) -> None:
    fake_lichess.replies["explorer.lichess.org"] = ["not", "an", "object"]
    with pytest.raises(LichessError, match="shape"):
        lichess.explorer(chess.Board())

    with pytest.raises(LichessError, match="shape"):
        lichess.explorer(chess.Board())
    assert len(fake_lichess.requests) == 2


def test_tablebase_needs_no_token_and_lists_the_best_move_first(
    fake_lichess: FakeLichess, cache_connection: sqlite3.Connection
) -> None:
    lichess = LichessClient(fake_lichess.client(), cache_connection, None)

    position = lichess.tablebase(chess.Board(ENDING_FEN))

    (request,) = fake_lichess.requests
    assert "Authorization" not in request.headers
    assert (position.category, position.dtm) == ("win", 17)
    assert [(move.san, move.category) for move in position.moves] == [
        ("h8=Q+", "loss"),
        ("h8=B", "win"),
    ]


def test_tablebase_answers_are_kept_for_good_and_ignore_the_move_counters(
    lichess: LichessClient, fake_lichess: FakeLichess, clock: FakeClock
) -> None:
    lichess.tablebase(chess.Board(ENDING_FEN))
    clock.now += 10 * 365 * 24 * 60 * 60

    lichess.tablebase(chess.Board(ENDING_FEN.replace("0 1", "12 40")))

    assert len(fake_lichess.requests) == 1


@pytest.mark.parametrize(
    "board",
    [
        chess.Board(),
        # No kings.
        chess.Board("8/8/8/8/8/8/4P3/8 w - - 0 1"),
    ],
)
def test_tablebase_refuses_positions_it_does_not_cover(
    lichess: LichessClient, fake_lichess: FakeLichess, board: chess.Board
) -> None:
    with pytest.raises(ValueError):
        lichess.tablebase(board)
    assert fake_lichess.requests == []


@pytest.mark.parametrize(
    ("ratings", "speeds"),
    [((), ("rapid",)), ((1500,), ("rapid",)), ((1400,), ()), ((1400,), ("fast",))],
)
def test_explorer_refuses_rating_groups_or_speeds_lichess_does_not_have(
    lichess: LichessClient,
    fake_lichess: FakeLichess,
    ratings: tuple[int, ...],
    speeds: tuple[str, ...],
) -> None:
    with pytest.raises(ValueError):
        lichess.explorer(chess.Board(), ratings, speeds)
    assert fake_lichess.requests == []
