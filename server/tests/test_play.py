import sqlite3
from typing import Any

import chess
import chess.engine
import chess.pgn
import httpx2
import pytest
from fastapi.testclient import TestClient

from chess_trainer import engines
from chess_trainer.main import app
from chess_trainer.play import store
from chess_trainer.play.game import (
    Ending,
    Result,
    TimeControl,
    parse_time_control,
    timeout_ending,
)
from chess_trainer.play.routes import get_players

Message = dict[str, Any]


class ScriptedEngine:
    """Plays the moves it's given in order, then the first legal move."""

    def __init__(self) -> None:
        self.moves: list[str] = []
        self.ratings: list[int | None] = []
        self.failure: Exception | None = None

    def choose_move(self, board: chess.Board, rating: int | None) -> chess.Move:
        if self.failure is not None:
            raise self.failure
        self.ratings.append(rating)
        if self.moves:
            return board.parse_uci(self.moves.pop(0))
        return next(iter(board.legal_moves))


@pytest.fixture
def maia() -> ScriptedEngine:
    return ScriptedEngine()


@pytest.fixture
def stockfish() -> ScriptedEngine:
    return ScriptedEngine()


@pytest.fixture
def play(
    api_client: TestClient, maia: ScriptedEngine, stockfish: ScriptedEngine
) -> TestClient:
    players = {"maia": maia, "stockfish": stockfish}
    app.dependency_overrides[get_players] = lambda: players
    return api_client


def start(
    client: TestClient,
    color: str = "white",
    time_control: str | None = "600",
    rating: int | None = 1500,
    opponent: str = "maia",
    fen: str | None = None,
) -> Message:
    response = client.post(
        "/api/play/games",
        json={
            "opponent": opponent,
            "rating": rating,
            "color": color,
            "time_control": time_control,
            "fen": fen,
        },
    )
    assert response.status_code == 200, response.text
    game: Message = response.json()
    return game


def move(
    client: TestClient, game: Message, uci: str, clock_ms: int | None = None
) -> httpx2.Response:
    return client.post(
        f"/api/play/games/{game['id']}/moves",
        json={"uci": uci, "clock_ms": clock_ms},
    )


def play_moves(client: TestClient, game: Message, ucis: list[str]) -> Message:
    for uci in ucis:
        response = move(client, game, uci)
        assert response.status_code == 200, response.text
    last: Message = response.json()
    return last


def current(client: TestClient) -> Message | None:
    game: Message | None = client.get("/api/play/games/current").json()
    return game


def sans(game: Message) -> list[str]:
    return [played["san"] for played in game["moves"]]


def test_time_control_reads_chesscom_format() -> None:
    assert parse_time_control("600") == TimeControl(600_000, 0)
    assert parse_time_control("900+10") == TimeControl(900_000, 10_000)
    for text in ["0", "10+", "ten"]:
        with pytest.raises(ValueError):
            parse_time_control(text)


def test_start_as_white_waits_for_my_move(
    play: TestClient, maia: ScriptedEngine
) -> None:
    game = start(play, "white", "600")

    assert game["moves"] == []
    assert game["fen"] == chess.STARTING_FEN
    assert game["clocks"] == {"white_ms": 600_000, "black_ms": 600_000}
    assert game["result"] is None
    assert '[White "Me"]' in game["pgn"]
    assert '[Black "Maia 1500"]' in game["pgn"]
    assert maia.ratings == []


def test_maia_moves_first_when_i_play_black(
    play: TestClient, maia: ScriptedEngine
) -> None:
    maia.moves = ["e2e4"]

    game = start(play, "black", None, rating=1200)

    assert sans(game) == ["e4"]
    assert game["clocks"] is None
    assert maia.ratings == [1200]


def test_my_move_and_maia_reply_are_saved_with_clocks(
    play: TestClient, maia: ScriptedEngine
) -> None:
    maia.moves = ["e7e5"]
    game = start(play, "white", "600")

    after = move(play, game, "e2e4", clock_ms=595_000).json()

    assert sans(after) == ["e4", "e5"]
    assert after["moves"][0]["clock_ms"] == 595_000
    assert "[%clk 0:09:55]" in after["pgn"]
    assert after["clocks"]["white_ms"] == 595_000
    # The fake answers at once, so Maia's clock barely moves.
    assert 599_000 < after["clocks"]["black_ms"] <= 600_000
    assert current(play) == after


def test_increment_is_added_after_each_move(play: TestClient) -> None:
    game = start(play, "white", "60+2")

    after = move(play, game, "e2e4", clock_ms=50_000).json()

    assert after["moves"][0]["clock_ms"] == 52_000
    assert after["clocks"]["black_ms"] > 61_000


