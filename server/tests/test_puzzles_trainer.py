import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import chess
import pytest
from fastapi.testclient import TestClient

from chess_trainer import engines
from chess_trainer.main import app
from chess_trainer.puzzles import store
from chess_trainer.puzzles.build import Puzzle, build_puzzle_database
from chess_trainer.puzzles.calculation import Evaluation
from chess_trainer.puzzles.glicko import Rating
from chess_trainer.puzzles.routes import get_line_evaluator

Message = dict[str, Any]

# Real Lichess puzzles. Every line was checked with python-chess.
NEAR_1500 = [
    Puzzle(
        "0000D",
        "5rk1/1p3ppp/pq3b2/8/8/1P1Q1N2/P4PPP/3R2K1 w - - 2 27",
        "d3d6 f8d8 d6d8 f6d8",
        1460, 75, 96, 37953,
        "advantage endgame short",
        "https://lichess.org/game/F8M8OS71#53",
        "",
    ),
    Puzzle(
        "00AFG",
        "r4rk1/2q2ppp/p3bp2/2P2N1Q/Ppp5/8/1PP2PPP/R2R2K1 b - - 6 21",
        "c7c5 f5h6 g7h6 h5c5",
        1560, 75, 99, 2704,
        "advantage discoveredAttack middlegame short",
        "https://lichess.org/game/xpx24bwV/black#42",
        "",
    ),
    Puzzle(
        "00LOy",
        "5k2/1p3pp1/p3pb2/r7/2P2B2/1P6/1PR1K1PP/8 b - - 0 33",
        "f6e5 b3b4 a5a1 f4e5",
        1503, 76, 94, 12533,
        "crushing endgame short",
        "https://lichess.org/game/dq3UiVvj/black#66",
        "",
    ),
    Puzzle(
        "00QnO",
        "1k1r1r2/pp4p1/6q1/2Qp4/5bP1/2P4p/PPN3NP/R4R1K w - - 0 30",
        "g2f4 g6e4 h1g1 f8f4",
        1538, 77, 92, 3230,
        "crushing fork intermezzo middlegame short",
        "https://lichess.org/game/9GENZopF#59",
        "",
    ),
]  # fmt: skip

FAR_ABOVE = Puzzle(
    "00008",
    "r6k/pp2r2p/4Rp1Q/3p4/8/1N1P2R1/PqP2bPP/7K b - - 0 24",
    "f2g3 e6e7 b2b1 b3c1 b1c1 h6c1",
    1866, 76, 95, 10675,
    "crushing hangingPiece long middlegame",
    "https://lichess.org/game/787zsVup/black#48",
    "",
)  # fmt: skip

PUZZLES = {puzzle.id: puzzle for puzzle in [*NEAR_1500, FAR_ABOVE]}


