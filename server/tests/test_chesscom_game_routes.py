import sqlite3
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from tests.fakes import FakeChesscom, make_game


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/chesscom/games/summary"),
        ("GET", "/api/chesscom/games/pending-months"),
        ("POST", "/api/chesscom/games/2024/3"),
    ],
)
def test_game_routes_need_a_connected_account(
    api_client: TestClient, method: str, path: str
) -> None:
    response = api_client.request(method, path)

    assert response.status_code == 409
    assert "Settings" in response.json()["detail"]


def test_import_all_months_then_resync_only_the_current_one(
    api_client: TestClient, fake_chesscom: FakeChesscom
) -> None:
    now = datetime.now(UTC)
    fake_chesscom.add_player("me_player")
    fake_chesscom.add_games("me_player", 2024, 1, [make_game("g1", "me_player", "a")])
    fake_chesscom.add_games(
        "me_player",
        2024,
        2,
        [make_game("g2", "b", "me_player"), make_game("g3", "me_player", "c")],
    )
    fake_chesscom.add_games(
        "me_player", now.year, now.month, [make_game("g4", "me_player", "d")]
    )
    api_client.put("/api/chesscom/account", json={"username": "me_player"})

    pending = api_client.get("/api/chesscom/games/pending-months").json()
    imports = [
        api_client.post(f"/api/chesscom/games/{month['year']}/{month['month']}").json()
        for month in pending
    ]
    pending_after = api_client.get("/api/chesscom/games/pending-months").json()
    summary = api_client.get("/api/chesscom/games/summary").json()

    current = {"year": now.year, "month": now.month}
    assert pending == [current, {"year": 2024, "month": 2}, {"year": 2024, "month": 1}]
    assert [result["games_added"] for result in imports] == [1, 2, 1]
    # Past months were fetched after they ended, so only this month comes back.
    assert pending_after == [current]
    assert summary["total"] == 4


def test_import_month_rejects_a_month_that_does_not_exist(
    api_client: TestClient, fake_chesscom: FakeChesscom
) -> None:
    fake_chesscom.add_player("me_player")
    api_client.put("/api/chesscom/account", json={"username": "me_player"})

    response = api_client.post("/api/chesscom/games/2024/13")

    assert response.status_code == 422


def test_connecting_another_account_removes_the_old_games(
    api_client: TestClient, fake_chesscom: FakeChesscom, connection: sqlite3.Connection
) -> None:
    fake_chesscom.add_player("me_player")
    fake_chesscom.add_player("someone_else")
    fake_chesscom.add_games("me_player", 2024, 1, [make_game("g1", "me_player", "a")])
    api_client.put("/api/chesscom/account", json={"username": "me_player"})
    api_client.post("/api/chesscom/games/2024/1")

    api_client.put("/api/chesscom/account", json={"username": "someone_else"})

    (games_left,) = connection.execute("SELECT COUNT(*) FROM chesscom_game").fetchone()
    (months_left,) = connection.execute(
        "SELECT COUNT(*) FROM chesscom_archive"
    ).fetchone()
    assert (games_left, months_left) == (0, 0)
