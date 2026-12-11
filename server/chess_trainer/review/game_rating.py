"""A rough rating for how one game was played, from its accuracy.

Chess.com doesn't publish how its game rating works, so this is our own. It
fits a straight line from accuracy to Chess.com rapid rating over my reviewed,
rated rapid games, counting both players in each. Then a game's accuracy reads
off a rating. One game says little, so the estimate comes with a range.
"""

import math
import statistics
from dataclasses import dataclass

# Fewer games leave the line too unsure to show.
MIN_GAMES = 20


@dataclass(frozen=True)
class RatingFit:
    intercept: float
    # Rating points for each point of accuracy.
    slope: float
    # How far a player's real rating usually sits from the line, as one
    # standard deviation.
    spread: float
    # The ratings the games cover. The line says nothing outside them.
    lowest_rating: int
    highest_rating: int


@dataclass(frozen=True)
class RatingEstimate:
    rating: int
    # Most players who play this accurately are rated in this range.
    low: int
    high: int
    # True when the line reads past the highest or lowest rating it has seen.
    # The rating is then that limit.
    above_range: bool
    below_range: bool


def fit_ratings(points: list[tuple[float, int]], games: int) -> RatingFit | None:
    """`points` holds an accuracy and the player's rating, two for each game.
    None until there are enough games, or when accuracy doesn't rise with
    rating."""
    if games < MIN_GAMES or len(points) < 3:
        return None
    accuracies = [accuracy for accuracy, _ in points]
    ratings = [float(rating) for _, rating in points]
    mean_accuracy = statistics.fmean(accuracies)
    mean_rating = statistics.fmean(ratings)
    variance = sum((accuracy - mean_accuracy) ** 2 for accuracy in accuracies)
    if variance == 0:
        return None
    covariance = sum(
        (accuracy - mean_accuracy) * (rating - mean_rating)
        for accuracy, rating in zip(accuracies, ratings, strict=True)
    )
    slope = covariance / variance
    # A line where better play means a lower rating is noise, not a signal.
    if slope <= 0:
        return None
    intercept = mean_rating - slope * mean_accuracy
    squared_errors = sum(
        (rating - (intercept + slope * accuracy)) ** 2
        for accuracy, rating in zip(accuracies, ratings, strict=True)
    )
    # Two of the points went into placing the line.
    spread = math.sqrt(squared_errors / (len(points) - 2))
    return RatingFit(
        intercept=intercept,
        slope=slope,
        spread=spread,
        lowest_rating=min(rating for _, rating in points),
        highest_rating=max(rating for _, rating in points),
    )


def estimate_rating(fit: RatingFit, accuracy: float) -> RatingEstimate:
    rating = fit.intercept + fit.slope * accuracy

    def clamp(value: float) -> int:
        bounded = max(fit.lowest_rating, min(fit.highest_rating, value))
        # Tens are as precise as one game allows, and more.
        return round(bounded / 10) * 10

    return RatingEstimate(
        rating=clamp(rating),
        low=clamp(rating - fit.spread),
        high=clamp(rating + fit.spread),
        above_range=rating > fit.highest_rating,
        below_range=rating < fit.lowest_rating,
    )
