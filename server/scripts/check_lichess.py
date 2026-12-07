"""Ask Lichess's tablebase and opening explorer one question each.

Run it with: make lichess
It proves both work and that the token in .env is good. Answers are saved in
data/lichess_cache.db, so a second run answers from there.
"""

import sys
import time
from contextlib import closing

import chess

from chess_trainer import settings
from chess_trainer.lichess.cache import connect_cache
from chess_trainer.lichess.client import LichessClient, LichessError, make_client

# A king and pawn ending from Lichess's API docs.
ENDING_FEN = "4k3/6KP/8/8/8/8/7p/8 w - - 0 1"


def main() -> None:
    started = int(time.time())

    def source(fetched_at: int) -> str:
        return "asked Lichess" if fetched_at >= started else "from the cache"

    failures = 0
    with make_client() as http_client, closing(connect_cache()) as cache_connection:
        lichess = LichessClient(http_client, cache_connection, settings.lichess_token())

        try:
            ending = lichess.tablebase(chess.Board(ENDING_FEN))
            print(
                f"Tablebase, {source(ending.fetched_at)}: {ending.category} for"
                f" White, best move {ending.moves[0].san}"
            )
        except LichessError as error:
            failures += 1
            print(f"Tablebase: {error}")

        try:
            start = lichess.explorer(chess.Board())
            total = start.white + start.draws + start.black
            print(
                f"Opening explorer, {source(start.fetched_at)}: {total:,} blitz and"
                " rapid games by players rated 1400 to 1999 on Lichess"
            )
            for move in start.moves[:3]:
                games = move.white + move.draws + move.black
                white_score = (move.white + move.draws / 2) / games
                print(
                    f"  {move.san:<4} {games / total:4.0%} of games,"
                    f" White scores {white_score:.0%}"
                )
        except LichessError as error:
            failures += 1
            print(f"Opening explorer: {error}")

    if failures:
        sys.exit(1)


if __name__ == "__main__":
    main()
