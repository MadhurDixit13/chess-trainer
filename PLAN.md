# Chess Trainer: Plan

A personal, open-source web app that runs on my laptop and trains me from
**1400 to 2000 Chess.com rapid**. It costs nothing to run. Every engine, library
and dataset below is free.

Last updated 2026-12-29. Work is tracked in [ISSUES.md](ISSUES.md). How to work
on the code, and the traps we've hit, is in [AGENTS.md](AGENTS.md).

## Decisions

| Decision | Choice | Why |
|---|---|---|
| License | AGPL-3.0 | Maia-3 (the bot engine) is AGPL, Chessground (the board) is GPL-3, and Lichess's code is AGPL. One AGPL repo can use all three and borrow from Lichess. |
| Where it runs | Locally (`localhost`) | One user. No hosting, accounts or bills. |
| Rating anchor | Chess.com rapid | It's the rating I'm trying to raise. |
| Budget | $0 | Only free data, free APIs and open-source tools. No paid AI APIs. |
| Content review by a strong player | Later | Stockfish and the tablebase check the chess for now. |
| Server port | 8100 | 8000 and 8001 are taken by other local dev servers. |
| Database access | Python's `sqlite3` with append-only migrations, no ORM | One user and a few tables. No new dependency, and the SQL stays visible. |
| Downloaded data | One SQLite file per dataset, rebuilt by a script | Puzzles are large and re-downloadable. Keeping them out of `app.db` keeps my own data small, and a rebuilt file needs no migrations. |
| Web routing | Hash URLs (`#/settings`), no router library yet | Few pages so far. Add a router when pages need URL parameters. |
| Game import | The browser imports one month per request | Progress for free, one request at a time to Chess.com, and an interrupted import resumes where it stopped. |

## What the app is for

The skills that separate 1400 from 2000:

- fewer blunders and missed tactics
- longer, more accurate calculation
- an opening repertoire I understand rather than memorize
- the dozen or so endgames that decide club games
- plans that come from the pawn structure

For most adults this climb takes a long time. The app's job is to make each
training hour count by aiming it at my own mistakes.

### The core loop

```
Import my Chess.com games ──► Review: I think first, then Stockfish shows the mistakes
        ▲                                        │
        │                                        ▼
Play Maia a bit above my level ◄── Train: mistake bank · puzzles · openings · endgames · lessons
```

## Chess.com connection

No login is needed. Ratings and games are public, so my username is enough.
The server uses Chess.com's free Published-Data API (PubAPI):

| Endpoint | Gives |
|---|---|
| `https://api.chess.com/pub/player/{username}` | Profile: avatar, country, join date |
| `.../{username}/stats` | Current and best rating per time control, win/loss/draw, highest and lowest puzzle rating |
| `.../{username}/games/archives` | The list of months that have games |
| `.../{username}/games/{YYYY}/{MM}` | That month's games, with PGN including clock times, ratings and result |

Rules for using it:

- Put the username in lowercase in the URL. Responses give it in lowercase too.
- Send one request at a time.
- On HTTP 429 (rate limited), wait and retry.
- Past months never change, so a re-sync skips any month fetched at least a day
  after it ended. That fetches the current month, plus the previous one near a
  month boundary. Don't use `Last-Modified` for this: it changes on past months
  whose games don't.

What the data looks like:

- There's no current puzzle rating, only the highest and lowest.
- The archive list shows only months that have games.
- Each game has a `uuid`, even from 2007, which makes it the key.
- Variants such as Chess960 are skipped, and so are voided games (result
  `aborted`, such as double forfeits). Chess.com leaves voided games out of its
  record too, so the imported counts match it exactly.
- Unrated games are kept, marked as unrated.

What the import powers:

- the current stage
- the weakness report
- the mistake bank
- the repertoire leak check
- the rating graph
- Maia calibration

Importing a Lichess account the same way can come later.

## Curriculum: three stages

