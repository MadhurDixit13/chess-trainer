"""Splits a game into opening, middlegame and endgame, as Lichess does.

Ported from scalachess's Divider.scala. The middlegame starts at the first
position with few pieces left, a sparse back rank, or White's and Black's
pieces mixed together. The endgame starts once six or fewer pieces other than
kings and pawns are left.
"""

from dataclasses import dataclass
from typing import Literal

import chess

Phase = Literal["opening", "middlegame", "endgame"]

PHASES: tuple[Phase, ...] = ("opening", "middlegame", "endgame")


@dataclass(frozen=True)
class Division:
    # Where each phase starts, as an index into the game's positions. None when
    # the game never reaches it.
    middlegame: int | None
    endgame: int | None

    def phase_at(self, index: int) -> Phase:
        if self.endgame is not None and index >= self.endgame:
            return "endgame"
        if self.middlegame is not None and index >= self.middlegame:
            return "middlegame"
        return "opening"


def divide(boards: list[chess.Board]) -> Division:
    """`boards` holds every position from the start, so an index is a ply."""
    middlegame = next(
        (
            index
            for index, board in enumerate(boards)
            if majors_and_minors(board) <= 10
            or back_rank_sparse(board)
            or mixedness(board) > 150
        ),
        None,
    )
    endgame = None
    if middlegame is not None:
        # Searched from the start, as Lichess does, not from the middlegame.
        endgame = next(
            (
                index
                for index, board in enumerate(boards)
                if majors_and_minors(board) <= 6
            ),
            None,
        )
    # A game can go straight from the opening to the endgame.
    if middlegame is not None and endgame is not None and middlegame >= endgame:
        middlegame = None
    return Division(middlegame, endgame)


def majors_and_minors(board: chess.Board) -> int:
    """Pieces other than kings and pawns, for both sides."""
    return chess.popcount(board.occupied & ~(board.kings | board.pawns))


def back_rank_sparse(board: chess.Board) -> bool:
    """Fewer than four pieces on either side's back rank, a sign of
    development."""
    white = chess.popcount(chess.BB_RANK_1 & board.occupied_co[chess.WHITE])
    black = chess.popcount(chess.BB_RANK_8 & board.occupied_co[chess.BLACK])
    return white < 4 or black < 4


# Every two-by-two block of squares. The first covers a1, b1, a2 and b2.
_REGIONS = [0x0303 << (file + 8 * rank) for rank in range(7) for file in range(7)]


def mixedness(board: chess.Board) -> int:
    """Lichess's measure of how mixed together White's and Black's pieces
    are."""
    total = 0
    for index, region in enumerate(_REGIONS):
        # The block's lower rank, counted from 1.
        rank = index // 7 + 1
        white = chess.popcount(board.occupied_co[chess.WHITE] & region)
        black = chess.popcount(board.occupied_co[chess.BLACK] & region)
        total += _region_score(rank, white, black)
    return total


def _region_score(rank: int, white: int, black: int) -> int:
    """Lichess's score for one block, from its rank and how many white and
    black pieces it holds."""
    match (white, black):
        case (0, 1):
            return 1 + rank
        case (0, 2):
            return 2 + (6 - rank) if rank < 6 else 0
        case (0, 3) | (0, 4):
            return 3 + (7 - rank) if rank < 7 else 0
        case (1, 0):
            return 1 + (8 - rank)
        case (1, 1):
            return 5 + abs(4 - rank)
        case (1, 2):
            return 4 + (7 - rank)
        case (1, 3):
            return 5 + (7 - rank)
        case (2, 0):
            return 2 + (rank - 2) if rank > 2 else 0
        case (2, 1):
            return 4 + (rank - 1)
        case (2, 2):
            return 7
        case (3, 0):
            return 3 + (rank - 1) if rank > 1 else 0
        case (3, 1):
            return 5 + (rank - 1)
        case (4, 0):
            # A group of four on the home rank scores nothing.
            return 3 + (rank - 1) if rank > 1 else 0
    return 0
