"""Judges a whole line I calculated for a puzzle: my moves and the replies I
expect.

My moves must follow Lichess's line, since its player moves are nearly always
the only good ones. Its defender replies often aren't: another reply can
defend just as well. So Stockfish judges a reply that leaves Lichess's line,
and every move after it.

Stockfish holds the two sides to different standards. My moves must keep the
win. A reply I expect must be about as tough as the best one, since
calculating means expecting the best defense.
"""

import os
import threading
from collections.abc import Callable, Mapping
from contextlib import suppress
from dataclasses import dataclass
from typing import Literal, Protocol

import chess
import chess.engine

from chess_trainer import engines
from chess_trainer.puzzles.solve import IllegalMoveError, start_position
from chess_trainer.review.judge import terminal_score, white_win_percent

# A move may cost its side less than this much win chance and still count.
# Review calls a smaller drop good, and a bigger one an inaccuracy.
MAX_DROP = 5

# Win chance hardly moves once a side is lost, so a reply must also give up
# less than a pawn, in centipawns, to count as the toughest defense.
MAX_DEFENSE_LOSS = 100

# The size of game review's searches. Every search is the same size, so
# scores compare fairly.
NODES = 1_000_000

# "move" is one of my moves, "defense" a reply I expected.
MistakeKind = Literal["move", "defense"]


@dataclass(frozen=True)
class Evaluation:
    # From White's side.
    score: chess.engine.Score
    # Stockfish's choice. None where the game is over.
    best: chess.Move | None


# Scores a position that isn't over. Stockfish in the app, a fake in tests.
Evaluate = Callable[[chess.Board], Evaluation]


@dataclass(frozen=True)
class Mistake:
    # Its place in my line, counted from 0.
    ply: int
    kind: MistakeKind
    # What to play there instead. None when no move there saves the line.
    better: chess.Move | None


@dataclass(frozen=True)
class LineVerdict:
    solved: bool
    mistake: Mistake | None = None
    # Where my line left Lichess's with a reply that defends as well. None if
    # it never did.
    left_solution_at: int | None = None


def judge_line(
    fen: str, solution: list[str], line: list[str], evaluate: Evaluate
) -> LineVerdict:
    """Judges a line I entered, both sides' moves, from the position after the
    opponent's first move. `solution` is the puzzle's moves as UCI, the
    opponent's first move included.

    Raises IllegalMoveError for a move that can't be played, or for a line
    that stops early or runs long.
    """
    board = start_position(fen, solution)
    me = board.turn
    expected = solution[1:]
    if not line:
        raise ValueError("Send at least one move.")
    if len(line) > len(expected):
        raise IllegalMoveError("The line runs past the end of the puzzle.")
    scores = _Scores(evaluate)
    left_at: int | None = None
    for ply, uci in enumerate(line):
        try:
            move = board.parse_uci(uci)
        except ValueError:
            raise IllegalMoveError(f"{uci} isn't legal here.") from None
        mine = board.turn == me
        follows = left_at is None and move == board.parse_uci(expected[ply])
        # Lichess counts any mate as solving the puzzle.
        if not follows and not (mine and _mates(board, move)):
            if mine and left_at is None:
                better = board.parse_uci(expected[ply])
                return LineVerdict(False, Mistake(ply, "move", better))
            best = scores(board).best
            # Only a finished game has no best move, and this one goes on.
            assert best is not None
            if move != best:
                # Two positions after a move each, so both searches are alike.
                best_score = _side(scores(_after(board, best)).score, board.turn)
                score = _side(scores(_after(board, move)).score, board.turn)
                judge = keeps_the_win if mine else defends_as_well
                if not judge(best_score, score):
                    kind: MistakeKind = "move" if mine else "defense"
                    return LineVerdict(False, Mistake(ply, kind, best), left_at)
            if left_at is None:
                left_at = ply
        board.push(move)
        if board.is_game_over() and ply + 1 < len(line):
            raise IllegalMoveError("The game is over before that move.")
        if board.is_game_over() and not (mine and board.is_checkmate()):
            # Only a draw or my own loss gets here, so my last move let it happen.
            last_mine = ply if mine else ply - 1
            return LineVerdict(False, Mistake(last_mine, "move", None), left_at)
    if not board.is_game_over() and len(line) < len(expected):
        my_moves = (len(expected) + 1) // 2
        raise IllegalMoveError(f"Enter the whole line: {my_moves} moves of yours.")
    return LineVerdict(True, left_solution_at=left_at)


