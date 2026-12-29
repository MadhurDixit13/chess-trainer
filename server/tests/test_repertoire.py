import sqlite3
from typing import Any

import chess
import pytest
from fastapi.testclient import TestClient

from chess_trainer.clock import get_now
from chess_trainer.main import app

Message = dict[str, Any]

NOW = 1_800_000_000

# Three chapters, as a Lichess study exports them. The last starts from a
# position of its own.
STUDY = """[Event "My Black repertoire: Italian"]
[Site "https://lichess.org/study/abc/def"]

1. e4 e5 2. Nf3 Nc6 3. Bc4 Bc5 { The Giuoco Piano. [%cal Gc5f2] } 4. c3
(4. d3 Nf6 $1) 4... Nf6 *

[Event "My Black repertoire: Scotch"]

1. e4 e5 2. Nf3 Nc6 3. d4 exd4 4. Nxd4 Nf6 { Hit e4 at once. } *

[Event "My Black repertoire: A position"]
[FEN "r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3"]
[SetUp "1"]

3. Bb5 a6 *
"""


class Clock:
    def __init__(self) -> None:
        self.now = NOW


@pytest.fixture
def clock(api_client: TestClient) -> Clock:
    fake = Clock()
    app.dependency_overrides[get_now] = lambda: fake.now
    return fake


def line(*sans: str) -> list[str]:
    """A line's moves as UCI, from the usual start."""
    board = chess.Board()
    return [board.push_san(san).uci() for san in sans]


def load(client: TestClient, name: str = "white") -> Message:
    response = client.get(f"/api/repertoires/{name}")
    assert response.status_code == 200, response.text
    repertoire: Message = response.json()
    return repertoire


def post(client: TestClient, path: str, body: Message) -> Any:
    return client.post(f"/api/repertoires/{path}", json=body)


def add(client: TestClient, name: str, *sans: str) -> Message:
    response = post(client, f"{name}/lines", {"moves": line(*sans)})
    assert response.status_code == 200, response.text
    repertoire: Message = response.json()
    return repertoire


def import_pgn(client: TestClient, name: str, pgn: str) -> Message:
    response = post(client, f"{name}/import", {"pgn": pgn})
    assert response.status_code == 200, response.text
    report: Message = response.json()
    return report


def moves_of(repertoire: Message) -> list[tuple[int | None, str]]:
    return [(move["parent"], move["san"]) for move in repertoire["moves"]]


def test_a_repertoire_starts_empty(api_client: TestClient, clock: Clock) -> None:
    white = load(api_client, "white")
    black = load(api_client, "black-e4")

    assert white["moves"] == []
    assert white["start_fen"] == chess.STARTING_FEN
    assert (white["name"], white["color"]) == ("white", "white")
    assert white["updated_at"] is None
    assert '[Event "Repertoire: White"]' in white["pgn"]
    assert (black["name"], black["color"]) == ("black-e4", "black")
    assert load(api_client, "black-other")["color"] == "black"


def test_a_line_is_saved_as_pgn(api_client: TestClient, clock: Clock) -> None:
    added = add(api_client, "white", "e4", "e5", "Nf3")

    saved = load(api_client)
    assert added == saved
    assert moves_of(saved) == [(None, "e4"), (0, "e5"), (1, "Nf3")]
    assert [move["uci"] for move in saved["moves"]] == ["e2e4", "e7e5", "g1f3"]
    assert "1. e4 e5 2. Nf3 *" in saved["pgn"]
    assert saved["updated_at"] == NOW


def test_a_second_line_branches_off_as_a_side_variation(
    api_client: TestClient, clock: Clock
) -> None:
    add(api_client, "white", "e4", "e5", "Nf3")

    repertoire = add(api_client, "white", "e4", "c5")

    # A parent comes before its children, and its first child is the main
    # line.
    assert moves_of(repertoire) == [
        (None, "e4"),
        (0, "e5"),
        (0, "c5"),
        (1, "Nf3"),
    ]
    assert "1. e4 e5 ( 1... c5 ) 2. Nf3 *" in repertoire["pgn"]


