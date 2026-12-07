import shutil
import sqlite3
import subprocess
from collections.abc import Iterator
from pathlib import Path

import httpx2
import pytest

from chess_trainer.puzzles.build import (
    Puzzle,
    PuzzleFilter,
    build_puzzle_database,
    parse_row,
)
from scripts.import_puzzles import download, read_csv_rows

HEADER = (
    "PuzzleId,FEN,Moves,Rating,RatingDeviation,Popularity,NbPlays,Themes,"
    "GameUrl,OpeningTags,DailyDate"
)


def make_row(
    puzzle_id: str = "00008",
    rating: int = 1500,
    popularity: int = 95,
    plays: int = 5000,
    themes: str = "fork middlegame short",
) -> dict[str, str]:
    """A row as csv.DictReader gives it, including the newer DailyDate column."""
    return {
        "PuzzleId": puzzle_id,
        "FEN": "r6k/pp2r2p/4Rp1Q/3p4/8/1N1P2R1/PqP2bPP/7K b - - 0 24",
        "Moves": "f2g3 e6e7 b2b1 b3c1 b1c1 h6c1",
        "Rating": str(rating),
        "RatingDeviation": "76",
        "Popularity": str(popularity),
        "NbPlays": str(plays),
        "Themes": themes,
        "GameUrl": "https://lichess.org/game/787zsVup/black#48",
        "OpeningTags": "",
        "DailyDate": "",
    }


def make_puzzle(puzzle_id: str, rating: int = 1500, themes: str = "fork") -> Puzzle:
    puzzle = parse_row(make_row(puzzle_id, rating, themes=themes), PuzzleFilter())
    assert puzzle is not None
    return puzzle


def test_parse_row_keeps_a_puzzle_that_passes_the_filter() -> None:
    puzzle = parse_row(make_row(), PuzzleFilter())

    assert puzzle is not None
    assert (puzzle.id, puzzle.rating, puzzle.play_count) == ("00008", 1500, 5000)
    assert puzzle.themes == "fork middlegame short"


@pytest.mark.parametrize(
    "row",
    [
        make_row(rating=999),
        make_row(rating=2601),
        make_row(popularity=89),
        make_row(plays=1999),
        {**make_row(), "Rating": "not a number"},
        {key: value for key, value in make_row().items() if key != "Moves"},
    ],
)
def test_parse_row_drops_what_the_filter_or_the_data_rules_out(
    row: dict[str, str],
) -> None:
    assert parse_row(row, PuzzleFilter()) is None


def test_filter_thresholds_are_inclusive() -> None:
    edge = make_row(rating=1000, popularity=90, plays=2000)

    assert parse_row(edge, PuzzleFilter()) is not None


def test_build_writes_puzzles_and_a_theme_lookup(tmp_path: Path) -> None:
    path = tmp_path / "puzzles.db"
    puzzles = [
        make_puzzle("easy_fork", 1200, "fork short"),
        make_puzzle("hard_fork", 2200, "fork long"),
        make_puzzle("pin", 1300, "pin short"),
    ]

    count = build_puzzle_database(path, puzzles)

    connection = sqlite3.connect(path)
    forks_near_1200 = connection.execute(
        "SELECT puzzle_id FROM puzzle_theme"
        " WHERE theme = 'fork' AND rating BETWEEN 1100 AND 1400"
    ).fetchall()
    assert count == 3
    assert forks_near_1200 == [("easy_fork",)]
    assert not (tmp_path / "puzzles.db.part").exists()


def test_rebuild_replaces_everything(tmp_path: Path) -> None:
    path = tmp_path / "puzzles.db"
    build_puzzle_database(path, [make_puzzle("old")])

    build_puzzle_database(path, [make_puzzle("new")])

    ids = sqlite3.connect(path).execute("SELECT id FROM puzzle").fetchall()
    assert ids == [("new",)]


def test_a_failed_build_leaves_the_old_file_alone(tmp_path: Path) -> None:
    path = tmp_path / "puzzles.db"
    build_puzzle_database(path, [make_puzzle("old")])

    def broken_source() -> Iterator[Puzzle]:
        yield make_puzzle("new")
        raise RuntimeError("download cut off")

    with pytest.raises(RuntimeError):
        build_puzzle_database(path, broken_source())

    ids = sqlite3.connect(path).execute("SELECT id FROM puzzle").fetchall()
    assert ids == [("old",)]
    assert not (tmp_path / "puzzles.db.part").exists()


@pytest.mark.skipif(shutil.which("zstd") is None, reason="needs the zstd command")
def test_read_csv_rows_streams_a_zstd_file(tmp_path: Path) -> None:
    row = make_row()
    csv_text = HEADER + "\n" + ",".join(row.values()) + "\n"
    compressed = tmp_path / "puzzles.csv.zst"
    subprocess.run(
        ["zstd", "--quiet", "-o", str(compressed)],
        input=csv_text.encode(),
        check=True,
    )

    rows = list(read_csv_rows(compressed))

    assert rows == [row]


def test_download_writes_the_file_only_when_complete(tmp_path: Path) -> None:
    path = tmp_path / "data" / "file.zst"
    http_client = httpx2.Client(
        transport=httpx2.MockTransport(
            lambda request: httpx2.Response(200, content=b"puzzle bytes")
        )
    )

    download(http_client, "https://example.com/file.zst", path)

    assert path.read_bytes() == b"puzzle bytes"
    assert not path.with_name("file.zst.part").exists()


def test_a_failed_download_leaves_nothing_behind(tmp_path: Path) -> None:
    path = tmp_path / "file.zst"
    http_client = httpx2.Client(
        transport=httpx2.MockTransport(lambda request: httpx2.Response(503))
    )

    with pytest.raises(httpx2.HTTPStatusError):
        download(http_client, "https://example.com/file.zst", path)

    assert not path.exists()
    assert not path.with_name("file.zst.part").exists()