def _mates(board: chess.Board, move: chess.Move) -> bool:
    return _after(board, move).is_checkmate()


def _after(board: chess.Board, move: chess.Move) -> chess.Board:
    after = board.copy(stack=False)
    after.push(move)
    return after


def _side(white_score: chess.engine.Score, side: chess.Color) -> chess.engine.Score:
    return white_score if side == chess.WHITE else -white_score


def _win_percent(score: chess.engine.Score) -> float:
    # The formula is the same for both sides, so a score from one side's view
    # gives that side's win chance.
    return white_win_percent(score)


def keeps_the_win(best: chess.engine.Score, played: chess.engine.Score) -> bool:
    """My move against Stockfish's, both scored from my side."""
    if played >= best:
        return True
    zero = chess.engine.Cp(0)
    if best.is_mate() and best > zero and not (played.is_mate() and played > zero):
        # It gives up a forced mate. A slower mate is fine.
        return False
    if played.is_mate() and played < zero:
        # It lets the opponent force mate.
        return False
    return _win_percent(best) - _win_percent(played) < MAX_DROP


def defends_as_well(best: chess.engine.Score, played: chess.engine.Score) -> bool:
    """A reply I expected against Stockfish's, both scored from the
    defender's side."""
    if played >= best:
        return True
    if played.is_mate() or best.is_mate():
        # A quicker mate, or a mate the best reply avoids.
        return False
    loss = best.score(mate_score=0) - played.score(mate_score=0)
    drop = _win_percent(best) - _win_percent(played)
    return loss < MAX_DEFENSE_LOSS and drop < MAX_DROP


class _Scores:
    """Scores each position once. The position after one move is the one
    before the next, so most positions are asked for twice."""

    def __init__(self, evaluate: Evaluate) -> None:
        self._evaluate = evaluate
        self._known: dict[str, Evaluation] = {}

    def __call__(self, board: chess.Board) -> Evaluation:
        key = board.fen()
        if key not in self._known:
            over = terminal_score(board) if board.is_game_over() else None
            self._known[key] = (
                Evaluation(over, None) if over is not None else self._evaluate(board)
            )
        return self._known[key]


class AnalysisEngine(Protocol):
    """The parts of python-chess's SimpleEngine that judging a line uses."""

    def configure(self, options: Mapping[str, int]) -> None: ...

    def analyse(
        self, board: chess.Board, limit: chess.engine.Limit
    ) -> chess.engine.InfoDict: ...

    def quit(self) -> None: ...

    def close(self) -> None: ...


def open_stockfish_for_lines() -> AnalysisEngine:
    engine = engines.open_stockfish()
    # One core stays free, so the browser and server stay responsive.
    threads = max(1, (os.cpu_count() or 2) - 1)
    engine.configure({"Threads": threads, "Hash": 256})
    return engine


class LineEvaluator:
    """One Stockfish process, shared by every check. It starts on first use,
    so a line that follows Lichess's never starts it."""

    def __init__(
        self,
        open_engine: Callable[[], AnalysisEngine] = open_stockfish_for_lines,
        nodes: int = NODES,
    ) -> None:
        self._open_engine = open_engine
        self._limit = chess.engine.Limit(nodes=nodes)
        self._engine: AnalysisEngine | None = None
        # python-chess cancels a waiting command when another one arrives, so
        # requests take turns.
        self._lock = threading.Lock()

    def evaluate(self, board: chess.Board) -> Evaluation:
        with self._lock:
            try:
                return self._evaluate(board)
            except chess.engine.EngineTerminatedError:
                # The process died. One fresh start usually fixes it.
                self._close_engine()
                return self._evaluate(board)

    def close(self) -> None:
        with self._lock:
            self._close_engine()

    def _evaluate(self, board: chess.Board) -> Evaluation:
        if self._engine is None:
            self._engine = self._open_engine()
        info = self._engine.analyse(board, self._limit)
        score = info.get("score")
        if score is None:
            raise chess.engine.EngineError("Stockfish sent no score.")
        line = info.get("pv", [])
        if not line:
            raise chess.engine.EngineError("Stockfish sent no move.")
        return Evaluation(score.white(), line[0])

    def _close_engine(self) -> None:
        engine, self._engine = self._engine, None
        if engine is None:
            return
        try:
            with suppress(chess.engine.EngineError):
                engine.quit()
        finally:
            engine.close()


line_evaluator = LineEvaluator()
