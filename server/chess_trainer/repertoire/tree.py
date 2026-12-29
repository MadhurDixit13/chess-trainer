"""A repertoire as one PGN game, whose side variations are its lines.

python-chess holds the game and writes it back, so the comments, annotation
marks and arrows of an imported study pass through untouched. Nothing here
shows them yet.

A line is named by its moves from the start, as UCI. That needs no ids, and it
can't point at the wrong move after another change.
"""

import io
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

import chess
import chess.pgn

from chess_trainer.play.game import Color

Name = Literal["white", "black-e4", "black-other"]

# The color I play in each repertoire.
COLORS: dict[Name, Color] = {
    "white": "white",
    "black-e4": "black",
    "black-other": "black",
}

TITLES: dict[Name, str] = {
    "white": "White",
    "black-e4": "Black against 1. e4",
    "black-other": "Black against 1. d4 and other first moves",
}

KINGS_PAWN = chess.Move.from_uci("e2e4")

# Longer than any opening line. It stops a runaway request.
MAX_LINE_MOVES = 200


class RepertoireError(ValueError):
    """A change the repertoire can't take. The message is for the user."""


@dataclass(frozen=True)
class ImportCounts:
    # Games in the PGN that have moves. A Lichess study has one per chapter.
    chapters: int
    # Moves that weren't in the repertoire before.
    added: int
    # Chapters left out: python-chess found an error in them, or they start
    # from another position.
    unreadable: int
    other_start: int
    # Lines left out because their first move belongs in another repertoire.
    wrong_first_move: int


def new_game(name: Name) -> chess.pgn.Game:
    game = chess.pgn.Game()
    game.headers["Event"] = f"Repertoire: {TITLES[name]}"
    return game


def read_game(name: Name, pgn: str | None) -> chess.pgn.Game:
    """The saved repertoire, or an empty one for None."""
    if pgn is None:
        return new_game(name)
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None or game.errors:
        raise ValueError(f"The saved {name} repertoire couldn't be read.")
    return game


def write_game(game: chess.pgn.Game) -> str:
    return str(game)


def first_move_fits(name: Name, move: chess.Move) -> bool:
    """Whether a line that starts with this move belongs in the repertoire."""
    if name == "black-e4":
        return move == KINGS_PAWN
    if name == "black-other":
        return move != KINGS_PAWN
    return True


def _first_move_rule(name: Name) -> str:
    if name == "black-e4":
        return "Lines here start with 1. e4. Other first moves have their own tab."
    return "1. e4 has its own tab. Lines here start with any other move."


def add_line(name: Name, game: chess.pgn.Game, moves: Sequence[str]) -> int:
    """Adds a line of UCI moves from the start, following the moves that are
    already there. Returns how many moves are new."""
    if not moves:
        raise RepertoireError("Play a move to add it.")
    if len(moves) > MAX_LINE_MOVES:
        raise RepertoireError(f"A line can have {MAX_LINE_MOVES} moves at most.")
    node: chess.pgn.GameNode = game
    board = game.board()
    added = 0
    for index, uci in enumerate(moves):
        try:
            move = board.parse_uci(uci)
        except ValueError:
            raise RepertoireError(f"{uci} isn't legal there.") from None
        if index == 0 and not first_move_fits(name, move):
            raise RepertoireError(_first_move_rule(name))
        if node.has_variation(move):
            node = node.variation(move)
        else:
            node = node.add_variation(move)
            added += 1
        board.push(move)
    return added


def find_move(game: chess.pgn.Game, moves: Sequence[str]) -> chess.pgn.ChildNode:
    """The move at the end of a line of UCI moves from the start."""
    node: chess.pgn.GameNode = game
    for uci in moves:
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            move = None
        if move is None or not node.has_variation(move):
            raise RepertoireError("That move isn't in the repertoire any more.")
        node = node.variation(move)
    if not isinstance(node, chess.pgn.ChildNode):
        raise RepertoireError("Pick a move first.")
    return node


def delete_line(game: chess.pgn.Game, moves: Sequence[str]) -> int:
    """Removes the move at the end of the line and everything after it.
    Returns how many moves went."""
    node = find_move(game, moves)
    removed = count_moves(node) + 1
    node.parent.remove_variation(node)
    return removed


def promote_line(game: chess.pgn.Game, moves: Sequence[str]) -> None:
    """Makes the line the main one: each of its moves becomes the first
    choice where it's played."""
    node: chess.pgn.GameNode = find_move(game, moves)
    while isinstance(node, chess.pgn.ChildNode):
        node.parent.promote_to_main(node)
        node = node.parent


def count_moves(node: chess.pgn.GameNode) -> int:
    """How many moves come after this one, side variations included."""
    count = 0
    pending = list(node.variations)
    while pending:
        child = pending.pop()
        count += 1
        pending.extend(child.variations)
    return count


def import_pgn(name: Name, game: chess.pgn.Game, text: str) -> ImportCounts:
    """Merges every game in a PGN into the repertoire. It only adds: a move,
    comment or mark that's already there stays as it is."""
    chapters = added = unreadable = other_start = wrong_first_move = 0
    handle = io.StringIO(text)
    while (source := chess.pgn.read_game(handle)) is not None:
        # python-chess reads any text as a game with no moves.
        if not source.variations:
            continue
        chapters += 1
        if source.errors:
            unreadable += 1
            continue
        start = source.board()
        if type(start) is not chess.Board or start.fen() != chess.STARTING_FEN:
            other_start += 1
            continue
        for first in source.variations:
            if not first_move_fits(name, first.move):
                wrong_first_move += 1
                continue
            added += _merge_move(game, first)
    return ImportCounts(chapters, added, unreadable, other_start, wrong_first_move)


def _merge_move(target: chess.pgn.GameNode, source: chess.pgn.ChildNode) -> int:
    """Copies a move and all that follows it into `target`. Returns how many
    moves are new."""
    added = 0
    # A list, not recursion, so a long line can't nest too deeply.
    pending = [(target, source)]
    while pending:
        parent, move = pending.pop()
        if parent.has_variation(move.move):
            node = parent.variation(move.move)
        else:
            node = parent.add_variation(move.move)
            added += 1
        node.comment = node.comment or move.comment
        node.starting_comment = node.starting_comment or move.starting_comment
        node.nags |= move.nags
        # Reversed, so the list hands them back in the PGN's own order.
        pending.extend((node, child) for child in reversed(move.variations))
    return added
