import sqlite3
from collections.abc import Iterator
from pathlib import Path

import chess
import pytest

from chess_trainer.openings.build import (
    Opening,
    build_openings_database,
    parse_row,
    position_key,
)
from chess_trainer.openings.lookup import find_opening
from scripts.import_openings import read_tsv_rows


def make_row(
    eco: str = "B20", name: str = "Sicilian Defense", pgn: str = "1. e4 c5"
) -> dict[str, str | None]:
    return {"eco": eco, "name": name, "pgn": pgn}


def make_opening(eco: str, name: str, pgn: str) -> Opening:
    opening = parse_row(make_row(eco, name, pgn))
    assert opening is not None
    return opening


def board_after(moves: str) -> chess.Board:
    board = chess.Board()
    for move in moves.split():
        board.push_san(move)
    return board


@pytest.fixture
def openings(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """A small openings database. The names are made up for the tests."""
    path = tmp_path / "openings.db"
    build_openings_database(
        path,
        [
            make_opening("A10", "Flank Opening", "1. c4"),
            make_opening("A40", "Center Opening", "1. d4"),
            make_opening("D06", "Center Gambit", "1. d4 d5 2. c4"),
            make_opening("B20", "Sicilian Defense", "1. e4 c5"),
            make_opening("C00", "French Defense", "1. e4 e6"),
        ],
    )
    connection = sqlite3.connect(path)
    yield connection
    connection.close()


def test_parse_row_replays_the_moves_into_a_position() -> None:
    opening = parse_row(make_row())

    assert opening is not None
    assert opening.epd == position_key(board_after("e4 c5"))
    assert opening.uci == "e2e4 c7c5"
    assert (opening.eco, opening.name, opening.pgn) == (
        "B20",
        "Sicilian Defense",
        "1. e4 c5",
    )


@pytest.mark.parametrize(
    "row",
    [
        make_row(eco="F00"),
        make_row(eco="B2"),
        make_row(name=""),
        make_row(pgn=""),
        make_row(pgn="1. e5"),
        {"eco": "B20", "name": "Sicilian Defense"},
        # csv.DictReader fills a short row with None.
        {"eco": "B20", "name": "Sicilian Defense", "pgn": None},
    ],
)
def test_parse_row_drops_a_row_it_cannot_read(row: dict[str, str | None]) -> None:
    assert parse_row(row) is None


def test_position_key_ignores_an_en_passant_square_no_one_can_use() -> None:
    d_pawn_last = board_after("e4 e6 d4")
    e_pawn_last = board_after("d4 e6 e4")

    assert d_pawn_last.epd(en_passant="fen") != e_pawn_last.epd(en_passant="fen")
    assert position_key(d_pawn_last) == position_key(e_pawn_last)


def test_position_key_keeps_an_en_passant_square_that_can_be_used() -> None:
    board = board_after("e4 d5 e5 f5")

    assert position_key(board).endswith(" f6")


def test_build_keeps_the_first_name_for_a_repeated_position(tmp_path: Path) -> None:
    path = tmp_path / "openings.db"
    openings = [
        make_opening("B20", "Sicilian Defense", "1. e4 c5"),
        make_opening("B20", "Same position, second name", "1. e4 c5"),
        make_opening("C00", "French Defense", "1. e4 e6"),
    ]

    count = build_openings_database(path, openings)

    names = sqlite3.connect(path).execute("SELECT name FROM opening").fetchall()
    assert count == 2
    assert sorted(names) == [("French Defense",), ("Sicilian Defense",)]
    assert not (tmp_path / "openings.db.part").exists()


def test_a_failed_build_leaves_the_old_file_alone(tmp_path: Path) -> None:
    path = tmp_path / "openings.db"
    build_openings_database(path, [make_opening("B20", "Old", "1. e4 c5")])

    def broken_source() -> Iterator[Opening]:
        yield make_opening("C00", "New", "1. e4 e6")
        raise RuntimeError("download cut off")

    with pytest.raises(RuntimeError):
        build_openings_database(path, broken_source())

    names = sqlite3.connect(path).execute("SELECT name FROM opening").fetchall()
    assert names == [("Old",)]
    assert not (tmp_path / "openings.db.part").exists()


def test_find_opening_keeps_the_name_after_the_known_moves_end(
    openings: sqlite3.Connection,
) -> None:
    opening = find_opening(openings, board_after("e4 c5 Nf3 d6 d4 cxd4"))

    assert opening is not None
    assert opening.name == "Sicilian Defense"


def test_find_opening_names_a_line_reached_in_another_move_order(
    openings: sqlite3.Connection,
) -> None:
    opening = find_opening(openings, board_after("c4 d5 d4"))

    assert opening is not None
    assert opening.name == "Center Gambit"


def test_find_opening_checks_a_position_given_without_moves(
    openings: sqlite3.Connection,
) -> None:
    board = chess.Board(board_after("e4 e6").fen())

    opening = find_opening(openings, board)

    assert opening is not None
    assert opening.name == "French Defense"


@pytest.mark.parametrize("moves", ["", "a3", "a3 e5 c4"])
def test_find_opening_returns_none_when_no_position_is_named(
    openings: sqlite3.Connection, moves: str
) -> None:
    assert find_opening(openings, board_after(moves)) is None


def test_read_tsv_rows_reads_by_header_and_keeps_quote_marks(tmp_path: Path) -> None:
    path = tmp_path / "c.tsv"
    path.write_text(
        'eco\tname\tpgn\tnote\nC20\tKing\'s "Pawn" Game\t1. e4 e5\tnew column\n',
        encoding="utf-8",
    )

    rows = list(read_tsv_rows(path))

    assert rows == [
        {
            "eco": "C20",
            "name": 'King\'s "Pawn" Game',
            "pgn": "1. e4 e5",
            "note": "new column",
        }
    ]