Puzzle ratings below are Lichess puzzle ratings. They run on a different scale
from game ratings, so treat them as starting points that my puzzle rating then
adjusts.

| | Stage A: 1400–1600 | Stage B: 1600–1800 | Stage C: 1800–2000 |
|---|---|---|---|
| **Focus** | Stop giving games away | Plan and calculate | Precision and depth |
| **Tactics and calculation** | Blunder check every move: checks, captures and threats for both sides. Puzzles 1500–1900: deflection, attraction, discovered attack, intermezzo, x-ray, clearance, mating patterns including the bishop sacrifice on h7 | Candidate moves; forcing lines 5–7 half-moves deep. Long puzzles 1700–2100. Finding the only defense. Visualization drills | Complex combinations; judging the position at the end of a line. Puzzles 1900–2300, very long lines |
| **Openings** | One repertoire to about 10–12 moves. Know each line's plan and pawn structure. Prepare for the 3 most common replies at 1400–1600 | Sidelines and move orders. A model game for each main line | Whole repertoire on spaced repetition. Fix the surprises that show up in my games |
| **Middlegame** | Outposts, weak squares, good vs bad bishop, open files and the 7th rank, pawn breaks, when to trade, attacks when kings castle on opposite sides | Structures from my repertoire: isolated queen's pawn (IQP), hanging pawns, Carlsbad and the minority attack, the French chain, Sicilian structures. Prophylaxis, improving the worst piece, two weaknesses | Static vs dynamic advantages, the positional exchange sacrifice, turning one advantage into another, defending worse positions |
| **Endgames** | King and pawn: opposition, key squares, outside passed pawn, triangulation. Lucena and Philidor. Rook activity, rook behind the passed pawn. Queen vs pawn on the 7th | Vancura. Rook vs pawns, cutting off the king. Opposite-colored bishops. Bishop vs knight. Corresponding squares | Queen vs rook. Defending rook and bishop vs rook. Bishop and knight mate. Rook endings with 4 vs 3 or 3 vs 2 on one side. Fortresses |
| **Practical** | Time use in rapid. Converting a material lead: trade pieces, not pawns | The think-first review habit | Decisions in time trouble, handling tilt, slower games |

**Gap check before Stage A.** A short diagnostic of the pre-1400 basics:
basic mates, rule of the square, opposition, quick forks/pins/skewers, back-rank
awareness and common opening traps. Anything I miss goes into the mistake bank,
so I fix holes without sitting through beginner lessons.

## Daily routine (what the Today page builds)

Starting numbers, adjusted as I go:

- **Due reviews, ~10 min:** mistake bank, opening and endgame cards.
- **Puzzles, ~20 min:** rated, at or above my puzzle rating. Calculation mode
  twice a week.
- **Learn, ~15 min:** one lesson or one endgame position.
- **Each week:** 3–5 rapid games at 15+10 or slower, against people on
  Chess.com or against Maia, each reviewed think-first. One model game in my
  openings.

## Data sources (all free)

