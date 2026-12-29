import sqlite3
from collections.abc import Iterator, Sequence
from datetime import datetime
from pathlib import Path
from typing import Any

import chess
import chess.pgn
import pytest
from chess.engine import Cp, Score
from fastapi.testclient import TestClient

from chess_trainer.clock import get_now
from chess_trainer.main import app
from chess_trainer.openings.build import build_openings_database, parse_row
from chess_trainer.openings.lookup import get_openings_connection
from chess_trainer.review.routes import get_review_worker
from chess_trainer.weaknesses import facts as facts_module
from chess_trainer.weaknesses.facts import connect_facts, opening_family
from tests.fakes import FakeChesscom, make_game
from tests.test_review import (
    FakeStockfish,
    WakeCounter,
    connect_chesscom,
    worker_with,
)

Message = dict[str, Any]

DAY = 86_400
NOON = int(datetime(2027, 1, 4, 12).timestamp())

ITALIAN = ["e4", "e5", "Nf3", "Nc6", "Bc4"]
TWO_KNIGHTS = [*ITALIAN, "Nf6"]
SICILIAN = ["e4", "c5"]
UNNAMED = ["a3"]

# I play Black and leave my queen where the knight takes it.
QUEEN_HUNG = [*ITALIAN, "Qg5", "Nxg5"]
QUEEN_HUNG_PLY = 6


@pytest.fixture
def clock(api_client: TestClient) -> None:
    app.dependency_overrides[get_now] = lambda: NOON


@pytest.fixture
def opening_names(api_client: TestClient, tmp_path: Path) -> None:
    """Names three positions. It replaces api_client's empty openings."""
    path = tmp_path / "openings.db"
    rows = [
        ("B20", "Sicilian Defense", "1. e4 c5"),
        ("C50", "Italian Game", "1. e4 e5 2. Nf3 Nc6 3. Bc4"),
        ("C55", "Italian Game: Two Knights Defense", "1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6"),
    ]
    parsed = [
        parse_row({"eco": eco, "name": name, "pgn": pgn}) for eco, name, pgn in rows
    ]
    build_openings_database(path, [opening for opening in parsed if opening])

    def connect() -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(path, check_same_thread=False)
        yield connection
        connection.close()

    app.dependency_overrides[get_openings_connection] = connect


@pytest.fixture
def waker(api_client: TestClient) -> WakeCounter:
    counter = WakeCounter()
    app.dependency_overrides[get_review_worker] = lambda: counter
    return counter


def pgn_text(sans: Sequence[str], color: str, my_clocks: Sequence[float]) -> str:
    """A PGN with a clock time after each move. Mine come from `my_clocks`,
    then stay at 500 seconds. The opponent's are always 550."""
    game = chess.pgn.Game()
    node: chess.pgn.GameNode = game
    clocks = iter(my_clocks)
    for index, san in enumerate(sans):
        node = node.add_main_variation(node.board().parse_san(san))
        mine = (index % 2 == 0) == (color == "white")
        node.set_clock(next(clocks, 500.0) if mine else 550.0)
    return str(game)


def rapid_game(
    uuid: str,
    sans: Sequence[str] = ITALIAN,
    *,
    color: str = "white",
    result: str = "win",
    lost_by: str = "resigned",
    my_clocks: Sequence[float] = (),
    end_time: int = NOON - DAY,
    time_class: str = "rapid",
    time_control: str = "600",
    rated: bool = True,
) -> Message:
    """A Chess.com game of mine. `color` and `result` are from my side."""
    mine = {"win": "win", "loss": lost_by, "draw": "agreed"}[result]
    theirs = {"win": lost_by, "loss": "win", "draw": "agreed"}[result]
    if color == "white":
        game = make_game(uuid, "me_player", "them", mine, theirs)
    else:
        game = make_game(uuid, "them", "me_player", theirs, mine)
    game.update(
        pgn=pgn_text(sans, color, my_clocks),
        end_time=end_time,
        time_class=time_class,
        time_control=time_control,
        rated=rated,
    )
    return game


