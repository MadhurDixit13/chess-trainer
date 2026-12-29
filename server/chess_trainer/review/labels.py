"""Chess.com's move labels, worked out from a review's scores.

Chess.com publishes its cutoffs for most labels as a loss of expected points,
from 0 to 1. A win percent is expected points times 100, so the same cutoffs
work on Lichess's win percents. Chess.com doesn't define great, brilliant,
miss or book exactly, so those rules are our own reading of its descriptions.
"""

import sqlite3
from dataclasses import dataclass
from typing import Literal

import chess
import chess.engine

from chess_trainer.openings.lookup import is_named_position
from chess_trainer.review.game import line_from, runner_up_score, stored_score
from chess_trainer.review.judge import (
    Judgment,
    MateChange,
    judge_mate,
    mate_change,
    white_win_percent,
)
from chess_trainer.review.store import PositionRecord

Label = Literal[
    "brilliant",
    "great",
    "best",
    "excellent",
    "good",
    "book",
    "inaccuracy",
    "mistake",
    "miss",
    "blunder",
]

# Each label covers drops in the mover's win percent below its number.
# Anything larger is a blunder.
DROP_LABELS: list[tuple[float, Label]] = [
    (2, "excellent"),
    (5, "good"),
    (10, "inaccuracy"),
    (20, "mistake"),
]

# From least to most harmful.
SEVERITY: list[Label] = ["excellent", "good", "inaccuracy", "mistake", "blunder"]

# A great move is the best one, and every other move costs at least this much.
# Captures don't count: taking back a piece is the only good move, but obvious.
GREAT_MOVE_MARGIN = 10

# Giving up a piece counts as a sacrifice. Giving up a pawn doesn't.
SACRIFICE_MATERIAL = 2

# A brilliant move leaves the mover at least level.
BRILLIANT_MIN_WIN_PERCENT = 50

# Where another move would leave the mover this far ahead, a sacrifice isn't
# needed, so it isn't brilliant.
BRILLIANT_MAX_ALTERNATIVE = 90

PIECE_VALUES = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
}

# A move that fails to punish one of these is a miss.
PUNISHABLE: tuple[Label, ...] = ("mistake", "miss", "blunder")

# Giving up a forced mate is a miss while the mover stays ahead.
MISSED_MATE_MIN_WIN_PERCENT = 50


@dataclass(frozen=True)
class LabeledMove:
    # The position the move leads to. The first move leads to ply 1.
    ply: int
    label: Label
    # Set when the move allowed a forced mate or gave one up.
    mate: MateChange | None
    # How far the mover's win percent fell, out of 100. Negative when it rose.
    win_percent_drop: float


def book_move_count(
    openings: sqlite3.Connection | None, boards: list[chess.Board]
) -> int:
    """How many moves from the start each reach a named opening position.

    The count stops at the first unnamed position, so a later transposition
    into a named one isn't book.
    """
    if openings is None:
        return 0
    count = 0
    for board in boards[1:]:
        if not is_named_position(openings, board):
            break
        count += 1
    return count


def label_moves(
    boards: list[chess.Board], positions: list[PositionRecord], book_moves: int
) -> list[LabeledMove]:
    """A label for each move whose positions on both sides have scores."""
    by_ply = {position.ply: position for position in positions}
    labeled: list[LabeledMove] = []
    for ply in range(1, len(boards)):
        before, after = by_ply.get(ply - 1), by_ply.get(ply)
        if before is None or after is None:
            continue
        previous = labeled[-1] if labeled and labeled[-1].ply == ply - 1 else None
        # Where the opponent's last move was a mistake, how the mover stood
        # before it.
        before_opponent_mistake = None
        if previous is not None and previous.label in PUNISHABLE:
            before_opponent_mistake = mover_win_percent(
                stored_score(by_ply[ply - 2], boards[ply - 2]), boards[ply - 1].turn
            )
        labeled.append(
            _label_move(
                ply,
                boards[ply - 1],
                boards[ply],
                before,
                after,
                before_opponent_mistake,
                in_book=ply <= book_moves,
            )
        )
    return labeled


def _label_move(
    ply: int,
    before_board: chess.Board,
    after_board: chess.Board,
    before_position: PositionRecord,
    after_position: PositionRecord,
    before_opponent_mistake: float | None,
    in_book: bool,
) -> LabeledMove:
    mover = before_board.turn
    before = stored_score(before_position, before_board)
    after = stored_score(after_position, after_board)
    after_percent = mover_win_percent(after, mover)
    drop = mover_win_percent(before, mover) - after_percent
    change = mate_change(before, after, mover)
    played = after_board.peek()
    best_line = line_from(before_board, before_position.best_line)
    # Any mate is best, even where Stockfish's line has another.
    played_best = after_board.is_checkmate() or best_line[:1] == [played]

    label: Label
    if in_book:
        label = "book"
    elif played_best:
        label = "best"
    else:
        label = worse(drop_label(drop), judge_mate(before, after, mover))

    if label in ("best", "excellent"):
        # Where the best move was played, the alternative is the second best.
        # Otherwise it's the best.
        alternative = runner_up_score(before_position) if label == "best" else before
        reply_line = line_from(after_board, after_position.best_line)
        if _is_brilliant(before_board, after_board, after, alternative, reply_line):
            label = "brilliant"
        elif (
            label == "best"
            and not before_board.is_capture(played)
            and _is_great(before, before_position, mover)
        ):
            label = "great"
    elif label in ("mistake", "blunder") and _is_miss(
        change, after_percent, before_opponent_mistake
    ):
        label = "miss"
    return LabeledMove(
        ply=ply, label=label, mate=change, win_percent_drop=round(drop, 1)
    )


