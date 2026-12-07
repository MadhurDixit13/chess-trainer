import sqlite3
from datetime import UTC, datetime

import pytest

from chess_trainer.chesscom import client, games, store
from chess_trainer.chesscom.games import Month
from tests.fakes import FakeChesscom, make_game


def timestamp(year: int, month: int, day: int, hour: int = 0) -> int:
    return int(datetime(year, month, day, hour, tzinfo=UTC).timestamp())


@pytest.mark.parametrize(
    ("month", "fetched_at", "complete"),
    [
        (Month(year=2024, month=3), timestamp(2024, 3, 20), False),
        # Within the day of slack after the month ends.
        (Month(year=2024, month=3), timestamp(2024, 4, 1, 12), False),
        (Month(year=2024, month=3), timestamp(2024, 4, 2), True),
        (Month(year=2024, month=12), timestamp(2024, 12, 31), False),
        (Month(year=2024, month=12), timestamp(2025, 1, 2), True),
    ],
)
def test_is_month_complete(month: Month, fetched_at: int, complete: bool) -> None:
    assert games.is_month_complete(month, fetched_at) is complete


def test_parse_game_as_white_winner() -> None:
    raw = make_game("g1", "Me_Player", "rival", "win", "resigned")

    game = games.parse_game(raw, "me_player")

    assert game is not None
    assert (game.color, game.result, game.result_reason) == ("white", "win", "resigned")
    assert (game.rating, game.opponent_username, game.opponent_rating) == (
        1450,
        "rival",
        1420,
    )
    assert game.eco == "B07"
    assert game.opening_url == "https://www.chess.com/openings/Pirc-Defense"
    assert "[%clk 0:09:52.8]" in game.pgn


def test_parse_game_as_black_losing_on_time() -> None:
    raw = make_game("g1", "rival", "me_player", "win", "timeout")

    game = games.parse_game(raw, "me_player")

    assert game is not None
    assert (game.color, game.result, game.result_reason) == ("black", "loss", "timeout")
    assert game.rating == 1420


def test_parse_game_draw() -> None:
    raw = make_game("g1", "me_player", "rival", "agreed", "agreed")

    game = games.parse_game(raw, "me_player")

    assert game is not None
    assert (game.result, game.result_reason) == ("draw", "agreed")


def test_parse_game_takes_accuracies_from_the_right_side() -> None:
    raw = make_game(
        "g1", "rival", "me_player", accuracies={"white": 81.5, "black": 74.2}
    )

    game = games.parse_game(raw, "me_player")

    assert game is not None
    assert (game.accuracy, game.opponent_accuracy) == (74.2, 81.5)


def test_parse_game_without_accuracies() -> None:
    game = games.parse_game(make_game("g1", "me_player", "rival"), "me_player")

    assert game is not None
    assert (game.accuracy, game.opponent_accuracy) == (None, None)


def test_parse_game_skips_variants_odd_shapes_and_other_peoples_games() -> None:
    chess960 = make_game("g1", "me_player", "rival", rules="chess960")
    no_pgn = make_game("g2", "me_player", "rival")
    del no_pgn["pgn"]
    someone_else = make_game("g3", "rival", "another_rival")

    assert games.parse_game(chess960, "me_player") is None
    assert games.parse_game(no_pgn, "me_player") is None
    assert games.parse_game(someone_else, "me_player") is None


def test_parse_game_skips_voided_games() -> None:
    double_forfeit = make_game("g1", "me_player", "rival", "aborted", "aborted")

    assert games.parse_game(double_forfeit, "me_player") is None


def test_fetch_archive_months_oldest_first(fake_chesscom: FakeChesscom) -> None:
    fake_chesscom.add_player("me_player")
    fake_chesscom.add_games("me_player", 2024, 2, [])
    fake_chesscom.add_games("me_player", 2023, 11, [])

    months = games.fetch_archive_months("me_player", fake_chesscom.client())

    assert months == [Month(year=2023, month=11), Month(year=2024, month=2)]