def results(prefix: str, wins: int, losses: int, **game: Any) -> list[Message]:
    """That many won and lost games, alike in everything else."""
    outcomes = ["win"] * wins + ["loss"] * losses
    return [
        rapid_game(f"{prefix}-{number}", result=outcome, **game)
        for number, outcome in enumerate(outcomes)
    ]


def read_games(client: TestClient) -> Message:
    response = client.post("/api/weaknesses/facts")
    assert response.status_code == 200, response.text
    progress: Message = response.json()
    return progress


def report(client: TestClient, window: str = "12m") -> Message:
    response = client.get("/api/weaknesses", params={"window": window})
    assert response.status_code == 200, response.text
    body: Message = response.json()
    return body


def saved_facts(facts_path: Path) -> dict[str, sqlite3.Row]:
    connection = connect_facts(facts_path)
    rows = connection.execute("SELECT * FROM game_fact").fetchall()
    connection.close()
    return {row["uuid"]: row for row in rows}


def review_and_reveal(
    client: TestClient,
    connection: sqlite3.Connection,
    uuid: str,
    engine: FakeStockfish,
    reveal: bool = True,
) -> None:
    path = f"/api/review/games/chesscom/{uuid}/think-first"
    assert client.post(path).status_code == 200
    worker_with(engine, connection).review_next(connection)
    if reveal:
        assert client.post(f"{path}/reveal").status_code == 200


def queen_hung_engine() -> FakeStockfish:
    # Level until 3... Qg5, which leaves White nine pawns up. Stockfish
    # wanted 3... d6, and answers the queen move by taking it.
    scores: dict[int, Score] = {6: Cp(900), 7: Cp(900)}
    return FakeStockfish(scores, lines={5: "d7d6", 6: "f3g5 g8h6"})


def test_reading_a_game_saves_its_opening_and_my_lowest_clock(
    api_client: TestClient,
    fake_chesscom: FakeChesscom,
    facts_path: Path,
    opening_names: None,
) -> None:
    connect_chesscom(
        api_client,
        fake_chesscom,
        [
            rapid_game("knights", TWO_KNIGHTS, my_clocks=[590, 300, 45]),
            rapid_game("sicilian", SICILIAN, color="black", result="loss"),
            rapid_game("odd", UNNAMED, result="draw"),
        ],
    )

    progress = read_games(api_client)

    assert progress == {"done": 3, "total": 3}
    saved = saved_facts(facts_path)
    knights, sicilian, odd = saved["knights"], saved["sicilian"], saved["odd"]
    assert knights["opening_name"] == "Italian Game: Two Knights Defense"
    assert knights["opening_family"] == "Italian Game"
    # 45 seconds of ten minutes.
    assert knights["lowest_clock"] == pytest.approx(0.075)
    assert (knights["color"], knights["result"]) == ("white", "win")
    assert sicilian["opening_family"] == "Sicilian Defense"
    assert (sicilian["color"], sicilian["result"]) == ("black", "loss")
    assert sicilian["result_reason"] == "resigned"
    assert odd["opening_name"] is None
    assert odd["opening_family"] is None


