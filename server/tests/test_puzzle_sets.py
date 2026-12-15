import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from chess_trainer.main import app
from chess_trainer.puzzles import store
from chess_trainer.puzzles.build import Puzzle, build_puzzle_database
from chess_trainer.puzzles.glicko import Rating

Message = dict[str, Any]

# Real Lichess puzzles rated 1200 to 1500, the span of a set built at my
# starting rating of 1500. Every line was checked with python-chess.
SET_PUZZLES = [
    Puzzle(
        "000lC",
        "3r3r/pQNk1ppp/1qnb1n2/1B6/8/8/PPP3PP/3R1R1K w - - 5 19",
        "d1d6 d7d6 b7b6 a7b6",
        1304, 76, 94, 4777,
        "advantage hangingPiece middlegame short",
        "https://lichess.org/game/vaqz2bx6#37",
        "",
    ),
    Puzzle(
        "003S3",
        "r4k1r/pNqnppb1/6pn/2p3Np/7P/2P2Q2/PP3PP1/R1B1K2R b KQ - 2 15",
        "a8b8 g5e6 f8g8 e6c7",
        1319, 75, 95, 15522,
        "advantage middlegame pin short",
        "https://lichess.org/game/Eu6S0GPA/black#30",
        "",
    ),
    Puzzle(
        "0040n",
        "r7/p2k1pp1/p1p1pn2/3p4/3P4/P3PQp1/1PP2P1q/2K4R w - - 0 20",
        "h1h2 g3h2 f3h3 f6g4",
        1331, 74, 98, 3186,
        "advancedPawn advantage endgame short",
        "https://lichess.org/game/WIUWcrdG#39",
        "",
    ),
    Puzzle(
        "004mT",
        "5Q2/8/1b1kp1p1/5p2/3p4/5qPK/7P/8 b - - 1 51",
        "d6c6 f8a8 c6d6 a8f3",
        1354, 75, 98, 9809,
        "advantage endgame short skewer",
        "https://lichess.org/game/Jqhi4ozb/black#102",
        "",
    ),
]  # fmt: skip

PUZZLES = {puzzle.id: puzzle for puzzle in SET_PUZZLES}


