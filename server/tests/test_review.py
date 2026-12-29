import sqlite3
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any

import chess
import chess.engine
import chess.pgn
import pytest
from chess.engine import Cp, Mate, Score
from fastapi.testclient import TestClient

from chess_trainer import db, engines
from chess_trainer.main import app
from chess_trainer.openings.build import build_openings_database, parse_row
from chess_trainer.openings.lookup import get_openings_connection
from chess_trainer.play import store as play_store
from chess_trainer.play.game import Ending
from chess_trainer.review import store
from chess_trainer.review.routes import get_review_worker
from chess_trainer.review.worker import NODES, ReviewWorker
from tests.fakes import FakeChesscom, make_game

Message = dict[str, Any]

# I play Black and walk into Scholar's mate. 2. Bc4 is a small slip by White,
# and 3... Nf6 allows mate in one.
SCHOLARS_MATE = ["e4", "e5", "Bc4", "Nc6", "Qh5", "Nf6", "Qxf7#"]
SCHOLARS_MATE_SCORES: dict[int, Score] = {
    0: Cp(30),
    1: Cp(30),
    2: Cp(30),
    3: Cp(-30),
    4: Cp(-30),
    5: Cp(-30),
    6: Mate(1),
}


LOST_BY_CHECKMATE = Ending("loss", "checkmated")


class FakeStockfish:
    """Scores each position from a table keyed by ply, or level by default.
    Its best line comes from `lines`, as UCI, or is the first legal move.

    A search with `root_moves` scores from `runner_ups`, or level by default.
    """

    def __init__(
        self,
        scores: Mapping[int, Score] | None = None,
        lines: Mapping[int, str] | None = None,
        runner_ups: Mapping[int, Score] | None = None,
    ) -> None:
        self.scores = scores or {}
        self.lines = lines or {}
        self.runner_ups = runner_ups or {}
        self.analysed_plies: list[int] = []
        # The ply and the moves of each search limited to some moves.
        self.runner_up_searches: list[tuple[int, list[chess.Move]]] = []
        self.limits: list[chess.engine.Limit] = []
        self.games: list[object] = []
        self.failure: Exception | None = None
        self.after_analyse: Callable[[], None] = lambda: None
        self.closed = False

    def configure(self, options: Mapping[str, int]) -> None:
        pass

    def analyse(
        self,
        board: chess.Board,
        limit: chess.engine.Limit,
        *,
        game: object = None,
        root_moves: Iterable[chess.Move] | None = None,
    ) -> chess.engine.InfoDict:
        if self.failure is not None:
            raise self.failure
        ply = len(board.move_stack)
        self.limits.append(limit)
        self.games.append(game)
        if root_moves is not None:
            moves = list(root_moves)
            self.runner_up_searches.append((ply, moves))
            score = self.runner_ups.get(ply, Cp(0))
            return {"score": chess.engine.PovScore(score, chess.WHITE), "pv": moves[:1]}
        self.analysed_plies.append(ply)
        self.after_analyse()
        score = self.scores.get(ply, Cp(0))
        line = [chess.Move.from_uci(uci) for uci in self.lines.get(ply, "").split()]
        return {
            "score": chess.engine.PovScore(score, chess.WHITE),
            "pv": line or [next(iter(board.legal_moves))],
        }

    def quit(self) -> None:
        pass

    def close(self) -> None:
        self.closed = True


class WakeCounter:
    def __init__(self) -> None:
        self.wakes = 0

    def wake(self) -> None:
        self.wakes += 1


@pytest.fixture
def waker(api_client: TestClient) -> WakeCounter:
    counter = WakeCounter()
    app.dependency_overrides[get_review_worker] = lambda: counter
    return counter


def add_bot_game(
    connection: sqlite3.Connection,
    sans: list[str],
    color: str = "black",
    ending: Ending | None = LOST_BY_CHECKMATE,
) -> int:
    game = chess.pgn.Game()
    node: chess.pgn.GameNode = game
    for san in sans:
        node = node.add_main_variation(node.board().parse_san(san))
    game_id = play_store.insert_game(
        connection,
        engine="maia3-5m",
        engine_rating=1500,
        color="black" if color == "black" else "white",
        time_control="600",
        started_at=1_800_000_000,
        pgn=str(game),
    )
    if ending is not None:
        play_store.save_game(
            connection, game_id, str(game), ending, 1_800_000_000 + game_id
        )
    return game_id


