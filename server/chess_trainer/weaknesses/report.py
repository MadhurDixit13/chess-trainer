"""The weakness report: where my rated rapid games go wrong.

Results by opening and time trouble come from every game's saved facts.
Mistakes by phase and hung pieces need Stockfish, so they come from the
reviewed games whose verdict I've seen. An unrevealed game stays out, as it
does from the mistake bank.
"""

import sqlite3
from collections import defaultdict
from typing import Literal

from pydantic import BaseModel

from chess_trainer.play.game import COLORS, Color, read_pgn
from chess_trainer.review import store as review_store
from chess_trainer.review.game import game_boards, line_from
from chess_trainer.review.labels import book_move_count, gives_up_material, label_moves
from chess_trainer.review.moments import KEY_MOMENT_LABELS
from chess_trainer.review.phases import PHASES, Phase, divide
from chess_trainer.weaknesses.facts import count_missing, start_seconds

# How far back the report looks.
Window = Literal["3m", "12m", "all"]
WINDOW_DAYS: dict[Window, int | None] = {"3m": 90, "12m": 365, "all": None}
DAY_SECONDS = 86_400

# An opening with fewer games than this says too little to list.
MIN_OPENING_GAMES = 10
MIN_VARIATION_GAMES = 5

# With under this share of the starting time left, I'm in time trouble.
LOW_CLOCK = 0.1

# The games the report covers: the ones my rating goal is about.
_GAMES = """
    FROM game_fact
    WHERE username = :username AND time_class = 'rapid' AND rated = 1
        AND (:since IS NULL OR end_time >= :since)
"""


class Tally(BaseModel):
    games: int
    wins: int
    draws: int
    losses: int
    # Points out of 100, with a win as one and a draw as a half. Null without
    # games.
    score: float | None


class Variation(Tally):
    # The opening's full name, such as "Italian Game: Two Knights Defense".
    name: str


class OpeningGroup(Tally):
    # The color I played.
    color: Color
    # Such as "Italian Game".
    family: str
    # How many points it cost me against my average with that color.
    # Negative for an opening I do better in.
    points_lost: float
    # Its lines with enough games, most played first.
    variations: list[Variation]


class Openings(BaseModel):
    # My results with each color, over every game in the window.
    white: Tally
    black: Tally
    # The costliest first.
    groups: list[OpeningGroup]
    # Games in openings too rare to list.
    other_games: int


class TimeTrouble(BaseModel):
    # Games where my clock fell under a tenth of its starting time.
    low: Tally
    # Games where it never did.
    rest: Tally
    lost_on_time: int


class MoveCount(BaseModel):
    # My moves, and how many of them were mistakes, misses or blunders.
    moves: int
    mistakes: int


class PhaseCount(MoveCount):
    phase: Phase


class Reviewed(BaseModel):
    """What Stockfish found in the reviewed games whose verdict I've seen."""

    games: int
    # Each phase I made a move in, in game order.
    phases: list[PhaseCount]
    # My moves with under a tenth of the clock left, and with more.
    low_clock: MoveCount
    enough_clock: MoveCount
    # All my mistakes, and those where the reply wins material at once.
    mistakes: int
    hung: int


class Report(BaseModel):
    window: Window
    # Where the window starts. Null for all time.
    since: int | None
    # My rated rapid games in the window.
    games: int
    # Games of mine with no saved facts yet, which the report leaves out.
    missing_games: int
    openings: Openings
    time_trouble: TimeTrouble
    reviewed: Reviewed


def tally(wins: int, draws: int, losses: int) -> Tally:
    games = wins + draws + losses
    score = None if games == 0 else round(100 * (wins + draws / 2) / games, 1)
    return Tally(games=games, wins=wins, draws=draws, losses=losses, score=score)


def _add(first: Tally, second: Tally) -> Tally:
    return tally(
        first.wins + second.wins,
        first.draws + second.draws,
        first.losses + second.losses,
    )


def opening_results(
    facts: sqlite3.Connection, username: str, since: int | None
) -> Openings:
    rows = facts.execute(
        f"""
        SELECT color, opening_family, opening_name,
            sum(result = 'win') AS wins,
            sum(result = 'draw') AS draws,
            sum(result = 'loss') AS losses
        {_GAMES}
        GROUP BY color, opening_family, opening_name
        """,
        {"username": username, "since": since},
    ).fetchall()
    empty = tally(0, 0, 0)
    by_color: dict[Color, Tally] = {"white": empty, "black": empty}
    families: dict[tuple[Color, str], Tally] = defaultdict(lambda: empty)
    lines: dict[tuple[Color, str], list[Variation]] = defaultdict(list)
    for row in rows:
        color: Color = row["color"]
        result = tally(row["wins"], row["draws"], row["losses"])
        by_color[color] = _add(by_color[color], result)
        if row["opening_family"] is None:
            continue
        key = (color, row["opening_family"])
        families[key] = _add(families[key], result)
        if result.games >= MIN_VARIATION_GAMES:
            lines[key].append(
                Variation(name=row["opening_name"], **result.model_dump())
            )

    groups: list[OpeningGroup] = []
    for (color, family), result in families.items():
        average = by_color[color].score
        if result.games < MIN_OPENING_GAMES or result.score is None or average is None:
            continue
        groups.append(
            OpeningGroup(
                color=color,
                family=family,
                points_lost=round(result.games * (average - result.score) / 100, 1),
                variations=sorted(
                    lines[(color, family)], key=lambda line: (-line.games, line.name)
                ),
                **result.model_dump(),
            )
        )
    groups.sort(key=lambda group: (-group.points_lost, group.family, group.color))
    games = by_color["white"].games + by_color["black"].games
    return Openings(
        white=by_color["white"],
        black=by_color["black"],
        groups=groups,
        other_games=games - sum(group.games for group in groups),
    )