def test_a_line_thats_already_there_changes_nothing(
    api_client: TestClient, clock: Clock
) -> None:
    first = add(api_client, "white", "e4", "e5", "Nf3")
    clock.now = NOW + 60

    again = add(api_client, "white", "e4", "e5")

    assert again == first
    assert again["updated_at"] == NOW


@pytest.mark.parametrize("moves", [["e2e5"], ["e2e4", "e2e4"], ["castle"]])
def test_a_line_with_an_illegal_move_is_refused(
    api_client: TestClient, clock: Clock, moves: list[str]
) -> None:
    response = post(api_client, "white/lines", {"moves": moves})

    assert response.status_code == 400
    assert response.json()["detail"] == f"{moves[-1]} isn't legal there."
    assert load(api_client)["moves"] == []
    # The refused change holds no lock, so the next one goes through.
    assert len(add(api_client, "white", "d4")["moves"]) == 1


def test_each_black_repertoire_takes_only_its_own_first_moves(
    api_client: TestClient, clock: Clock
) -> None:
    queens_pawn = post(api_client, "black-e4/lines", {"moves": line("d4", "d5")})
    kings_pawn = post(api_client, "black-other/lines", {"moves": line("e4", "e5")})

    assert queens_pawn.status_code == 400
    assert queens_pawn.json()["detail"] == (
        "Lines here start with 1. e4. Other first moves have their own tab."
    )
    assert kings_pawn.status_code == 400
    assert kings_pawn.json()["detail"] == (
        "1. e4 has its own tab. Lines here start with any other move."
    )
    assert len(add(api_client, "black-e4", "e4", "e5")["moves"]) == 2
    assert len(add(api_client, "black-other", "c4", "e5")["moves"]) == 2
    # White plays any first move, and each repertoire is its own.
    assert len(add(api_client, "white", "d4")["moves"]) == 1


def test_deleting_a_move_takes_everything_after_it(
    api_client: TestClient, clock: Clock
) -> None:
    add(api_client, "white", "e4", "e5", "Nf3", "Nc6")
    add(api_client, "white", "e4", "c5")

    response = post(api_client, "white/lines/delete", {"moves": line("e4", "e5")})

    assert response.status_code == 200, response.text
    assert moves_of(response.json()) == [(None, "e4"), (0, "c5")]
    assert load(api_client) == response.json()


@pytest.mark.parametrize("action", ["delete", "promote"])
def test_a_move_that_isnt_there_cant_be_changed(
    api_client: TestClient, clock: Clock, action: str
) -> None:
    before = add(api_client, "white", "e4", "e5")

    response = post(api_client, f"white/lines/{action}", {"moves": line("e4", "c5")})

    assert response.status_code == 404
    assert response.json()["detail"] == "That move isn't in the repertoire any more."
    assert load(api_client) == before


def test_promoting_a_line_makes_it_the_first_choice_all_the_way_down(
    api_client: TestClient, clock: Clock
) -> None:
    add(api_client, "white", "e4", "e5", "Nf3")
    add(api_client, "white", "e4", "c5", "Nf3")
    add(api_client, "white", "e4", "c5", "c3")

    response = post(
        api_client, "white/lines/promote", {"moves": line("e4", "c5", "c3")}
    )

    assert response.status_code == 200, response.text
    assert moves_of(response.json()) == [
        (None, "e4"),
        (0, "c5"),
        (0, "e5"),
        (1, "c3"),
        (1, "Nf3"),
        (2, "Nf3"),
    ]


def test_importing_a_study_merges_its_chapters_and_keeps_their_notes(
    api_client: TestClient, clock: Clock
) -> None:
    report = import_pgn(api_client, "black-e4", STUDY)

    assert {key: report[key] for key in report if key != "repertoire"} == {
        "chapters": 3,
        "added": 14,
        "unreadable": 0,
        # The chapter that starts from a position of its own.
        "other_start": 1,
        "wrong_first_move": 0,
    }
    repertoire = report["repertoire"]
    assert repertoire == load(api_client, "black-e4")
    # The two chapters share their first four moves.
    assert moves_of(repertoire)[:6] == [
        (None, "e4"),
        (0, "e5"),
        (1, "Nf3"),
        (2, "Nc6"),
        (3, "Bc4"),
        (3, "d4"),
    ]
    pgn = repertoire["pgn"]
    assert "{ The Giuoco Piano. [%cal Gc5f2] }" in pgn
    assert "{ Hit e4 at once. }" in pgn
    assert "$1" in pgn