def connect_chesscom(
    client: TestClient, fake_chesscom: FakeChesscom, games: list[Message]
) -> None:
    fake_chesscom.add_player("me_player")
    fake_chesscom.add_games("me_player", 2024, 1, games)
    client.put("/api/chesscom/account", json={"username": "me_player"})
    client.post("/api/chesscom/games/2024/1")


def get_review(client: TestClient, source: str, game_id: object) -> Message:
    response = client.get(f"/api/review/games/{source}/{game_id}")
    assert response.status_code == 200, response.text
    review: Message = response.json()
    return review


def request_review(client: TestClient, source: str, game_id: object) -> Message:
    response = client.post(f"/api/review/games/{source}/{game_id}/review")
    assert response.status_code == 200, response.text
    review: Message = response.json()
    return review


def worker_with(engine: FakeStockfish, connection: sqlite3.Connection) -> ReviewWorker:
    return ReviewWorker(connect=lambda: connection, open_engine=lambda: engine)


def test_requesting_a_review_queues_it_and_wakes_the_worker(
    api_client: TestClient, connection: sqlite3.Connection, waker: WakeCounter
) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)

    before = get_review(api_client, "bot", game_id)
    queued = request_review(api_client, "bot", game_id)

    assert before["review"] is None
    assert [move["san"] for move in queued["moves"]] == SCHOLARS_MATE
    assert queued["review"]["status"] == "reviewing"
    assert queued["review"]["positions"] == []
    assert queued["review"]["nodes"] == NODES
    assert waker.wakes == 1


def test_the_worker_scores_every_position_and_labels_each_move(
    api_client: TestClient, connection: sqlite3.Connection, waker: WakeCounter
) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    request_review(api_client, "bot", game_id)
    engine = FakeStockfish(SCHOLARS_MATE_SCORES)
    worker = worker_with(engine, connection)

    assert worker.review_next(connection) is True
    assert worker.review_next(connection) is False

    # The final position is checkmate, so Stockfish never sees it.
    assert engine.analysed_plies == [0, 1, 2, 3, 4, 5, 6]
    assert {limit.nodes for limit in engine.limits} == {NODES}
    review = get_review(api_client, "bot", game_id)["review"]
    assert review["status"] == "done"
    assert len(review["positions"]) == review["position_count"] == 8
    labels = {move["ply"]: move["label"] for move in review["moves"]}
    # The fake's best move is never the game's, except that any mate is best.
    assert labels == {
        1: "excellent",
        2: "excellent",
        3: "inaccuracy",
        4: "excellent",
        5: "excellent",
        6: "blunder",
        7: "best",
    }
    assert review["has_runner_ups"] is True
    mates = {move["ply"]: move["mate"] for move in review["moves"]}
    assert mates[6] == "allowed"
    assert mates[3] is None
    # Only my own mistakes and blunders count as key moments.
    assert review["key_moments"] == [6]
    assert review["my_accuracy"] < review["opponent_accuracy"]
    last = review["positions"][-1]
    assert last["score"] is None
    assert last["white_win_percent"] > 97
    start = chess.Board()
    first_legal = start.san(next(iter(start.legal_moves)))
    assert review["positions"][0]["best_line"] == [
        {"uci": next(iter(start.legal_moves)).uci(), "san": first_legal}
    ]


def test_a_finished_review_splits_accuracy_by_phase(
    api_client: TestClient, connection: sqlite3.Connection, waker: WakeCounter
) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    request_review(api_client, "bot", game_id)
    worker_with(FakeStockfish(SCHOLARS_MATE_SCORES), connection).review_next(connection)

    review = get_review(api_client, "bot", game_id)["review"]

    # Seven moves never leave the opening, so its accuracy is the game's.
    assert review["phases"] == [
        {
            "phase": "opening",
            "my_accuracy": pytest.approx(review["my_accuracy"]),
            "opponent_accuracy": pytest.approx(review["opponent_accuracy"]),
        }
    ]
    # No Chess.com games are reviewed, so there's no line to read a rating off.
    assert review["played_like"] == {
        "me": None,
        "opponent": None,
        "games": 0,
        "games_needed": 20,
    }


