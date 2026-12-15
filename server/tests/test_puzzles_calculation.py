import shutil

import chess
import chess.engine
import pytest
from chess.engine import Cp, Mate, Score

from chess_trainer.puzzles.calculation import (
    Evaluation,
    LineEvaluator,
    LineVerdict,
    Mistake,
    defends_as_well,
    judge_line,
    keeps_the_win,
)
from chess_trainer.puzzles.solve import IllegalMoveError

needs_stockfish = pytest.mark.skipif(
    shutil.which("stockfish") is None, reason="Stockfish is not installed"
)

# Lichess puzzle 1HmIy, rated 1928. After Bxe6+, Black plays Bxe6+, Nxe6 Qc4+,
# Kb1 Nxd2+. White's first reply has equals: Ka1 and Kb1 are within a pawn
# of Nxe6. Stockfish's scores below came from the real engine.
FEN = "r4b1r/2qb1kp1/3pp2p/7n/p1BNn2P/4BP2/KPPQN3/3R3R w - - 0 21"
SOLUTION = ["c4e6", "d7e6", "d4e6", "c7c4", "a2b1", "e4d2"]
LICHESS_LINE = SOLUTION[1:]
# Ka1 Nxd2 Nxe6 Nb3+: Stockfish's line after Ka1.
EQUAL_REPLY_LINE = ["d7e6", "a2a1", "e4d2", "d4e6", "d2b3"]
# b3 Nxd2 Nxe6 Nxb3: b3 is five pawns worse for White than Nxe6.
WEAKER_REPLY_LINE = ["d7e6", "b2b3", "e4d2", "d4e6", "d2b3"]

# Made up for this test: after ...c6, both Ra8 and Rb8 mate.
MATE_FEN = "7k/2p3pp/8/8/8/8/8/RR4K1 b - - 0 1"
MATE_SOLUTION = ["c7c6", "b1b8"]


def position(*moves: str) -> str:
    """The FEN after the opponent's first move and then `moves`."""
    board = chess.Board(FEN)
    for uci in [SOLUTION[0], *moves]:
        board.push_uci(uci)
    return board.fen()


def white(centipawns: int, best: str) -> Evaluation:
    return Evaluation(Cp(centipawns), chess.Move.from_uci(best))


class FakeStockfish:
    """Answers only the positions a test expects Stockfish to see."""

    def __init__(self, evaluations: dict[str, Evaluation]) -> None:
        self.evaluations = evaluations
        self.asked: list[str] = []

    def __call__(self, board: chess.Board) -> Evaluation:
        fen = board.fen()
        self.asked.append(fen)
        assert fen in self.evaluations, f"Stockfish wasn't expected at {fen}"
        return self.evaluations[fen]


# After Bxe6+, Stockfish's scores for White's replies, and its best moves in
# the line after Ka1.
AFTER_BXE6 = {
    position("d7e6"): white(-870, "d4e6"),
    position("d7e6", "d4e6"): white(-870, "c7c4"),
    position("d7e6", "a2a1"): white(-928, "e4d2"),
    position("d7e6", "b2b3"): white(-1378, "e4d2"),
    position("d7e6", "a2a1", "e4d2"): white(-958, "d4e6"),
    position("d7e6", "a2a1", "e4d2", "d4e6"): white(-958, "d2b3"),
}


def test_lichess_line_solves_it_without_stockfish() -> None:
    stockfish = FakeStockfish({})

    verdict = judge_line(FEN, SOLUTION, LICHESS_LINE, stockfish)

    assert verdict == LineVerdict(solved=True)
    assert stockfish.asked == []


def test_a_wrong_move_of_mine_fails_without_stockfish() -> None:
    stockfish = FakeStockfish({})

    verdict = judge_line(FEN, SOLUTION, ["f7e7", "d4e6"], stockfish)

    assert verdict == LineVerdict(
        solved=False, mistake=Mistake(0, "move", chess.Move.from_uci("d7e6"))
    )
    assert stockfish.asked == []


def test_a_reply_that_defends_as_well_leaves_the_line() -> None:
    stockfish = FakeStockfish(AFTER_BXE6)

    verdict = judge_line(FEN, SOLUTION, EQUAL_REPLY_LINE, stockfish)

    assert verdict == LineVerdict(solved=True, left_solution_at=1)


