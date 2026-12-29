import sqlite3
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException

from chess_trainer.chesscom.routes import require_username
from chess_trainer.clock import Now
from chess_trainer.review.routes import Connection, Openings
from chess_trainer.weaknesses.facts import Progress, fill_facts, get_facts_connection
from chess_trainer.weaknesses.report import Report, Window, build_report

router = APIRouter(prefix="/weaknesses")

# Well under a second of work. The page asks again until every game is read,
# which gives it a progress bar.
FACTS_PER_REQUEST = 500

Facts = Annotated[sqlite3.Connection, Depends(get_facts_connection)]


@router.post("/facts")
def read_games(connection: Connection, facts: Facts, openings: Openings) -> Progress:
    """Saves the facts of the next games that have none: each one's opening
    and my lowest clock. Says how many games are done."""
    username = require_username(connection)
    if openings is None:
        raise HTTPException(
            status_code=503,
            detail="Opening names aren't built yet. Run: make openings",
        )
    return fill_facts(connection, facts, openings, username, FACTS_PER_REQUEST)


@router.get("")
def get_report(
    connection: Connection,
    facts: Facts,
    openings: Openings,
    now: Now,
    window: Window = "12m",
) -> Report:
    """Where my rated rapid games go wrong, over the last 3 or 12 months or
    all time."""
    username = require_username(connection)
    return build_report(connection, facts, openings, username, window, now)
