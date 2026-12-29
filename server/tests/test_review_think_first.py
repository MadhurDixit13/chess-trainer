import sqlite3
from pathlib import Path
from typing import Any

import chess
import pytest
from chess.engine import Cp, Mate, Score
from fastapi.testclient import TestClient

from chess_trainer import db, engines
from chess_trainer.main import app
from chess_trainer.puzzles.calculation import Evaluation
from chess_trainer.review import think_first
from chess_trainer.review.labels import LabeledMove
from chess_trainer.review.moments import think_first_moments
from chess_trainer.review.routes import get_review_worker
from chess_trainer.review.store import GameKey, PositionRecord
from chess_trainer.review.think_first_routes import get_move_evaluator
from tests.test_review import (
    SCHOLARS_MATE,
    SCHOLARS_MATE_SCORES,
    FakeStockfish,
    WakeCounter,
    add_bot_game,
    worker_with,
)

Message = dict[str, Any]

GREAT_PLY = 4
BLUNDER_PLY = 6


class FakeEvaluator:
    """Scores every position the same, and remembers each one it was asked."""

    def __init__(self) -> None:
        self.score: Score = Cp(0)
        self.boards: list[chess.Board] = []

    def __call__(self, board: chess.Board) -> Evaluation:
        self.boards.append(board.copy())
        return Evaluation(self.score, next(iter(board.legal_moves)))


@pytest.fixture
def waker(api_client: TestClient) -> WakeCounter:
    counter = WakeCounter()
    app.dependency_overrides[get_review_worker] = lambda: counter
    return counter


@pytest.fixture
def evaluator(api_client: TestClient) -> FakeEvaluator:
    fake = FakeEvaluator()
    app.dependency_overrides[get_move_evaluator] = lambda: fake
    return fake


def path(game_id: int) -> str:
    return f"/api/review/games/bot/{game_id}/think-first"


def ok(response: Any) -> Message:
    assert response.status_code == 200, response.text
    message: Message = response.json()
    return message


def reviewed_game(client: TestClient, connection: sqlite3.Connection) -> int:
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    ok(client.post(path(game_id)))
    # I play Black. 2... Nc6 is Stockfish's move, and any other would drop me
    # from about 53% to 14%, so it's great. 3... Nf6 blunders into mate.
    engine = FakeStockfish(
        SCHOLARS_MATE_SCORES,
        lines={3: "b8c6", 5: "g7g6"},
        runner_ups={3: Cp(500)},
    )
    worker_with(engine, connection).review_next(connection)
    return game_id


def write_note(
    client: TestClient, game_id: int, ply: int, thinking: str, move_now: str | None
) -> Any:
    return client.put(
        f"{path(game_id)}/notes/{ply}",
        json={"thinking": thinking, "move_now": move_now},
    )


def revealed_notes(client: TestClient, game_id: int) -> list[Message]:
    ok(client.post(f"{path(game_id)}/reveal"))
    review = ok(client.get(f"/api/review/games/bot/{game_id}"))
    notes: list[Message] = review["notes"]
    return notes


def test_a_new_game_waits_for_the_review_that_picks_its_moments(
    api_client: TestClient, connection: sqlite3.Connection, waker: WakeCounter
) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)

    before = ok(api_client.get(path(game_id)))
    started = ok(api_client.post(path(game_id)))

    assert before["revealed"] is False
    assert before["review_status"] is None
    assert [move["san"] for move in before["moves"]] == SCHOLARS_MATE
    assert started["review_status"] == "reviewing"
    assert started["positions_scored"] == 0
    assert started["position_count"] == 8
    assert started["moments"] == []
    assert waker.wakes == 1


def test_moments_mix_my_mistakes_with_my_best_moves_and_show_no_grades(
    api_client: TestClient, connection: sqlite3.Connection, waker: WakeCounter
) -> None:
    game_id = reviewed_game(api_client, connection)

    state = ok(api_client.get(path(game_id)))

    assert state["review_status"] == "done"
    assert state["moments"] == [
        {"ply": GREAT_PLY, "thinking": "", "move_now": None},
        {"ply": BLUNDER_PLY, "thinking": "", "move_now": None},
    ]
    # Game facts and progress only: no labels, scores or best moves.
    assert set(state) == {
        "source", "game_id", "kind", "ended_at", "time_control", "color",
        "result", "result_reason", "my_rating", "opponent", "opponent_rating",
        "start_fen", "moves", "revealed", "review_status", "review_error",
        "reviews_ahead", "positions_scored", "position_count", "moments",
    }  # fmt: skip


