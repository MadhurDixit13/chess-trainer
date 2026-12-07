import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from chess_trainer import db
from chess_trainer.chesscom.routes import get_http_client
from chess_trainer.main import app
from tests.fakes import FakeChesscom


@pytest.fixture
def connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    test_connection = db.connect(tmp_path / "test.db")
    db.migrate(test_connection)
    yield test_connection
    test_connection.close()


@pytest.fixture
def fake_chesscom() -> FakeChesscom:
    return FakeChesscom()


@pytest.fixture
def api_client(
    connection: sqlite3.Connection, fake_chesscom: FakeChesscom
) -> Iterator[TestClient]:
    app.dependency_overrides[db.get_connection] = lambda: connection
    app.dependency_overrides[get_http_client] = fake_chesscom.client
    # Not used as a context manager, so startup never touches the real database.
    yield TestClient(app)
    app.dependency_overrides.clear()
