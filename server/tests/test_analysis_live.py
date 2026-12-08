import asyncio
import shutil
from collections.abc import Iterator
from typing import Any

import chess
import chess.engine
import pytest
from fastapi.testclient import TestClient
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from chess_trainer import engines
from chess_trainer.analysis.live import (
    AnalyseRequest,
    LiveSettings,
    PositionError,
    line_from_info,
    position_from_request,
)
from chess_trainer.analysis.routes import get_engine_opener, get_live_settings
from chess_trainer.main import app

# Positions checked with python-chess.
START = chess.STARTING_FEN
WHITE_MATES_IN_ONE = "6k1/5ppp/8/8/8/8/5PPP/3R2K1 w - - 0 1"
BLACK_IS_MATED = "rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3"
STALEMATE = "7k/5Q2/6K1/8/8/8/8/8 b - - 0 1"
ONE_LEGAL_MOVE = "7k/8/5K2/8/8/8/8/6R1 b - - 0 1"
OPPOSITE_CHECK = "4k3/4R3/8/8/8/8/8/4K3 w - - 0 1"

needs_stockfish = pytest.mark.skipif(
    shutil.which("stockfish") is None, reason="Stockfish is not installed"
)

Message = dict[str, Any]


def use_settings(max_depth: int, max_seconds: float = 10) -> None:
    settings = LiveSettings(
        threads=1, hash_mb=16, max_depth=max_depth, max_seconds=max_seconds
    )
    app.dependency_overrides[get_live_settings] = lambda: settings


@pytest.fixture
def live(api_client: TestClient) -> Iterator[WebSocketTestSession]:
    use_settings(max_depth=8)
    with api_client.websocket_connect("/api/analysis/live") as websocket:
        yield websocket


def analyse(
    websocket: WebSocketTestSession, request_id: int, fen: str, moves: list[str]
) -> None:
    websocket.send_json(
        {"type": "analyse", "id": request_id, "fen": fen, "moves": moves}
    )


def receive_until_done(
    websocket: WebSocketTestSession, request_id: int
) -> list[Message]:
    messages: list[Message] = []
    while True:
        message: Message = websocket.receive_json()
        messages.append(message)
        if message["id"] == request_id and (
            message["type"] == "error" or message["done"]
        ):
            return messages


def test_position_includes_the_moves() -> None:
    board = position_from_request(
        AnalyseRequest(type="analyse", id=1, fen=START, moves=["e2e4", "e7e5"])
    )

    assert board.fen() == (
        "rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2"
    )
    assert len(board.move_stack) == 2


@pytest.mark.parametrize(
    ("fen", "moves", "message"),
    [
        ("not a fen", [], "That FEN isn't valid."),
        (OPPOSITE_CHECK, [], "That position can't arise in a game."),
        (START, ["e2e5"], "e2e5 isn't legal in that position."),
        (START, ["hello"], "hello isn't a move."),
    ],
)
def test_bad_position_is_refused(fen: str, moves: list[str], message: str) -> None:
    request = AnalyseRequest(type="analyse", id=1, fen=fen, moves=moves)

    with pytest.raises(PositionError, match=message):
        position_from_request(request)


def test_line_score_is_from_whites_side() -> None:
    board = chess.Board()
    board.push_san("e4")
    info: chess.engine.InfoDict = {
        "multipv": 2,
        "depth": 12,
        "score": chess.engine.PovScore(chess.engine.Cp(-40), chess.BLACK),
        "pv": [chess.Move.from_uci("e7e5"), chess.Move.from_uci("g1f3")],
    }

    line = line_from_info(board, info)

    assert line is not None
    assert (line.rank, line.depth) == (2, 12)
    assert (line.score.centipawns, line.score.mate) == (40, None)
    assert [move.san for move in line.moves] == ["e5", "Nf3"]


def test_line_with_mate_has_no_centipawns() -> None:
    info: chess.engine.InfoDict = {
        "score": chess.engine.PovScore(chess.engine.Mate(1), chess.WHITE),
        "pv": [chess.Move.from_uci("d1d8")],
    }

    line = line_from_info(chess.Board(WHITE_MATES_IN_ONE), info)

    assert line is not None
    assert (line.score.centipawns, line.score.mate) == (None, 1)
    assert [move.san for move in line.moves] == ["Rd8#"]


def test_line_stops_at_an_illegal_move() -> None:
    info: chess.engine.InfoDict = {
        "score": chess.engine.PovScore(chess.engine.Cp(20), chess.WHITE),
        "pv": [chess.Move.from_uci("e2e4"), chess.Move.from_uci("e2e4")],
    }

    line = line_from_info(chess.Board(), info)

    assert line is not None
    assert [move.uci for move in line.moves] == ["e2e4"]


def test_bound_scores_are_skipped() -> None:
    info: chess.engine.InfoDict = {
        "score": chess.engine.PovScore(chess.engine.Cp(20), chess.WHITE),
        "pv": [chess.Move.from_uci("e2e4")],
        # python-chess sets this key, though its InfoDict type leaves it out.
        "lowerbound": True,  # type: ignore[typeddict-unknown-key]
    }

    assert line_from_info(chess.Board(), info) is None


