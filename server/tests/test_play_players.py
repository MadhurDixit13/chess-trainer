import threading
import time
from collections.abc import Mapping

import chess
import chess.engine
import pytest

from chess_trainer import engines
from chess_trainer.play.players import (
    EnginePlayer,
    open_maia_for_play,
    open_stockfish_for_play,
)


class FakeEngine:
    def __init__(self) -> None:
        self.options: dict[str, int] = {}
        self.crashed = False
        self.reply: chess.Move | None = None
        self.seconds_per_move = 0.0
        self.playing = 0
        self.most_playing_at_once = 0
        self.stopped = False

    def configure(self, options: Mapping[str, int]) -> None:
        self.options.update(options)

    def play(
        self, board: chess.Board, limit: chess.engine.Limit
    ) -> chess.engine.PlayResult:
        if self.crashed:
            raise chess.engine.EngineTerminatedError("engine process died")
        self.playing += 1
        self.most_playing_at_once = max(self.most_playing_at_once, self.playing)
        time.sleep(self.seconds_per_move)
        self.playing -= 1
        move = self.reply or next(iter(board.legal_moves))
        return chess.engine.PlayResult(move, None)

    def quit(self) -> None:
        if self.crashed:
            raise chess.engine.EngineTerminatedError("engine process died")

    def close(self) -> None:
        self.stopped = True


class FakeOpener:
    def __init__(self) -> None:
        self.opened: list[FakeEngine] = []

    def __call__(self) -> FakeEngine:
        engine = FakeEngine()
        self.opened.append(engine)
        return engine


def rated_player(opener: FakeOpener) -> EnginePlayer:
    return EnginePlayer(opener, chess.engine.Limit(nodes=1), rating_option="Elo")


def test_one_process_plays_every_move_at_the_asked_rating() -> None:
    opener = FakeOpener()
    player = rated_player(opener)

    player.choose_move(chess.Board(), 1100)
    player.choose_move(chess.Board(), 1900)

    assert len(opener.opened) == 1
    assert opener.opened[0].options == {"Elo": 1900}


def test_a_crashed_process_is_replaced() -> None:
    opener = FakeOpener()
    player = rated_player(opener)
    player.choose_move(chess.Board(), 1500)
    opener.opened[0].crashed = True

    move = player.choose_move(chess.Board(), 1500)

    assert chess.Board().is_legal(move)
    assert len(opener.opened) == 2
    assert opener.opened[0].stopped


def test_moves_take_turns() -> None:
    opener = FakeOpener()
    player = rated_player(opener)
    player.choose_move(chess.Board(), 1500)
    engine = opener.opened[0]
    engine.seconds_per_move = 0.05

    threads = [
        threading.Thread(target=player.choose_move, args=(chess.Board(), 1500))
        for _ in range(3)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert engine.most_playing_at_once == 1


def test_an_illegal_move_from_the_engine_is_an_error() -> None:
    opener = FakeOpener()
    player = rated_player(opener)
    player.choose_move(chess.Board(), 1500)
    opener.opened[0].reply = chess.Move.from_uci("e2e5")

    with pytest.raises(chess.engine.EngineError):
        player.choose_move(chess.Board(), 1500)


def test_close_stops_the_process_and_the_next_move_starts_one() -> None:
    opener = FakeOpener()
    player = rated_player(opener)
    player.choose_move(chess.Board(), 1500)

    player.close()
    player.choose_move(chess.Board(), 1500)

    assert opener.opened[0].stopped
    assert len(opener.opened) == 2


class StartedEngine:
    def ping(self) -> None:
        pass


def test_play_starts_maia_with_a_new_seed_each_time(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    commands: list[list[str]] = []

    def popen_uci(command: list[str]) -> StartedEngine:
        commands.append(command)
        return StartedEngine()

    monkeypatch.setattr("chess.engine.SimpleEngine.popen_uci", popen_uci)

    open_maia_for_play()
    open_maia_for_play()

    seeds = [command[command.index("--seed") + 1] for command in commands]
    assert seeds[0] != seeds[1]


def test_an_unrated_engine_is_never_configured() -> None:
    opener = FakeOpener()
    player = EnginePlayer(opener, chess.engine.Limit(time=0.1), rating_option=None)

    player.choose_move(chess.Board(), None)

    assert opener.opened[0].options == {}


def test_a_rating_must_match_whether_the_engine_takes_one() -> None:
    rated = rated_player(FakeOpener())
    unrated = EnginePlayer(
        FakeOpener(), chess.engine.Limit(time=0.1), rating_option=None
    )

    with pytest.raises(ValueError):
        rated.choose_move(chess.Board(), None)
    with pytest.raises(ValueError):
        unrated.choose_move(chess.Board(), 1500)


def test_real_stockfish_plays_a_legal_move() -> None:
    player = EnginePlayer(
        open_stockfish_for_play, chess.engine.Limit(nodes=1000), rating_option=None
    )
    board = chess.Board()
    board.push_san("e4")
    try:
        move = player.choose_move(board, None)
    except engines.EngineNotFoundError:
        pytest.skip("Stockfish isn't installed. Run brew install stockfish.")
    finally:
        player.close()

    assert board.is_legal(move)


def test_real_maia_plays_a_legal_move() -> None:
    player = EnginePlayer(
        open_maia_for_play, chess.engine.Limit(nodes=1), rating_option="Elo"
    )
    board = chess.Board()
    board.push_san("e4")
    try:
        move = player.choose_move(board, 1500)
    except engines.EngineNotFoundError:
        pytest.skip("Maia's weights aren't downloaded. Run make install.")
    finally:
        player.close()

    assert board.is_legal(move)
