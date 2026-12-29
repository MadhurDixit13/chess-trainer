"""Turns the mistakes in my reviewed games into cards, and judges my answers
to them.

A game is banked once, when its review is done and I've seen Stockfish's
verdict. A card made any earlier would give a think-first moment away. A card
keeps the scores it was made with, so reviewing the game again or changing a
label's cutoff leaves the bank alone.
"""

import logging
import sqlite3
from collections.abc import Sequence

import chess

from chess_trainer.mistakes import store
from chess_trainer.mistakes.store import CardRecord, NewCard
from chess_trainer.play.game import COLORS
from chess_trainer.puzzles.calculation import Evaluate
from chess_trainer.review import store as review_store
from chess_trainer.review.game import line_from, mainline_boards
from chess_trainer.review.judge import terminal_score
from chess_trainer.review.labels import (
    Label,
    LabeledMove,
    book_move_count,
    label_moves,
    label_other_move,
)
from chess_trainer.review.store import PositionRecord

logger = logging.getLogger(__name__)

CARD_LABELS: tuple[Label, ...] = ("mistake", "miss", "blunder")

# Win percent hardly moves once a game is lost, so almost any answer there
# would pass. A card needs a drop this big, or a forced mate I gave up.
MIN_DROP = 10

# An answer is right when a review would give it one of these.
RIGHT_LABELS: tuple[Label, ...] = ("best", "excellent", "good")


def game_mistakes(
    boards: Sequence[chess.Board],
    positions: Sequence[PositionRecord],
    moves: Sequence[LabeledMove],
    my_color: chess.Color,
) -> list[NewCard]:
    """A card for each of my mistakes, misses and blunders, in game order."""
    by_ply = {position.ply: position for position in positions}
    cards: list[NewCard] = []
    for move in moves:
        before_board = boards[move.ply - 1]
        before = by_ply[move.ply - 1]
        if before_board.turn != my_color or move.label not in CARD_LABELS:
            continue
        if move.win_percent_drop < MIN_DROP and move.mate != "missed":
            continue
        has_score = before.centipawns is not None or before.mate is not None
        if not has_score or not line_from(before_board, before.best_line):
            # Without Stockfish's move, the card would have no answer.
            continue
        cards.append(
            NewCard(
                ply=move.ply,
                fen=before_board.fen(),
                opponent_move=before_board.peek().uci()
                if before_board.move_stack
                else None,
                played=boards[move.ply].peek().uci(),
                label=move.label,
                win_percent_drop=move.win_percent_drop,
                best_line=before.best_line,
                centipawns=before.centipawns,
                mate=before.mate,
            )
        )
    return cards


def bank_new_games(
    connection: sqlite3.Connection, openings: sqlite3.Connection | None, now: int
) -> None:
    """Banks every game that's ready and isn't banked yet."""
    for review in store.unbanked_reviews(connection):
        cards: list[NewCard] = []
        game = review_store.load_game(connection, review_store.game_key(review))
        if game is not None:
            try:
                boards = mainline_boards(game.pgn)
                positions = review_store.load_positions(connection, review.id)
                moves = label_moves(
                    boards, positions, book_move_count(openings, boards)
                )
                cards = game_mistakes(boards, positions, moves, COLORS[game.color])
            except ValueError:
                # Banked without cards, so every visit doesn't try it again.
                logger.exception("A game's mistakes couldn't be banked.")
        store.bank_review(connection, review, cards, now)


def grade_answer(
    card: CardRecord, move: chess.Move, evaluate: Evaluate
) -> tuple[Label, float]:
    """How a review would label my answer to a card, and how far it drops my
    win percent. `move` must be legal in the card's position.

    Stockfish searches only when it has to: its own move is best, and the
    move I played in the game keeps the label it got then.
    """
    board = chess.Board(card.fen)
    if move.uci() == card.played:
        return card.label, card.win_percent_drop
    best_line = line_from(board, card.best_line)
    if best_line[:1] == [move]:
        return "best", 0.0
    after_board = board.copy(stack=False)
    after_board.push(move)
    after = terminal_score(after_board)
    if after is None:
        after = evaluate(after_board).score
    before = store.position_score(card)
    return label_other_move(board, after_board, before, after, best_line)