def test_a_cheap_mistake_in_a_decided_game_is_not_a_key_moment(
    api_client: TestClient, connection: sqlite3.Connection, waker: WakeCounter
) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    request_review(api_client, "bot", game_id)
    # Already lost by ten pawns, so allowing mate costs almost nothing.
    scores = {ply: Cp(1000) for ply in range(6)} | {6: Mate(1)}
    worker_with(FakeStockfish(scores), connection).review_next(connection)

    review = get_review(api_client, "bot", game_id)["review"]

    labeled = {move["ply"]: move for move in review["moves"]}
    assert labeled[6]["label"] == "inaccuracy"
    assert labeled[6]["mate"] == "allowed"
    assert review["key_moments"] == []


def test_the_second_best_move_is_searched_only_after_the_best_was_played(
    api_client: TestClient, connection: sqlite3.Connection, waker: WakeCounter
) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    request_review(api_client, "bot", game_id)
    # Stockfish's line matches 1. e4, but not 1... e5.
    engine = FakeStockfish(
        SCHOLARS_MATE_SCORES,
        lines={0: "e2e4 e7e5", 1: "c7c5"},
        runner_ups={0: Cp(-300)},
    )
    worker_with(engine, connection).review_next(connection)

    review = get_review(api_client, "bot", game_id)["review"]

    ((ply, moves),) = engine.runner_up_searches
    assert ply == 0
    assert chess.Move.from_uci("e2e4") not in moves
    assert len(moves) == 19
    # Every other first move would drop White from about 53% to 25%.
    assert review["moves"][0]["label"] == "great"


def test_reviewing_again_starts_over_and_finds_great_moves(
    api_client: TestClient, connection: sqlite3.Connection, waker: WakeCounter
) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    request_review(api_client, "bot", game_id)
    worker_with(FakeStockfish(), connection).review_next(connection)
    # As a review from before runner-ups were searched.
    connection.execute("UPDATE game_review SET has_runner_ups = 0")
    connection.commit()

    old = get_review(api_client, "bot", game_id)["review"]
    response = api_client.post(
        f"/api/review/games/bot/{game_id}/review", params={"again": True}
    )

    assert old["has_runner_ups"] is False
    assert response.status_code == 200
    again = response.json()["review"]
    assert again["status"] == "reviewing"
    assert again["positions"] == []
    assert again["my_accuracy"] is None
    assert again["has_runner_ups"] is True


def test_reviewing_again_leaves_a_review_that_is_still_running(
    api_client: TestClient, connection: sqlite3.Connection, waker: WakeCounter
) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    request_review(api_client, "bot", game_id)
    engine = FakeStockfish()
    worker = worker_with(engine, connection)
    engine.after_analyse = lambda: (
        worker.stop() if len(engine.analysed_plies) == 3 else None
    )
    worker.review_next(connection)

    response = api_client.post(
        f"/api/review/games/bot/{game_id}/review", params={"again": True}
    )

    assert len(response.json()["review"]["positions"]) == 3


@pytest.fixture
def openings(api_client: TestClient, tmp_path: Path) -> None:
    """Names the positions after 1. e4 and 1. e4 e5. The names are made up.
    It replaces the api_client fixture's empty openings."""
    path = tmp_path / "openings.db"
    rows = [("B00", "1. e4"), ("C20", "1. e4 e5")]
    parsed = [
        parse_row({"eco": eco, "name": "Made up", "pgn": pgn}) for eco, pgn in rows
    ]
    build_openings_database(path, [opening for opening in parsed if opening])

    def connect() -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(path, check_same_thread=False)
        yield connection
        connection.close()

    app.dependency_overrides[get_openings_connection] = connect


def test_moves_into_named_openings_are_book(
    api_client: TestClient,
    connection: sqlite3.Connection,
    waker: WakeCounter,
    openings: None,
) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    request_review(api_client, "bot", game_id)
    worker_with(FakeStockfish(SCHOLARS_MATE_SCORES), connection).review_next(connection)

    review = get_review(api_client, "bot", game_id)["review"]

    labels = [move["label"] for move in review["moves"]]
    assert labels[:3] == ["book", "book", "inaccuracy"]