def test_missing_stockfish_is_explained(api_client: TestClient) -> None:
    async def no_stockfish() -> chess.engine.UciProtocol:
        raise engines.EngineNotFoundError("Install it with: brew install stockfish")

    app.dependency_overrides[get_engine_opener] = lambda: no_stockfish

    with api_client.websocket_connect("/api/analysis/live") as websocket:
        message = websocket.receive_json()
        with pytest.raises(WebSocketDisconnect):
            websocket.receive_json()

    assert message == {
        "type": "error",
        "id": None,
        "detail": "Install it with: brew install stockfish",
    }


def test_async_open_names_the_install_command(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("shutil.which", lambda name: None)

    with pytest.raises(engines.EngineNotFoundError, match="brew install stockfish"):
        asyncio.run(engines.open_stockfish_async())


@needs_stockfish
def test_start_position_streams_three_lines(live: WebSocketTestSession) -> None:
    analyse(live, 1, START, [])

    messages = receive_until_done(live, 1)

    assert all(message["id"] == 1 for message in messages)
    depths = [message["depth"] for message in messages]
    assert depths == sorted(depths)
    final = messages[-1]
    assert final["done"] is True
    assert final["depth"] == 8
    assert [line["rank"] for line in final["lines"]] == [1, 2, 3]
    board = chess.Board()
    for line in final["lines"]:
        first = line["moves"][0]
        move = chess.Move.from_uci(first["uci"])
        assert board.is_legal(move)
        assert board.san(move) == first["san"]


@needs_stockfish
def test_mate_in_one_is_found(live: WebSocketTestSession) -> None:
    analyse(live, 1, WHITE_MATES_IN_ONE, [])

    best = receive_until_done(live, 1)[-1]["lines"][0]

    assert best["score"] == {"centipawns": None, "mate": 1}
    board = chess.Board(WHITE_MATES_IN_ONE)
    board.push_uci(best["moves"][0]["uci"])
    assert board.is_checkmate()


@needs_stockfish
def test_moves_are_played_before_analysing(live: WebSocketTestSession) -> None:
    analyse(live, 1, START, ["f2f3", "e7e5", "g2g4"])

    best = receive_until_done(live, 1)[-1]["lines"][0]

    # Black mates, so the score from White's side is negative.
    assert best["score"] == {"centipawns": None, "mate": -1}
    assert best["moves"][0]["san"] == "Qh4#"


@needs_stockfish
@pytest.mark.parametrize("fen", [BLACK_IS_MATED, STALEMATE])
def test_finished_game_has_no_lines(live: WebSocketTestSession, fen: str) -> None:
    analyse(live, 1, fen, [])

    assert receive_until_done(live, 1) == [
        {"type": "analysis", "id": 1, "depth": 0, "lines": [], "done": True}
    ]


@needs_stockfish
def test_fewer_lines_when_fewer_moves(live: WebSocketTestSession) -> None:
    analyse(live, 1, ONE_LEGAL_MOVE, [])

    final = receive_until_done(live, 1)[-1]

    assert [line["moves"][0]["san"] for line in final["lines"]] == ["Kh7"]


@needs_stockfish
def test_bad_request_leaves_the_connection_working(
    live: WebSocketTestSession,
) -> None:
    analyse(live, 1, START, ["e2e5"])
    live.send_text("not json")

    assert live.receive_json() == {
        "type": "error",
        "id": 1,
        "detail": "e2e5 isn't legal in that position.",
    }
    assert live.receive_json() == {
        "type": "error",
        "id": None,
        "detail": "The server didn't understand that.",
    }
    analyse(live, 2, START, [])
    assert receive_until_done(live, 2)[-1]["done"] is True


@needs_stockfish
def test_new_position_replaces_the_running_analysis(
    api_client: TestClient,
) -> None:
    # Deep enough that the first analysis is still running when the next starts.
    use_settings(max_depth=60, max_seconds=30)
    with api_client.websocket_connect("/api/analysis/live") as websocket:
        analyse(websocket, 1, START, [])
        assert websocket.receive_json()["id"] == 1
        analyse(websocket, 2, BLACK_IS_MATED, [])

        messages = receive_until_done(websocket, 2)

    ids = [message["id"] for message in messages]
    assert ids[-1] == 2
    assert 2 not in ids[:-1]
    assert not any(message["done"] for message in messages if message["id"] == 1)


@needs_stockfish
def test_stop_ends_the_analysis(api_client: TestClient) -> None:
    use_settings(max_depth=60, max_seconds=30)
    with api_client.websocket_connect("/api/analysis/live") as websocket:
        analyse(websocket, 1, START, [])
        assert websocket.receive_json()["id"] == 1
        websocket.send_json({"type": "stop"})
        analyse(websocket, 2, STALEMATE, [])

        messages = receive_until_done(websocket, 2)

    assert not any(message["done"] for message in messages if message["id"] == 1)
