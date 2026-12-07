"""Download Lichess's puzzle database and build data/puzzles.db from it.

Run it with: make puzzles
It downloads data/lichess_db_puzzle.csv.zst only if that file is missing.
Needs the zstd command: brew install zstd
"""

import argparse
import csv
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import httpx2

from chess_trainer.db import DATA_DIR
from chess_trainer.puzzles.build import (
    PUZZLE_DATABASE_PATH,
    Puzzle,
    PuzzleFilter,
    build_puzzle_database,
    parse_row,
)
from scripts.download import download

PUZZLE_URL = "https://database.lichess.org/lichess_db_puzzle.csv.zst"
PUZZLE_FILE = DATA_DIR / "lichess_db_puzzle.csv.zst"


def read_csv_rows(path: Path) -> Iterator[dict[str, str]]:
    # zstd decompresses as we read, so the full CSV never sits in memory or on disk.
    with subprocess.Popen(
        ["zstd", "--decompress", "--stdout", "--quiet", str(path)],
        stdout=subprocess.PIPE,
        text=True,
    ) as process:
        assert process.stdout is not None
        # By header name, so a column Lichess adds later can't shift the others.
        yield from csv.DictReader(process.stdout)
    if process.returncode != 0:
        raise RuntimeError(f"zstd failed with exit code {process.returncode}.")


def main() -> None:
    defaults = PuzzleFilter()
    parser = argparse.ArgumentParser(description="Build data/puzzles.db.")
    parser.add_argument(
        "--download", action="store_true", help="download the file again"
    )
    parser.add_argument("--min-popularity", type=int, default=defaults.min_popularity)
    parser.add_argument("--min-plays", type=int, default=defaults.min_plays)
    args = parser.parse_args()

    if args.download or not PUZZLE_FILE.exists():
        with httpx2.Client(follow_redirects=True, timeout=60.0) as client:
            download(client, PUZZLE_URL, PUZZLE_FILE)

    puzzle_filter = PuzzleFilter(
        min_popularity=args.min_popularity, min_plays=args.min_plays
    )
    rows_read = 0

    def kept_puzzles() -> Iterator[Puzzle]:
        nonlocal rows_read
        for row in read_csv_rows(PUZZLE_FILE):
            rows_read += 1
            puzzle = parse_row(row, puzzle_filter)
            if puzzle is not None:
                yield puzzle

    started = time.perf_counter()
    try:
        kept = build_puzzle_database(PUZZLE_DATABASE_PATH, kept_puzzles())
    except FileNotFoundError as error:
        if error.filename == "zstd":
            sys.exit("The zstd command is missing. Install it with: brew install zstd")
        raise
    seconds = time.perf_counter() - started
    print(f"Kept {kept:,} of {rows_read:,} puzzles in {seconds:.0f}s.")
    print(f"Wrote {PUZZLE_DATABASE_PATH}")


if __name__ == "__main__":
    main()
