"""My level on Maia's rating scale, from my results against it.

Maia's ratings are on the Lichess scale, and it never runs short of time, so
its number alone doesn't say how I'd do. The Elo formula gives my expected
score against Maia at each rating. My level is the rating that makes my
expected total match my real one.
"""

import math
from dataclasses import dataclass

from chess_trainer.play.game import Result

# Maia's settings, as the Play page offers them.
LOWEST_SETTING = 600
HIGHEST_SETTING = 2600
SETTING_STEP = 100

# Training plays Maia this much above my level.
TRAINING_MARGIN = 100

# A starting guess, counted as two draws against Maia at this rating. Without
# it, a single win would put my level at infinity. Real games soon outweigh it.
GUESS_RATING = 1500
GUESS_DRAWS = 2

# In the Elo formula, a gap of this many points is ten-to-one odds.
ELO_SCALE = 400

SCORES: dict[Result, float] = {"win": 1.0, "draw": 0.5, "loss": 0.0}


@dataclass(frozen=True)
class Level:
    rating: float
    # One standard error: my real level is usually within this many points.
    uncertainty: float
    # Real games, without the starting guess.
    games: int


def expected_score(my_rating: float, maia_rating: float) -> float:
    """From 0 to 1: a win counts 1 and a draw a half."""
    return 1 / (1 + 10 ** ((maia_rating - my_rating) / ELO_SCALE))


def estimate_level(results: list[tuple[int, Result]]) -> Level:
    """`results` holds Maia's rating and my result for each game."""
    games = [(float(rating), SCORES[result]) for rating, result in results]
    games += [(float(GUESS_RATING), SCORES["draw"])] * GUESS_DRAWS
    actual = sum(score for _, score in games)

    def expected(my_rating: float) -> float:
        return sum(expected_score(my_rating, rating) for rating, _ in games)

    # The expected total rises with my rating, so halving the range homes in
    # on the rating where it equals the actual total.
    low = min(rating for rating, _ in games) - 2000
    high = max(rating for rating, _ in games) + 2000
    for _ in range(60):
        middle = (low + high) / 2
        if expected(middle) < actual:
            low = middle
        else:
            high = middle
    rating = (low + high) / 2

    # Games near even say the most about my level. Their information adds up,
    # and the uncertainty is one over its square root.
    slope = math.log(10) / ELO_SCALE
    information = sum(
        score * (1 - score) * slope**2
        for score in (expected_score(rating, maia) for maia, _ in games)
    )
    return Level(
        rating=rating, uncertainty=1 / math.sqrt(information), games=len(results)
    )


def nearest_setting(rating: float) -> int:
    """The Maia setting the Play page offers that's closest to `rating`."""
    # Rounds halves up. Python's round() would round 16.5 down to 16.
    steps = math.floor(rating / SETTING_STEP + 0.5)
    return max(LOWEST_SETTING, min(HIGHEST_SETTING, steps * SETTING_STEP))
