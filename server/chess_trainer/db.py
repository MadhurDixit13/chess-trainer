import sqlite3
from collections.abc import Iterator
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[2] / "data"
DATABASE_PATH = DATA_DIR / "app.db"

# Each entry moves the schema up one version. Only ever append to this list:
# a database that already ran an entry never runs it again.
MIGRATIONS = [
    """
    CREATE TABLE chesscom_profile (
        username TEXT PRIMARY KEY,
        name TEXT,
        avatar_url TEXT,
        country_code TEXT,
        joined_at INTEGER NOT NULL,
        puzzle_rating_highest INTEGER,
        puzzle_rating_lowest INTEGER,
        fetched_at INTEGER NOT NULL
    ) STRICT;

    CREATE TABLE chesscom_rating (
        username TEXT NOT NULL
            REFERENCES chesscom_profile (username) ON DELETE CASCADE,
        time_class TEXT NOT NULL,
        rating INTEGER NOT NULL,
        rating_deviation INTEGER,
        best_rating INTEGER,
        best_rating_at INTEGER,
        wins INTEGER NOT NULL,
        losses INTEGER NOT NULL,
        draws INTEGER NOT NULL,
        PRIMARY KEY (username, time_class)
    ) STRICT;
    """,
    """
    CREATE TABLE chesscom_archive (
        username TEXT NOT NULL
            REFERENCES chesscom_profile (username) ON DELETE CASCADE,
        year INTEGER NOT NULL,
        month INTEGER NOT NULL,
        fetched_at INTEGER NOT NULL,
        PRIMARY KEY (username, year, month)
    ) STRICT;

    CREATE TABLE chesscom_game (
        uuid TEXT PRIMARY KEY,
        username TEXT NOT NULL
            REFERENCES chesscom_profile (username) ON DELETE CASCADE,
        url TEXT NOT NULL,
        end_time INTEGER NOT NULL,
        time_class TEXT NOT NULL,
        time_control TEXT NOT NULL,
        rated INTEGER NOT NULL,
        color TEXT NOT NULL,
        result TEXT NOT NULL,
        result_reason TEXT NOT NULL,
        rating INTEGER NOT NULL,
        opponent_username TEXT NOT NULL,
        opponent_rating INTEGER NOT NULL,
        eco TEXT,
        opening_url TEXT,
        accuracy REAL,
        opponent_accuracy REAL,
        pgn TEXT NOT NULL
    ) STRICT;

    CREATE INDEX chesscom_game_by_end_time ON chesscom_game (username, end_time);
    """,
    # Voided games were first saved as draws. Imports skip them now.
    """
    DELETE FROM chesscom_game WHERE result_reason = 'aborted';
    """,
    # Games played in the app against its own engines, such as Maia.
    """
    CREATE TABLE bot_game (
        id INTEGER PRIMARY KEY,
        engine TEXT NOT NULL,
        -- The rating the engine played at, for engines that take one.
        engine_rating INTEGER,
        -- My color.
        color TEXT NOT NULL,
        -- Chess.com's format, such as 600 or 900+10. Null for no clock.
        time_control TEXT,
        started_at INTEGER NOT NULL,
        -- These three stay null while the game is in progress.
        ended_at INTEGER,
        result TEXT,
        result_reason TEXT,
        -- Rewritten after every move, so a game in progress survives a reload.
        pgn TEXT NOT NULL
    ) STRICT;

    -- Every unfinished game has the same key here, so only one can exist.
    CREATE UNIQUE INDEX bot_game_in_progress ON bot_game (ended_at IS NULL)
        WHERE ended_at IS NULL;
    """,
    # Stockfish's review of a game, and its score for each position.
    """
    CREATE TABLE game_review (
        id INTEGER PRIMARY KEY,
        -- Exactly one of these two names the game.
        chesscom_uuid TEXT UNIQUE
            REFERENCES chesscom_game (uuid) ON DELETE CASCADE,
        bot_game_id INTEGER UNIQUE REFERENCES bot_game (id) ON DELETE CASCADE,
        -- Stockfish's search size for every position, so scores compare fairly.
        nodes INTEGER NOT NULL,
        queued_at INTEGER NOT NULL,
        -- Both null while the review waits or runs.
        finished_at INTEGER,
        error TEXT,
        -- Set when the review finishes. Lists of games show them.
        white_accuracy REAL,
        black_accuracy REAL,
        CHECK ((chesscom_uuid IS NULL) != (bot_game_id IS NULL))
    ) STRICT;

    CREATE TABLE review_position (
        review_id INTEGER NOT NULL REFERENCES game_review (id) ON DELETE CASCADE,
        -- Half-moves played before this position. The start is 0.
        ply INTEGER NOT NULL,
        -- From White's side. Both null when the game is over here, as after
        -- checkmate, since Stockfish has nothing to search.
        centipawns INTEGER,
        mate INTEGER,
        -- Stockfish's best line from here, as UCI moves split by spaces.
        best_line TEXT NOT NULL,
        PRIMARY KEY (review_id, ply)
    ) STRICT;
    """,
    # The second-best move's score, which finds great and brilliant moves.
    """
    -- From White's side. Searched only where the game's move was Stockfish's
    -- best and another move was legal. Both null elsewhere.
    ALTER TABLE review_position ADD COLUMN runner_up_centipawns INTEGER;
    ALTER TABLE review_position ADD COLUMN runner_up_mate INTEGER;
    -- 1 for reviews that search runner-ups. Older reviews keep 0 and can't
    -- find great or brilliant moves until they're reviewed again.
    ALTER TABLE game_review ADD COLUMN has_runner_ups INTEGER NOT NULL DEFAULT 0;
    """,
    # Games started from a position other than the usual start.
    """
    -- Null for the usual start. The PGN's FEN header holds it too, but my Maia
    -- level needs to skip these games in SQL.
    ALTER TABLE bot_game ADD COLUMN start_fen TEXT;
    """,
    # My puzzle attempts, which set my Glicko-2 puzzle rating.
    """
    -- My first try at each puzzle, the one that counts toward my rating.
    -- Puzzles are named by id only, since make puzzles rebuilds puzzles.db.
    CREATE TABLE puzzle_attempt (
        id INTEGER PRIMARY KEY,
        puzzle_id TEXT NOT NULL UNIQUE,
        -- The puzzle's rating and deviation when I tried it.
        puzzle_rating INTEGER NOT NULL,
        puzzle_deviation INTEGER NOT NULL,
        solved INTEGER NOT NULL,
        -- From the puzzle appearing to its end. Null if the page didn't say.
        milliseconds INTEGER,
        finished_at INTEGER NOT NULL,
        -- My puzzle rating after this attempt. The newest row is my current one.
        rating REAL NOT NULL,
        deviation REAL NOT NULL,
        volatility REAL NOT NULL
    ) STRICT;
    """,
    # Practice attempts, such as themed puzzles, which leave my rating alone.
    """
    -- 0 for practice. Its rating columns keep my rating as it was.
    ALTER TABLE puzzle_attempt ADD COLUMN rated INTEGER NOT NULL DEFAULT 1;
    """,
    # Which trainer each attempt came from, so the Today page can tell when I
    # last practiced calculation.
    """
    ALTER TABLE puzzle_attempt ADD COLUMN mode TEXT NOT NULL DEFAULT 'rated'
        CHECK (mode IN ('rated', 'themes', 'calculation'));
    -- Until now, practice always meant themed puzzles.
    UPDATE puzzle_attempt SET mode = 'themes' WHERE rated = 0;
    """,
    # Repetition sets: a fixed set of puzzles, solved again in faster cycles.
    """
    CREATE TABLE puzzle_set (
        id INTEGER PRIMARY KEY,
        created_at INTEGER NOT NULL,
        -- The puzzle ratings it was built from.
        low_rating INTEGER NOT NULL,
        high_rating INTEGER NOT NULL
    ) STRICT;

    -- Puzzles are named by id only, since make puzzles rebuilds puzzles.db.
    CREATE TABLE puzzle_set_puzzle (
        set_id INTEGER NOT NULL REFERENCES puzzle_set (id) ON DELETE CASCADE,
        puzzle_id TEXT NOT NULL,
        PRIMARY KEY (set_id, puzzle_id)
    ) STRICT;

    -- Other trainers skip any puzzle in a set.
    CREATE INDEX puzzle_set_puzzle_by_puzzle ON puzzle_set_puzzle (puzzle_id);

    CREATE TABLE puzzle_set_cycle (
        set_id INTEGER NOT NULL REFERENCES puzzle_set (id) ON DELETE CASCADE,
        -- Counts from 1.
        number INTEGER NOT NULL,
        started_at INTEGER NOT NULL,
        -- Null until every puzzle in the set has an attempt.
        finished_at INTEGER,
        PRIMARY KEY (set_id, number)
    ) STRICT;

    -- My first try at each puzzle in a cycle. Later tries don't count.
    CREATE TABLE puzzle_set_attempt (
        set_id INTEGER NOT NULL,
        cycle INTEGER NOT NULL,
        puzzle_id TEXT NOT NULL,
        solved INTEGER NOT NULL,
        -- From the puzzle appearing to its end.
        milliseconds INTEGER NOT NULL,
        finished_at INTEGER NOT NULL,
        PRIMARY KEY (set_id, cycle, puzzle_id),
        FOREIGN KEY (set_id, cycle)
            REFERENCES puzzle_set_cycle (set_id, number) ON DELETE CASCADE
    ) STRICT;
    """,
    # Timed sprints: short puzzles against the clock, each a little harder.
    """
    CREATE TABLE puzzle_sprint (
        id INTEGER PRIMARY KEY,
        started_at INTEGER NOT NULL,
        -- The clock's starting time.
        seconds INTEGER NOT NULL,
        -- My puzzle rating at the start. The puzzles climb from below it.
        rating INTEGER NOT NULL,
        -- Null until the clock runs out. A sprint left open was abandoned.
        finished_at INTEGER
    ) STRICT;

    -- Each puzzle I finished in a sprint, in the order I met them.
    -- Puzzles are named by id only, since make puzzles rebuilds puzzles.db.
    CREATE TABLE puzzle_sprint_attempt (
        id INTEGER PRIMARY KEY,
        sprint_id INTEGER NOT NULL
            REFERENCES puzzle_sprint (id) ON DELETE CASCADE,
        puzzle_id TEXT NOT NULL,
        -- The puzzle's rating when I met it.
        puzzle_rating INTEGER NOT NULL,
        solved INTEGER NOT NULL,
        -- From the puzzle appearing to its end.
        milliseconds INTEGER NOT NULL,
        finished_at INTEGER NOT NULL,
        UNIQUE (sprint_id, puzzle_id)
    ) STRICT;

    -- Other trainers skip any puzzle I've met in a sprint.
    CREATE INDEX puzzle_sprint_attempt_by_puzzle
        ON puzzle_sprint_attempt (puzzle_id);
    """,
    # Think-first review: my notes at a game's moments, written before
    # Stockfish's verdict shows.
    """
    CREATE TABLE think_first (
        id INTEGER PRIMARY KEY,
        -- Exactly one of these two names the game.
        chesscom_uuid TEXT UNIQUE
            REFERENCES chesscom_game (uuid) ON DELETE CASCADE,
        bot_game_id INTEGER UNIQUE REFERENCES bot_game (id) ON DELETE CASCADE,
        -- Null until I ask for Stockfish's verdict. My notes lock then.
        revealed_at INTEGER,
        CHECK ((chesscom_uuid IS NULL) != (bot_game_id IS NULL))
    ) STRICT;

    CREATE TABLE think_first_note (
        think_first_id INTEGER NOT NULL
            REFERENCES think_first (id) ON DELETE CASCADE,
        -- The position after my move, as in a review's key moments.
        ply INTEGER NOT NULL,
        -- What I was thinking when I played the move.
        thinking TEXT NOT NULL,
        -- The move I'd play now, as UCI. Null when I didn't pick one.
        move_now TEXT,
        -- Stockfish's score after that move, from White's side. Both null
        -- for the move I played, which the review scores, or one that ends
        -- the game.
        move_now_centipawns INTEGER,
        move_now_mate INTEGER,
        written_at INTEGER NOT NULL,
        PRIMARY KEY (think_first_id, ply)
    ) STRICT;

    -- I've already seen Stockfish's verdict on the games reviewed so far.
    INSERT INTO think_first (chesscom_uuid, bot_game_id, revealed_at)
    SELECT chesscom_uuid, bot_game_id, finished_at
    FROM game_review
    WHERE finished_at IS NOT NULL;
    """,
    # The mistake bank: my mistakes from reviewed games, as cards that come
    # back on a spaced-repetition schedule.
    """
    CREATE TABLE mistake_card (
        id INTEGER PRIMARY KEY,
        -- Exactly one of these two names the game.
        chesscom_uuid TEXT REFERENCES chesscom_game (uuid) ON DELETE CASCADE,
        bot_game_id INTEGER REFERENCES bot_game (id) ON DELETE CASCADE,
        -- The position after my move, as in a review's key moments.
        ply INTEGER NOT NULL,
        -- The position before my move, which the card asks me to play.
        fen TEXT NOT NULL,
        -- The opponent's move that led there, as UCI. Null when the game
        -- started there.
        opponent_move TEXT,
        -- The move I played in the game, as UCI, with its label and how far
        -- it dropped my win percent when the card was made.
        played TEXT NOT NULL,
        label TEXT NOT NULL,
        win_percent_drop REAL NOT NULL,
        -- Stockfish's best line from the position, as UCI moves split by
        -- spaces, and its score from White's side.
        best_line TEXT NOT NULL,
        centipawns INTEGER,
        mate INTEGER,
        created_at INTEGER NOT NULL,
        -- Set when I take the card out of the bank.
        removed_at INTEGER,
        -- When the card comes back. A new card is due at once.
        due INTEGER NOT NULL,
        -- FSRS's memory of the card. All null until my first rated answer.
        stability REAL,
        difficulty REAL,
        last_review INTEGER,
        CHECK ((chesscom_uuid IS NULL) != (bot_game_id IS NULL)),
        CHECK ((centipawns IS NULL) != (mate IS NULL)),
        -- One card for each mistake. Nulls never clash, so each rule only
        -- binds its own kind of game.
        UNIQUE (chesscom_uuid, ply),
        UNIQUE (bot_game_id, ply)
    ) STRICT;

    -- Each answer I gave to a card.
    CREATE TABLE mistake_answer (
        id INTEGER PRIMARY KEY,
        card_id INTEGER NOT NULL REFERENCES mistake_card (id) ON DELETE CASCADE,
        -- As UCI. Null when I asked to see the answer.
        move TEXT,
        -- Null while a right answer waits for me to rate it.
        rating TEXT CHECK (rating IN ('again', 'hard', 'good', 'easy')),
        answered_at INTEGER NOT NULL
    ) STRICT;

    CREATE INDEX mistake_answer_by_card ON mistake_answer (card_id);

    -- When the review's mistakes went into the bank. Null before.
    ALTER TABLE game_review ADD COLUMN banked_at INTEGER;
    """,
    # My opening repertoire, in three parts.
    """
    CREATE TABLE repertoire (
        -- white, black-e4 or black-other. A repertoire with no row is empty.
        name TEXT PRIMARY KEY,
        -- One game. Its side variations are the repertoire's lines, and its
        -- comments and annotations are kept as they came.
        pgn TEXT NOT NULL,
        updated_at INTEGER NOT NULL
    ) STRICT;
    """,
]


def connect(path: Path = DATABASE_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    # FastAPI can run a request's dependency and endpoint on different threads.
    # Each request gets its own connection, so sharing it across threads is safe.
    connection = sqlite3.connect(path, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def migrate(connection: sqlite3.Connection) -> None:
    # SQLite keeps this number in the file header for apps to use as they like.
    (version,) = connection.execute("PRAGMA user_version").fetchone()
    for number, script in enumerate(MIGRATIONS[version:], start=version + 1):
        try:
            connection.executescript(
                f"BEGIN;\n{script}\nPRAGMA user_version = {number};\nCOMMIT;"
            )
        except sqlite3.Error:
            connection.rollback()
            raise


def get_connection() -> Iterator[sqlite3.Connection]:
    connection = connect()
    try:
        yield connection
    finally:
        connection.close()