def test_the_page_cannot_give_me_more_time_than_i_had(play: TestClient) -> None:
    game = start(play, "white", "600")

    after = move(play, game, "e2e4", clock_ms=900_000).json()

    assert after["clocks"]["white_ms"] == 600_000


def test_a_game_with_a_clock_needs_my_clock_time(play: TestClient) -> None:
    game = start(play, "white", "600")

    response = move(play, game, "e2e4")

    assert response.status_code == 400
    assert response.json()["detail"] == "Send your clock time with each move."


def test_illegal_move_is_refused_and_nothing_is_saved(play: TestClient) -> None:
    game = start(play, "white", None)

    response = move(play, game, "e2e5")

    assert response.status_code == 400
    assert response.json()["detail"] == "e2e5 isn't legal in this position."
    assert current(play) == game


def test_only_one_game_can_be_in_progress(play: TestClient) -> None:
    start(play)

    response = play.post("/api/play/games", json={"rating": 1500, "color": "white"})

    assert response.status_code == 409
    assert response.json()["detail"] == "Finish or resign the game in progress first."


def test_database_refuses_a_second_game_in_progress(
    connection: sqlite3.Connection,
) -> None:
    def insert() -> int:
        return store.insert_game(
            connection,
            engine="maia3-5m",
            engine_rating=1500,
            color="white",
            time_control=None,
            started_at=0,
            pgn="*",
        )

    insert()

    with pytest.raises(store.GameInProgressError):
        insert()


def test_my_checkmate_ends_the_game_without_asking_maia(
    play: TestClient, maia: ScriptedEngine
) -> None:
    # Scholar's mate: 1. e4 e5 2. Bc4 Nc6 3. Qh5 Nf6 4. Qxf7#
    maia.moves = ["e7e5", "b8c6", "g8f6"]
    game = start(play, "white", None)

    final = play_moves(play, game, ["e2e4", "f1c4", "d1h5", "h5f7"])

    assert sans(final)[-1] == "Qxf7#"
    assert (final["result"], final["result_reason"]) == ("win", "checkmated")
    assert final["ended_at"] is not None
    assert '[Result "1-0"]' in final["pgn"]
    assert len(maia.ratings) == 3
    assert current(play) is None


def test_maia_checkmating_me_is_a_loss(play: TestClient, maia: ScriptedEngine) -> None:
    # Fool's mate: 1. f3 e5 2. g4 Qh4#
    maia.moves = ["e7e5", "d8h4"]
    game = start(play, "white", None)

    final = play_moves(play, game, ["f2f3", "g2g4"])

    assert (final["result"], final["result_reason"]) == ("loss", "checkmated")
    assert '[Result "0-1"]' in final["pgn"]


def test_repetition_draws_only_once_the_position_repeats(
    play: TestClient, maia: ScriptedEngine
) -> None:
    # The starting position comes back after Black's second and fourth moves.
    # After my fourth move, Black could repeat it a third time, which a draw
    # claim would already count. Chess.com waits until it happens.
    maia.moves = ["g8f6", "f6g8", "g8f6", "f6g8"]
    game = start(play, "white", None)

    final = play_moves(play, game, ["g1f3", "f3g1", "g1f3", "f3g1"])

    assert len(final["moves"]) == 8
    assert (final["result"], final["result_reason"]) == ("draw", "repetition")
    assert '[Result "1/2-1/2"]' in final["pgn"]


def test_resigning_is_a_loss_and_lets_a_new_game_start(play: TestClient) -> None:
    game = start(play, "black")

    response = play.post(
        f"/api/play/games/{game['id']}/end", json={"reason": "resigned"}
    )

    ended = response.json()
    assert (ended["result"], ended["result_reason"]) == ("loss", "resigned")
    assert '[Result "1-0"]' in ended["pgn"]
    assert current(play) is None
    start(play)


def test_finished_games_are_listed_newest_first(play: TestClient) -> None:
    for rating in [1200, 1800]:
        game = start(play, "black", rating=rating)
        play.post(f"/api/play/games/{game['id']}/end", json={"reason": "resigned"})
    start(play)

    listed = play.get("/api/play/games").json()

    assert [game["engine_rating"] for game in listed] == [1800, 1200]
    assert listed[0]["result"] == "loss"
    assert listed[0]["result_reason"] == "resigned"
    assert "pgn" not in listed[0]


def add_finished_game(
    connection: sqlite3.Connection,
    rating: int,
    result: Result,
    time_control: str | None = "600",
    engine: str = engines.MAIA_MODEL,
    start_fen: str | None = None,
) -> None:
    game_id = store.insert_game(
        connection,
        engine=engine,
        engine_rating=rating,
        color="white",
        time_control=time_control,
        started_at=1_800_000_000,
        pgn=str(chess.pgn.Game()),
        start_fen=start_fen,
    )
    ending = Ending(result, "resigned" if result == "loss" else "checkmated")
    store.save_game(connection, game_id, "*", ending, 1_800_000_000 + game_id)


