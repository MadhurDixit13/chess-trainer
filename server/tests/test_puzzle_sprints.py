import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from chess_trainer.main import app
from chess_trainer.puzzles import sprints, store
from chess_trainer.puzzles.build import Puzzle, build_puzzle_database
from chess_trainer.puzzles.glicko import Rating

Message = dict[str, Any]

# Real Lichess puzzles. Every line and wrong move was checked with
# python-chess. Tests move a puzzle's rating to control where it sits.
SHORT = [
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

LONG = Puzzle(
    "00008",
    "r6k/pp2r2p/4Rp1Q/3p4/8/1N1P2R1/PqP2bPP/7K b - - 0 24",
    "f2g3 e6e7 b2b1 b3c1 b1c1 h6c1",
    1866, 76, 95, 10675,
    "crushing hangingPiece long middlegame",
    "https://lichess.org/game/787zsVup/black#48",
    "",
)  # fmt: skip

PUZZLES = {puzzle.id: puzzle for puzzle in [*SHORT, LONG]}

# A legal first move for me that isn't the puzzle's.
WRONG_MOVES = {
    "000lC": "d7e7",
    "003S3": "a1b1",
    "0040n": "a6a5",
    "004mT": "f8a3",
}

# My starting rating is 1500, so a sprint starts at 900. Spaced this far
# apart, the short puzzles come in this order.
LADDER = [
    SHORT[0]._replace(rating=900),
    SHORT[1]._replace(rating=1000),
    SHORT[2]._replace(rating=1100),
    SHORT[3]._replace(rating=1200),
]

Serve = Callable[[list[Puzzle]], TestClient]


@pytest.fixture
def serve(api_client: TestClient, tmp_path: Path) -> Iterator[Serve]:
    """Builds a puzzles.db from the puzzles given, for the app to use."""
    opened: list[sqlite3.Connection] = []

    def use(puzzles: list[Puzzle]) -> TestClient:
        path = tmp_path / f"puzzles-{len(opened)}.db"
        build_puzzle_database(path, puzzles)
        connection = sqlite3.connect(path, check_same_thread=False)
        connection.row_factory = sqlite3.Row
        opened.append(connection)
        app.dependency_overrides[store.get_puzzles_connection] = lambda: connection
        return api_client

    yield use
    for connection in opened:
        connection.close()


@pytest.fixture
def client(serve: Serve) -> TestClient:
    return serve(LADDER)


def ok(response: Any) -> Any:
    assert response.status_code == 200, response.text
    return response.json()


def start(client: TestClient, seconds: int = 180) -> int:
    sprint: Message = ok(client.post("/api/puzzle-sprints", json={"seconds": seconds}))
    sprint_id: int = sprint["id"]
    return sprint_id


def next_puzzle(client: TestClient, sprint_id: int) -> str:
    puzzle_id: str = ok(client.get(f"/api/puzzle-sprints/{sprint_id}/next"))["id"]
    return puzzle_id


def play(client: TestClient, sprint_id: int, puzzle_id: str, moves: list[str]) -> Any:
    return client.post(
        f"/api/puzzle-sprints/{sprint_id}/puzzles/{puzzle_id}/moves",
        json={"moves": moves, "milliseconds": 5000},
    )


def solve(client: TestClient, sprint_id: int, puzzle_id: str) -> Message:
    """Plays every move of mine in the solution at once."""
    my_moves = PUZZLES[puzzle_id].moves.split()[1::2]
    verdict: Message = ok(play(client, sprint_id, puzzle_id, my_moves))
    return verdict


def miss(client: TestClient, sprint_id: int, puzzle_id: str) -> Message:
    verdict: Message = ok(play(client, sprint_id, puzzle_id, [WRONG_MOVES[puzzle_id]]))
    return verdict


def finish(client: TestClient, sprint_id: int) -> Message:
    result: Message = ok(client.post(f"/api/puzzle-sprints/{sprint_id}/finish"))
    return result


def solve_next(client: TestClient, sprint_id: int, times: int = 1) -> None:
    for _ in range(times):
        solve(client, sprint_id, next_puzzle(client, sprint_id))


def pretend_finished(
    connection: sqlite3.Connection, sprint_id: int, count: int
) -> None:
    """Saves `count` made-up attempts, moving the sprint up its ladder."""
    for number in range(count):
        sprints.save_attempt(
            connection,
            sprint_id,
            f"done{number}",
            puzzle_rating=900,
            solved=True,
            milliseconds=1000,
            finished_at=0,
        )


def test_the_ladder_starts_600_below_and_climbs_25_a_puzzle() -> None:
    assert sprints.ladder_rating(1929, 0) == 1329
    assert sprints.ladder_rating(1929, 1) == 1354
    assert sprints.ladder_rating(1929, 24) == 1929


def test_the_ladder_stops_at_the_hardest_puzzles_kept() -> None:
    assert sprints.ladder_rating(1929, 100) == 2600


def test_a_sprint_starts_well_below_my_rating(serve: Serve) -> None:
    client = serve([SHORT[0]._replace(rating=900), SHORT[1]._replace(rating=1500)])

    sprint = ok(client.post("/api/puzzle-sprints", json={"seconds": 180}))

    assert (sprint["rating"], sprint["seconds"]) == (1500, 180)
    assert (sprint["solved"], sprint["missed"], sprint["finished_at"]) == (0, 0, None)
    assert next_puzzle(client, sprint["id"]) == "000lC"


def test_each_finished_puzzle_makes_the_next_harder(
    serve: Serve, connection: sqlite3.Connection
) -> None:
    client = serve([SHORT[0]._replace(rating=900), SHORT[1]._replace(rating=1400)])
    sprint_id = start(client)
    pretend_finished(connection, sprint_id, 20)

    # The 21st puzzle sits 20 steps up the ladder, at 1400.
    assert next_puzzle(client, sprint_id) == "003S3"


def test_a_long_sprint_keeps_finding_the_hardest_puzzles(
    serve: Serve, connection: sqlite3.Connection
) -> None:
    client = serve([SHORT[0]._replace(rating=2600)])
    sprint_id = start(client)
    # 900 + 25 * 150 would be 4650, far past any puzzle.
    pretend_finished(connection, sprint_id, 150)

    assert next_puzzle(client, sprint_id) == "000lC"


def test_sprints_serve_only_short_puzzles(serve: Serve) -> None:
    client = serve([LONG._replace(rating=900), SHORT[0]._replace(rating=1000)])
    sprint_id = start(client)

    assert next_puzzle(client, sprint_id) == "000lC"


def test_the_score_counts_solved_and_missed_puzzles(client: TestClient) -> None:
    sprint_id = start(client)
    solve_next(client, sprint_id, times=2)
    miss(client, sprint_id, next_puzzle(client, sprint_id))

    result = finish(client, sprint_id)

    sprint = result["sprint"]
    assert (sprint["solved"], sprint["missed"]) == (2, 1)
    assert sprint["top_rating"] == 1000
    assert sprint["finished_at"] is not None
    assert result["previous_best"] is None
    puzzles = result["puzzles"]
    assert [puzzle["puzzle"]["id"] for puzzle in puzzles] == ["000lC", "003S3", "0040n"]
    assert [puzzle["solved"] for puzzle in puzzles] == [True, True, False]
    assert [puzzle["rating"] for puzzle in puzzles] == [900, 1000, 1100]
    assert puzzles[2]["solution"][0] == {"uci": "g3h2", "san": "gxh2"}
    assert puzzles[2]["milliseconds"] == 5000


def test_a_right_move_gets_the_reply_and_counts_nothing_yet(
    client: TestClient,
) -> None:
    sprint_id = start(client)
    puzzle_id = next_puzzle(client, sprint_id)

    verdict = ok(play(client, sprint_id, puzzle_id, ["d7d6"]))

    assert verdict["status"] == "correct"
    assert verdict["reply"] == {"uci": "b7b6", "san": "Qxb6"}
    sprint = finish(client, sprint_id)["sprint"]
    assert (sprint["solved"], sprint["missed"]) == (0, 0)


def test_only_the_first_try_at_a_puzzle_counts(client: TestClient) -> None:
    sprint_id = start(client)
    puzzle_id = next_puzzle(client, sprint_id)

    wrong = miss(client, sprint_id, puzzle_id)
    again = solve(client, sprint_id, puzzle_id)

    assert wrong["status"] == "failed"
    assert again["status"] == "solved"
    sprint = finish(client, sprint_id)["sprint"]
    assert (sprint["solved"], sprint["missed"]) == (0, 1)


def test_a_finished_sprint_takes_no_more_puzzles_or_moves(client: TestClient) -> None:
    sprint_id = start(client)
    puzzle_id = next_puzzle(client, sprint_id)
    finish(client, sprint_id)

    moves = play(client, sprint_id, puzzle_id, ["d7d6"])
    puzzle = client.get(f"/api/puzzle-sprints/{sprint_id}/next")

    assert moves.status_code == 409
    assert moves.json()["detail"] == "This sprint is over."
    assert puzzle.status_code == 409


def test_finishing_again_keeps_the_first_result(client: TestClient) -> None:
    sprint_id = start(client)
    solve_next(client, sprint_id)

    first = finish(client, sprint_id)
    second = finish(client, sprint_id)

    assert second == first


def test_best_scores_count_finished_sprints_at_each_clock_time(
    client: TestClient,
) -> None:
    three_minutes = start(client, seconds=180)
    solve_next(client, three_minutes, times=2)
    finish(client, three_minutes)
    five_minutes = start(client, seconds=300)
    solve_next(client, five_minutes)
    finish(client, five_minutes)
    # Left open, as when the page closes mid-sprint.
    abandoned = start(client, seconds=180)
    solve_next(client, abandoned)

    history = ok(client.get("/api/puzzle-sprints"))

    assert history["best"] == [
        {"seconds": 180, "solved": 2},
        {"seconds": 300, "solved": 1},
    ]
    assert [sprint["id"] for sprint in history["recent"]] == [
        five_minutes,
        three_minutes,
    ]


def test_the_result_compares_with_my_best_before_it(client: TestClient) -> None:
    first = start(client)
    solve_next(client, first, times=2)
    finish(client, first)
    second = start(client)
    solve_next(client, second)

    result = finish(client, second)

    assert result["previous_best"] == 2
    assert result["sprint"]["solved"] == 1


def test_sprint_puzzles_never_come_back_in_other_trainers(serve: Serve) -> None:
    # Rated puzzles would reach this far below my rating of 1500 to find it.
    client = serve([SHORT[0]._replace(rating=900)])
    sprint_id = start(client)
    solve_next(client, sprint_id)

    response = client.get("/api/puzzles/next")

    assert response.status_code == 404


def test_a_sprint_skips_puzzles_i_have_tried(
    client: TestClient, connection: sqlite3.Connection
) -> None:
    tried = store.PuzzleRecord.model_validate(LADDER[0]._asdict())
    store.save_attempt(
        connection,
        tried,
        solved=True,
        milliseconds=None,
        finished_at=0,
        rating=Rating(1500, 350, 0.06),
        mode="rated",
    )
    sprint_id = start(client)

    assert next_puzzle(client, sprint_id) == "003S3"


def test_sprints_leave_my_rating_alone(client: TestClient) -> None:
    sprint_id = start(client)

    verdict = solve(client, sprint_id, next_puzzle(client, sprint_id))

    assert verdict["rating"] is None
    rating = ok(client.get("/api/puzzles/rating"))
    assert (rating["rating"], rating["attempts"]) == (1500, 0)


def test_a_sprint_lasts_three_or_five_minutes(client: TestClient) -> None:
    response = client.post("/api/puzzle-sprints", json={"seconds": 60})

    assert response.status_code == 422


def test_a_puzzle_dropped_by_a_rebuild_is_left_out_of_the_result(
    client: TestClient, serve: Serve
) -> None:
    sprint_id = start(client)
    solve_next(client, sprint_id, times=2)
    serve(LADDER[1:])

    result = finish(client, sprint_id)

    assert [puzzle["puzzle"]["id"] for puzzle in result["puzzles"]] == ["003S3"]
    assert result["sprint"]["solved"] == 2


def test_a_missing_sprint_is_not_found(client: TestClient) -> None:
    response = client.post("/api/puzzle-sprints/99/finish")

    assert response.status_code == 404
    assert response.json()["detail"] == "That sprint doesn't exist."
