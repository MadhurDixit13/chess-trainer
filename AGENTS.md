# Working in this repo

A local web app that trains one player from 1400 to 2000 Chess.com rapid. The
design is in [PLAN.md](PLAN.md) and the work list is in [ISSUES.md](ISSUES.md).
This file covers how to work on the code: commands, layout, conventions, and
traps we've already hit.

## Commands

Install the prerequisites first: `brew install stockfish zstd`, plus
[uv](https://docs.astral.sh/uv/) and Node 24.

| Command | What it does |
|---|---|
| `make install` | Installs server and web dependencies and downloads Maia's weights. |
| `make dev` | Runs the server on :8100 and the web app on http://localhost:5173. Ctrl-C stops both. |
| `make check` | Lint, type check and tests for both halves. Run it before calling work done. |
| `make engines` | Asks Stockfish and Maia for a move, to prove both work. |
| `make lichess` | Asks Lichess's tablebase and opening explorer one question each, to prove both and the token in `.env` work. |
| `make puzzles` | Downloads Lichess's puzzles on the first run, then rebuilds `data/puzzles.db`. |
| `make openings` | Downloads Lichess's opening names on the first run, then rebuilds `data/openings.db`. |

## Layout

```
server/chess_trainer/   FastAPI app
  main.py               mounts routers under /api; migrates, starts the review worker
  db.py                 data/app.db: connections and migrations
  engines.py            starts Stockfish and Maia
  settings.py           reads LICHESS_TOKEN from the environment or .env
  scheduling.py         FSRS through py-fsrs: when a card comes back
  clock.py              the time as a dependency, so tests can set it
  analysis/             live Stockfish over a WebSocket; PGN into a move tree
  chesscom/             Chess.com client, game import, storage, routes
  puzzles/              builds data/puzzles.db; rated puzzles with Glicko-2;
                        calculation mode's line judge; repetition sets;
                        timed sprints
  openings/             builds data/openings.db; find_opening names a position
  play/                 games against Maia or Stockfish, kept in data/app.db as PGN
  lichess/              explorer and tablebase clients, cached in data/
  repertoire/           my openings as PGN; what players at my level play, and
                        Stockfish's scores for it in data/move_scores.db
  review/               game review: a Stockfish worker, Chess.com-style labels,
                        think-first notes
  mistakes/             the mistake bank: cards from my reviewed games, and
                        Stockfish's verdict on my answers
  repertoire/           my opening repertoire: three PGNs with side
                        variations, and the changes to them
  weaknesses/           the weakness report, and data/game_facts.db, which
                        saves each game's opening and lowest clock
server/scripts/         scripts run by hand: python -m scripts.<name>
server/tests/           pytest; fakes.py holds the fake Chess.com
web/src/
  api.ts                every call to the server
  analysis/             move tree, live engine hook, evaluation bar
  board/                Board component (Chessground) and chess.js helpers
  play/                 clock and game helpers for the Play page
  puzzles/              puzzle helpers, the shared solver and other puzzle
                        parts, the Lichess themes
  review/               review helpers, the win chance graph, think-first
  mistakes/             mistake bank helpers
  openings/             repertoire helpers for the Openings page
  weaknesses/           weakness report helpers
  openings/             repertoire helpers, the table of moves people play
  pages/                one component per page
  App.tsx               header and page switching
data/                   git-ignored: databases, the Lichess cache, downloads
```

## Working on an issue

- Follow the rules at the top of ISSUES.md for status and branch names.
- Read the issue's section of PLAN.md and the code it touches before changing
  anything.
- When something in PLAN.md or ISSUES.md turns out to be wrong, fix the doc in
  the same change.
- A lesson that could bite again goes under Traps below. Prefer a test that
  catches it, when one can.

## Server conventions

- **Python 3.12 through uv.** Add packages with `uv add`. Never use `pip` or
  `uv pip install`: the next `uv sync` removes anything `pyproject.toml`
  doesn't list. Discuss any new dependency before adding it.
- **Ruff and strict mypy** cover everything under `server/`. Type every
  function.
- **Routes:** one `APIRouter` per feature, included under `/api`. Endpoints
  are plain `def`. Database connections and HTTP clients arrive through
  `Depends`, so tests can swap them.
- **Errors:** raise `HTTPException` with a `detail` the user can read, since
  the web app shows it as is. Wrap Chess.com calls in `chesscom_errors()`.
- **`data/app.db` holds the user's own data.** Change its schema by appending
  to `db.MIGRATIONS`. Never edit a migration that has already run, and use
  migrations for data fixes too. Tables are `STRICT`. Times are Unix seconds
  in `INTEGER` columns.
- **Downloaded reference data** (puzzles, openings) lives in its own file
  under `data/`. A script rebuilds it from scratch, writes it as `.part`, then
  renames it into place.
- **Caches** of API answers live in their own file under `data/`, such as
  `lichess_cache.db`. Deleting one is always safe, so there are no
  migrations: change the schema and delete the file.
  - `game_facts.db` saves facts worked out from my games. Bump
    `FACTS_VERSION` when a column or a fact's rule changes, and the file
    empties itself.
  - `move_scores.db` saves Stockfish's scores for opening moves. Delete it
    after a Stockfish upgrade to score them again.
- **Secrets** such as `LICHESS_TOKEN` come from the environment or the
  git-ignored `.env`, through `settings.py`. Never log or print them.
- **External APIs:** one request at a time. The User-Agent stays generic,
  with no personal details.
  - Chess.com: retry HTTP 429 with backoff (`chesscom.client.get_json`).
  - Lichess: after a 429, send nothing to that host for a minute, and serve
    saved answers meanwhile (`lichess.client.LichessClient`).
- **Chess correctness:** never trust a chess move or evaluation written by an
  AI. Stockfish and the tablebase decide. Check every FEN and move with
  python-chess.

## Web conventions

- Every server call goes through `request()` in `api.ts`, which turns
  FastAPI's `detail` into the error message. The one exception is live
  analysis's WebSocket, which `analysis/useLiveAnalysis.ts` owns. Its message
  types still live in `api.ts`.
- Pages are listed in `PAGES` in `App.tsx` and addressed by hash URLs such as
  `#/settings`. A page reads options after a `?`, as in `#/analysis?game=12`,
  with `hashParam` from `location.ts`. A page also owns the paths below it,
  such as `#/puzzles/themes`, and picks what to show with `hashPath`. There's
  no router library yet.
- An effect that fetches data uses an `ignore` flag, so a reply that arrives
  after the page closes doesn't update it.
- Every chessboard is `<Board>` from `board/Board.tsx`. The page owns the
  game: `Board` shows `fen` and reports each legal move to `onMove`, and the
  page answers with the next FEN, or the same one to refuse the move.
- Oxlint and `tsc` check the code. Vitest tests logic kept in plain `.ts`
  files. There's no DOM testing library yet, so check UI changes in a browser.

## Tests

- **No network.** Tests reach Chess.com through the fake in `tests/fakes.py`,
  built on httpx2's `MockTransport`. Its data has the shape of real responses
  but made-up players.
- **No real data.** The `api_client` fixture swaps in a temporary database
  and a temporary `game_facts.db`. Never write `with TestClient(app)`: that
  runs startup, which migrates the real `data/app.db`.
- Name a test after the behavior it checks, such as
  `test_unknown_player_is_not_saved`.

## Writing

- Comments: short sentences, one idea each, plain words, no ticket numbers.
  Delete a weak comment rather than shortening it. Keep any comment that
  guards something the code doesn't show.
- Names are spelled out: `pending_months`, not `pend`.
- Keep lines under 88 characters. Ruff doesn't rewrap comments.
- Commits and PRs carry no AI attribution lines. PR titles are short and
  lowercase.

## Traps

- **`chess` must stay below 2.0.** Maia-3 depends on `python-chess`, whose
  current release only allows `chess` 1.x. With `chess` 2 in
  `pyproject.toml`, uv falls back to `python-chess` 1.2.0, which overwrites
  the `chess` module with a 2020 copy. To check,
  `uv run python -c "import chess; print(chess.__version__)"` should match
  `uv.lock`.
- **Port 8000 is often taken** by other local Docker stacks (so are 8001, 5432,
  5433, 8025 and 9000-9001). This app uses 8100, set in both the `Makefile`
  and `web/vite.config.ts`.
- **Saving a server file runs migrations.** `make dev` reloads the server on
  every save under `server/`, and startup migrates `data/app.db`. Don't delete
  `app.db` while the server runs: migrations only run at startup, so requests
  fail until the next reload.
- **Maia ignores search limits.** Every `go` is one pass of its network.
  `maia3-uci` picks moves at random with temperature 1.0 and a fixed seed of
  42, so every new process makes the same choices. Pass a random `--seed` for
  play. Maia's ratings are on the Lichess scale.
- **Maia reads only downloaded weights** (`--local-files-only`). They come from
  `make install`, and a missing model fails in `open_maia` with a hint.
- **Maia's weights are pinned** to `MAIA_REVISION` in `engines.py`, which both
  `make install` and `open_maia` read. Without the pin, `make install` fetches
  the newest weights and `--local-files-only` loads them, so my measured level
  on Maia's scale would no longer hold.
- **Chess.com's PubAPI:**
  - Usernames come back lowercase.
  - Stats give only the highest and lowest puzzle rating, not the current one.
  - The archive list shows only months with games.
  - A past month's `Last-Modified` changes even though its games don't. Decide
    what to re-fetch with `games.is_month_complete`, not headers.
  - Voided games (result `aborted`, such as a double forfeit) are skipped,
    as are variants.
  - Unrated games are stored with `rated = 0`, so filter them out of anything
    about ratings.
- **Lichess puzzle CSV:**
  - Read it by header name, since Lichess adds columns (`DailyDate` arrived
    unannounced).
  - The FEN is the position before the opponent's move. Play `Moves[0]`
    automatically; the solution starts at `Moves[1]`.
  - In mate puzzles, accept any move that mates.
  - Only the player's moves are unique. In 60 of 100 long puzzles, a
    defender's reply had another within half a pawn, so never grade a reply
    I predicted against Lichess's line.
- **lichess-org/chess-openings:**
  - The TSV files on GitHub have only `eco`, `name` and `pgn`. The `uci` and
    `epd` columns its README lists exist only in the generated `dist/`, so the
    build replays each line with python-chess.
  - Build and lookup must write positions the same way, so both call
    `position_key()`.
  - Chess.com's `eco` comes from its own book and often follows move order.
    Name openings with `find_opening` instead.
- **Lichess APIs:**
  - The explorer moved to `explorer.lichess.org`; old examples use `.ovh`.
    It needs a token, and without one nginx answers 401 in HTML.
  - The tablebase ignores the move counters. A "win" with a high halfmove
    clock can still be a 50-move draw, so check the clock yourself.
  - A tablebase move's `category` is the opponent's result after it, so the
    best move reads "loss".
- **Chessground:**
  - The npm package is `@lichess-org/chessground`. The old `chessground`
    package is deprecated.
  - It knows no chess rules. It won't remove a pawn taken en passant or
    promote a pawn, so `Board` resets the pieces from the FEN after each
    move.
  - It empties the element it's given, so React must render nothing inside
    it.
  - Setting a FEN erases the arrows the user drew, so `Board` sends one only
    when the pieces differ.
  - It hides unused highlight squares instead of removing them. A browser
    check must count only squares whose `style.display` isn't `none`.
- **PGN with variations:**
  - chess.js's `loadPgn` keeps only the main line, so the server reads PGN
    with python-chess.
  - python-chess's `read_game` reads any text, even "hello", as a game with
    no moves and no errors. Refuse a game with errors or without moves.
- **python-chess's async engines:**
  - `await engine.quit()` leaves the pipes open. Close `engine.transport` in
    a `finally` that also runs when the task is cancelled, as on server
    shutdown. Starlette's `TestClient` cancels the app when a test's
    WebSocket closes, so a missed close shows up as "Event loop is closed".
  - Bound scores arrive as `info["lowerbound"]` or `info["upperbound"]`,
    keys its `InfoDict` type leaves out.
- **python-chess scores a checkmated position as mate 0 for both sides**, so
  `.mate()` can't tell who won. Compare the score with `Cp(0)` instead, as
  `review.judge` does.
- **Win chance can't rank moves in a lost position.** It stops near 0 or 100
  past about nine pawns, so every reply there loses only a few points. Add a
  limit in centipawns, as `calculation.defends_as_well` does.
- **React's StrictMode runs every effect twice in development.** A request an
  effect sends must be safe to send twice, as queuing a review is.
- **zsh ties `path` to `PATH`.** A shell loop variable named `path` empties
  the command search path. Use another name, such as `file`.
- **httpx2 mock replies built with `content=`** are read when they're made, so
  `num_bytes_downloaded` stays 0. Use `stream=httpx2.ByteStream(...)` to test
  a streamed download.
- **SQLite with FastAPI:** a request's dependency and endpoint can run on
  different threads, so connections use `check_same_thread=False`. Each
  request has its own connection.
- **`include_router` copies routes when it's called**, so define a router's
  routes before including it.
- **There's no formatter in `web/`.** Don't run `npx prettier`: npx downloads
  it and rewrites whole files in its own style.
- **Strict mypy rejects reaching through a module's imports**, such as
  `monkeypatch.setattr(client.time, ...)`. Patch by path instead:
  `monkeypatch.setattr("time.sleep", ...)`.
