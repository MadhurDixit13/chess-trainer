"""Lichess's win percent, accuracy and forced-mate rules, ported from lila and
scalachess. labels.py builds Chess.com's labels on top of them.

Scores here are python-chess scores from White's side unless a name says
otherwise. Win percents run from 0 to 100.
"""

import math
import statistics
from dataclasses import dataclass
from typing import Literal

import chess
import chess.engine

Judgment = Literal["inaccuracy", "mistake", "blunder"]

# Scores past ten pawns count as ten pawns, and so does a mate.
CENTIPAWN_CEILING = 1000


def winning_chances(centipawns: int) -> float:
    """From -1 to 1, for the side the score belongs to."""
    return 2 / (1 + math.exp(-0.00368208 * centipawns)) - 1


def white_win_percent(score: chess.engine.Score) -> float:
    # A mate gets a large number here, which the ceiling then caps.
    centipawns = score.score(mate_score=100_000)
    capped = max(-CENTIPAWN_CEILING, min(CENTIPAWN_CEILING, centipawns))
    return 50 + 50 * winning_chances(capped)


def terminal_score(board: chess.Board) -> chess.engine.Score | None:
    """The score of a position where the game is over. None if it goes on."""
    if board.is_checkmate():
        return chess.engine.PovScore(chess.engine.Mate(0), board.turn).white()
    # Chess.com and the Play page draw a repetition or 50 moves automatically.
    if board.is_game_over() or board.is_repetition(3) or board.is_fifty_moves():
        return chess.engine.Cp(0)
    return None


# Whether a move let the opponent force mate, or gave up the mover's own
# forced mate.
MateChange = Literal["allowed", "missed"]


def mate_change(
    before: chess.engine.Score, after: chess.engine.Score, mover: chess.Color
) -> MateChange | None:
    before_mover = before if mover == chess.WHITE else -before
    after_mover = after if mover == chess.WHITE else -after
    zero = chess.engine.Cp(0)
    if not before_mover.is_mate() and after_mover.is_mate() and after_mover < zero:
        return "allowed"
    had_mate = before_mover.is_mate() and before_mover > zero
    still_has_mate = after_mover.is_mate() and after_mover > zero
    if had_mate and not still_has_mate:
        return "missed"
    return None


def judge_mate(
    before: chess.engine.Score, after: chess.engine.Score, mover: chess.Color
) -> Judgment | None:
    """How bad it is to allow a forced mate or to miss one. None for a move
    that does neither.

    A drop in win percent can't say this, because a mate and a ten-pawn lead
    have the same win percent.
    """
    change = mate_change(before, after, mover)
    before_mover = before if mover == chess.WHITE else -before
    after_mover = after if mover == chess.WHITE else -after
    # Lichess counts a mate as 0 centipawns in these comparisons.
    before_centipawns = before_mover.score() or 0
    after_centipawns = after_mover.score() or 0
    if change == "allowed":
        # It matters less when the game was already lost.
        if before_centipawns < -999:
            return "inaccuracy"
        if before_centipawns < -700:
            return "mistake"
        return "blunder"
    if change == "missed":
        # It matters less when the game is still easily won.
        if after_centipawns > 999:
            return "inaccuracy"
        if after_centipawns > 700:
            return "mistake"
        return "blunder"
    return None


def move_accuracy(before: float, after: float) -> float:
    """From 0 to 100, given the mover's win percent before and after."""
    if after >= before:
        return 100.0
    drop = before - after
    # Lichess fitted this curve through points it chose by hand.
    raw = 103.1668100711649 * math.exp(-0.04354415386753951 * drop) - 3.166924740191411
    # Lichess adds 1 for the engine's own imperfection.
    return max(0.0, min(100.0, raw + 1))


@dataclass(frozen=True)
class WeightedMove:
    """One move's accuracy, and how much it counts toward a mean."""

    # The position the move leads to. The first move leads to ply 1.
    ply: int
    mover: chess.Color
    accuracy: float
    weight: float


def weighted_moves(
    white_win_percents: list[float], first_mover: chess.Color
) -> list[WeightedMove]:
    """Each move's accuracy, given White's win percent at each position.

    Moves in sharp stretches of the game weigh more: a move's weight is how
    much the win percent swings in a window of positions around it.
    """
    count = len(white_win_percents)
    window_size = max(2, min(8, (count - 1) // 10))
    # One window for each move. The first few moves reuse the first window.
    windows = [white_win_percents[:window_size]] * (min(window_size, count) - 2)
    windows += [
        white_win_percents[start : start + window_size]
        for start in range(count - window_size + 1)
    ]
    moves: list[WeightedMove] = []
    for index, window in enumerate(windows):
        before = white_win_percents[index]
        after = white_win_percents[index + 1]
        mover = first_mover if index % 2 == 0 else not first_mover
        if mover == chess.BLACK:
            before, after = 100 - before, 100 - after
        weight = max(0.5, min(12.0, statistics.pstdev(window)))
        moves.append(
            WeightedMove(index + 1, mover, move_accuracy(before, after), weight)
        )
    return moves


def mean_accuracy(moves: list[WeightedMove]) -> float | None:
    """Lichess's accuracy over some moves. None without any.

    It averages two means. The first is weighted by each move's weight. The
    second, a harmonic mean, punishes the worst moves.
    """
    if not moves:
        return None
    weighted_mean = sum(move.accuracy * move.weight for move in moves) / sum(
        move.weight for move in moves
    )
    harmonic_mean = len(moves) / sum(1 / max(1.0, move.accuracy) for move in moves)
    return (weighted_mean + harmonic_mean) / 2


def game_accuracy(
    white_win_percents: list[float], first_mover: chess.Color
) -> dict[chess.Color, float] | None:
    """Each side's accuracy over a game, given White's win percent at each
    position. None when a side made no move."""
    moves = weighted_moves(white_win_percents, first_mover)
    accuracies: dict[chess.Color, float] = {}
    for color in (chess.WHITE, chess.BLACK):
        accuracy = mean_accuracy([move for move in moves if move.mover == color])
        if accuracy is None:
            return None
        accuracies[color] = accuracy
    return accuracies
