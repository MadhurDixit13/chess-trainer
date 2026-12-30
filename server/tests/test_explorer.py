import sqlite3
from collections.abc import Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

import chess
import chess.engine
import pytest
from chess.engine import Cp, Mate, PovScore
from fastapi.testclient import TestClient

from chess_trainer import engines
from chess_trainer.lichess.cache import connect_cache
from chess_trainer.lichess.client import LichessClient
from chess_trainer.main import app
from chess_trainer.repertoire.explorer_routes import get_lichess, get_move_scorer
from chess_trainer.repertoire.scoring import (
    MoveScorer,
    ScoringEngine,
    connect_scores,
    get_scores_connection,
    open_stockfish_for_scoring,
)
from tests.fakes import FakeLichess

Message = dict[str, Any]

# White can castle on either side.
CASTLING_FEN = "r3k2r/pppppppp/8/8/8/8/PPPPPPPP/R3K2R w KQkq - 0 1"


class FakeEngine:
    """Gives each move the score 10, 20 and so on for the side to move."""

    def __init__(self) -> None:
        self.searches: list[list[chess.Move]] = []
        self.failures: list[Exception] = []
        self.first_score: chess.engine.Score = Cp(10)
        self.skipped = 0
        self.closed = 0

    def configure(self, options: Mapping[str, int]) -> None:
        pass

    def analyse(
        self,
        board: chess.Board,
        limit: chess.engine.Limit,
        *,
        multipv: int,
        game: object = None,
        root_moves: Iterable[chess.Move] | None = None,
    ) -> list[chess.engine.InfoDict]:
        if self.failures:
            raise self.failures.pop(0)
        moves = list(root_moves or [])
        assert multipv == len(moves)
        self.searches.append(moves)
        lines: list[chess.engine.InfoDict] = [
            {
                "score": PovScore(
                    self.first_score if index == 0 else Cp(10 * (index + 1)),
                    board.turn,
                ),
                "pv": [move],
            }
            for index, move in enumerate(moves)
        ]
        return lines[self.skipped :]

    def quit(self) -> None:
        pass

    def close(self) -> None:
        self.closed += 1


@pytest.fixture
def fake_lichess() -> FakeLichess:
    return FakeLichess()


@pytest.fixture
def engine() -> FakeEngine:
    return FakeEngine()


@pytest.fixture
def scores_connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = connect_scores(tmp_path / "move_scores.db")
    yield connection
    connection.close()


@pytest.fixture
def client(
    api_client: TestClient,
    fake_lichess: FakeLichess,
    engine: FakeEngine,
    scores_connection: sqlite3.Connection,
    tmp_path: Path,
) -> Iterator[TestClient]:
    cache_connection = connect_cache(tmp_path / "lichess_cache.db")
    lichess = LichessClient(fake_lichess.client(), cache_connection, "test-token")
    scorer = MoveScorer(lambda: engine)
    app.dependency_overrides[get_lichess] = lambda: lichess
    app.dependency_overrides[get_scores_connection] = lambda: scores_connection
    app.dependency_overrides[get_move_scorer] = lambda: scorer
    yield api_client
    cache_connection.close()


def explorer_reply(*ucis: str) -> Message:
    return {
        "white": 5,
        "draws": 1,
        "black": 4,
        "opening": None,
        "moves": [
            {
                "uci": uci,
                "san": "?",
                "averageRating": 1600,
                "white": 5,
                "draws": 1,
                "black": 4,
            }
            for uci in ucis
        ],
    }


def get(client: TestClient, path: str, fen: str = chess.STARTING_FEN) -> Message:
    response = client.get(f"/api/explorer/{path}", params={"fen": fen})
    assert response.status_code == 200, response.text
    body: Message = response.json()
    return body


def test_moves_come_with_their_results(client: TestClient) -> None:
    played = get(client, "moves")

    assert (played["white"], played["draws"], played["black"]) == (1000, 100, 900)
    assert played["moves"][0] == {
        "uci": "e2e4",
        "san": "e4",
        "white": 520,
        "draws": 40,
        "black": 440,
    }


def test_castling_written_as_king_takes_rook_is_read(
    client: TestClient, fake_lichess: FakeLichess
) -> None:
    fake_lichess.replies["explorer.lichess.org"] = explorer_reply("e1h1", "e1c1")

    moves = get(client, "moves", CASTLING_FEN)["moves"]

    assert [(move["uci"], move["san"]) for move in moves] == [
        ("e1g1", "O-O"),
        ("e1c1", "O-O-O"),
    ]
    assert set(get(client, "scores", CASTLING_FEN)["scores"]) == {"e1g1", "e1c1"}


def test_a_move_that_isnt_legal_is_left_out(
    client: TestClient, fake_lichess: FakeLichess
) -> None:
    fake_lichess.replies["explorer.lichess.org"] = explorer_reply(
        "e2e5", "0000", "what", "e2e4"
    )

    assert [move["uci"] for move in get(client, "moves")["moves"]] == ["e2e4"]


