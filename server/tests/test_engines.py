import pytest

from chess_trainer import engines


def test_missing_stockfish_says_how_to_install(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("shutil.which", lambda name: None)

    with pytest.raises(engines.EngineNotFoundError, match="brew install stockfish"):
        engines.open_stockfish()