def test_a_weaker_reply_misses_the_toughest_defense() -> None:
    verdict = judge_line(FEN, SOLUTION, WEAKER_REPLY_LINE, FakeStockfish(AFTER_BXE6))

    nxe6 = chess.Move.from_uci("d4e6")
    assert verdict == LineVerdict(solved=False, mistake=Mistake(1, "defense", nxe6))


def test_a_reply_that_allows_mate_misses_the_toughest_defense() -> None:
    allows_mate = Evaluation(Mate(-6), chess.Move.from_uci("c7c4"))
    stockfish = FakeStockfish({**AFTER_BXE6, position("d7e6", "d4b3"): allows_mate})

    verdict = judge_line(FEN, SOLUTION, ["d7e6", "d4b3"], stockfish)

    assert verdict.mistake == Mistake(1, "defense", chess.Move.from_uci("d4e6"))


def test_off_the_line_my_moves_must_keep_the_win() -> None:
    # Qc5 lets White off the hook in this made-up score.
    qc5 = position("d7e6", "a2a1", "c7c5")
    stockfish = FakeStockfish({**AFTER_BXE6, qc5: white(-150, "a1b1")})

    verdict = judge_line(FEN, SOLUTION, ["d7e6", "a2a1", "c7c5"], stockfish)

    assert verdict == LineVerdict(
        solved=False,
        mistake=Mistake(2, "move", chess.Move.from_uci("e4d2")),
        left_solution_at=1,
    )


def test_any_mate_solves_it() -> None:
    verdict = judge_line(MATE_FEN, MATE_SOLUTION, ["a1a8"], FakeStockfish({}))

    assert verdict == LineVerdict(solved=True)


@pytest.mark.parametrize(
    ("line", "message"),
    [
        (["d4e6"], "d4e6 isn't legal here."),
        (["nonsense"], "nonsense isn't legal here."),
        ([*LICHESS_LINE, "b1a1"], "The line runs past the end of the puzzle."),
        (LICHESS_LINE[:3], "Enter the whole line: 3 moves of yours."),
    ],
)
def test_lines_that_cannot_be_judged_are_refused(line: list[str], message: str) -> None:
    with pytest.raises(IllegalMoveError, match=message):
        judge_line(FEN, SOLUTION, line, FakeStockfish({}))


@pytest.mark.parametrize(
    ("best", "played", "keeps"),
    [
        (Cp(900), Cp(750), True),
        (Cp(900), Cp(400), False),
        (Cp(150), Cp(0), False),
        # A slower mate still wins.
        (Mate(2), Mate(5), True),
        (Mate(3), Cp(900), False),
        (Cp(900), Mate(-4), False),
    ],
)
def test_my_move_must_keep_the_win(best: Score, played: Score, keeps: bool) -> None:
    assert keeps_the_win(best, played) is keeps


@pytest.mark.parametrize(
    ("best", "played", "defends"),
    [
        (Cp(-870), Cp(-928), True),
        # Win chance barely moves here, but five pawns is far from the best.
        (Cp(-870), Cp(-1378), False),
        # Under a pawn, but near equality that's a big drop in win chance.
        (Cp(-100), Cp(-180), False),
        (Mate(-5), Mate(-5), True),
        (Mate(-5), Mate(-3), False),
        (Cp(-870), Mate(-6), False),
        (Mate(-5), Cp(-2000), True),
    ],
)
def test_a_reply_must_defend_about_as_well(
    best: Score, played: Score, defends: bool
) -> None:
    assert defends_as_well(best, played) is defends


def judge_with_stockfish(line: list[str]) -> LineVerdict:
    evaluator = LineEvaluator()
    try:
        return judge_line(FEN, SOLUTION, line, evaluator.evaluate)
    finally:
        evaluator.close()


@needs_stockfish
def test_real_stockfish_accepts_a_reply_as_good_as_lichess() -> None:
    verdict = judge_with_stockfish(EQUAL_REPLY_LINE)

    assert verdict == LineVerdict(solved=True, left_solution_at=1)


@needs_stockfish
def test_real_stockfish_refuses_a_weaker_reply() -> None:
    verdict = judge_with_stockfish(WEAKER_REPLY_LINE)

    assert verdict.mistake is not None
    assert (verdict.mistake.ply, verdict.mistake.kind) == (1, "defense")
    # Stockfish's threads make its choice among near-equal replies vary.
    board = chess.Board(position("d7e6"))
    assert verdict.mistake.better is not None
    assert board.san(verdict.mistake.better) in {"Nxe6", "Kb1", "Ka1", "Ka3"}
