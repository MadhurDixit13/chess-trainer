"""The moments of a game worth a second look, picked from a review's labels.

Moments are plies: the position after my move, so the first move is ply 1.
"""

import heapq
from collections.abc import Sequence

import chess

from chess_trainer.review.game import runner_up_score, stored_score
from chess_trainer.review.labels import Label, LabeledMove, mover_win_percent
from chess_trainer.review.store import PositionRecord

KEY_MOMENT_COUNT = 5

# A mistake in a game that's already decided can cost almost nothing, so it
# isn't a key moment.
KEY_MOMENT_MIN_DROP = 10

KEY_MOMENT_LABELS: tuple[Label, ...] = ("mistake", "miss", "blunder")

# Thinking first also asks about some of my best moves. Otherwise every
# moment would give away that I went wrong there.
GOOD_MOMENT_COUNT = 2

GOOD_MOMENT_LABELS: tuple[Label, ...] = ("brilliant", "great")


def key_moments(
    boards: Sequence[chess.Board],
    moves: Sequence[LabeledMove],
    my_color: chess.Color,
) -> list[int]:
    """My costliest mistakes, misses and blunders, in game order."""
    my_mistakes = [
        move
        for move in moves
        if move.label in KEY_MOMENT_LABELS
        and move.win_percent_drop >= KEY_MOMENT_MIN_DROP
        and boards[move.ply - 1].turn == my_color
    ]
    worst = heapq.nlargest(
        KEY_MOMENT_COUNT, my_mistakes, key=lambda move: move.win_percent_drop
    )
    return sorted(move.ply for move in worst)


def think_first_moments(
    boards: Sequence[chess.Board],
    positions: Sequence[PositionRecord],
    moves: Sequence[LabeledMove],
    my_color: chess.Color,
) -> list[int]:
    """The key moments, plus my great and brilliant moves where the other
    moves cost the most, in game order."""
    by_ply = {position.ply: position for position in positions}

    def margin(move: LabeledMove) -> float:
        """How far the second-best move would have dropped my win percent."""
        before = by_ply[move.ply - 1]
        runner_up = runner_up_score(before)
        if runner_up is None:
            return 0
        best = stored_score(before, boards[move.ply - 1])
        return mover_win_percent(best, my_color) - mover_win_percent(
            runner_up, my_color
        )

    my_good_moves = [
        move
        for move in moves
        if move.label in GOOD_MOMENT_LABELS and boards[move.ply - 1].turn == my_color
    ]
    best = heapq.nlargest(GOOD_MOMENT_COUNT, my_good_moves, key=margin)
    return sorted({*key_moments(boards, moves, my_color), *(move.ply for move in best)})