def open_puzzles(path: Path, puzzles: list[Puzzle]) -> sqlite3.Connection:
    build_puzzle_database(path, puzzles)
    connection = sqlite3.connect(path, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    return connection


@pytest.fixture
def puzzles_connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    connection = open_puzzles(tmp_path / "puzzles.db", SET_PUZZLES)
    yield connection
    connection.close()


@pytest.fixture
def client(
    api_client: TestClient, puzzles_connection: sqlite3.Connection
) -> TestClient:
    app.dependency_overrides[store.get_puzzles_connection] = lambda: puzzles_connection
    return api_client


def ok(response: Any) -> Any:
    assert response.status_code == 200, response.text
    return response.json()


def build(client: TestClient, size: int = 4) -> Message:
    built: Message = ok(client.post("/api/puzzle-sets", json={"size": size}))
    return built


def next_puzzle(client: TestClient, set_id: int) -> Message | None:
    puzzle: Message | None = ok(client.get(f"/api/puzzle-sets/{set_id}/next"))
    return puzzle


def solve(
    client: TestClient, set_id: int, puzzle_id: str, milliseconds: int = 10_000
) -> Message:
    """Plays every move of mine in the solution at once."""
    my_moves = PUZZLES[puzzle_id].moves.split()[1::2]
    verdict: Message = ok(
        client.post(
            f"/api/puzzle-sets/{set_id}/puzzles/{puzzle_id}/moves",
            json={"moves": my_moves, "milliseconds": milliseconds},
        )
    )
    return verdict


def solve_the_cycle(client: TestClient, set_id: int) -> list[str]:
    solved = []
    while (puzzle := next_puzzle(client, set_id)) is not None:
        solve(client, set_id, puzzle["id"])
        solved.append(puzzle["id"])
    return solved


def current_cycle(client: TestClient) -> Message:
    cycle: Message = ok(client.get("/api/puzzle-sets/current"))["cycles"][-1]
    return cycle


def test_there_is_no_set_until_i_build_one(client: TestClient) -> None:
    assert ok(client.get("/api/puzzle-sets/current")) is None


def test_building_a_set_starts_its_first_cycle(client: TestClient) -> None:
    built = build(client)

    assert built["size"] == 4
    assert (built["low_rating"], built["high_rating"]) == (1200, 1500)
    [cycle] = built["cycles"]
    assert cycle["number"] == 1
    assert cycle["finished_at"] is None
    assert (cycle["attempted"], cycle["solved"], cycle["milliseconds"]) == (0, 0, 0)
    assert cycle["target_milliseconds"] is None
    assert built["next_target_milliseconds"] is None
    assert ok(client.get("/api/puzzle-sets/current")) == built


def test_a_set_skips_puzzles_i_have_tried(
    client: TestClient,
    connection: sqlite3.Connection,
    puzzles_connection: sqlite3.Connection,
) -> None:
    tried = store.load_puzzle(puzzles_connection, "000lC")
    assert tried is not None
    store.save_attempt(
        connection,
        tried,
        solved=True,
        milliseconds=None,
        finished_at=0,
        rating=Rating(1500, 350, 0.06),
        mode="themes",
    )

    set_id = build(client, size=3)["id"]

    assert set(solve_the_cycle(client, set_id)) == {"003S3", "0040n", "004mT"}


def test_too_few_new_puzzles_says_so(client: TestClient) -> None:
    response = client.post("/api/puzzle-sets", json={"size": 5})

    assert response.status_code == 404
    assert response.json()["detail"] == (
        "Only 4 new puzzles are rated 1200 to 1500, too few for a set of 5."
    )


def test_set_puzzles_never_come_back_as_other_puzzles(client: TestClient) -> None:
    build(client)

    response = client.get("/api/puzzles/next")

    assert response.status_code == 404


def test_each_puzzle_comes_once_a_cycle_then_the_cycle_ends(
    client: TestClient,
) -> None:
    set_id = build(client)["id"]

    solved = solve_the_cycle(client, set_id)

    assert sorted(solved) == sorted(PUZZLES)
    cycle = current_cycle(client)
    assert cycle["finished_at"] is not None
    assert (cycle["attempted"], cycle["solved"]) == (4, 4)
    assert cycle["milliseconds"] == 40_000


def test_the_next_cycle_aims_for_half_the_time(client: TestClient) -> None:
    set_id = build(client)["id"]
    solve_the_cycle(client, set_id)
    finished = ok(client.get("/api/puzzle-sets/current"))

    started = ok(client.post(f"/api/puzzle-sets/{set_id}/cycles"))

    assert finished["next_target_milliseconds"] == 20_000
    cycle = started["cycles"][-1]
    assert (cycle["number"], cycle["target_milliseconds"]) == (2, 20_000)
    assert started["next_target_milliseconds"] is None
    assert sorted(solve_the_cycle(client, set_id)) == sorted(PUZZLES)


def test_the_next_cycle_waits_for_this_one(client: TestClient) -> None:
    set_id = build(client)["id"]

    response = client.post(f"/api/puzzle-sets/{set_id}/cycles")

    assert response.status_code == 409
    assert response.json()["detail"] == "Finish this cycle before starting the next."


def test_a_finished_cycle_takes_no_more_moves(client: TestClient) -> None:
    set_id = build(client)["id"]
    solve_the_cycle(client, set_id)

    response = client.post(
        f"/api/puzzle-sets/{set_id}/puzzles/000lC/give-up", json={"milliseconds": 1}
    )

    assert response.status_code == 409


def test_a_wrong_move_is_a_miss_and_only_the_first_try_counts(
    client: TestClient,
) -> None:
    set_id = build(client)["id"]
    wrong = ok(
        client.post(
            f"/api/puzzle-sets/{set_id}/puzzles/000lC/moves",
            json={"moves": ["d7e7"], "milliseconds": 3000},
        )
    )

    again = solve(client, set_id, "000lC")

    assert wrong["status"] == "failed"
    assert wrong["solution"][0] == {"uci": "d7d6", "san": "Kxd6"}
    assert again["status"] == "solved"
    cycle = current_cycle(client)
    assert (cycle["attempted"], cycle["solved"], cycle["milliseconds"]) == (1, 0, 3000)


def test_a_right_move_gets_the_reply(client: TestClient) -> None:
    set_id = build(client)["id"]

    verdict = ok(
        client.post(
            f"/api/puzzle-sets/{set_id}/puzzles/003S3/moves",
            json={"moves": ["g5e6"], "milliseconds": 1000},
        )
    )

    assert verdict["status"] == "correct"
    assert verdict["reply"] == {"uci": "f8g8", "san": "Kg8"}
    assert current_cycle(client)["attempted"] == 0


def test_giving_up_counts_as_a_miss(client: TestClient) -> None:
    set_id = build(client)["id"]

    verdict = ok(
        client.post(
            f"/api/puzzle-sets/{set_id}/puzzles/004mT/give-up",
            json={"milliseconds": 8000},
        )
    )

    assert verdict["status"] == "failed"
    cycle = current_cycle(client)
    assert (cycle["attempted"], cycle["solved"]) == (1, 0)


def test_sets_leave_my_rating_alone(client: TestClient) -> None:
    set_id = build(client)["id"]

    verdict = solve(client, set_id, "0040n")

    assert verdict["rating"] is None
    rating = ok(client.get("/api/puzzles/rating"))
    assert (rating["rating"], rating["attempts"]) == (1500, 0)


def test_a_puzzle_outside_the_set_is_refused(client: TestClient) -> None:
    set_id = build(client, size=3)["id"]
    in_the_set = solve_the_cycle(client, set_id)
    [outside] = [puzzle_id for puzzle_id in PUZZLES if puzzle_id not in in_the_set]
    client.post(f"/api/puzzle-sets/{set_id}/cycles")

    response = client.post(
        f"/api/puzzle-sets/{set_id}/puzzles/{outside}/give-up",
        json={"milliseconds": 1},
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "That puzzle isn't in this set."


def test_a_puzzle_dropped_by_a_rebuild_is_skipped(
    client: TestClient, tmp_path: Path
) -> None:
    set_id = build(client)["id"]
    rebuilt = open_puzzles(tmp_path / "rebuilt.db", SET_PUZZLES[:3])
    app.dependency_overrides[store.get_puzzles_connection] = lambda: rebuilt

    solved = solve_the_cycle(client, set_id)

    assert "004mT" not in solved
    cycle = current_cycle(client)
    assert cycle["finished_at"] is not None
    assert cycle["attempted"] == 3
    rebuilt.close()


def test_a_cycle_whose_puzzles_are_all_gone_ends(
    client: TestClient, tmp_path: Path
) -> None:
    set_id = build(client)["id"]
    rebuilt = open_puzzles(tmp_path / "rebuilt.db", [])
    app.dependency_overrides[store.get_puzzles_connection] = lambda: rebuilt

    assert next_puzzle(client, set_id) is None
    assert current_cycle(client)["finished_at"] is not None
    rebuilt.close()


def test_a_missing_set_is_not_found(client: TestClient) -> None:
    response = client.post("/api/puzzle-sets/99/cycles")

    assert response.status_code == 404
    assert response.json()["detail"] == "That set doesn't exist."