def test_a_move_now_is_scored_by_stockfish_but_graded_only_after_revealing(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    evaluator: FakeEvaluator,
) -> None:
    game_id = reviewed_game(api_client, connection)
    # 3... a6 allows 4. Qxf7#.
    evaluator.score = Mate(1)

    state = ok(write_note(api_client, game_id, BLUNDER_PLY, "Develop.", "a7a6"))
    notes = revealed_notes(api_client, game_id)

    assert state["moments"][1] == {
        "ply": BLUNDER_PLY,
        "thinking": "Develop.",
        "move_now": {"uci": "a7a6", "san": "a6"},
    }
    (searched,) = evaluator.boards
    assert searched.move_stack[-1] == chess.Move.from_uci("a7a6")
    assert len(searched.move_stack) == BLUNDER_PLY
    assert notes == [
        {
            "ply": BLUNDER_PLY,
            "thinking": "Develop.",
            "move_now": {"uci": "a7a6", "san": "a6"},
            "move_now_label": "blunder",
            "move_now_drop": pytest.approx(50.3, abs=0.1),
        }
    ]


def test_stockfishs_own_move_now_is_best(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    evaluator: FakeEvaluator,
) -> None:
    game_id = reviewed_game(api_client, connection)
    evaluator.score = Cp(-30)

    ok(write_note(api_client, game_id, BLUNDER_PLY, "", "g7g6"))
    (note,) = revealed_notes(api_client, game_id)

    assert note["move_now_label"] == "best"
    assert note["move_now_drop"] == 0


def test_the_move_i_played_keeps_its_label_without_a_search(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    evaluator: FakeEvaluator,
) -> None:
    game_id = reviewed_game(api_client, connection)

    ok(write_note(api_client, game_id, GREAT_PLY, "Knights first.", "b8c6"))
    ok(write_note(api_client, game_id, BLUNDER_PLY, "Attack e4.", "g8f6"))
    great, blunder = revealed_notes(api_client, game_id)

    assert evaluator.boards == []
    assert great["move_now_label"] == "great"
    assert blunder["move_now_label"] == "blunder"
    review = ok(api_client.get(f"/api/review/games/bot/{game_id}"))["review"]
    played = review["moves"][BLUNDER_PLY - 1]
    assert blunder["move_now_drop"] == played["win_percent_drop"]


def test_notes_lock_once_the_verdict_shows(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    evaluator: FakeEvaluator,
) -> None:
    game_id = reviewed_game(api_client, connection)
    ok(write_note(api_client, game_id, BLUNDER_PLY, "First try.", None))
    ok(api_client.post(f"{path(game_id)}/reveal"))

    response = write_note(api_client, game_id, BLUNDER_PLY, "Second try.", None)

    assert response.status_code == 409
    assert "locked" in response.json()["detail"]
    assert [note["thinking"] for note in revealed_notes(api_client, game_id)] == [
        "First try."
    ]


def test_notes_wait_until_stockfish_picks_the_moments(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    evaluator: FakeEvaluator,
) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    ok(api_client.post(path(game_id)))

    response = write_note(api_client, game_id, BLUNDER_PLY, "Too early.", None)

    assert response.status_code == 409
    assert response.json()["detail"] == "Stockfish is still choosing the moments."


def test_only_moments_take_notes(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    evaluator: FakeEvaluator,
) -> None:
    game_id = reviewed_game(api_client, connection)

    # 1... e5, an ordinary move of mine.
    response = write_note(api_client, game_id, 2, "Center.", None)

    assert response.status_code == 404


@pytest.mark.parametrize("move_now", ["e2e4", "not a move"])
def test_an_illegal_move_now_is_refused(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    evaluator: FakeEvaluator,
    move_now: str,
) -> None:
    game_id = reviewed_game(api_client, connection)

    response = write_note(api_client, game_id, BLUNDER_PLY, "", move_now)

    assert response.status_code == 400
    assert response.json()["detail"] == "That move isn't legal there."


