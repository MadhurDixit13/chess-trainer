"""Stockfish's score for each move people play in a position.

One search scores all the moves together, so their scores compare fairly.
Scores are saved in data/move_scores.db, so a position is searched only once.
Deleting the file is always safe.
"""

import os
import sqlite3
import threading
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import suppress
from pathlib import Path
from typing import Protocol

import chess
import chess.engine
from pydantic import TypeAdapter

from chess_trainer import db, engines
from chess_trainer.analysis.live import Score
from chess_trainer.openings.build import position_key

SCORES_PATH = db.DATA_DIR / "move_scores.db"

# Shared by all the moves. With twelve moves it takes about a second and
# reaches depth 13 to 15.
NODES = 4_000_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS move_scores (
    -- The position without its move counters.
    position TEXT NOT NULL,
    -- The moves searched together, as sorted UCI. Lichess's list can change.
    moves TEXT NOT NULL,
    nodes INTEGER NOT NULL,
    -- Each move's score as JSON, keyed by UCI.
    scores TEXT NOT NULL,
    PRIMARY KEY (position, moves, nodes)
) STRICT
"""

# Keyed by UCI. Every score is from White's side.
Scores = dict[str, Score]

_scores_json = TypeAdapter(Scores)


def connect_scores(path: Path = SCORES_PATH) -> sqlite3.Connection:
    connection = db.connect(path)
    connection.execute(SCHEMA)
    return connection


def get_scores_connection() -> Iterator[sqlite3.Connection]:
    connection = connect_scores()
    try:
        yield connection
    finally:
        connection.close()


class ScoringEngine(Protocol):
    """The parts of python-chess's SimpleEngine that scoring moves uses."""

    def configure(self, options: Mapping[str, int]) -> None: ...

    def analyse(
        self,
        board: chess.Board,
        limit: chess.engine.Limit,
        *,
        multipv: int,
        game: object = None,
        root_moves: Iterable[chess.Move] | None = None,
    ) -> list[chess.engine.InfoDict]: ...

    def quit(self) -> None: ...

    def close(self) -> None: ...


def open_stockfish_for_scoring() -> ScoringEngine:
    engine = engines.open_stockfish()
    # One core stays free, so the browser and server stay responsive.
    threads = max(1, (os.cpu_count() or 2) - 1)
    engine.configure({"Threads": threads, "Hash": 256})
    return engine


class MoveScorer:
    """One Stockfish process for every request. It starts on first use."""

    def __init__(
        self,
        open_engine: Callable[[], ScoringEngine] = open_stockfish_for_scoring,
        nodes: int = NODES,
    ) -> None:
        self._open_engine = open_engine
        self._nodes = nodes
        self._engine: ScoringEngine | None = None
        # python-chess cancels a waiting command when another one arrives, so
        # requests take turns.
        self._lock = threading.Lock()

    def scores(
        self,
        connection: sqlite3.Connection,
        board: chess.Board,
        moves: Sequence[chess.Move],
    ) -> Scores:
        """Each move's score. The moves must be legal and all different."""
        if not moves:
            return {}
        key = (
            position_key(board),
            " ".join(sorted(move.uci() for move in moves)),
            self._nodes,
        )
        saved = _load(connection, key)
        if saved is not None:
            return saved
        with self._lock:
            # Another request may have scored it while this one waited.
            saved = _load(connection, key)
            if saved is not None:
                return saved
            try:
                scores = self._search(board, moves)
            except chess.engine.EngineTerminatedError:
                # The process died. One fresh start usually fixes it.
                self._close_engine()
                scores = self._search(board, moves)
            _save(connection, key, scores)
            return scores

    def close(self) -> None:
        with self._lock:
            self._close_engine()

    def _search(self, board: chess.Board, moves: Sequence[chess.Move]) -> Scores:
        if self._engine is None:
            self._engine = self._open_engine()
        lines = self._engine.analyse(
            board,
            chess.engine.Limit(nodes=self._nodes),
            multipv=len(moves),
            # A new game each time clears what the last search remembered.
            game=object(),
            root_moves=moves,
        )
        scores: Scores = {}
        for info in lines:
            score = info.get("score")
            line = info.get("pv")
            if score is None or not line:
                continue
            white = score.white()
            scores[line[0].uci()] = Score(centipawns=white.score(), mate=white.mate())
        if len(scores) != len(moves):
            raise chess.engine.EngineError("Stockfish didn't score every move.")
        return scores

    def _close_engine(self) -> None:
        engine, self._engine = self._engine, None
        if engine is None:
            return
        try:
            with suppress(chess.engine.EngineError):
                engine.quit()
        finally:
            engine.close()


def _load(connection: sqlite3.Connection, key: tuple[str, str, int]) -> Scores | None:
    row = connection.execute(
        "SELECT scores FROM move_scores WHERE position = ? AND moves = ? AND nodes = ?",
        key,
    ).fetchone()
    return None if row is None else _scores_json.validate_json(row["scores"])


def _save(
    connection: sqlite3.Connection, key: tuple[str, str, int], scores: Scores
) -> None:
    with connection:
        connection.execute(
            "INSERT OR REPLACE INTO move_scores VALUES (?, ?, ?, ?)",
            (*key, _scores_json.dump_json(scores).decode()),
        )


move_scorer = MoveScorer()