def test_a_stopped_review_resumes_where_it_left_off(
    api_client: TestClient, connection: sqlite3.Connection, waker: WakeCounter
) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    request_review(api_client, "bot", game_id)
    first_engine = FakeStockfish()
    first_worker = worker_with(first_engine, connection)
    first_engine.after_analyse = lambda: (
        first_worker.stop() if len(first_engine.analysed_plies) == 3 else None
    )

    first_worker.review_next(connection)
    halfway = get_review(api_client, "bot", game_id)["review"]
    second_engine = FakeStockfish()
    worker_with(second_engine, connection).review_next(connection)

    assert halfway["status"] == "reviewing"
    assert len(halfway["positions"]) == 3
    assert second_engine.analysed_plies == [3, 4, 5, 6]
    assert get_review(api_client, "bot", game_id)["review"]["status"] == "done"


def test_a_crash_fails_the_review_and_asking_again_starts_over(
    api_client: TestClient, connection: sqlite3.Connection, waker: WakeCounter
) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    request_review(api_client, "bot", game_id)
    engine = FakeStockfish()
    engine.failure = chess.engine.EngineTerminatedError("crashed")
    worker = worker_with(engine, connection)

    worker.review_next(connection)
    failed = get_review(api_client, "bot", game_id)["review"]
    retried = request_review(api_client, "bot", game_id)["review"]

    assert failed["status"] == "failed"
    assert "Stockfish stopped" in failed["error"]
    assert engine.closed
    assert retried["status"] == "reviewing"
    assert retried["error"] is None
    assert waker.wakes == 2


def test_a_missing_stockfish_fails_the_review_with_the_install_hint(
    api_client: TestClient, connection: sqlite3.Connection, waker: WakeCounter
) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    request_review(api_client, "bot", game_id)

    def missing() -> FakeStockfish:
        raise engines.EngineNotFoundError("Stockfish is not on PATH.")

    ReviewWorker(connect=lambda: connection, open_engine=missing).review_next(
        connection
    )

    review = get_review(api_client, "bot", game_id)["review"]
    assert review["status"] == "failed"
    assert review["error"] == "Stockfish is not on PATH."


def test_later_reviews_wait_their_turn(
    api_client: TestClient, connection: sqlite3.Connection, waker: WakeCounter
) -> None:
    first = add_bot_game(connection, SCHOLARS_MATE)
    second = add_bot_game(connection, ["e4", "e5"], ending=Ending("loss", "resigned"))

    request_review(api_client, "bot", first)
    waiting = request_review(api_client, "bot", second)["review"]

    assert waiting["status"] == "waiting"
    assert waiting["reviews_ahead"] == 1


def test_asking_twice_keeps_the_first_review(
    api_client: TestClient, connection: sqlite3.Connection, waker: WakeCounter
) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    request_review(api_client, "bot", game_id)
    worker_with(FakeStockfish(), connection).review_next(connection)

    again = request_review(api_client, "bot", game_id)["review"]

    assert again["status"] == "done"
    assert len(again["positions"]) == 8


def test_queuing_the_same_game_from_two_connections_keeps_one_review(
    connection: sqlite3.Connection, tmp_path: Path
) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    key = store.GameKey("bot", str(game_id))
    # Two requests use two connections.
    other = db.connect(tmp_path / "test.db")

    first = store.queue_review(connection, key, NODES, queued_at=1)
    second = store.queue_review(other, key, NODES, queued_at=2)
    other.close()

    assert first.id == second.id
    assert second.queued_at == 1


def test_a_game_in_progress_cannot_be_reviewed(
    api_client: TestClient, connection: sqlite3.Connection, waker: WakeCounter
) -> None:
    game_id = add_bot_game(connection, ["e4"], ending=None)

    response = api_client.post(f"/api/review/games/bot/{game_id}/review")

    assert response.status_code == 409
    assert response.json()["detail"] == "That game is still being played."


@pytest.mark.parametrize(
    ("path", "status"),
    [
        ("/api/review/games/bot/99", 404),
        ("/api/review/games/bot/abc", 404),
        ("/api/review/games/chesscom/no-such-game", 404),
        ("/api/review/games/lichess/1", 422),
    ],
)
def test_unknown_games_are_refused(
    api_client: TestClient, path: str, status: int
) -> None:
    assert api_client.get(path).status_code == status


