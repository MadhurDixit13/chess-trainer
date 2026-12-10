import chess
import pytest
from chess.engine import Cp, Mate, Score

from chess_trainer.review.judge import (
    Judgment,
    game_accuracy,
    judge_mate,
    mate_change,
    move_accuracy,
    terminal_score,
    white_win_percent,
)


def test_win_percent_follows_the_lichess_curve() -> None:
    assert white_win_percent(Cp(0)) == 50
    # 50 + 50·(2/(1+e^(−0.368208)) − 1)
    assert white_win_percent(Cp(100)) == pytest.approx(59.10, abs=0.01)
    assert white_win_percent(Cp(-100)) == pytest.approx(40.90, abs=0.01)


def test_win_percent_caps_scores_and_mates_at_ten_pawns() -> None:
    ten_pawns = white_win_percent(Cp(1000))

    assert ten_pawns == pytest.approx(97.54, abs=0.01)
    assert white_win_percent(Cp(5000)) == ten_pawns
    assert white_win_percent(Mate(3)) == ten_pawns
    assert white_win_percent(Mate(-3)) == pytest.approx(100 - ten_pawns)


@pytest.mark.parametrize(
    ("before", "judgment"),
    [(Cp(50), "blunder"), (Cp(-800), "mistake"), (Cp(-1200), "inaccuracy")],
)
def test_allowing_a_forced_mate_is_judged_by_how_lost_the_game_was(
    before: Score, judgment: Judgment
) -> None:
    assert judge_mate(before, Mate(-3), chess.WHITE) == judgment


@pytest.mark.parametrize(
    ("after", "judgment"),
    [(Cp(300), "blunder"), (Cp(800), "mistake"), (Cp(1200), "inaccuracy")],
)
def test_missing_a_forced_mate_is_judged_by_how_won_the_game_stays(
    after: Score, judgment: Judgment
) -> None:
    assert judge_mate(Mate(2), after, chess.WHITE) == judgment


def test_a_slower_mate_or_a_found_mate_is_fine() -> None:
    assert judge_mate(Mate(2), Mate(4), chess.WHITE) is None
    assert judge_mate(Cp(200), Mate(5), chess.WHITE) is None
    # Black was being mated and still is.
    assert judge_mate(Mate(3), Mate(2), chess.BLACK) is None


def test_mate_changes_are_named() -> None:
    assert mate_change(Cp(50), Mate(-3), chess.WHITE) == "allowed"
    assert mate_change(Mate(2), Cp(300), chess.WHITE) == "missed"
    # From Black's side, White's mate is one Black allowed.
    assert mate_change(Cp(0), Mate(4), chess.BLACK) == "allowed"
    assert mate_change(Cp(200), Mate(5), chess.WHITE) is None
    assert mate_change(Cp(200), Cp(-200), chess.WHITE) is None


def test_stalemating_instead_of_mating_is_a_blunder() -> None:
    assert judge_mate(Mate(3), Cp(0), chess.WHITE) == "blunder"


def test_a_move_without_a_mate_on_either_side_is_left_to_the_drop() -> None:
    assert judge_mate(Cp(900), Cp(0), chess.WHITE) is None


def test_checkmate_scores_for_the_winner() -> None:
    white_mated = chess.Board(
        "rnb1kbnr/pppp1ppp/8/4p3/6Pq/5P2/PPPPP2P/RNBQKBNR w KQkq - 1 3"
    )
    black_mated = chess.Board(
        "r1bqkb1r/pppp1Qpp/2n2n2/4p3/2B1P3/8/PPPP1PPP/RNB1K1NR b KQkq - 0 4"
    )

    assert white_win_percent(terminal_score(white_mated) or Cp(0)) < 3
    assert white_win_percent(terminal_score(black_mated) or Cp(0)) > 97
    assert terminal_score(chess.Board()) is None


def test_stalemate_and_bare_kings_score_as_draws() -> None:
    assert terminal_score(chess.Board("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1")) == Cp(0)
    assert terminal_score(chess.Board("8/8/4k3/8/8/4K3/8/8 w - - 0 1")) == Cp(0)


@pytest.mark.parametrize(
    ("drop", "accuracy"),
    [(0, 100), (5, 80.82), (10, 64.58), (20, 41.02), (40, 15.91), (60, 5.40)],
)
def test_move_accuracy_falls_with_the_win_percent_drop(
    drop: float, accuracy: float
) -> None:
    assert move_accuracy(80, 80 - drop) == pytest.approx(accuracy, abs=0.01)


def test_gaining_win_percent_is_perfect_accuracy() -> None:
    assert move_accuracy(40, 55) == 100


def test_a_steady_game_is_perfectly_accurate() -> None:
    assert game_accuracy([50.0] * 11, chess.WHITE) == {
        chess.WHITE: 100,
        chess.BLACK: 100,
    }


def test_one_blunder_costs_its_maker_most_of_the_accuracy() -> None:
    # White's third move drops from 52% to 20%. Worked by hand: a weighted
    # mean of 38.5 and a harmonic mean of 60.0 average to 49.3.
    win_percents = [50.0, 52, 51, 53, 52, 20, 21, 20, 22, 21, 22]

    accuracy = game_accuracy(win_percents, chess.WHITE)

    assert accuracy is not None
    assert accuracy[chess.WHITE] == pytest.approx(49.25, abs=0.05)
    assert accuracy[chess.BLACK] == pytest.approx(96.69, abs=0.05)


def test_a_side_without_moves_has_no_accuracy() -> None:
    assert game_accuracy([50.0, 52.0], chess.WHITE) is None