| Source | What | Size | License | Used for |
|---|---|---|---|---|
| [Lichess puzzle DB](https://database.lichess.org/) | Rated, theme-tagged puzzles from real games | ~6.2M (297 MB compressed); ~1.08M kept | CC0 | Puzzle trainer |
| Lichess game DB | Rated games | ~8.4B | CC0 | Structure miner; my own opening stats if the explorer is down |
| Lichess eval DB | Positions with Stockfish evaluations | ~419M | CC0 | Optional instant evaluations |
| [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings) | Opening names and ECO codes (A00–E99) | TSV | CC0 | Naming positions |
| Lichess opening explorer API | Move statistics filtered by rating and speed | API | Free, needs a Lichess token | Repertoire builder |
| Lichess tablebase API | Perfect play for 7 or fewer pieces | API | Free | Endgame play-outs |
| Lichess broadcasts | Over-the-board games | ~1.34M | CC BY-SA 4.0 (credit, same license) | Model games |
| Chess.com PubAPI | My profile and games | API | Free, public data | Import |
| [Capablanca, *Chess Fundamentals*](https://www.gutenberg.org/ebooks/33870); [Edward Lasker, *Chess Strategy*](https://gutenberg.org/ebooks/5614) | Classic instruction | Books | Public domain in the US | Lesson ideas |
| [Wikibooks Chess Opening Theory](https://en.wikibooks.org/wiki/Chess_Opening_Theory) | Opening notes | Uneven | CC BY-SA (check the page footer) | Opening notes, with credit |

Large downloads live in `data/`, which git ignores. Scripts in
`server/scripts/` download them again when needed. `make puzzles` keeps puzzles
rated 1000–2600 with popularity ≥ 90 and at least 2,000 plays, since more plays
mean a more settled rating. That builds `data/puzzles.db` (354 MB) in about 17
seconds. The first guess, popularity ≥ 80 and 500 plays, kept 2.3M puzzles,
more than anyone could solve. `make openings` builds `data/openings.db`, 3,865
named positions in 1 MB, in under a second.

## Engines and bots

| Engine | Job | Install | License |
|---|---|---|---|
| Stockfish 19 (Sept 2026) | Analysis, game review, hints, strongest opponent | `brew install stockfish` | GPL-3 |
| [Maia-3](https://github.com/CSSLab/maia3) | Human-like opponent at any rating from about 600 to 2600 | A git dependency in `server/pyproject.toml`. `make install` downloads the weights (21 MB for 5M) | AGPL-3, weights included |

Both speak UCI, the text protocol chess engines use. The server drives both the
same way through python-chess.

About Maia-3:

- Its UCI options are:
  - `Elo`: sets both players' ratings.
  - `SelfElo` and `OppoElo`: set each side separately.
  - `Temperature`: how much randomness; 0 means it always plays its top move.
  - `TopP`: limits random picks to the most likely moves.
- It picks a move from one pass of its neural network (`nodes=1`) and doesn't
  search ahead. That's why it makes human mistakes, and why it's quick even on a
  CPU.
- Models come in 5M, 23M and 79M sizes. Start with 5M or 23M on CPU. The 5M
  model starts in about 0.5 s and picks a move in about 12 ms on this laptop.
- Its ratings are on the Lichess scale, not Chess.com's, and it never runs short
  of time. So the Play page measures my level on Maia's scale from my 30 newest
  timed games against it from the usual start (CT-011). The Elo formula gives
  my expected score against each setting, and my level is the rating where the
  expected total matches my real one. Two imaginary draws against 1500 stand in
  until I've played a few games. Ten games still leave about ±100 points of
  doubt.
- The app starts it with `--use-uci-history`, so it sees the moves that led to
  the position, and `--local-files-only`, so it never downloads at startup.
- Its weights are pinned to one version (`MAIA_REVISION` in `engines.py`), so
  my measured level stays true.
- With temperature above 0 it picks moves at random, but from a fixed seed (42),
  so every new process makes the same choices. Play needs a random `--seed`.
- Play shares one Maia process across games. The first move starts it with a
  random seed, which takes about 1.1 s with torch loading. Moves take turns
  behind a lock, since python-chess cancels a command that's waiting when
  another arrives.

About game review:

- Review and live analysis share a board. Trying a move or continuing a
  preview starts a temporary variation, keeping the game and its grades intact.
  A free board for pasted games and positions lives at `#/review/board`.
- A worker thread in the server reviews queued games one at a time. Each
  search gets 1,000,000 nodes, about 0.25 s on nine threads of this laptop.
  Where the game's move was Stockfish's best, a second search scores the best
  of the other moves. A rapid game takes 10 to 40 s.
- Win chances and accuracy follow Lichess's published code. Accuracy won't
  match Chess.com's, which uses its own formula.
- Labels follow Chess.com's published cutoffs for the drop in the mover's win
  chance: under 2 points is excellent, under 5 good, under 10 an inaccuracy,
  under 20 a mistake, and more a blunder. Stockfish's own move is best.
  Allowing or missing a forced mate is judged by Lichess's mate rule instead,
  since a mate and a ten-pawn lead have the same win chance.
- Chess.com doesn't define the other labels, so these are our own reading:
  - Book: every move so far reaches a named position in `openings.db`.
  - Great: the best move, not a capture, where every other move costs at
    least 10 points.
  - Brilliant: the best move or an excellent one that offers a piece the
    reply takes, leaves the mover at least level, and isn't needed because
    another move wins easily anyway.
  - Miss: a mistake or blunder after the opponent's mistake, or one that gives
    up a forced mate, which doesn't leave the mover worse off than before.
- Over 12 of my rapid games, about 2 moves a game were great, and none were
  brilliant once pieces already hanging stopped counting as sacrifices.
- Phases follow Lichess's divider: the middlegame starts once few pieces are
  left, a back rank thins out, or the two sides' pieces mix, and the endgame
  once six or fewer pieces besides kings and pawns remain. A move belongs to
  the phase of the position it was played in.
- "Played like" is our own estimate, since Chess.com doesn't publish how its
  game rating works. A straight line through accuracy and rating in my
  reviewed, rated rapid Chess.com games, both players in each, reads a rating
  off a game's accuracy. It needs 20 such games, and it shows the range where
  most players with that accuracy are rated, since one game says little.
- Scores are saved per position, and labels are worked out when a review is
  read, so changing a threshold never needs Stockfish again. Accuracy is saved
  when a review finishes, so lists of games can show it.
- Every new game opens think-first. Stockfish picks the moments, and the page
  asks only for positions until I reveal the game, so no grade can leak.
  "Skip to Stockfish" reveals it at once. The move I'd play now gets one search
  at the review's size, so its grade compares fairly with the game's moves. It
  can't be great or brilliant, since those need the review's extra searches.

About the mistake bank:

- A card is the position before one of my mistakes, misses or blunders, with
  Stockfish's line and score as they were when the card was made. Reviewing
  the game again, or changing a label's cutoff, leaves the card alone.
- A move becomes a card only if it cost at least 10 points of win chance or
  gave up a forced mate. Win chance hardly moves in a lost position, so any
  answer there would pass. My first 31 reviewed games gave 118 cards, about
  four a game.
- Games are banked when the bank is read, not when a review finishes or is
  revealed. One path then covers old games, new ones, and games I revealed
  while Stockfish was still working.
- An answer is right when a review would call it best, excellent or good.
  Stockfish's own move needs no search, and neither does the move I played in
  the game. Any other move gets one search at the review's size.
- A right answer is saved first and rated second. Judging the move again at
  rating time could flip the verdict, since two searches of one position
  rarely agree exactly: the same move cost 7.3 points in one and 7.0 in the
  next.
- FSRS runs with py-fsrs's default weights and its 90% target for recall, but
  without same-day steps and without random fuzz. A first "good" comes back in
  2 days, then 11, 46 and 163. "Again" comes back the next day.
- A card is due on its day, not at its second. One I answer at 9 in the
  morning is due from midnight on its day, so the next morning's session at 8
  still gets it. Days follow the laptop's clock.
- At most 10 new cards start in a day, from my newest game first. Cards I've
  seen before always come first.

About the weakness report:

- It covers rated rapid games, the ones my rating goal is about, over the last
  3 months, 12 months or all time.
- Openings are grouped by family and by my color, such as "Sicilian Defense as
  White". Full names are too many to compare: my 2,339 rapid games have 353 of
  them, and only 30 have 20 games. An opening needs 10 games to be listed, and
  the list is sorted by the points it cost me against my average score with
  that color.
- Time trouble means my clock fell under a tenth of its starting time. Over
  all my rated rapid games that happened in 11%, and I scored 38% in them
  against 54% in the rest.
- Each game's opening and lowest clock are saved once in
  `data/game_facts.db`. Reading all 2,459 games takes about 3 seconds, too
  long for every visit, and a finished game never changes. The page reads 500
  games per request, so it can show progress. The file empties itself when
  `FACTS_VERSION` changes, and `make openings` removes it, since new opening
  names would make the saved ones stale.
- Mistakes by phase and hung pieces need Stockfish, so they come from reviewed
  games I've revealed, as the mistake bank's cards do. They're worked out on
  each visit, about 8 ms a game, so they follow any change to a label's
  cutoff.
- A hung piece is a mistake whose best reply wins two pawns' worth of
  material or more at once. A rule that only looks at the board, "attacked,
  undefended, then taken", was wrong four times in five against Stockfish:
  most such moves are trades. In my first 29 reviewed games, 8 of 118
  mistakes hung a piece.

About the repertoire:

- It has three parts: White, Black against 1. e4, and Black against every
  other first move. Each is one PGN game whose side variations are the lines,
  kept as a row in `data/app.db`. A file under `content/` in git, the first
  plan, would have tied my repertoire to the branch that was checked out and
  mixed its changes in with code. Export downloads the PGN.
- python-chess holds the game and writes it back, so the comments, annotation
  marks and arrows of an imported study survive every change. The page
  doesn't show them yet.
- A change names a line by its moves from the start: add this line, delete
  from this move, make this line the main one. The server changes the saved
  game and sends the repertoire back. The page never sends the whole tree,
  since its tree holds no comments and one save would wipe them.
- Import merges every game of a PGN, and a Lichess study has one game per
  chapter. It only adds: a move or comment that's already there stays. A
  chapter that starts from another position is left out, and so is a line
  whose first move belongs in another part.
- I may keep two answers for my side in one position. The page lists those
  positions, since a drill will need one answer.
- At each position a table shows what Lichess players rated 1400 to 1999 play
  in blitz and rapid, how it goes for my side, and Stockfish's score. The
  page asks for the scores separately, so the moves show at once.
- One search of 4,000,000 nodes scores all the moves in the table together.
  Twelve moves take about a second and reach depth 13 to 15. One search per
  move took about 3 seconds. Scores can shift by 0.1 to 0.2 pawns between
  search sizes, enough to tell a bad move from a fine one but not to rank two
  good ones. Live Stockfish, off until I switch it on, looks deeper.
- The scores are saved in `data/move_scores.db`, so each position is searched
  once.

## Architecture

```
Browser: web/  (React + TypeScript, built with Vite)       localhost:5173
  Chessground board · chess.js rules
  Pages: Today · Review & analysis · Puzzles · Play · Openings · Endgames
         · Lessons · Settings
        │  HTTP + WebSocket
Server: server/  (Python, FastAPI)                         localhost:8100
  python-chess ──► Stockfish 19 (native, all cores)
               └─► Maia-3 (UCI)
  Chess.com and Lichess clients (httpx2), with a cache
  py-fsrs for spaced repetition · Glicko-2 for my puzzle rating
  SQLite: data/app.db (my data, migrated) · puzzles.db, openings.db (rebuilt)
          · lichess_cache.db, move_scores.db (safe to delete)
Scripts: server/scripts/  (run by hand: make engines, make puzzles, ...)
  puzzle CSV → puzzles.db · openings TSV → openings.db · structure miner
Content: content/  (lessons as YAML, in git)
```

Why these choices:

- **Python server.** It's my strongest language. python-chess is excellent, and
  Maia-3 is a Python package.
- **Native Stockfish on the server, not WebAssembly in the browser.** Since it
  runs locally, it gets full strength on all cores but one, which stays free
  for the browser and server.
  - Cost: the live evaluation has to stream over a WebSocket.
  - Live analysis of one position stops at depth 30 or after 30 seconds, so an
    idle page doesn't keep the cores busy. Depth 20 takes about 2 seconds with
    three lines on this laptop, and depth 30 about 23.
  - Fallback: the `stockfish` npm package (WebAssembly in the browser) is
    simpler but weaker.
- **React + TypeScript.** Chessground and chess.js are TypeScript and
  JavaScript, and React has the most learning material.
- **SQLite.** One file, no database server, plenty for one user and a few
  million puzzles.
- **py-fsrs (MIT).** FSRS is the spaced-repetition scheduler Anki uses. It
  decides when each card comes back.

The web dev server forwards `/api` to FastAPI, so the browser sees one origin
and needs no cross-origin (CORS) setup. The WebSocket for live analysis goes
through the same forwarding.

Setup notes:

- The system Python is 3.9, which is too old. The server uses Python 3.12 in a
  uv-managed environment.
- Prerequisites: `brew install stockfish zstd`, uv and Node 24. Then
  `make install`. The opening explorer needs a free Lichess token in `.env`
  (see `.env.example`).

Repo layout:

```
web/              React app
server/           FastAPI app
server/scripts/   engine check, data download and import scripts
content/          lessons/*.yaml
data/             downloads, databases and the Lichess cache (git-ignored)
```

## Milestones

| | Milestone | Done when |
|---|---|---|
| M0 | Setup and data | Both engines answer from Python; my Chess.com profile and games are in SQLite; puzzles are loaded |
| M1 | Board, analysis, play | I can analyze any position with live Stockfish, and play a full game against Maia that gets saved |
| M2 | Puzzles | Daily rated puzzles with my own rating, theme practice and calculation mode |
| M3 | Review and mistake bank | Any imported game can be reviewed, and my mistakes come back as cards |
| M4 | Openings | A repertoire built from 1400–2000 stats, drilled daily, with a leak check on my games |
| M5 | Endgames | Key positions played out against tablebase-perfect defense |
| M6 | Lessons | The gap check and the first Stage A lessons are playable |
| M7 | Daily loop | The Today page says what to do, and the dashboard shows progress |

Game review (CT-018) was pulled ahead of the puzzles, because reviewing my own
games was what I wanted first. The rest of M3 still follows M2.
Lessons come late because writing them takes the longest.

## Gotchas

- **Lichess puzzle CSV:** the FEN is the position *before* the opponent's move.
  Play `Moves[0]` automatically; the solution starts at `Moves[1]`. In mate
  puzzles, accept any move that mates. Read columns by header name: Lichess
  adds columns (`DailyDate` appeared without notice).
- **Opening names:** name a game by position, not move order. Chess.com's ECO
  codes come from its own book and often follow move order. They differ from
  ours on about a quarter of my games, as when 1. e4 d5 2. e5 e6 3. d4
  transposes into the French Advance.
- **Lichess opening explorer:** lives at `explorer.lichess.org` (no longer
  `.ovh`), needs a token, doesn't publish its rate limits, and had an outage in
  February 2026. Cache every answer. After a 429, send nothing for a minute.
- **Lichess tablebase:** covers only positions with 7 or fewer pieces. It
  ignores the move counters, so a "win" with a high halfmove clock can still be
  a 50-move draw. Each move's `category` is the opponent's result after it, so
  the best move reads "loss".
- **Maia ratings:** Lichess scale, not Chess.com. Trust the level the Play page
  measures, not the setting's number.
- **Data in git:** never commit `data/`. It holds files several gigabytes in
  size.
- **AGPL:** anyone I let use a hosted copy must be able to get the source. This
  public repo already satisfies that.
- **No paid AI:** draft lessons in Claude Code sessions, and let the validator
  (CT-029) check every FEN and move. Never trust an AI's chess moves or
  evaluations; Stockfish and the tablebase decide.
- **Borrowing:** take mechanics from Chess.com, Chessly, Chessreps and
  Chessable, never their text, videos, bot characters or names.

## Later

- Content review by a strong player.
- Importing a Lichess account.
- A mobile-friendly layout, or an installable web app (PWA).
- Hosting it for other people. That would need accounts; AGPL already allows it.
