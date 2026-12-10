import logging
import os
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from contextlib import closing, suppress
from typing import Protocol

import chess
import chess.engine

from chess_trainer import db, engines
from chess_trainer.review import store
from chess_trainer.review.game import accuracies, mainline_boards
from chess_trainer.review.judge import terminal_score

logger = logging.getLogger(__name__)

# About 0.3 seconds a search on nine cores of an M5. A rapid game takes 20 to
# 40 seconds, with a second search wherever the game's move was the best.
# Every search is the same size, so scores compare fairly.
NODES = 1_000_000

# Enough of Stockfish's line to show why its move is best.
BEST_LINE_LENGTH = 8

ENGINE_STOPPED = "Stockfish stopped unexpectedly. Review the game again to retry."


class ReviewEngine(Protocol):
    """The parts of python-chess's SimpleEngine that reviews use."""

    def configure(self, options: Mapping[str, int]) -> None: ...

    def analyse(
        self,
        board: chess.Board,
        limit: chess.engine.Limit,
        *,
        game: object = None,
        root_moves: Iterable[chess.Move] | None = None,
    ) -> chess.engine.InfoDict: ...

    def quit(self) -> None: ...

    def close(self) -> None: ...


def open_stockfish_for_review() -> ReviewEngine:
    engine = engines.open_stockfish()
    # One core stays free, so the browser and server stay responsive.
    threads = max(1, (os.cpu_count() or 2) - 1)
    engine.configure({"Threads": threads, "Hash": 256})
    return engine


class ReviewWorker:
    """Reviews queued games one at a time, on a thread of its own.

    Each position is saved as soon as Stockfish scores it, so the page can
    show progress, and a stopped review picks up where it left off.
    """

    def __init__(
        self,
        connect: Callable[[], sqlite3.Connection] = db.connect,
        open_engine: Callable[[], ReviewEngine] = open_stockfish_for_review,
    ) -> None:
        self._connect = connect
        self._open_engine = open_engine
        self._engine: ReviewEngine | None = None
        self._wake = threading.Event()
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stopping.clear()
        self._thread = threading.Thread(
            target=self._run, name="review-worker", daemon=True
        )
        self._thread.start()

    def wake(self) -> None:
        """Tells the worker that a review was queued."""
        self._wake.set()

    def stop(self) -> None:
        """Finishes the current position, then stops. Blocks until it has."""
        self._stopping.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join()
            self._thread = None
        # The thread closes Stockfish as it ends. This covers a worker run by
        # hand, as in tests.
        self._close_engine()

    def _run(self) -> None:
        with closing(self._connect()) as connection:
            while not self._stopping.is_set():
                # Cleared before looking, so a review queued meanwhile isn't
                # missed.
                self._wake.clear()
                try:
                    reviewed = self.review_next(connection)
                except Exception:
                    logger.exception("The review worker failed.")
                    reviewed = False
                if not reviewed:
                    # Stockfish holds memory, so it stops while there's no work.
                    self._close_engine()
                    self._wake.wait()
        self._close_engine()

    def review_next(self, connection: sqlite3.Connection) -> bool:
        """Works on the oldest queued review. False when none is waiting."""
        review = store.next_pending_review(connection)
        if review is None:
            return False
        try:
            self._review(connection, review)
        except chess.engine.EngineError:
            # EngineTerminatedError is one of these.
            logger.exception("Stockfish failed during a review.")
            self._close_engine()
            store.fail_review(connection, review.id, ENGINE_STOPPED)
        except engines.EngineNotFoundError as error:
            store.fail_review(connection, review.id, str(error))
        except ValueError:
            logger.exception("A game couldn't be reviewed.")
            store.fail_review(
                connection, review.id, "That game's moves couldn't be read."
            )
        return True

    def _review(
        self, connection: sqlite3.Connection, review: store.ReviewRecord
    ) -> None:
        game = store.load_game(connection, store.game_key(review))
        if game is None:
            # The game was deleted just now, and its review with it.
            return
        boards = mainline_boards(game.pgn)
        saved = {
            position.ply for position in store.load_positions(connection, review.id)
        }
        for ply, board in enumerate(boards):
            if self._stopping.is_set():
                return
            if ply not in saved:
                played = boards[ply + 1].peek() if ply + 1 < len(boards) else None
                position = self._score(board, ply, played, review)
                store.save_position(connection, review.id, position)
        accuracy = accuracies(boards, store.load_positions(connection, review.id))
        store.finish_review(
            connection,
            review.id,
            finished_at=int(time.time()),
            white_accuracy=accuracy[chess.WHITE] if accuracy else None,
            black_accuracy=accuracy[chess.BLACK] if accuracy else None,
        )

    def _score(
        self,
        board: chess.Board,
        ply: int,
        played: chess.Move | None,
        review: store.ReviewRecord,
    ) -> store.PositionRecord:
        """Scores a position. Where the game's next move, `played`, was the
        best, it also scores the best of the other moves."""
        if terminal_score(board) is not None:
            # The result decides, and stored_score works it out from the board.
            return store.PositionRecord(
                ply=ply, centipawns=None, mate=None, best_line=""
            )
        info = self._analyse(board, review)
        white = self._white_score(info)
        line = info.get("pv", [])[:BEST_LINE_LENGTH]
        runner_up = None
        others = [move for move in board.legal_moves if move != played]
        if line[:1] == [played] and others:
            runner_up = self._white_score(self._analyse(board, review, others))
        return store.PositionRecord(
            ply=ply,
            centipawns=white.score(),
            mate=white.mate(),
            best_line=" ".join(move.uci() for move in line),
            runner_up_centipawns=None if runner_up is None else runner_up.score(),
            runner_up_mate=None if runner_up is None else runner_up.mate(),
        )

    def _analyse(
        self,
        board: chess.Board,
        review: store.ReviewRecord,
        root_moves: list[chess.Move] | None = None,
    ) -> chess.engine.InfoDict:
        if self._engine is None:
            self._engine = self._open_engine()
        return self._engine.analyse(
            board,
            chess.engine.Limit(nodes=review.nodes),
            # A new game clears Stockfish's memory of the last one.
            game=review.id,
            # Only these moves are searched, when given.
            root_moves=root_moves,
        )

    @staticmethod
    def _white_score(info: chess.engine.InfoDict) -> chess.engine.Score:
        score = info.get("score")
        if score is None:
            raise chess.engine.EngineError("Stockfish sent no score.")
        return score.white()

    def _close_engine(self) -> None:
        engine = self._engine
        self._engine = None
        if engine is None:
            return
        try:
            with suppress(chess.engine.EngineError):
                engine.quit()
        finally:
            engine.close()


review_worker = ReviewWorker()