def time_trouble(
    facts: sqlite3.Connection, username: str, since: int | None
) -> TimeTrouble:
    row = facts.execute(
        f"""
        SELECT
            coalesce(sum(lowest_clock < :low AND result = 'win'), 0) AS low_wins,
            coalesce(sum(lowest_clock < :low AND result = 'draw'), 0) AS low_draws,
            coalesce(sum(lowest_clock < :low AND result = 'loss'), 0) AS low_losses,
            coalesce(sum(lowest_clock >= :low AND result = 'win'), 0) AS rest_wins,
            coalesce(sum(lowest_clock >= :low AND result = 'draw'), 0) AS rest_draws,
            coalesce(sum(lowest_clock >= :low AND result = 'loss'), 0)
                AS rest_losses,
            coalesce(sum(result = 'loss' AND result_reason = 'timeout'), 0)
                AS lost_on_time
        {_GAMES}
        """,
        {"username": username, "since": since, "low": LOW_CLOCK},
    ).fetchone()
    return TimeTrouble(
        low=tally(row["low_wins"], row["low_draws"], row["low_losses"]),
        rest=tally(row["rest_wins"], row["rest_draws"], row["rest_losses"]),
        lost_on_time=row["lost_on_time"],
    )


def reviewed_games(
    connection: sqlite3.Connection,
    openings: sqlite3.Connection | None,
    username: str,
    since: int | None,
) -> Reviewed:
    rows = connection.execute(
        """
        SELECT review.id, game.color, game.time_control, game.pgn
        FROM game_review AS review
        JOIN chesscom_game AS game ON game.uuid = review.chesscom_uuid
        JOIN think_first ON think_first.chesscom_uuid = game.uuid
        WHERE review.finished_at IS NOT NULL
            AND think_first.revealed_at IS NOT NULL
            AND game.username = :username
            AND game.time_class = 'rapid' AND game.rated = 1
            AND (:since IS NULL OR game.end_time >= :since)
        ORDER BY review.id
        """,
        {"username": username, "since": since},
    ).fetchall()
    games = mistakes = hung = 0
    # Each holds my moves, then my mistakes among them.
    phases: dict[Phase, list[int]] = {phase: [0, 0] for phase in PHASES}
    low_clock = [0, 0]
    enough_clock = [0, 0]
    for row in rows:
        try:
            game = read_pgn(row["pgn"])
            boards = game_boards(game)
            positions = review_store.load_positions(connection, row["id"])
            moves = label_moves(boards, positions, book_move_count(openings, boards))
        except ValueError:
            # The review page can't show this game either.
            continue
        games += 1
        by_ply = {position.ply: position for position in positions}
        clocks = [node.clock() for node in game.mainline()]
        start = start_seconds(row["time_control"])
        division = divide(boards)
        for move in moves:
            before_board, after_board = boards[move.ply - 1], boards[move.ply]
            if before_board.turn != COLORS[row["color"]]:
                continue
            mistake = move.label in KEY_MOMENT_LABELS
            counts = [phases[division.phase_at(move.ply - 1)]]
            clock = clocks[move.ply - 1]
            if clock is not None and start is not None:
                counts.append(low_clock if clock / start < LOW_CLOCK else enough_clock)
            for count in counts:
                count[0] += 1
                count[1] += mistake
            if mistake:
                mistakes += 1
                reply = line_from(after_board, by_ply[move.ply].best_line)
                hung += gives_up_material(before_board, after_board, reply)
    return Reviewed(
        games=games,
        phases=[
            PhaseCount(phase=phase, moves=moves, mistakes=wrong)
            for phase, (moves, wrong) in phases.items()
            if moves > 0
        ],
        low_clock=MoveCount(moves=low_clock[0], mistakes=low_clock[1]),
        enough_clock=MoveCount(moves=enough_clock[0], mistakes=enough_clock[1]),
        mistakes=mistakes,
        hung=hung,
    )


def build_report(
    connection: sqlite3.Connection,
    facts: sqlite3.Connection,
    openings: sqlite3.Connection | None,
    username: str,
    window: Window,
    now: int,
) -> Report:
    days = WINDOW_DAYS[window]
    since = None if days is None else now - days * DAY_SECONDS
    results = opening_results(facts, username, since)
    return Report(
        window=window,
        since=since,
        games=results.white.games + results.black.games,
        missing_games=count_missing(connection, facts, username),
        openings=results,
        time_trouble=time_trouble(facts, username, since),
        reviewed=reviewed_games(connection, openings, username, since),
    )