def test_emptying_a_note_removes_it(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    evaluator: FakeEvaluator,
) -> None:
    game_id = reviewed_game(api_client, connection)
    ok(write_note(api_client, game_id, BLUNDER_PLY, "Oops.", "g7g6"))

    state = ok(write_note(api_client, game_id, BLUNDER_PLY, "", None))

    assert state["moments"][1]["move_now"] is None
    assert revealed_notes(api_client, game_id) == []


def test_a_missing_stockfish_keeps_the_note_unsaved(
    api_client: TestClient, connection: sqlite3.Connection, waker: WakeCounter
) -> None:
    game_id = reviewed_game(api_client, connection)

    def missing(board: chess.Board) -> Evaluation:
        raise engines.EngineNotFoundError("Install it with: brew install stockfish")

    app.dependency_overrides[get_move_evaluator] = lambda: missing

    response = write_note(api_client, game_id, BLUNDER_PLY, "Lost.", "a7a6")

    assert response.status_code == 503
    assert response.json()["detail"] == "Install it with: brew install stockfish"
    assert revealed_notes(api_client, game_id) == []


def test_the_game_list_hides_my_accuracy_until_i_reveal(
    api_client: TestClient, connection: sqlite3.Connection, waker: WakeCounter
) -> None:
    game_id = reviewed_game(api_client, connection)

    def listed() -> Message:
        response = api_client.get("/api/review/games", params={"kind": "maia"})
        games: list[Message] = response.json()
        (game,) = games
        return game

    hidden = listed()
    ok(api_client.post(f"{path(game_id)}/reveal"))
    shown = listed()

    assert hidden["revealed"] is False
    assert hidden["review_status"] == "done"
    assert hidden["my_accuracy"] is None
    assert shown["revealed"] is True
    assert shown["my_accuracy"] is not None


def test_revealing_twice_keeps_the_first_time(connection: sqlite3.Connection) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    key = GameKey("bot", str(game_id))

    think_first.reveal(connection, key, revealed_at=100)
    think_first.reveal(connection, key, revealed_at=200)

    (revealed_at,) = connection.execute(
        "SELECT revealed_at FROM think_first"
    ).fetchone()
    assert revealed_at == 100


def test_notes_go_away_with_their_game(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    evaluator: FakeEvaluator,
) -> None:
    game_id = reviewed_game(api_client, connection)
    ok(write_note(api_client, game_id, BLUNDER_PLY, "Gone soon.", None))

    with connection:
        connection.execute("DELETE FROM bot_game WHERE id = ?", (game_id,))

    for table in ("think_first", "think_first_note"):
        (count,) = connection.execute(f"SELECT count(*) FROM {table}").fetchone()
        assert count == 0


def test_only_the_best_moves_with_the_most_at_stake_become_moments() -> None:
    boards = [chess.Board()]
    for san in SCHOLARS_MATE:
        board = boards[-1].copy()
        board.push_san(san)
        boards.append(board)
    # White's moves at plies 1, 3 and 5 are great. The second-best move would
    # have cost about 15, 34 and 24 points.
    runner_ups = {0: Cp(-170), 2: Cp(-450), 4: Cp(-290)}
    positions = [
        PositionRecord(
            ply=ply,
            centipawns=0,
            mate=None,
            best_line="",
            runner_up_centipawns=runner_ups[ply].score() if ply in runner_ups else None,
        )
        for ply in range(len(boards) - 1)
    ]
    moves = [LabeledMove(ply, "great", None, 0) for ply in (1, 3, 5)]

    assert think_first_moments(boards, positions, moves, chess.WHITE) == [3, 5]


def test_games_reviewed_before_think_first_count_as_revealed(tmp_path: Path) -> None:
    connection = db.connect(tmp_path / "old.db")
    for script in db.MIGRATIONS[:12]:
        connection.executescript(script)
    connection.execute("PRAGMA user_version = 12")
    finished = add_bot_game(connection, SCHOLARS_MATE)
    unfinished = add_bot_game(connection, SCHOLARS_MATE)
    connection.executemany(
        """
        INSERT INTO game_review (bot_game_id, nodes, queued_at, finished_at)
        VALUES (?, 1000, 1, ?)
        """,
        [(finished, 50), (unfinished, None)],
    )
    connection.commit()

    db.migrate(connection)

    rows = connection.execute("SELECT bot_game_id, revealed_at FROM think_first")
    assert [tuple(row) for row in rows] == [(finished, 50)]
