import math

import pytest

from chess_trainer.play.calibration import (
    estimate_level,
    expected_score,
    nearest_setting,
)
from chess_trainer.play.game import Result


def test_four_hundred_points_is_ten_to_one_odds() -> None:
    assert expected_score(1500, 1500) == 0.5
    assert expected_score(1900, 1500) == pytest.approx(10 / 11)
    assert expected_score(1500, 1900) == pytest.approx(1 / 11)


def test_without_games_the_level_is_the_starting_guess() -> None:
    level = estimate_level([])

    assert level.rating == pytest.approx(1500)
    assert level.games == 0
    # Two draws say little: 400 / ln(10) / sqrt(2 · 0.25) ≈ 246.
    assert level.uncertainty == pytest.approx(245.7, abs=0.1)


def test_one_win_moves_the_level_without_sending_it_to_infinity() -> None:
    level = estimate_level([(1500, "win")])

    # With the two guessed draws, 2 points of 3 against 1500 is 120 above it.
    assert level.rating == pytest.approx(1500 + 400 * math.log10(2))


def test_even_results_put_the_level_near_maias_rating() -> None:
    results: list[tuple[int, Result]] = [(1600, "win"), (1600, "loss")] * 5

    level = estimate_level(results)

    # The guessed draws at 1500 pull it a little below 1600.
    assert 1575 < level.rating < 1600


def test_more_games_mean_less_uncertainty() -> None:
    ten: list[tuple[int, Result]] = [(1600, "win"), (1600, "loss")] * 5
    thirty = ten * 3

    assert estimate_level(thirty).uncertainty < estimate_level(ten).uncertainty


def test_winning_every_game_gives_a_high_but_finite_level() -> None:
    level = estimate_level([(2600, "win")] * 10)

    assert 2900 < level.rating < 4600


def test_draws_count_half() -> None:
    assert estimate_level([(1700, "draw")] * 4).rating == pytest.approx(
        estimate_level([(1700, "win"), (1700, "loss")] * 2).rating
    )


@pytest.mark.parametrize(
    ("rating", "setting"),
    [(1640, 1600), (1650, 1700), (1749, 1700), (450, 600), (2900, 2600)],
)
def test_settings_round_to_the_nearest_hundred_maia_offers(
    rating: float, setting: int
) -> None:
    assert nearest_setting(rating) == setting
