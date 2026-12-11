import secrets
import threading
from collections.abc import Callable, Mapping
from contextlib import suppress
from typing import Protocol

import chess
import chess.engine

from chess_trainer import engines


class MoveChooser(Protocol):
    def choose_move(self, board: chess.Board, rating: int | None) -> chess.Move: ...


class UciEngine(Protocol):
    """The parts of python-chess's SimpleEngine that EnginePlayer uses."""

    def configure(self, options: Mapping[str, int]) -> None: ...

    def play(
        self, board: chess.Board, limit: chess.engine.Limit
    ) -> chess.engine.PlayResult: ...

    def quit(self) -> None: ...

    def close(self) -> None: ...


def open_maia_for_play() -> UciEngine:
    # A fresh seed for each process, so games don't repeat.
    return engines.open_maia(seed=secrets.randbelow(2**32))


def open_stockfish_for_play() -> UciEngine:
    return engines.open_stockfish()


class EnginePlayer:
    """One engine process, shared by every game. It starts on the first move."""

    def __init__(
        self,
        open_engine: Callable[[], UciEngine],
        limit: chess.engine.Limit,
        # The UCI option that sets the engine's rating. None for an engine that
        # always plays its best.
        rating_option: str | None,
    ):
        self._open_engine = open_engine
        self._limit = limit
        self._rating_option = rating_option
        self._engine: UciEngine | None = None
        # python-chess cancels a waiting command when another one arrives, so
        # requests take turns.
        self._lock = threading.Lock()

    def choose_move(self, board: chess.Board, rating: int | None) -> chess.Move:
        if (rating is None) != (self._rating_option is None):
            raise ValueError("Give a rating exactly when the engine takes one.")
        with self._lock:
            try:
                return self._choose_move(board, rating)
            except chess.engine.EngineTerminatedError:
                # The process died. One fresh start usually fixes it.
                self._close_engine()
                return self._choose_move(board, rating)

    def close(self) -> None:
        with self._lock:
            self._close_engine()

    def _choose_move(self, board: chess.Board, rating: int | None) -> chess.Move:
        if self._engine is None:
            self._engine = self._open_engine()
        if self._rating_option is not None and rating is not None:
            self._engine.configure({self._rating_option: rating})
        move = self._engine.play(board, self._limit).move
        if move is None or not board.is_legal(move):
            raise chess.engine.EngineError(f"The engine sent an illegal move: {move}")
        return move

    def _close_engine(self) -> None:
        engine, self._engine = self._engine, None
        if engine is None:
            return
        try:
            with suppress(chess.engine.EngineError):
                engine.quit()
        finally:
            engine.close()


# Maia ignores search limits: every move is one pass of its network.
maia_player = EnginePlayer(
    open_maia_for_play, chess.engine.Limit(nodes=1), rating_option="Elo"
)

# Full strength. Half a second a move on one thread is far beyond any human.
stockfish_player = EnginePlayer(
    open_stockfish_for_play, chess.engine.Limit(time=0.5), rating_option=None
)
