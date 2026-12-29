import chess
import chess.engine
import chess.pgn

from chess_trainer.play.game import read_pgn
from chess_trainer.review.judge import game_accuracy, terminal_score, white_win_percent
from chess_trainer.review.store import PositionRecord


def mainline_boards(pgn: str) -> list[chess.Board]:
    """Every position of the main line, from the start. Each keeps its moves,
    so Stockfish sees the history and can spot repetitions."""
    return game_boards(read_pgn(pgn))


def game_boards(game: chess.pgn.Game) -> list[chess.Board]:
    """The same, for a game that's already read."""
    board = game.board()
    boards = [board.copy()]
    for move in game.mainline_moves():
        board.push(move)
        boards.append(board.copy())
    return boards


def stored_score(position: PositionRecord, board: chess.Board) -> chess.engine.Score:
    """A saved score, or the result for a position where the game is over."""
    if position.mate is not None:
        return chess.engine.Mate(position.mate)
    if position.centipawns is not None:
        return chess.engine.Cp(position.centipawns)
    score = terminal_score(board)
    if score is None:
        raise ValueError(f"Position {position.ply} has no score.")
    return score


def runner_up_score(position: PositionRecord) -> chess.engine.Score | None:
    """The second-best move's score, where the worker searched for one."""
    if position.runner_up_mate is not None:
        return chess.engine.Mate(position.runner_up_mate)
    if position.runner_up_centipawns is not None:
        return chess.engine.Cp(position.runner_up_centipawns)
    return None


def line_from(board: chess.Board, uci_line: str) -> list[chess.Move]:
    """A stored line's moves, up to any that isn't legal."""
    moves: list[chess.Move] = []
    replay = board.copy(stack=False)
    for uci in uci_line.split():
        move = chess.Move.from_uci(uci)
        if not replay.is_legal(move):
            break
        moves.append(move)
        replay.push(move)
    return moves


def accuracies(
    boards: list[chess.Board], positions: list[PositionRecord]
) -> dict[chess.Color, float] | None:
    """Each side's accuracy. None until every position has a score."""
    if len(positions) != len(boards):
        return None
    win_percents = [
        white_win_percent(stored_score(position, boards[position.ply]))
        for position in positions
    ]
    return game_accuracy(win_percents, boards[0].turn)
