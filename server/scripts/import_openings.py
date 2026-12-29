"""Download Lichess's chess-openings files and build data/openings.db from them.

Run it with: make openings
It downloads the files into data/chess-openings/ only if they are missing.
"""

import argparse
import csv
from collections.abc import Iterator
from pathlib import Path

import httpx2

from chess_trainer.db import DATA_DIR
from chess_trainer.openings.build import (
    OPENINGS_DATABASE_PATH,
    Opening,
    build_openings_database,
    parse_row,
)
from chess_trainer.weaknesses.facts import FACTS_PATH
from scripts.download import download

SOURCE_URL = "https://raw.githubusercontent.com/lichess-org/chess-openings/master"
# One file per volume of the Encyclopaedia of Chess Openings, A to E.
SOURCE_NAMES = [f"{volume}.tsv" for volume in "abcde"]
SOURCE_DIR = DATA_DIR / "chess-openings"


def read_tsv_rows(path: Path) -> Iterator[dict[str, str | None]]:
    with path.open(newline="", encoding="utf-8") as file:
        # The files never quote fields, so a quote mark is just part of a name.
        yield from csv.DictReader(file, delimiter="\t", quoting=csv.QUOTE_NONE)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build data/openings.db.")
    parser.add_argument(
        "--download", action="store_true", help="download the files again"
    )
    args = parser.parse_args()

    paths = [SOURCE_DIR / name for name in SOURCE_NAMES]
    to_download = [path for path in paths if args.download or not path.exists()]
    if to_download:
        with httpx2.Client(follow_redirects=True, timeout=60.0) as client:
            for path in to_download:
                download(client, f"{SOURCE_URL}/{path.name}", path)

    rows_read = 0

    def parsed_openings() -> Iterator[Opening]:
        nonlocal rows_read
        for path in paths:
            for row in read_tsv_rows(path):
                rows_read += 1
                opening = parse_row(row)
                if opening is not None:
                    yield opening

    kept = build_openings_database(OPENINGS_DATABASE_PATH, parsed_openings())
    print(f"Kept {kept:,} of {rows_read:,} openings.")
    print(f"Wrote {OPENINGS_DATABASE_PATH}")
    if FACTS_PATH.exists():
        # It holds each game's opening under the old names.
        FACTS_PATH.unlink()
        print(f"Removed {FACTS_PATH}. The weakness report reads the games again.")


if __name__ == "__main__":
    main()
