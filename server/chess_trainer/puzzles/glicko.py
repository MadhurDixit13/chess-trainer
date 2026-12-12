"""Glicko-2, the rating system Lichess uses, from Mark Glickman's paper
"Example of the Glicko-2 system".

Besides the rating, it keeps a deviation, how unsure it is of the rating, and
a volatility, how erratic the results are. A rating with a large deviation
moves a lot with each result, and the deviation shrinks as results come in.
"""

import math
from dataclasses import dataclass

# Glicko-2 works on its own scale. This converts to and from the usual one.
SCALE = 173.7178

# How much the volatility may change. Glickman suggests 0.3 to 1.2. Smaller
# values keep a lucky streak from swinging the rating.
SYSTEM_CONSTANT = 0.5

# When the volatility search stops.
TOLERANCE = 0.000001


@dataclass(frozen=True)
class Rating:
    rating: float
    deviation: float
    volatility: float


@dataclass(frozen=True)
class Result:
    """One game against an opponent, or one puzzle."""

    opponent_rating: float
    opponent_deviation: float
    # 1 for a win, 0.5 for a draw, 0 for a loss.
    score: float


def _g(phi: float) -> float:
    """Shrinks a result's weight when the opponent's rating is unsure."""
    return 1 / math.sqrt(1 + 3 * phi**2 / math.pi**2)


def _expected(mu: float, opponent_mu: float, opponent_phi: float) -> float:
    return 1 / (1 + math.exp(-_g(opponent_phi) * (mu - opponent_mu)))


def update(
    player: Rating,
    results: list[Result],
    system_constant: float = SYSTEM_CONSTANT,
) -> Rating:
    """The player's rating after one rating period's results, of which there
    must be at least one. The steps follow the paper's numbering."""
    if not results:
        raise ValueError("A rating period needs at least one result.")
    # Step 2: to the Glicko-2 scale.
    mu = (player.rating - 1500) / SCALE
    phi = player.deviation / SCALE
    sigma = player.volatility

    # Step 3: the estimated variance of the rating from the results alone.
    opponents = [
        (
            (result.opponent_rating - 1500) / SCALE,
            result.opponent_deviation / SCALE,
            result.score,
        )
        for result in results
    ]
    variance = 1 / sum(
        _g(opponent_phi) ** 2
        * _expected(mu, opponent_mu, opponent_phi)
        * (1 - _expected(mu, opponent_mu, opponent_phi))
        for opponent_mu, opponent_phi, _ in opponents
    )

    # Step 4: how much better or worse the results were than expected.
    improvement_sum = sum(
        _g(opponent_phi) * (score - _expected(mu, opponent_mu, opponent_phi))
        for opponent_mu, opponent_phi, score in opponents
    )
    delta = variance * improvement_sum

    # Step 5: the new volatility, by the Illinois algorithm.
    new_sigma = _new_volatility(sigma, phi, variance, delta, system_constant)

    # Steps 6 and 7: the new deviation and rating.
    phi_star = math.sqrt(phi**2 + new_sigma**2)
    new_phi = 1 / math.sqrt(1 / phi_star**2 + 1 / variance)
    new_mu = mu + new_phi**2 * improvement_sum

    # Step 8: back to the usual scale.
    return Rating(new_mu * SCALE + 1500, new_phi * SCALE, new_sigma)


def _new_volatility(
    sigma: float, phi: float, variance: float, delta: float, system_constant: float
) -> float:
    a = math.log(sigma**2)

    def f(x: float) -> float:
        exp_x = math.exp(x)
        return (
            exp_x
            * (delta**2 - phi**2 - variance - exp_x)
            / (2 * (phi**2 + variance + exp_x) ** 2)
            - (x - a) / system_constant**2
        )

    low = a
    if delta**2 > phi**2 + variance:
        high = math.log(delta**2 - phi**2 - variance)
    else:
        steps = 1
        while f(a - steps * system_constant) < 0:
            steps += 1
        high = a - steps * system_constant
    f_low, f_high = f(low), f(high)
    while abs(high - low) > TOLERANCE:
        middle = low + (low - high) * f_low / (f_high - f_low)
        f_middle = f(middle)
        # "At most zero", not "below zero": a guess that lands exactly on the
        # root then still ends the loop.
        if f_middle * f_high <= 0:
            low, f_low = high, f_high
        else:
            f_low /= 2
        high, f_high = middle, f_middle
    return math.exp(low / 2)