def test_games_are_read_a_batch_at_a_time_newest_first(
    api_client: TestClient,
    fake_chesscom: FakeChesscom,
    facts_path: Path,
    opening_names: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("chess_trainer.weaknesses.routes.FACTS_PER_REQUEST", 2)
    connect_chesscom(
        api_client,
        fake_chesscom,
        [
            rapid_game("oldest", end_time=NOON - 3 * DAY),
            rapid_game("newest", end_time=NOON - DAY),
            rapid_game("middle", end_time=NOON - 2 * DAY),
        ],
    )

    first = read_games(api_client)
    after_first = set(saved_facts(facts_path))
    second = read_games(api_client)
    third = read_games(api_client)

    assert first == {"done": 2, "total": 3}
    assert after_first == {"newest", "middle"}
    assert second == third == {"done": 3, "total": 3}


def test_a_game_is_read_only_once(
    api_client: TestClient,
    fake_chesscom: FakeChesscom,
    opening_names: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connect_chesscom(api_client, fake_chesscom, [rapid_game("only")])
    read_games(api_client)

    def unreadable(text: str) -> chess.pgn.Game:
        raise AssertionError("The game was read again.")

    monkeypatch.setattr("chess_trainer.weaknesses.facts.read_pgn", unreadable)

    assert read_games(api_client) == {"done": 1, "total": 1}


def test_reading_games_needs_opening_names(
    api_client: TestClient, fake_chesscom: FakeChesscom
) -> None:
    connect_chesscom(api_client, fake_chesscom, [rapid_game("only")])

    response = api_client.post("/api/weaknesses/facts")

    assert response.status_code == 503
    assert response.json()["detail"] == (
        "Opening names aren't built yet. Run: make openings"
    )


@pytest.mark.parametrize("method", ["get", "post"])
def test_the_report_needs_a_connected_account(
    api_client: TestClient, method: str
) -> None:
    path = "/api/weaknesses" if method == "get" else "/api/weaknesses/facts"

    response = api_client.request(method, path)

    assert response.status_code == 409
    assert response.json()["detail"] == (
        "Connect a Chess.com account in Settings first."
    )


def test_openings_are_grouped_by_family_and_color_costliest_first(
    api_client: TestClient,
    fake_chesscom: FakeChesscom,
    opening_names: None,
    clock: None,
) -> None:
    connect_chesscom(
        api_client,
        fake_chesscom,
        [
            # With White I score 55%: 30% in the Italian, 80% against the
            # Sicilian.
            *results("italian", 1, 3, sans=ITALIAN),
            *results("knights", 2, 4, sans=TWO_KNIGHTS),
            *results("sicilian", 8, 2, sans=SICILIAN),
            # With Black I score 50%, in the Sicilian and outside it.
            *results("black", 5, 5, sans=SICILIAN, color="black"),
            *results("odd", 1, 1, sans=UNNAMED, color="black"),
        ],
    )
    read_games(api_client)

    openings = report(api_client)["openings"]

    assert openings["white"] == {
        "games": 20,
        "wins": 11,
        "draws": 0,
        "losses": 9,
        "score": 55.0,
    }
    assert openings["black"]["score"] == 50.0
    assert [
        (group["family"], group["color"], group["games"], group["score"])
        for group in openings["groups"]
    ] == [
        ("Italian Game", "white", 10, 30.0),
        ("Sicilian Defense", "black", 10, 50.0),
        ("Sicilian Defense", "white", 10, 80.0),
    ]
    assert [group["points_lost"] for group in openings["groups"]] == [2.5, 0.0, -2.5]
    # Only a line with enough games of its own is listed.
    italian = openings["groups"][0]
    assert italian["variations"] == [
        {
            "name": "Italian Game: Two Knights Defense",
            "games": 6,
            "wins": 2,
            "draws": 0,
            "losses": 4,
            "score": 33.3,
        }
    ]
    # The two games with no named opening.
    assert openings["other_games"] == 2


def test_an_opening_with_few_games_is_left_out(
    api_client: TestClient,
    fake_chesscom: FakeChesscom,
    opening_names: None,
    clock: None,
) -> None:
    connect_chesscom(
        api_client, fake_chesscom, results("sicilian", 0, 9, sans=SICILIAN)
    )
    read_games(api_client)

    openings = report(api_client)["openings"]

    assert openings["groups"] == []
    assert openings["white"]["games"] == 9
    assert openings["other_games"] == 9


def test_the_report_covers_rated_rapid_games_in_its_window(
    api_client: TestClient,
    fake_chesscom: FakeChesscom,
    opening_names: None,
    clock: None,
) -> None:
    connect_chesscom(
        api_client,
        fake_chesscom,
        [
            rapid_game("recent", end_time=NOON - 30 * DAY),
            rapid_game("months-ago", end_time=NOON - 200 * DAY),
            rapid_game("years-ago", end_time=NOON - 800 * DAY),
            rapid_game("blitz", time_class="blitz", time_control="180"),
            rapid_game("unrated", rated=False),
        ],
    )
    read_games(api_client)

    three_months = report(api_client, "3m")
    twelve_months = report(api_client)
    all_time = report(api_client, "all")

    assert (three_months["games"], three_months["since"]) == (1, NOON - 90 * DAY)
    assert (twelve_months["games"], twelve_months["window"]) == (2, "12m")
    assert (all_time["games"], all_time["since"]) == (3, None)


def test_games_not_read_yet_are_counted_as_missing(
    api_client: TestClient,
    fake_chesscom: FakeChesscom,
    opening_names: None,
    clock: None,
) -> None:
    connect_chesscom(api_client, fake_chesscom, [rapid_game("a"), rapid_game("b")])

    before = report(api_client)
    read_games(api_client)
    after = report(api_client)

    assert (before["games"], before["missing_games"]) == (0, 2)
    assert (after["games"], after["missing_games"]) == (2, 0)


def test_time_trouble_compares_games_where_my_clock_ran_low(
    api_client: TestClient,
    fake_chesscom: FakeChesscom,
    opening_names: None,
    clock: None,
) -> None:
    # Under a minute of ten is under a tenth.
    low = [400, 59]
    connect_chesscom(
        api_client,
        fake_chesscom,
        [
            rapid_game("low-win", my_clocks=low),
            rapid_game("low-loss", result="loss", my_clocks=low),
            rapid_game("flagged", result="loss", lost_by="timeout", my_clocks=low),
            rapid_game("calm-win", my_clocks=[400, 60]),
            rapid_game("calm-draw", result="draw"),
        ],
    )
    read_games(api_client)

    time_trouble = report(api_client)["time_trouble"]

    assert time_trouble["low"] == {
        "games": 3,
        "wins": 1,
        "draws": 0,
        "losses": 2,
        "score": 33.3,
    }
    assert time_trouble["rest"] == {
        "games": 2,
        "wins": 1,
        "draws": 1,
        "losses": 0,
        "score": 75.0,
    }
    assert time_trouble["lost_on_time"] == 1


def test_reviewed_games_give_mistakes_by_phase_and_clock_and_hung_pieces(
    api_client: TestClient,
    connection: sqlite3.Connection,
    fake_chesscom: FakeChesscom,
    opening_names: None,
    clock: None,
    waker: WakeCounter,
) -> None:
    connect_chesscom(
        api_client,
        fake_chesscom,
        [
            rapid_game(
                "hung",
                QUEEN_HUNG,
                color="black",
                result="loss",
                # I hang the queen with 30 seconds left.
                my_clocks=[580, 570, 30],
            )
        ],
    )
    review_and_reveal(api_client, connection, "hung", queen_hung_engine())

    reviewed = report(api_client)["reviewed"]

    assert reviewed == {
        "games": 1,
        "phases": [{"phase": "opening", "moves": 3, "mistakes": 1}],
        "low_clock": {"moves": 1, "mistakes": 1},
        "enough_clock": {"moves": 2, "mistakes": 0},
        "mistakes": 1,
        "hung": 1,
    }


def test_a_mistake_that_loses_no_material_at_once_isnt_a_hung_piece(
    api_client: TestClient,
    connection: sqlite3.Connection,
    fake_chesscom: FakeChesscom,
    opening_names: None,
    clock: None,
    waker: WakeCounter,
) -> None:
    connect_chesscom(
        api_client,
        fake_chesscom,
        [rapid_game("slow", QUEEN_HUNG, color="black", result="loss")],
    )
    # The same blunder on the scores, but Stockfish's reply takes nothing.
    scores: dict[int, Score] = {6: Cp(900), 7: Cp(900)}
    engine = FakeStockfish(scores, lines={5: "d7d6", 6: "d2d3 g5g2"})
    review_and_reveal(api_client, connection, "slow", engine)

    reviewed = report(api_client)["reviewed"]

    assert (reviewed["mistakes"], reviewed["hung"]) == (1, 0)


def test_a_game_i_havent_revealed_stays_out_of_the_reviewed_part(
    api_client: TestClient,
    connection: sqlite3.Connection,
    fake_chesscom: FakeChesscom,
    opening_names: None,
    clock: None,
    waker: WakeCounter,
) -> None:
    connect_chesscom(
        api_client,
        fake_chesscom,
        [rapid_game("hidden", QUEEN_HUNG, color="black", result="loss")],
    )
    review_and_reveal(
        api_client, connection, "hidden", queen_hung_engine(), reveal=False
    )

    hidden = report(api_client)["reviewed"]
    path = "/api/review/games/chesscom/hidden/think-first/reveal"
    assert api_client.post(path).status_code == 200
    shown = report(api_client)["reviewed"]

    assert (hidden["games"], hidden["mistakes"], hidden["phases"]) == (0, 0, [])
    assert (shown["games"], shown["mistakes"]) == (1, 1)


def test_facts_from_another_account_are_ignored(
    api_client: TestClient,
    fake_chesscom: FakeChesscom,
    facts_path: Path,
    opening_names: None,
    clock: None,
) -> None:
    connect_chesscom(api_client, fake_chesscom, [rapid_game("mine")])
    read_games(api_client)
    connection = connect_facts(facts_path)
    with connection:
        connection.execute(
            """
            INSERT INTO game_fact
            SELECT 'theirs', 'someone_else', end_time, time_class, rated, color,
                result, result_reason, opening_name, opening_family, lowest_clock
            FROM game_fact
            """
        )
    connection.close()

    assert report(api_client)["games"] == 1
    assert read_games(api_client) == {"done": 1, "total": 1}


def test_a_file_from_another_version_starts_over(tmp_path: Path) -> None:
    path = tmp_path / "game_facts.db"
    row = "'a', 'me', 1, 'rapid', 1, 'white', 'win', 'resigned', NULL, NULL, NULL"
    first = connect_facts(path)
    with first:
        first.execute(f"INSERT INTO game_fact VALUES ({row})")
    first.close()

    same_version = connect_facts(path)
    (kept,) = same_version.execute("SELECT count(*) FROM game_fact").fetchone()
    with same_version:
        same_version.execute("PRAGMA user_version = 0")
    same_version.close()
    other_version = connect_facts(path)
    (left,) = other_version.execute("SELECT count(*) FROM game_fact").fetchone()
    (version,) = other_version.execute("PRAGMA user_version").fetchone()
    other_version.close()

    assert kept == 1
    assert left == 0
    assert version == facts_module.FACTS_VERSION


def test_a_game_that_cant_be_read_or_has_no_clock_still_gets_facts(
    api_client: TestClient,
    connection: sqlite3.Connection,
    fake_chesscom: FakeChesscom,
    facts_path: Path,
    opening_names: None,
) -> None:
    connect_chesscom(
        api_client,
        fake_chesscom,
        [
            rapid_game("broken"),
            rapid_game("daily", time_class="daily", time_control="1/86400"),
        ],
    )
    with connection:
        # An illegal move. Text without any moves would read as an empty game.
        connection.execute(
            "UPDATE chesscom_game SET pgn = '1. e4 e5 2. Ke3 *' WHERE uuid = 'broken'"
        )

    progress = read_games(api_client)

    saved = saved_facts(facts_path)
    assert progress == {"done": 2, "total": 2}
    assert saved["broken"]["opening_name"] is None
    assert saved["broken"]["lowest_clock"] is None
    assert saved["daily"]["opening_family"] == "Italian Game"
    assert saved["daily"]["lowest_clock"] is None


def test_an_openings_family_is_its_name_before_the_colon() -> None:
    assert opening_family("Italian Game: Two Knights Defense") == "Italian Game"
    assert opening_family("Sicilian Defense") == "Sicilian Defense"
