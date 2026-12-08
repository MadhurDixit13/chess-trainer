import re

import pytest
from fastapi.testclient import TestClient

from chess_trainer.analysis.pgn import PgnError, parse_pgn

VARIATIONS = "1. e4 e5 (1... c5 2. Nf3) 2. Nf3 {a comment} Nc6 (2... d6) 3. Bb5 *"


def test_variations_keep_their_place_in_the_tree() -> None:
    game = parse_pgn(VARIATIONS)

    assert game.start_fen == "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
    assert [(move.parent, move.san) for move in game.moves] == [
        (None, "e4"),
        (0, "e5"),
        (0, "c5"),
        (1, "Nf3"),
        (2, "Nf3"),
        (3, "Nc6"),
        (3, "d6"),
        (5, "Bb5"),
    ]
    assert [move.uci for move in game.moves[:3]] == ["e2e4", "e7e5", "c7c5"]


def test_alternative_first_moves_are_siblings() -> None:
    game = parse_pgn("1. e4 (1. d4 d5) 1... e5 *")

    assert [(move.parent, move.san) for move in game.moves] == [
        (None, "e4"),
        (None, "d4"),
        (0, "e5"),
        (1, "d5"),
    ]


def test_fen_header_sets_the_start() -> None:
    game = parse_pgn(
        '[SetUp "1"]\n[FEN "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"]\n\n1. e4 Kd7 *'
    )

    assert game.start_fen == "4k3/8/8/8/8/8/4P3/4K3 w - - 0 1"
    assert [move.san for move in game.moves] == ["e4", "Kd7"]


def test_chesscom_clock_comments_are_ignored() -> None:
    game = parse_pgn(
        '[Event "Live Chess"]\n\n'
        "1. e4 {[%clk 0:09:58.7]} 1... e5 {[%clk 0:09:57.1]} "
        "2. Nf3 {[%clk 0:09:55]} 1-0"
    )

    assert [move.san for move in game.moves] == ["e4", "e5", "Nf3"]


@pytest.mark.parametrize(
    ("text", "message"),
    [
        ("", "Paste a FEN or a PGN first."),
        ("hello world", "That PGN has no moves in it."),
        ("1. e4 e5 2. Ke3 Nc6", "Couldn't read that PGN: illegal san: 'Ke3'"),
        ("1. e4 e5 2. Zz9 Nc6", "Couldn't read that PGN: illegal san: 'Nc6'"),
        ('[Variant "Crazyhouse"]\n\n1. e4 *', "Only standard chess"),
        (
            '[Variant "Chess960"]\n'
            '[FEN "bqnb1rkr/pp3ppp/3ppn2/2p5/5P2/P2P4/NPP1P1PP/BQ1BNRKR w HFhf - 2 9"]'
            "\n\n9. g3 *",
            "Only standard chess",
        ),
    ],
)
def test_unreadable_pgn_is_refused(text: str, message: str) -> None:
    with pytest.raises(PgnError, match=re.escape(message)):
        parse_pgn(text)


def test_pgn_route_returns_the_tree(api_client: TestClient) -> None:
    response = api_client.post("/api/analysis/pgn", json={"pgn": VARIATIONS})

    assert response.status_code == 200
    assert response.json()["moves"][0] == {"parent": None, "uci": "e2e4", "san": "e4"}


def test_pgn_route_explains_a_bad_pgn(api_client: TestClient) -> None:
    response = api_client.post("/api/analysis/pgn", json={"pgn": "hello world"})

    assert response.status_code == 400
    assert response.json() == {"detail": "That PGN has no moves in it."}
