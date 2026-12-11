import sqlite3

import pytest

from chess_trainer.review import store
from chess_trainer.review.game_rating import (
    MIN_GAMES,
    RatingEstimate,
    estimate_rating,
    fit_ratings,
)
from chess_trainer.review.routes import played_like


def on_a_line(games: int) -> list[tuple[float, int]]:
    """Two players a game, rated exactly 500 plus ten points per accuracy."""
    points: list[tuple[float, int]] = []
    for game in range(games):
        for accuracy in (50.0 + game, 70.0 + game):
            points.append((accuracy, round(500 + 10 * accuracy)))
    return points


def test_a_perfect_line_reads_back_exactly() -> None:
    fit = fit_ratings(on_a_line(MIN_GAMES), MIN_GAMES)

    assert fit is not None
    assert fit.slope == pytest.approx(10)
    assert fit.intercept == pytest.approx(500)
    assert estimate_rating(fit, 75.0) == RatingEstimate(
        rating=1250, low=1250, high=1250, above_range=False, below_range=False
    )


def test_the_range_is_how_far_ratings_sit_from_the_line() -> None:
    points: list[tuple[float, int]] = []
    for game in range(MIN_GAMES):
        accuracy = 50.0 + game
        line = 500 + 10 * accuracy
        points += [(accuracy, round(line - 100)), (accuracy, round(line + 100))]

    fit = fit_ratings(points, MIN_GAMES)

    assert fit is not None
    # Forty errors of 100 points, over forty points less the two for the line.
    assert fit.spread == pytest.approx((40 * 100**2 / 38) ** 0.5)
    estimate = estimate_rating(fit, 60.0)
    assert (estimate.low, estimate.rating, estimate.high) == (1000, 1100, 1200)


def test_too_few_games_give_no_fit() -> None:
    games = MIN_GAMES - 1

    assert fit_ratings(on_a_line(games), games) is None


def test_ratings_falling_with_accuracy_give_no_fit() -> None:
    points = [(accuracy, 2000 - 10 * round(accuracy)) for accuracy, _ in on_a_line(20)]

    assert fit_ratings(points, MIN_GAMES) is None


def test_an_estimate_stays_within_the_ratings_seen() -> None:
    fit = fit_ratings(on_a_line(MIN_GAMES), MIN_GAMES)
    assert fit is not None

    high = estimate_rating(fit, 99.0)
    low = estimate_rating(fit, 10.0)

    # The games cover 1000 to 1390.
    assert (high.rating, high.above_range) == (1390, True)
    assert (low.rating, low.below_range) == (1000, True)


def add_profile(connection: sqlite3.Connection) -> None:
    with connection:
        connection.execute(
            """
            INSERT INTO chesscom_profile (username, joined_at, fetched_at)
            VALUES ('me_player', 0, 0)
            """
        )


def add_reviewed_game(
    connection: sqlite3.Connection,
    uuid: str,
    *,
    color: str = "white",
    rating: int = 1200,
    opponent_rating: int = 1100,
    white_accuracy: float | None = 80.0,
    black_accuracy: float | None = 70.0,
    time_class: str = "rapid",
    rated: int = 1,
    finished: bool = True,
) -> None:
    with connection:
        connection.execute(
            """
            INSERT INTO chesscom_game (
                uuid, username, url, end_time, time_class, time_control, rated,
                color, result, result_reason, rating, opponent_username,
                opponent_rating, pgn
            )
            VALUES (?, 'me_player', '', 0, ?, '600', ?, ?, 'win', 'resigned', ?,
                'someone', ?, '*')
            """,
            (uuid, time_class, rated, color, rating, opponent_rating),
        )
        connection.execute(
            """
            INSERT INTO game_review (
                chesscom_uuid, nodes, queued_at, finished_at, white_accuracy,
                black_accuracy
            )
            VALUES (?, 1, 0, ?, ?, ?)
            """,
            (uuid, 1 if finished else None, white_accuracy, black_accuracy),
        )


def test_only_reviewed_rated_rapid_games_count(
    connection: sqlite3.Connection,
) -> None:
    add_profile(connection)
    add_reviewed_game(
        connection,
        "counted",
        color="black",
        rating=1250,
        opponent_rating=1300,
        white_accuracy=81.0,
        black_accuracy=74.0,
    )
    add_reviewed_game(connection, "unrated", rated=0)
    add_reviewed_game(connection, "blitz", time_class="blitz")
    add_reviewed_game(connection, "reviewing", finished=False)

    points, games = store.rated_rapid_accuracies(connection, "me_player")

    # I played Black, so Black's accuracy goes with my rating.
    assert points == [(74.0, 1250), (81.0, 1300)]
    assert games == 1


def test_played_like_waits_for_enough_games(connection: sqlite3.Connection) -> None:
    add_profile(connection)
    add_reviewed_game(connection, "only")

    estimate = played_like(connection, 80.0, 70.0)

    assert (estimate.me, estimate.opponent) == (None, None)
    assert (estimate.games, estimate.games_needed) == (1, MIN_GAMES)


def test_played_like_reads_both_sides_off_my_games(
    connection: sqlite3.Connection,
) -> None:
    add_profile(connection)
    for game in range(MIN_GAMES):
        mine, theirs = 50.0 + game, 70.0 + game
        add_reviewed_game(
            connection,
            f"game {game}",
            rating=round(500 + 10 * mine),
            opponent_rating=round(500 + 10 * theirs),
            white_accuracy=mine,
            black_accuracy=theirs,
        )

    estimate = played_like(connection, 60.0, 75.0)

    assert estimate.me is not None and estimate.opponent is not None
    assert (estimate.me.rating, estimate.opponent.rating) == (1100, 1250)
    assert estimate.games == MIN_GAMES
