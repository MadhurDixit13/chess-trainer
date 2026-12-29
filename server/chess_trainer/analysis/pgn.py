import io
from collections import deque

import chess
import chess.pgn
from pydantic import BaseModel


class PgnError(ValueError):
    pass


class PgnMove(BaseModel):
    # The index in PgnGame.moves of the move this one follows. None for a
    # first move.
    parent: int | None
    uci: str
    san: str


class PgnGame(BaseModel):
    start_fen: str
    # A flat list, so a long game never nests deeply. Each move comes after its
    # parent. A parent's first child continues its line, and later children
    # are side variations.
    moves: list[PgnMove]


def parse_pgn(text: str) -> PgnGame:
    game = chess.pgn.read_game(io.StringIO(text))
    if game is None:
        raise PgnError("Paste a FEN or a PGN first.")
    if game.errors:
        raise PgnError(f"Couldn't read that PGN: {game.errors[0]}")
    start = game.board()
    if type(start) is not chess.Board or start.chess960:
        raise PgnError("Only standard chess can be analyzed here.")
    # python-chess reads any text as a game with no moves, so junk lands here.
    if not game.variations:
        raise PgnError("That PGN has no moves in it.")
    return game_tree(game)


def game_tree(game: chess.pgn.Game) -> PgnGame:
    """Every move of a game, side variations included, as a flat list."""
    start = game.board()
    moves: list[PgnMove] = []
    # Breadth first, so a parent is always listed before its children.
    pending: deque[tuple[chess.pgn.GameNode, chess.Board, int | None]] = deque(
        [(game, start, None)]
    )
    while pending:
        node, board, parent = pending.popleft()
        for child in node.variations:
            moves.append(
                PgnMove(parent=parent, uci=child.move.uci(), san=board.san(child.move))
            )
            after = board.copy(stack=False)
            after.push(child.move)
            pending.append((child, after, len(moves) - 1))
    return PgnGame(start_fen=start.fen(), moves=moves)