def test_maia_level_starts_from_the_guess(play: TestClient) -> None:
    level = play.get("/api/play/maia-level").json()

    assert level == {
        "rating": 1500,
        "uncertainty": 246,
        "games": 0,
        "even_rating": 1500,
        "training_rating": 1600,
    }


def test_maia_level_counts_only_finished_timed_games_against_this_maia(
    play: TestClient, connection: sqlite3.Connection
) -> None:
    add_finished_game(connection, 1500, "win")
    add_finished_game(connection, 1500, "win", time_control="900+10")
    add_finished_game(connection, 1500, "loss", time_control=None)
    add_finished_game(connection, 1500, "loss", engine="maia3-23m")
    add_finished_game(connection, 1500, "loss", start_fen=KING_AND_PAWN)
    start(play, rating=2000)

    level = play.get("/api/play/maia-level").json()

    # Two wins and the two guessed draws: 3 points of 4 against 1500 is about
    # 1500 + 400 · log10(3).
    assert level["games"] == 2
    assert level["rating"] == 1691
    assert level["even_rating"] == 1700
    assert level["training_rating"] == 1800


def test_running_out_of_time_is_a_loss(play: TestClient) -> None:
    game = start(play, "white", "600")

    response = play.post(
        f"/api/play/games/{game['id']}/end", json={"reason": "timeout"}
    )

    ended = response.json()
    assert (ended["result"], ended["result_reason"]) == ("loss", "timeout")


def test_timeout_needs_a_clock(play: TestClient) -> None:
    game = start(play, "white", None)

    response = play.post(
        f"/api/play/games/{game['id']}/end", json={"reason": "timeout"}
    )

    assert response.status_code == 400
    assert current(play) == game


def test_timeout_is_a_draw_when_the_opponent_cannot_mate() -> None:
    # White has a king and pawn, Black a bare king. Checked with python-chess.
    board = chess.Board("8/8/8/4k3/8/8/4P3/4K3 w - - 0 1")
    assert board.is_valid()

    assert timeout_ending(board, chess.WHITE) == Ending("draw", "timevsinsufficient")
    assert timeout_ending(board, chess.BLACK) == Ending("loss", "timeout")


def test_a_finished_game_refuses_moves(play: TestClient) -> None:
    game = start(play, "white", None)
    play.post(f"/api/play/games/{game['id']}/end", json={"reason": "resigned"})

    response = move(play, game, "e2e4")

    assert response.status_code == 409
    assert response.json()["detail"] == "That game is over."


def test_a_finished_game_can_be_loaded_for_analysis(play: TestClient) -> None:
    game = start(play, "white", None)
    play_moves(play, game, ["e2e4"])
    play.post(f"/api/play/games/{game['id']}/end", json={"reason": "resigned"})

    loaded = play.get(f"/api/play/games/{game['id']}").json()

    assert sans(loaded)[0] == "e4"
    assert loaded["result"] == "loss"


def test_unknown_game_is_not_found(play: TestClient) -> None:
    response = play.get("/api/play/games/99")

    assert response.status_code == 404
    assert response.json()["detail"] == "That game doesn't exist."


def test_abort_before_my_first_move_deletes_the_game(play: TestClient) -> None:
    game = start(play, "black")

    response = play.delete(f"/api/play/games/{game['id']}")

    assert response.status_code == 204
    assert play.get(f"/api/play/games/{game['id']}").status_code == 404
    assert current(play) is None


def test_abort_after_my_move_is_refused(play: TestClient) -> None:
    game = start(play, "white", None)
    play_moves(play, game, ["e2e4"])

    response = play.delete(f"/api/play/games/{game['id']}")

    assert response.status_code == 409
    assert response.json()["detail"] == "You've already moved, so resign instead."


def test_maia_failing_saves_nothing(play: TestClient, maia: ScriptedEngine) -> None:
    game = start(play, "white", None)
    maia.failure = chess.engine.EngineError("crashed")

    response = move(play, game, "e2e4")

    assert response.status_code == 503
    assert response.json()["detail"] == "Maia stopped unexpectedly. Try again."
    assert current(play) == game


def test_missing_maia_weights_say_how_to_fix_it(
    play: TestClient, maia: ScriptedEngine
) -> None:
    maia.failure = engines.EngineNotFoundError("run: uv run maia3-cache")

    response = play.post("/api/play/games", json={"rating": 1500, "color": "black"})

    assert response.status_code == 503
    assert "maia3-cache" in response.json()["detail"]
    assert current(play) is None