def test_notes_survive_later_changes(api_client: TestClient, clock: Clock) -> None:
    import_pgn(api_client, "black-e4", STUDY)

    add(api_client, "black-e4", "e4", "c5")
    post(api_client, "black-e4/lines/promote", {"moves": line("e4", "c5")})
    deleted = post(
        api_client,
        "black-e4/lines/delete",
        {"moves": line("e4", "e5", "Nf3", "Nc6", "d4")},
    )

    pgn = deleted.json()["pgn"]
    assert "{ The Giuoco Piano. [%cal Gc5f2] }" in pgn
    assert "$1" in pgn
    # That note was on the deleted line.
    assert "Hit e4 at once." not in pgn


def test_importing_again_adds_nothing_and_keeps_my_notes(
    api_client: TestClient, clock: Clock
) -> None:
    first = import_pgn(api_client, "black-e4", STUDY)
    clock.now = NOW + 60
    other_note = STUDY.replace("The Giuoco Piano.", "Someone else's note.")

    again = import_pgn(api_client, "black-e4", other_note)

    assert again["added"] == 0
    assert again["repertoire"] == first["repertoire"]
    assert "The Giuoco Piano." in again["repertoire"]["pgn"]


def test_importing_leaves_out_lines_that_belong_in_another_repertoire(
    api_client: TestClient, clock: Clock
) -> None:
    mixed = "1. e4 e5 (1... c5) *\n\n1. d4 d5 *\n\n1. e4 (1. c4 e5) 1... e6 *\n"

    report = import_pgn(api_client, "black-e4", mixed)

    assert (report["chapters"], report["added"]) == (3, 4)
    assert report["wrong_first_move"] == 2
    assert moves_of(report["repertoire"]) == [
        (None, "e4"),
        (0, "e5"),
        (0, "c5"),
        (0, "e6"),
    ]


def test_a_chapter_with_an_illegal_move_is_left_out(
    api_client: TestClient, clock: Clock
) -> None:
    report = import_pgn(api_client, "white", "1. e4 e5 2. Ke3 *\n\n1. d4 d5 *\n")

    assert (report["chapters"], report["unreadable"]) == (2, 1)
    assert moves_of(report["repertoire"]) == [(None, "d4"), (0, "d5")]


@pytest.mark.parametrize("pgn", ["", "hello", '[Event "Empty"]\n\n*\n'])
def test_importing_text_without_moves_is_refused(
    api_client: TestClient, clock: Clock, pgn: str
) -> None:
    before = add(api_client, "white", "e4")

    response = post(api_client, "white/import", {"pgn": pgn})

    assert response.status_code == 400
    assert response.json()["detail"] == "That PGN has no moves in it."
    assert load(api_client) == before


def test_a_pgn_thats_too_big_is_refused_in_words(
    api_client: TestClient, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("chess_trainer.repertoire.routes.MAX_IMPORT_CHARACTERS", 10)

    response = post(api_client, "white/import", {"pgn": "1. e4 e5 2. Nf3 *"})

    assert response.status_code == 400
    assert response.json()["detail"] == "That PGN is too big. Import it in parts."
    assert load(api_client)["moves"] == []


def test_there_are_only_three_repertoires(api_client: TestClient) -> None:
    assert api_client.get("/api/repertoires/black-d4").status_code == 422


def test_a_repertoire_is_one_row_of_pgn(
    api_client: TestClient, connection: sqlite3.Connection, clock: Clock
) -> None:
    add(api_client, "white", "e4", "e5")
    add(api_client, "white", "d4")
    add(api_client, "black-e4", "e4", "c5")

    rows = connection.execute(
        "SELECT name, pgn, updated_at FROM repertoire ORDER BY name"
    ).fetchall()

    assert [row["name"] for row in rows] == ["black-e4", "white"]
    assert rows[1]["pgn"].endswith("1. e4 ( 1. d4 ) 1... e5 *")
    assert rows[1]["updated_at"] == NOW
