import secrets
import threading
from collections.abc import Callable, Mapping
from contextlib import suppress
from typing import Protocol

import chess
import chess.engine

from chess_trainer import engines


class MoveChooser(Protocol):
    def choose_move(self, board: chess.Board, rating: int) -> chess.Move: ...


class UciEngine(Protocol):
    """The parts of python-chess's SimpleEngine that MaiaPlayer uses."""

    def configure(self, options: Mapping[str, int]) -> None: ...

    def play(
        self, board: chess.Board, limit: chess.engine.Limit
    ) -> chess.engine.PlayResult: ...

    def quit(self) -> None: ...

    def close(self) -> None: ...


def open_maia_for_play() -> UciEngine:
    # A fresh seed for each process, so games don't repeat.
    return engines.open_maia(seed=secrets.randbelow(2**32))


class MaiaPlayer:
    """One Maia process, shared by every game. It starts on the first move."""

    def __init__(self, open_engine: Callable[[], UciEngine] = open_maia_for_play):
        self._open_engine = open_engine
        self._engine: UciEngine | None = None
        # python-chess cancels a waiting command when another one arrives, so
        # requests take turns.
        self._lock = threading.Lock()

    def choose_move(self, board: chess.Board, rating: int) -> chess.Move:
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

    def _choose_move(self, board: chess.Board, rating: int) -> chess.Move:
        if self._engine is None:
            self._engine = self._open_engine()
        self._engine.configure({"Elo": rating})
        # Maia ignores search limits: every move is one pass of its network.
        move = self._engine.play(board, chess.engine.Limit(nodes=1)).move
        if move is None or not board.is_legal(move):
            raise chess.engine.EngineError(f"Maia sent an illegal move: {move}")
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


# Started by the first move of a game and stopped when the server shuts down.
maia_player = MaiaPlayer()