def test_start_refuses_a_rating_maia_cannot_play(play: TestClient) -> None:
    response = play.post("/api/play/games", json={"rating": 3000, "color": "white"})

    assert response.status_code == 422


# King and pawn against king, White to move. Checked with python-chess.
KING_AND_PAWN = "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"

# White to move mates with Ra8. Checked with python-chess.
BACK_RANK_MATE_IN_ONE = "6k1/5ppp/8/8/8/8/8/R5K1 w - - 0 1"


def test_a_game_can_start_from_a_position(play: TestClient) -> None:
    game = start(play, "white", None, fen=KING_AND_PAWN)

    assert game["start_fen"] == KING_AND_PAWN
    assert game["fen"] == KING_AND_PAWN
    assert '[FEN "8/8/8/4k3/8/8/4P3/4K3 w - - 0 1"]' in game["pgn"]
    assert '[SetUp "1"]' in game["pgn"]

    after = move(play, game, "e2e4").json()

    assert sans(after)[0] == "e4"


def test_the_engine_moves_first_when_the_position_has_it_to_move(
    play: TestClient, maia: ScriptedEngine
) -> None:
    maia.moves = ["e1d2"]

    game = start(play, "black", None, fen=KING_AND_PAWN)

    assert sans(game) == ["Kd2"]
    assert game["start_fen"] == KING_AND_PAWN


def test_the_usual_start_sent_as_a_fen_is_a_normal_game(
    play: TestClient, connection: sqlite3.Connection
) -> None:
    game = start(play, fen=chess.STARTING_FEN)

    assert "SetUp" not in game["pgn"]
    record = store.load_game(connection, game["id"])
    assert record is not None and record.start_fen is None


def test_an_engine_mate_on_its_first_move_ends_the_game(
    play: TestClient, stockfish: ScriptedEngine
) -> None:
    stockfish.moves = ["a1a8"]

    game = start(
        play,
        "black",
        None,
        rating=None,
        opponent="stockfish",
        fen=BACK_RANK_MATE_IN_ONE,
    )

    assert sans(game) == ["Ra8#"]
    assert (game["result"], game["result_reason"]) == ("loss", "checkmated")
    assert '[Result "1-0"]' in game["pgn"]
    assert current(play) is None


@pytest.mark.parametrize(
    ("fen", "detail"),
    [
        ("nonsense", "That FEN isn't a chess position."),
        # Black is in check with White to move.
        (
            "k7/8/8/8/8/8/8/R3K3 w - - 0 1",
            "That position can't come up in a real game.",
        ),
        # Two bare kings can't checkmate.
        ("8/8/8/8/8/8/8/K6k w - - 0 1", "The game is already over in that position."),
    ],
)
def test_start_refuses_a_position_that_cannot_be_played(
    play: TestClient, fen: str, detail: str
) -> None:
    response = play.post(
        "/api/play/games",
        json={"rating": 1500, "color": "white", "fen": fen},
    )

    assert response.status_code == 400
    assert response.json()["detail"] == detail
    assert current(play) is None


def test_stockfish_plays_without_a_rating(
    play: TestClient, maia: ScriptedEngine, stockfish: ScriptedEngine
) -> None:
    stockfish.moves = ["e7e5"]
    game = start(play, "white", None, rating=None, opponent="stockfish")

    after = move(play, game, "e2e4").json()

    assert sans(after) == ["e4", "e5"]
    assert after["engine"] == "stockfish"
    assert after["engine_rating"] is None
    assert after["opponent"] == "Stockfish"
    assert '[Black "Stockfish"]' in after["pgn"]
    assert stockfish.ratings == [None]
    assert maia.ratings == []


def test_stockfish_ignores_a_rating(play: TestClient) -> None:
    game = start(play, "white", None, rating=1500, opponent="stockfish")

    assert game["engine_rating"] is None


def test_maia_needs_a_rating(play: TestClient) -> None:
    response = play.post("/api/play/games", json={"color": "white"})

    assert response.status_code == 400
    assert response.json()["detail"] == "Pick a rating for Maia."


def test_finished_games_say_who_played_and_from_where(play: TestClient) -> None:
    game = start(play, "white", None, rating=None, opponent="stockfish")
    play.post(f"/api/play/games/{game['id']}/end", json={"reason": "resigned"})
    game = start(play, "white", None, fen=KING_AND_PAWN)
    play.post(f"/api/play/games/{game['id']}/end", json={"reason": "resigned"})

    listed = play.get("/api/play/games").json()

    assert [(game["opponent"], game["from_position"]) for game in listed] == [
        ("Maia 1500", True),
        ("Stockfish", False),
    ]