def test_every_move_is_scored_in_one_search(
    client: TestClient, engine: FakeEngine, fake_lichess: FakeLichess
) -> None:
    get(client, "moves")

    scores = get(client, "scores")["scores"]

    assert scores == {
        "e2e4": {"centipawns": 10, "mate": None},
        "d2d4": {"centipawns": 20, "mate": None},
    }
    assert len(engine.searches) == 1
    # The scores used the moves already fetched.
    assert len(fake_lichess.requests) == 1


def test_scores_are_from_whites_side_when_black_moves(
    client: TestClient, engine: FakeEngine, fake_lichess: FakeLichess
) -> None:
    board = chess.Board()
    board.push_san("e4")
    fake_lichess.replies["explorer.lichess.org"] = explorer_reply("e7e5", "c7c5")
    engine.first_score = Mate(3)

    assert get(client, "scores", board.fen())["scores"] == {
        "e7e5": {"centipawns": None, "mate": -3},
        "c7c5": {"centipawns": -20, "mate": None},
    }


def test_a_scored_position_isnt_searched_again(
    client: TestClient, engine: FakeEngine
) -> None:
    first = get(client, "scores")

    # Other move counters, but the same position.
    again = get(client, "scores", chess.STARTING_FEN.replace("0 1", "4 9"))

    assert again == first
    assert len(engine.searches) == 1


def test_a_changed_list_of_moves_is_searched_again(
    scores_connection: sqlite3.Connection, engine: FakeEngine
) -> None:
    scorer = MoveScorer(lambda: engine)
    board = chess.Board()
    e4, d4, c4 = (board.parse_san(san) for san in ("e4", "d4", "c4"))

    scorer.scores(scores_connection, board, [e4, d4])
    scorer.scores(scores_connection, board, [d4, e4])
    scorer.scores(scores_connection, board, [e4, d4, c4])

    assert engine.searches == [[e4, d4], [e4, d4, c4]]


def test_a_position_nobody_reached_needs_no_stockfish(
    client: TestClient, engine: FakeEngine, fake_lichess: FakeLichess
) -> None:
    fake_lichess.replies["explorer.lichess.org"] = explorer_reply()

    assert get(client, "moves")["moves"] == []
    assert get(client, "scores")["scores"] == {}
    assert engine.searches == []


def test_stockfish_is_restarted_once_when_it_dies(
    client: TestClient, engine: FakeEngine
) -> None:
    engine.failures = [chess.engine.EngineTerminatedError("died")]

    assert len(get(client, "scores")["scores"]) == 2
    assert engine.closed == 1


def test_partial_scores_are_an_error_and_not_saved(
    client: TestClient, engine: FakeEngine
) -> None:
    engine.skipped = 1

    response = client.get("/api/explorer/scores", params={"fen": chess.STARTING_FEN})

    assert response.status_code == 503
    assert response.json()["detail"] == "Stockfish stopped unexpectedly. Try again."
    engine.skipped = 0
    assert len(get(client, "scores")["scores"]) == 2


def test_missing_stockfish_is_explained(client: TestClient) -> None:
    def missing() -> ScoringEngine:
        raise engines.EngineNotFoundError("Stockfish isn't installed.")

    app.dependency_overrides[get_move_scorer] = lambda: MoveScorer(missing)

    response = client.get("/api/explorer/scores", params={"fen": chess.STARTING_FEN})

    assert response.status_code == 503
    assert response.json()["detail"] == "Stockfish isn't installed."


@pytest.mark.parametrize("path", ["moves", "scores"])
def test_lichess_trouble_is_explained(
    client: TestClient, fake_lichess: FakeLichess, path: str
) -> None:
    fake_lichess.unreachable = True

    response = client.get(f"/api/explorer/{path}", params={"fen": chess.STARTING_FEN})

    assert response.status_code == 502
    assert "Couldn't reach Lichess" in response.json()["detail"]


@pytest.mark.parametrize("path", ["moves", "scores"])
@pytest.mark.parametrize("fen", ["hello", "8/8/8/8/8/8/8/8 w - - 0 1"])
def test_a_bad_position_is_refused(
    client: TestClient, fake_lichess: FakeLichess, path: str, fen: str
) -> None:
    response = client.get(f"/api/explorer/{path}", params={"fen": fen})

    assert response.status_code == 400
    assert fake_lichess.requests == []


def test_real_stockfish_scores_every_move(
    scores_connection: sqlite3.Connection,
) -> None:
    scorer = MoveScorer(open_stockfish_for_scoring, nodes=20_000)
    # Black to move, and Qh4 is mate.
    board = chess.Board()
    for san in ("f3", "e5", "g4"):
        board.push_san(san)
    moves = [board.parse_san(san) for san in ("Qh4#", "d5", "a6")]
    try:
        scores = scorer.scores(scores_connection, board, moves)
    finally:
        scorer.close()

    assert set(scores) == {"d8h4", "d7d5", "a7a6"}
    assert scores["d8h4"].mate == -1
