import sqlite3

from fastapi.testclient import TestClient

from tests.fakes import FakeChesscom


def profile_count(connection: sqlite3.Connection) -> int:
    (count,) = connection.execute("SELECT COUNT(*) FROM chesscom_profile").fetchone()
    return int(count)


def test_no_account_before_connecting(api_client: TestClient) -> None:
    response = api_client.get("/api/chesscom/account")

    assert response.status_code == 200
    assert response.json() is None


def test_connect_saves_the_account(
    api_client: TestClient, fake_chesscom: FakeChesscom
) -> None:
    fake_chesscom.add_player("example_player")

    connected = api_client.put(
        "/api/chesscom/account", json={"username": " Example_Player "}
    )
    loaded = api_client.get("/api/chesscom/account")

    assert connected.status_code == 200
    assert connected.json()["username"] == "example_player"
    assert loaded.json() == connected.json()
    assert [rating["time_class"] for rating in loaded.json()["ratings"]] == [
        "rapid",
        "blitz",
        "daily",
    ]


def test_unknown_player_is_not_saved(
    api_client: TestClient, connection: sqlite3.Connection
) -> None:
    response = api_client.put("/api/chesscom/account", json={"username": "nobody"})

    assert response.status_code == 404
    assert "username" in response.json()["detail"]
    assert profile_count(connection) == 0


def test_invalid_username_is_rejected_before_calling_chesscom(
    api_client: TestClient, fake_chesscom: FakeChesscom
) -> None:
    response = api_client.put("/api/chesscom/account", json={"username": "../x"})

    assert response.status_code == 400
    assert fake_chesscom.requests == []


def test_connecting_another_player_replaces_the_first(
    api_client: TestClient, fake_chesscom: FakeChesscom, connection: sqlite3.Connection
) -> None:
    fake_chesscom.add_player("first_player")
    fake_chesscom.add_player("second_player")

    api_client.put("/api/chesscom/account", json={"username": "first_player"})
    api_client.put("/api/chesscom/account", json={"username": "second_player"})

    assert api_client.get("/api/chesscom/account").json()["username"] == "second_player"
    assert profile_count(connection) == 1
    (orphans,) = connection.execute(
        "SELECT COUNT(*) FROM chesscom_rating WHERE username = 'first_player'"
    ).fetchone()
    assert orphans == 0


def test_reconnecting_the_same_player_refreshes_the_ratings(
    api_client: TestClient, fake_chesscom: FakeChesscom, connection: sqlite3.Connection
) -> None:
    fake_chesscom.add_player("example_player", rapid_rating=1432)
    api_client.put("/api/chesscom/account", json={"username": "example_player"})

    fake_chesscom.add_player("example_player", rapid_rating=1460)
    api_client.put("/api/chesscom/account", json={"username": "example_player"})

    ratings = api_client.get("/api/chesscom/account").json()["ratings"]
    assert ratings[0] == {**ratings[0], "time_class": "rapid", "rating": 1460}
    assert profile_count(connection) == 1