def test_chesscom_games_need_a_connected_account_but_maia_games_do_not(
    api_client: TestClient, connection: sqlite3.Connection
) -> None:
    add_bot_game(connection, SCHOLARS_MATE)
    add_bot_game(connection, ["e4"], ending=None)

    refused = api_client.get("/api/review/games")
    maia_games = api_client.get("/api/review/games", params={"kind": "maia"}).json()

    assert refused.status_code == 409
    assert "Settings" in refused.json()["detail"]
    # The game in progress isn't listed.
    assert [game["opponent"] for game in maia_games] == ["Maia"]
    assert maia_games[0]["opponent_rating"] == 1500


def test_listed_games_are_filtered_by_kind_and_show_their_review(
    api_client: TestClient,
    connection: sqlite3.Connection,
    fake_chesscom: FakeChesscom,
    waker: WakeCounter,
) -> None:
    connect_chesscom(
        api_client,
        fake_chesscom,
        [
            make_game("old", "me_player", "a", end_time=1_700_000_000),
            make_game(
                "new", "b", "me_player", "resigned", "win", end_time=1_700_100_000
            ),
            make_game("quick", "me_player", "c", time_class="blitz"),
        ],
    )
    request_review(api_client, "chesscom", "old")
    worker_with(FakeStockfish(), connection).review_next(connection)
    api_client.post("/api/review/games/chesscom/old/think-first/reveal")

    rapid = api_client.get("/api/review/games").json()
    everything = api_client.get("/api/review/games", params={"kind": "all"}).json()

    assert [game["game_id"] for game in rapid] == ["new", "old"]
    assert rapid[0]["color"] == "black"
    assert rapid[0]["result"] == "win"
    assert rapid[0]["review_status"] is None
    assert rapid[1]["review_status"] == "done"
    assert rapid[1]["my_accuracy"] is not None
    assert len(everything) == 3


def test_a_review_goes_away_with_its_game(
    api_client: TestClient,
    connection: sqlite3.Connection,
    fake_chesscom: FakeChesscom,
    waker: WakeCounter,
) -> None:
    connect_chesscom(api_client, fake_chesscom, [make_game("g1", "me_player", "a")])
    request_review(api_client, "chesscom", "g1")
    fake_chesscom.add_player("someone_else")

    # Connecting another account removes the old account's games.
    api_client.put("/api/chesscom/account", json={"username": "someone_else"})

    assert connection.execute("SELECT COUNT(*) FROM game_review").fetchone()[0] == 0


def test_the_worker_thread_reviews_what_is_queued_then_stops(tmp_path: Path) -> None:
    path = tmp_path / "worker.db"
    connection = db.connect(path)
    db.migrate(connection)
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    engine = FakeStockfish()
    worker = ReviewWorker(connect=lambda: db.connect(path), open_engine=lambda: engine)
    worker.start()

    store.queue_review(connection, store.GameKey("bot", str(game_id)), 1000, 1)
    worker.wake()
    review = None
    for _ in range(200):
        review = store.load_review(connection, store.GameKey("bot", str(game_id)))
        if review is not None and review.finished_at is not None:
            break
        time.sleep(0.01)
    worker.stop()
    connection.close()

    assert review is not None and review.finished_at is not None
    assert engine.closed


def test_real_stockfish_finds_the_blunder_in_scholars_mate(
    connection: sqlite3.Connection,
) -> None:
    game_id = add_bot_game(connection, SCHOLARS_MATE)
    key = store.GameKey("bot", str(game_id))
    # A small search finds a mate in one.
    store.queue_review(connection, key, nodes=20_000, queued_at=1)
    worker = ReviewWorker(connect=lambda: connection)
    try:
        worker.review_next(connection)
    finally:
        worker.stop()

    review = store.load_review(connection, key)
    assert review is not None
    if review.error and "PATH" in review.error:
        pytest.skip("Stockfish isn't installed. Run brew install stockfish.")
    positions = store.load_positions(connection, review.id)
    assert review.finished_at is not None
    assert positions[6].mate == 1