def label_other_move(
    before_board: chess.Board,
    after_board: chess.Board,
    before: chess.engine.Score,
    after: chess.engine.Score,
    best_line: list[chess.Move],
) -> tuple[Label, float]:
    """The label for a move that wasn't played in the game, and how far it
    drops the mover's win percent. The scores are from White's side.

    It's judged like a game move, but it can't be great or brilliant: those
    need searches that only the review makes.
    """
    mover = before_board.turn
    drop = mover_win_percent(before, mover) - mover_win_percent(after, mover)
    # Any mate is best, even where Stockfish's line has another.
    if after_board.is_checkmate() or best_line[:1] == [after_board.peek()]:
        return "best", round(drop, 1)
    label = worse(drop_label(drop), judge_mate(before, after, mover))
    return label, round(drop, 1)


def mover_win_percent(score: chess.engine.Score, mover: chess.Color) -> float:
    """The mover's win percent, given a score from White's side."""
    white = white_win_percent(score)
    return white if mover == chess.WHITE else 100 - white


def drop_label(drop: float) -> Label:
    for ceiling, label in DROP_LABELS:
        if drop < ceiling:
            return label
    return "blunder"


def worse(label: Label, mate_judgment: Judgment | None) -> Label:
    """A forced mate allowed or missed can be worse than the drop says."""
    if mate_judgment is None:
        return label
    return max(label, mate_judgment, key=SEVERITY.index)


def _is_miss(
    change: MateChange | None,
    after_percent: float,
    before_opponent_mistake: float | None,
) -> bool:
    """Whether a mistake lets a chance go: the opponent's mistake goes
    unpunished, or a forced mate is given up.

    A move that leaves the mover worse off than before the chance came is a
    mistake of its own, not a miss.
    """
    if change == "missed" and after_percent >= MISSED_MATE_MIN_WIN_PERCENT:
        return True
    return (
        before_opponent_mistake is not None and after_percent >= before_opponent_mistake
    )


def _is_great(
    best: chess.engine.Score, position: PositionRecord, mover: chess.Color
) -> bool:
    runner_up = runner_up_score(position)
    if runner_up is None:
        return False
    margin = mover_win_percent(best, mover) - mover_win_percent(runner_up, mover)
    return margin >= GREAT_MOVE_MARGIN


def _is_brilliant(
    before_board: chess.Board,
    after_board: chess.Board,
    after: chess.engine.Score,
    alternative: chess.engine.Score | None,
    reply_line: list[chess.Move],
) -> bool:
    mover = before_board.turn
    if alternative is None:
        return False
    if mover_win_percent(after, mover) < BRILLIANT_MIN_WIN_PERCENT:
        return False
    if mover_win_percent(alternative, mover) >= BRILLIANT_MAX_ALTERNATIVE:
        return False
    return is_sacrifice(before_board, after_board, reply_line)


def material_balance(board: chess.Board, color: chess.Color) -> int:
    """The color's material minus the opponent's, in pawns."""
    return sum(
        value * (len(board.pieces(piece, color)) - len(board.pieces(piece, not color)))
        for piece, value in PIECE_VALUES.items()
    )


def is_sacrifice(
    before_board: chess.Board, after_board: chess.Board, reply_line: list[chess.Move]
) -> bool:
    """Whether the move gives up a piece that the best reply takes.

    `reply_line` is Stockfish's best line after the move. A piece that was
    hanging before the move doesn't count, since the move didn't offer it.
    """
    if reply_line and _was_hanging(before_board, reply_line[0].to_square):
        return False
    return gives_up_material(before_board, after_board, reply_line)


def gives_up_material(
    before_board: chess.Board, after_board: chess.Board, reply_line: list[chess.Move]
) -> bool:
    """Whether the best reply to a move wins two pawns' worth or more.

    `reply_line` is Stockfish's best line after the move. The mover's next
    move must not win the material straight back, so a trade doesn't count.
    """
    mover = before_board.turn
    ceiling = material_balance(before_board, mover) - SACRIFICE_MATERIAL
    replay = after_board.copy(stack=False)
    balances: list[int] = []
    for move in reply_line[:2]:
        replay.push(move)
        balances.append(material_balance(replay, mover))
    return bool(balances) and max(balances) <= ceiling


def _was_hanging(board: chess.Board, square: chess.Square) -> bool:
    """Whether the side to move's piece on the square could already be taken
    for a profit: it's attacked, and undefended or attacked by a cheaper piece.
    """
    mover = board.turn
    piece = board.piece_at(square)
    if piece is None or piece.color != mover or piece.piece_type == chess.KING:
        return False
    attackers = board.attackers(not mover, square)
    if not attackers:
        return False
    if not board.attackers(mover, square):
        return True
    # A king can't take a defended piece, so it counts as the dearest attacker.
    cheapest = min(
        PIECE_VALUES.get(board.piece_type_at(attacker) or chess.KING, 100)
        for attacker in attackers
    )
    return cheapest < PIECE_VALUES[piece.piece_type]
