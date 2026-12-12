import pytest

from chess_trainer.puzzles.glicko import SCALE, Rating, Result, update


def test_glickmans_worked_example() -> None:
    player = Rating(rating=1500, deviation=200, volatility=0.06)
    results = [Result(1400, 30, 1.0), Result(1550, 100, 0.0), Result(1700, 300, 0.0)]

    after = update(player, results)

    # The paper rounds as it goes: four decimals on its own scale, and five
    # for the volatility. Its 1464.06 converts the already rounded -0.2069,
    # so compare on that scale instead.
    assert (after.rating - 1500) / SCALE == pytest.approx(-0.2069, abs=0.00005)
    assert after.deviation / SCALE == pytest.approx(0.8722, abs=0.00005)
    assert after.volatility == pytest.approx(0.05999, abs=0.00001)
    assert after.deviation == pytest.approx(151.52, abs=0.005)


def test_beating_a_stronger_opponent_gains_more() -> None:
    player = Rating(1500, 100, 0.06)

    against_stronger = update(player, [Result(1800, 75, 1.0)])
    against_weaker = update(player, [Result(1200, 75, 1.0)])

    assert against_stronger.rating > against_weaker.rating > player.rating


def test_an_unsure_rating_moves_further() -> None:
    sure = update(Rating(1500, 60, 0.06), [Result(1500, 75, 0.0)])
    unsure = update(Rating(1500, 350, 0.06), [Result(1500, 75, 0.0)])

    assert 1500 - unsure.rating > 1500 - sure.rating > 0
    assert unsure.deviation < 350


def test_a_rating_period_needs_a_result() -> None:
    with pytest.raises(ValueError):
        update(Rating(1500, 350, 0.06), [])
