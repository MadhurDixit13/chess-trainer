from pathlib import Path

import pytest

from chess_trainer.settings import lichess_token, read_env_file


def test_read_env_file_skips_comments_and_strips_quotes(tmp_path: Path) -> None:
    path = tmp_path / ".env"
    path.write_text(
        "# A comment\n\nLICHESS_TOKEN = 'abc123'\nOTHER=\"x=y\"\nnot a setting\n"
    )

    assert read_env_file(path) == {"LICHESS_TOKEN": "abc123", "OTHER": "x=y"}


def test_a_missing_env_file_reads_as_empty(tmp_path: Path) -> None:
    assert read_env_file(tmp_path / ".env") == {}


def test_the_environment_wins_over_the_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / ".env"
    path.write_text("LICHESS_TOKEN=from-file\n")
    monkeypatch.setenv("LICHESS_TOKEN", "from-environment")

    assert lichess_token(path) == "from-environment"


def test_the_env_file_is_used_when_the_environment_has_no_token(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / ".env"
    path.write_text("LICHESS_TOKEN=from-file\n")
    monkeypatch.delenv("LICHESS_TOKEN", raising=False)

    assert lichess_token(path) == "from-file"


def test_an_empty_token_counts_as_none(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / ".env"
    path.write_text("LICHESS_TOKEN=\n")
    monkeypatch.delenv("LICHESS_TOKEN", raising=False)

    assert lichess_token(path) is None
