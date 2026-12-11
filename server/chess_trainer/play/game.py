import io
import re
import time
from dataclasses import dataclass
from typing import Literal

import chess
import chess.pgn

Color = Literal["white", "black"]
Result = Literal["win", "loss", "draw"]

COLORS: dict[Color, chess.Color] = {"white": chess.WHITE, "black": chess.BLACK}

# Seconds, then an optional increment: 600 or 900+10, as Chess.com writes them.
TIME_CONTROL_PATTERN = r"[1-9][0-9]{0,4}(\+[0-9]{1,3})?"


@dataclass(frozen=True)
class TimeControl:
    initial_ms: int
    increment_ms: int


def parse_time_control(text: str) -> TimeControl:
    match = re.fullmatch(TIME_CONTROL_PATTERN, text)
    if match is None:
        raise ValueError(f"{text} isn't a time control.")
    initial, _, increment = text.partition("+")
    return TimeControl(int(initial) * 1000, int(increment or 0) * 1000)


def clock_after_move(before_ms: int, used_ms: int, increment_ms: int) -> int:
    return max(0, before_ms - used_ms) + increment_ms


@dataclass(frozen=True)
class Ending:
    """How a game ended, from my side of the board."""

    result: Result
    # Chess.com's word for it, so these games read like imported ones.
    reason: str


AUTOMATIC_ENDINGS = {
    chess.Termination.CHECKMATE: "checkmated",
    chess.Termination.STALEMATE: "stalemate",
    chess.Termination.INSUFFICIENT_MATERIAL: "insufficient",
    chess.Termination.SEVENTYFIVE_MOVES: "50move",
    chess.Termination.FIVEFOLD_REPETITION: "repetition",
}


def rules_ending(board: chess.Board, my_color: chess.Color) -> Ending | None:
    """How the rules ended the game, or None while it goes on."""
    outcome = board.outcome()
    if outcome is not None:
        reason = AUTOMATIC_ENDINGS[outcome.termination]
        if outcome.winner is None:
            return Ending("draw", reason)
        return Ending("win" if outcome.winner == my_color else "loss", reason)
    # Chess.com draws these at once, like the endings above. Not
    # outcome(claim_draw=True): it also ends the game when the side to move
    # could repeat a position, before anyone has.
    if board.is_repetition(3):
        return Ending("draw", "repetition")
    if board.is_fifty_moves():
        return Ending("draw", "50move")
    return None


def timeout_ending(board: chess.Board, my_color: chess.Color) -> Ending:
    # As on Chess.com, running out of time only loses if the opponent could
    # still checkmate.
    if board.has_insufficient_material(not my_color):
        return Ending("draw", "timevsinsufficient")
    return Ending("loss", "timeout")


def result_header(ending: Ending, my_color: chess.Color) -> str:
    if ending.result == "draw":
        return "1/2-1/2"
    white_won = (ending.result == "win") == (my_color == chess.WHITE)
    return "1-0" if white_won else "0-1"


def start_board(fen: str | None) -> chess.Board:
    """The position a new game starts from. The usual start without a FEN.

    Raises ValueError with a message the page can show.
    """
    if fen is None:
        return chess.Board()
    try:
        board = chess.Board(fen)
    except ValueError:
        raise ValueError("That FEN isn't a chess position.") from None
    if not board.is_valid():
        raise ValueError("That position can't come up in a real game.")
    # Either color works here: only whether the game is over matters.
    if rules_ending(board, chess.WHITE) is not None:
        raise ValueError("The game is already over in that position.")
    return board


def is_usual_start(board: chess.Board) -> bool:
    return board.fen() == chess.STARTING_FEN


def new_game(
    board: chess.Board,
    my_color: chess.Color,
    opponent: str,
    rating: int | None,
    time_control: str | None,
    started_at: int,
) -> chess.pgn.Game:
    game = chess.pgn.Game()
    game.headers["Event"] = f"Game against {opponent}"
    game.headers["Site"] = "Chess Trainer"
    game.headers["Date"] = time.strftime("%Y.%m.%d", time.localtime(started_at))
    opponent_side = "Black" if my_color == chess.WHITE else "White"
    my_side = "White" if my_color == chess.WHITE else "Black"
    game.headers[my_side] = "Me"
    if rating is None:
        game.headers[opponent_side] = opponent
    else:
        game.headers[opponent_side] = f"{opponent} {rating}"
        game.headers[f"{opponent_side}Elo"] = str(rating)
    # "-" means no time control in PGN.
    game.headers["TimeControl"] = time_control or "-"
    if not is_usual_start(board):
        # Adds the FEN and SetUp headers, which game.board() reads back.
        game.setup(board)
    return game


def read_pgn(text: str) -> chess.pgn.Game:
    game = chess.pgn.read_game(io.StringIO(text))
    if game is None or game.errors:
        raise ValueError("A saved game's PGN couldn't be read.")
    return game


def add_move(game: chess.pgn.Game, move: chess.Move, clock_ms: int | None) -> None:
    node = game.end().add_main_variation(move)
    if clock_ms is not None:
        node.set_clock(clock_ms / 1000)


def remaining_clocks(
    game: chess.pgn.Game, time_control: TimeControl
) -> dict[chess.Color, int]:
    """Each side's time left: its clock after its last move, or the full time."""
    remaining = {
        chess.WHITE: time_control.initial_ms,
        chess.BLACK: time_control.initial_ms,
    }
    for node in game.mainline():
        clock = node.clock()
        if clock is not None:
            # A node's turn is the side to move after it, so the mover is the other.
            remaining[not node.turn()] = round(clock * 1000)
    return remaining


def has_moved(game: chess.pgn.Game, color: chess.Color) -> bool:
    return any(node.turn() != color for node in game.mainline())
