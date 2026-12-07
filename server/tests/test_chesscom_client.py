import httpx2
import pytest

from chess_trainer.chesscom import client
from tests.fakes import FakeChesscom, make_profile, make_stats


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    sleeps: list[float] = []
    monkeypatch.setattr("time.sleep", sleeps.append)
    return sleeps


def test_normalize_username_trims_and_lowercases() -> None:
    assert client.normalize_username("  Example_Player ") == "example_player"


@pytest.mark.parametrize("raw", ["", "   ", "../stats", "two words", "a/b"])
def test_normalize_username_rejects_what_cannot_be_a_username(raw: str) -> None:
    with pytest.raises(ValueError):
        client.normalize_username(raw)


def test_fetch_account_reads_profile_and_ratings(fake_chesscom: FakeChesscom) -> None:
    fake_chesscom.add_player("example_player")

    account = client.fetch_account("example_player", fake_chesscom.client())

    assert account.username == "example_player"
    assert account.name == "Example Player"
    assert account.country_code == "IN"
    assert account.joined_at == 1600000000
    assert account.puzzle_rating_highest == 1890
    assert account.puzzle_rating_lowest == 400
    # Rapid comes first. Bullet is missing because the player has no bullet games.
    assert [rating.time_class for rating in account.ratings] == [
        "rapid",
        "blitz",
        "daily",
    ]
    rapid = account.ratings[0]
    assert (rapid.rating, rapid.rating_deviation, rapid.best_rating) == (1432, 45, 1501)
    assert (rapid.wins, rapid.losses, rapid.draws) == (120, 110, 12)
    blitz = account.ratings[1]
    assert (blitz.best_rating, blitz.best_rating_at) == (None, None)


def test_fetch_account_names_itself_and_asks_one_thing_at_a_time(
    fake_chesscom: FakeChesscom,
) -> None:
    fake_chesscom.add_player("example_player")

    client.fetch_account("example_player", fake_chesscom.client())

    assert [request.url.path for request in fake_chesscom.requests] == [
        "/pub/player/example_player",
        "/pub/player/example_player/stats",
    ]
    assert fake_chesscom.requests[0].headers["User-Agent"] == client.USER_AGENT


def test_unknown_player_raises_not_found(fake_chesscom: FakeChesscom) -> None:
    with pytest.raises(client.PlayerNotFoundError):
        client.fetch_account("nobody_here", fake_chesscom.client())


def queued_client(responses: list[httpx2.Response]) -> httpx2.Client:
    """A client whose requests get the given responses, in order."""
    return client.make_client(
        transport=httpx2.MockTransport(lambda request: responses.pop(0))
    )


def test_rate_limit_waits_and_retries(no_waiting: list[float]) -> None:
    responses = [
        httpx2.Response(429, headers={"Retry-After": "3"}),
        httpx2.Response(429),
        httpx2.Response(200, json=make_profile("example_player")),
        httpx2.Response(200, json=make_stats()),
    ]

    account = client.fetch_account("example_player", queued_client(responses))

    assert account.username == "example_player"
    # Retry-After when Chess.com sends it, otherwise 1, 2, 4 seconds.
    assert no_waiting == [3.0, 2.0]


def test_rate_limit_gives_up_after_the_last_retry(no_waiting: list[float]) -> None:
    responses = [httpx2.Response(429) for _ in range(client.MAX_RETRIES + 1)]

    with pytest.raises(client.ChesscomError, match="limiting"):
        client.fetch_account("example_player", queued_client(responses))
    assert no_waiting == [1.0, 2.0, 4.0]


def test_retry_after_is_capped() -> None:
    response = httpx2.Response(429, headers={"Retry-After": "3600"})

    assert client._retry_delay(response, attempt=0) == client.MAX_RETRY_SECONDS


def test_network_failure_raises_a_chesscom_error() -> None:
    def refuse(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("no network", request=request)

    http_client = client.make_client(transport=httpx2.MockTransport(refuse))

    with pytest.raises(client.ChesscomError, match="internet"):
        client.fetch_account("example_player", http_client)


def test_a_reply_that_is_not_json_raises_a_chesscom_error() -> None:
    responses = [httpx2.Response(200, text="<html>Down for maintenance</html>")]

    with pytest.raises(client.ChesscomError, match="isn't JSON"):
        client.fetch_account("example_player", queued_client(responses))


def test_unexpected_json_raises_a_chesscom_error() -> None:
    profile_without_join_date = make_profile("example_player")
    del profile_without_join_date["joined"]
    responses = [
        httpx2.Response(200, json=profile_without_join_date),
        httpx2.Response(200, json=make_stats()),
    ]

    with pytest.raises(client.ChesscomError, match="shape"):
        client.fetch_account("example_player", queued_client(responses))
