import chess
import pytest

from chess_trainer.puzzles.solve import IllegalMoveError, Verdict, check_moves

# Lichess puzzle 0000D: after Qd6, Black plays Rd8, Qxd8+ Bxd8.
FEN = "5rk1/1p3ppp/pq3b2/8/8/1P1Q1N2/P4PPP/3R2K1 w - - 2 27"
SOLUTION = ["d3d6", "f8d8", "d6d8", "f6d8"]

# Made up for this test: after ...c6, both Ra8 and Rb8 mate. Checked below.
MATE_FEN = "7k/2p3pp/8/8/8/8/8/RR4K1 b - - 0 1"
MATE_SOLUTION = ["c7c6", "b1b8"]


def test_a_right_move_gets_the_opponents_reply() -> None:
    verdict = check_moves(FEN, SOLUTION, ["f8d8"])

    assert verdict == Verdict("correct", chess.Move.from_uci("d6d8"), "Qxd8+")


def test_the_last_right_move_solves_it() -> None:
    assert check_moves(FEN, SOLUTION, ["f8d8", "f6d8"]).status == "solved"


def test_a_wrong_move_ends_it() -> None:
    board = chess.Board(FEN)
    board.push_uci("d3d6")
    assert board.is_legal(chess.Move.from_uci("b6c7"))

    assert check_moves(FEN, SOLUTION, ["b6c7"]).status == "wrong"


def test_any_mate_solves_a_mate_puzzle() -> None:
    board = chess.Board(MATE_FEN)
    board.push_uci("c7c6")
    for uci in ["a1a8", "b1b8"]:
        after = board.copy()
        after.push_uci(uci)
        assert after.is_checkmate()

    verdict = check_moves(MATE_FEN, MATE_SOLUTION, ["a1a8"])

    assert verdict.status == "solved"


@pytest.mark.parametrize(
    "played",
    [
        # A white move, while Black is to move.
        ["d6d8"],
        ["nonsense"],
        # A move after the puzzle has ended.
        ["f8d8", "f6d8", "g8f8"],
    ],
)
def test_moves_that_cannot_be_played_are_refused(played: list[str]) -> None:
    with pytest.raises(IllegalMoveError):
        check_moves(FEN, SOLUTION, played)