@pytest.fixture
def puzzles_connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    path = tmp_path / "puzzles.db"
    build_puzzle_database(path, PUZZLES.values())
    connection = sqlite3.connect(path, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    yield connection
    connection.close()


@pytest.fixture
def client(
    api_client: TestClient, puzzles_connection: sqlite3.Connection
) -> TestClient:
    app.dependency_overrides[store.get_puzzles_connection] = lambda: puzzles_connection
    return api_client


def rating(client: TestClient) -> Message:
    response: Message = client.get("/api/puzzles/rating").json()
    return response


def play(
    client: TestClient, puzzle_id: str, moves: list[str], mode: str = "rated"
) -> Message:
    response = client.post(
        f"/api/puzzles/{puzzle_id}/moves",
        json={"moves": moves, "milliseconds": 9000, "mode": mode},
    )
    assert response.status_code == 200, response.text
    verdict: Message = response.json()
    return verdict


def my_moves(puzzle_id: str) -> list[str]:
    """The solution's moves for my side."""
    return PUZZLES[puzzle_id].moves.split()[1::2]


def test_my_rating_starts_unsure_at_1500(client: TestClient) -> None:
    assert rating(client) == {
        "rating": 1500,
        "deviation": 350,
        "attempts": 0,
        "provisional": True,
    }


def test_the_next_puzzle_is_near_my_rating(client: TestClient) -> None:
    for _ in range(10):
        puzzle = client.get("/api/puzzles/next").json()

        assert puzzle["id"] in {near.id for near in NEAR_1500}

    loaded = client.get("/api/puzzles/next").json()
    assert set(loaded) == {"id", "fen", "first_move", "color", "moves_to_find"}


def test_the_next_puzzle_says_how_many_moves_to_find(client: TestClient) -> None:
    # Only 00008 is long, and it's far above my rating.
    puzzle = client.get("/api/puzzles/next", params={"themes": "long"}).json()

    assert puzzle["id"] == FAR_ABOVE.id
    assert puzzle["moves_to_find"] == 3


def test_the_first_move_is_the_opponents(
    client: TestClient,
    connection: sqlite3.Connection,
    puzzles_connection: sqlite3.Connection,
) -> None:
    # Only one puzzle is left near 1500.
    for puzzle in NEAR_1500[1:]:
        add_attempt(connection, puzzles_connection, puzzle.id)

    puzzle = client.get("/api/puzzles/next").json()

    assert puzzle["id"] == "0000D"
    assert puzzle["first_move"] == {"uci": "d3d6", "san": "Qd6"}
    assert puzzle["color"] == "black"


def add_attempt(
    connection: sqlite3.Connection,
    puzzles_connection: sqlite3.Connection,
    puzzle_id: str,
) -> None:
    """An attempt that leaves my rating at 1500."""
    puzzle = store.load_puzzle(puzzles_connection, puzzle_id)
    assert puzzle is not None
    store.save_attempt(
        connection,
        puzzle,
        solved=True,
        milliseconds=None,
        finished_at=0,
        rating=Rating(1500, 300, 0.06),
        mode="rated",
    )


def test_a_right_move_gets_a_reply_and_saves_nothing(client: TestClient) -> None:
    verdict = play(client, "0000D", ["f8d8"])

    assert verdict == {
        "status": "correct",
        "reply": {"uci": "d6d8", "san": "Qxd8+"},
        "solution": None,
        "puzzle": None,
        "rating": None,
    }
    assert rating(client)["attempts"] == 0


def test_solving_raises_my_rating(client: TestClient) -> None:
    verdict = play(client, "0000D", my_moves("0000D"))

    assert verdict["status"] == "solved"
    assert verdict["rating"]["before"] == 1500
    assert verdict["rating"]["after"] > 1500
    assert verdict["rating"]["rated"] is True
    assert [move["san"] for move in verdict["solution"]] == ["Rd8", "Qxd8+", "Bxd8"]
    assert verdict["puzzle"] == {
        "rating": 1460,
        "themes": ["advantage", "endgame", "short"],
        "game_url": "https://lichess.org/game/F8M8OS71#53",
    }
    now = rating(client)
    assert (now["rating"], now["attempts"]) == (verdict["rating"]["after"], 1)
    assert now["deviation"] < 350


def test_a_wrong_move_lowers_my_rating_and_shows_the_answer(
    client: TestClient,
) -> None:
    verdict = play(client, "0000D", ["b6c7"])

    assert verdict["status"] == "failed"
    assert verdict["rating"]["after"] < 1500
    assert verdict["solution"][0] == {"uci": "f8d8", "san": "Rd8"}


def test_only_the_first_try_counts(client: TestClient) -> None:
    first = play(client, "0000D", ["b6c7"])

    again = play(client, "0000D", my_moves("0000D"))

    assert again["status"] == "solved"
    assert again["rating"] == {
        "before": first["rating"]["after"],
        "after": first["rating"]["after"],
        "rated": False,
    }
    assert rating(client)["attempts"] == 1


def test_giving_up_counts_as_a_miss(client: TestClient) -> None:
    response = client.post("/api/puzzles/0000D/give-up", json={"milliseconds": 500})

    verdict = response.json()
    assert verdict["status"] == "failed"
    assert verdict["rating"]["after"] < 1500
    assert len(verdict["solution"]) == 3


def test_the_window_widens_once_nearby_puzzles_are_done(
    client: TestClient,
    connection: sqlite3.Connection,
    puzzles_connection: sqlite3.Connection,
) -> None:
    for puzzle in NEAR_1500:
        add_attempt(connection, puzzles_connection, puzzle.id)

    puzzle = client.get("/api/puzzles/next").json()

    assert puzzle["id"] == FAR_ABOVE.id


def test_no_puzzles_left_says_so(
    client: TestClient,
    connection: sqlite3.Connection,
    puzzles_connection: sqlite3.Connection,
) -> None:
    for puzzle_id in PUZZLES:
        add_attempt(connection, puzzles_connection, puzzle_id)

    response = client.get("/api/puzzles/next")

    assert response.status_code == 404
    assert response.json()["detail"] == "No new puzzles are left near your rating."


def test_themes_pick_only_puzzles_with_one_of_them(client: TestClient) -> None:
    for _ in range(10):
        puzzle = client.get(
            "/api/puzzles/next", params={"themes": ["fork", "discoveredAttack"]}
        ).json()

        # 00QnO has a fork and 00AFG a discovered attack.
        assert puzzle["id"] in {"00QnO", "00AFG"}


def test_a_rare_theme_widens_the_window(client: TestClient) -> None:
    puzzle = client.get("/api/puzzles/next", params={"themes": "hangingPiece"}).json()

    assert puzzle["id"] == FAR_ABOVE.id


def test_an_unknown_theme_is_refused(client: TestClient) -> None:
    response = client.get("/api/puzzles/next", params={"themes": ["fork", "nope"]})

    assert response.status_code == 400
    assert response.json()["detail"] == "No puzzle has the theme nope."


def test_no_puzzles_left_with_a_theme_says_so(
    client: TestClient,
    connection: sqlite3.Connection,
    puzzles_connection: sqlite3.Connection,
) -> None:
    add_attempt(connection, puzzles_connection, "00QnO")

    response = client.get("/api/puzzles/next", params={"themes": "fork"})

    assert response.status_code == 404
    assert response.json()["detail"] == (
        "No new puzzles with those themes are left near your rating."
    )


def test_practice_leaves_my_rating_alone(client: TestClient) -> None:
    solved = play(client, "0000D", my_moves("0000D"))

    practiced = play(client, "00AFG", my_moves("00AFG"), mode="themes")

    after_solving = solved["rating"]["after"]
    assert practiced["status"] == "solved"
    assert practiced["rating"] == {
        "before": after_solving,
        "after": after_solving,
        "rated": False,
    }
    now = rating(client)
    assert (now["rating"], now["attempts"]) == (after_solving, 1)


def test_a_practiced_puzzle_is_not_served_again(client: TestClient) -> None:
    for puzzle in NEAR_1500:
        given_up = client.post(
            f"/api/puzzles/{puzzle.id}/give-up", json={"mode": "themes"}
        ).json()
        assert given_up["rating"]["rated"] is False

    puzzle = client.get("/api/puzzles/next").json()

    assert puzzle["id"] == FAR_ABOVE.id
    assert rating(client)["rating"] == 1500


def saved_modes(connection: sqlite3.Connection) -> dict[str, str]:
    rows = connection.execute("SELECT puzzle_id, mode FROM puzzle_attempt")
    return {row["puzzle_id"]: row["mode"] for row in rows}


def test_each_attempt_keeps_its_mode(
    client: TestClient, connection: sqlite3.Connection
) -> None:
    play(client, "0000D", my_moves("0000D"))
    play(client, "00AFG", my_moves("00AFG"), mode="themes")
    client.post("/api/puzzles/00008/give-up", json={"mode": "calculation"})

    assert saved_modes(connection) == {
        "0000D": "rated",
        "00AFG": "themes",
        "00008": "calculation",
    }


def no_stockfish(board: chess.Board) -> Evaluation:
    raise AssertionError("A line that follows Lichess's needs no Stockfish.")


def check_line(client: TestClient, puzzle_id: str, line: list[str]) -> Message:
    app.dependency_overrides[get_line_evaluator] = lambda: no_stockfish
    response = client.post(
        f"/api/puzzles/{puzzle_id}/line", json={"moves": line, "milliseconds": 9000}
    )
    assert response.status_code == 200, response.text
    verdict: Message = response.json()
    return verdict


def test_a_calculated_line_is_practice(
    client: TestClient, connection: sqlite3.Connection
) -> None:
    line = FAR_ABOVE.moves.split()[1:]

    verdict = check_line(client, "00008", line)

    assert verdict["status"] == "solved"
    assert verdict["mistake"] is None
    assert verdict["left_solution_at"] is None
    assert verdict["rating"] == {"before": 1500, "after": 1500, "rated": False}
    assert [move["san"] for move in verdict["solution"]] == [
        "Rxe7", "Qb1+", "Nc1", "Qxc1+", "Qxc1",
    ]  # fmt: skip
    assert saved_modes(connection) == {"00008": "calculation"}
    assert rating(client)["attempts"] == 0


def test_a_wrong_line_names_the_move_to_play_instead(client: TestClient) -> None:
    verdict = check_line(client, "00008", ["h6f8"])

    assert verdict["status"] == "failed"
    assert verdict["mistake"] == {
        "ply": 0,
        "kind": "move",
        "better": {"uci": "e6e7", "san": "Rxe7"},
    }


def test_an_unfinished_line_is_refused(
    client: TestClient, connection: sqlite3.Connection
) -> None:
    app.dependency_overrides[get_line_evaluator] = lambda: no_stockfish

    response = client.post("/api/puzzles/00008/line", json={"moves": ["e6e7"]})

    assert response.status_code == 400
    assert response.json()["detail"] == "Enter the whole line: 3 moves of yours."
    assert saved_modes(connection) == {}


def test_a_line_off_lichess_needs_stockfish_installed(
    client: TestClient, connection: sqlite3.Connection
) -> None:
    def missing(board: chess.Board) -> Evaluation:
        raise engines.EngineNotFoundError("Install it with: brew install stockfish")

    app.dependency_overrides[get_line_evaluator] = lambda: missing

    # Qc1+ instead of Lichess's Qb1+.
    response = client.post("/api/puzzles/00008/line", json={"moves": ["e6e7", "b2c1"]})

    assert response.status_code == 503
    assert response.json()["detail"] == "Install it with: brew install stockfish"
    assert saved_modes(connection) == {}


def test_an_illegal_move_is_refused(client: TestClient) -> None:
    response = client.post("/api/puzzles/0000D/moves", json={"moves": ["e1e8"]})

    assert response.status_code == 400
    assert rating(client)["attempts"] == 0


def test_an_unknown_puzzle_is_not_found(client: TestClient) -> None:
    response = client.post("/api/puzzles/nope/give-up", json={})

    assert response.status_code == 404
    assert response.json()["detail"] == "That puzzle doesn't exist."


def test_puzzles_need_make_puzzles_first(api_client: TestClient) -> None:
    app.dependency_overrides[store.get_puzzles_connection] = lambda: None

    response = api_client.get("/api/puzzles/next")

    assert response.status_code == 503
    assert response.json()["detail"] == "Puzzles aren't built yet. Run: make puzzles"
