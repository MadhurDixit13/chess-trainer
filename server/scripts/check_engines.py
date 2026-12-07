"""Ask Stockfish and Maia-3 for a move in the same position.

Run it with: make engines
"""

import time

import chess
import chess.engine

from chess_trainer.engines import open_maia, open_stockfish

# A position where Maia's three ratings pick three different moves.
# Moves, not a FEN, so Maia sees the game's history the way it would in play.
MOVES = (
    "e4 e5 Nf3 Nf6 c4 Nc6 d4 exd4 Nxd4 Nxd4 Qxd4 c5 Qc3 Nxe4 Qe3 Qe7 Bd3 Nf6"
    " O-O d6 Re1 Be6 Nc3 O-O-O Bf5 Re8 Bxe6+ fxe6 Nb5 b6"
)
MAIA_RATINGS = (1100, 1500, 1900)
STOCKFISH_DEPTH = 20


def main() -> None:
    board = chess.Board()
    for move_text in MOVES.split():
        board.push_san(move_text)
    print(chess.Board().variation_san(board.move_stack))
    print(f"{'White' if board.turn else 'Black'} to move.\n")

    with open_stockfish() as stockfish:
        started = time.perf_counter()
        info = stockfish.analyse(board, chess.engine.Limit(depth=STOCKFISH_DEPTH))
        seconds = time.perf_counter() - started
        best = board.san(info["pv"][0])
        score = info["score"].white()
        print(f"{stockfish.id['name']}, depth {STOCKFISH_DEPTH}: {best}", end="")
        print(f" (score {score} for White, {seconds:.1f}s)")

    started = time.perf_counter()
    with open_maia() as maia:
        print(f"Maia-3 loaded in {time.perf_counter() - started:.1f}s")
        for rating in MAIA_RATINGS:
            # Temperature 0 means Maia always plays its most likely move.
            maia.configure({"Elo": rating, "Temperature": "0"})
            started = time.perf_counter()
            maia_move = maia.play(board, chess.engine.Limit(nodes=1)).move
            milliseconds = (time.perf_counter() - started) * 1000
            assert maia_move is not None
            print(f"  Maia at {rating}: {board.san(maia_move)} ({milliseconds:.0f} ms)")


if __name__ == "__main__":
    main()