def test_fetch_month_games_keeps_standard_chess_only(
    fake_chesscom: FakeChesscom,
) -> None:
    fake_chesscom.add_player("me_player")
    fake_chesscom.add_games(
        "me_player",
        2024,
        3,
        [
            make_game("g1", "me_player", "rival"),
            make_game("g2", "me_player", "rival", rules="chess960"),
        ],
    )

    month_games = games.fetch_month_games(
        "me_player", Month(year=2024, month=3), fake_chesscom.client()
    )

    assert [game.uuid for game in month_games] == ["g1"]
    assert fake_chesscom.requests[-1].url.path == "/pub/player/me_player/games/2024/03"


def connect(connection: sqlite3.Connection, fake_chesscom: FakeChesscom) -> None:
    fake_chesscom.add_player("me_player")
    account = client.fetch_account("me_player", fake_chesscom.client())
    store.save_account(connection, account)


def test_save_month_games_counts_only_new_games(
    connection: sqlite3.Connection, fake_chesscom: FakeChesscom
) -> None:
    connect(connection, fake_chesscom)
    march = Month(year=2024, month=3)
    first = games.parse_game(make_game("g1", "me_player", "rival"), "me_player")
    second = games.parse_game(make_game("g2", "rival", "me_player"), "me_player")
    assert first is not None and second is not None

    added_first_time = store.save_month_games(
        connection, "me_player", march, [first], fetched_at=0
    )
    added_second_time = store.save_month_games(
        connection, "me_player", march, [first, second], fetched_at=0
    )

    assert (added_first_time, added_second_time) == (1, 1)


def test_saving_a_game_again_picks_up_new_accuracies(
    connection: sqlite3.Connection, fake_chesscom: FakeChesscom
) -> None:
    connect(connection, fake_chesscom)
    march = Month(year=2024, month=3)
    before = games.parse_game(make_game("g1", "me_player", "rival"), "me_player")
    after = games.parse_game(
        make_game("g1", "me_player", "rival", accuracies={"white": 90, "black": 60}),
        "me_player",
    )
    assert before is not None and after is not None

    store.save_month_games(connection, "me_player", march, [before], fetched_at=0)
    added = store.save_month_games(
        connection, "me_player", march, [after], fetched_at=0
    )

    (accuracy,) = connection.execute(
        "SELECT accuracy FROM chesscom_game WHERE uuid = 'g1'"
    ).fetchone()
    assert (added, accuracy) == (0, 90.0)


def test_pending_months_skips_complete_months_and_lists_newest_first(
    connection: sqlite3.Connection, fake_chesscom: FakeChesscom
) -> None:
    connect(connection, fake_chesscom)
    january = Month(year=2024, month=1)
    february = Month(year=2024, month=2)
    march = Month(year=2024, month=3)
    # January was fetched after it ended. February was fetched while it ran.
    store.save_month_games(
        connection, "me_player", january, [], fetched_at=timestamp(2024, 2, 10)
    )
    store.save_month_games(
        connection, "me_player", february, [], fetched_at=timestamp(2024, 2, 20)
    )

    pending = store.pending_months(connection, "me_player", [january, february, march])

    assert pending == [march, february]


def test_game_summary(
    connection: sqlite3.Connection, fake_chesscom: FakeChesscom
) -> None:
    connect(connection, fake_chesscom)
    raw_games = [
        make_game("g1", "me_player", "rival", time_class="blitz", end_time=100),
        make_game("g2", "me_player", "rival", time_class="rapid", end_time=300),
        make_game("g3", "me_player", "rival", time_class="rapid", end_time=200),
    ]
    parsed = [games.parse_game(raw, "me_player") for raw in raw_games]
    store.save_month_games(
        connection,
        "me_player",
        Month(year=2024, month=3),
        [game for game in parsed if game is not None],
        fetched_at=999,
    )

    summary = store.game_summary(connection, "me_player")

    assert summary.total == 3
    assert list(summary.by_time_class.items()) == [("rapid", 2), ("blitz", 1)]
    assert (summary.newest_end_time, summary.last_synced_at) == (300, 999)


def test_game_summary_with_no_games(
    connection: sqlite3.Connection, fake_chesscom: FakeChesscom
) -> None:
    connect(connection, fake_chesscom)

    summary = store.game_summary(connection, "me_player")

    assert (summary.total, summary.by_time_class) == (0, {})
    assert (summary.newest_end_time, summary.last_synced_at) == (None, None)
