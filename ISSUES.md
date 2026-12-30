# Issues

This file is the issue tracker. The plan behind it is in [PLAN.md](PLAN.md).

## How to use this file

- **Status** lives only in the tables below, so it can't disagree with itself.
  Values: `todo`, `doing`, `done`, `blocked`, `dropped`.
- **New issue:** take the next free ID, add a row to the right milestone's
  table, and add a section under "Details" with 2–4 sentences on what and why.
  Never reuse an ID.
- **Working on an issue:**
  1. Set its status to `doing`.
  2. Branch as `ct-<number>-<short-description>`, for example
     `ct-003-chesscom-connect`.
  3. Set it to `done` once it's merged to `main`.
- **Order:** milestone order is priority order. Within a milestone, go top to
  bottom unless something is blocked.

## Board

### M0: Setup and data

| ID | Title | Status |
|---|---|---|
| CT-001 | Project skeleton: web and server, one start command | done |
| CT-002 | Install Stockfish 19 and Maia-3, prove both answer from Python | done |
| CT-003 | Connect Chess.com: profile and ratings from my username | done |
| CT-004 | Import all my Chess.com games | done |
| CT-005 | Puzzle pipeline: Lichess puzzles into SQLite | done |
| CT-006 | Opening names: chess-openings into SQLite | done |
| CT-007 | Cached Lichess explorer and tablebase clients | done |

### M1: Board, analysis, play

| ID | Title | Status |
|---|---|---|
| CT-008 | Board component (Chessground + chess.js) | done |
| CT-009 | Analysis board with live Stockfish | done |
| CT-010 | Play against Maia | done |
| CT-011 | Calibrate Maia's rating against my Chess.com rapid | done |
| CT-012 | Play from any position | done |

### M2: Puzzles

| ID | Title | Status |
|---|---|---|
| CT-013 | Rated puzzle trainer with my own puzzle rating | done |
| CT-014 | Themed puzzle practice | done |
| CT-015 | Calculation mode | done |
| CT-016 | Repetition sets (Woodpecker-style) | done |
| CT-017 | Timed puzzle sprint | done |

### M3: Review and mistake bank

| ID | Title | Status |
|---|---|---|
| CT-018 | Game review with Stockfish | done |
| CT-019 | Think-first review mode | done |
| CT-020 | Mistake bank on spaced repetition | done |
| CT-021 | Weakness report | done |
| CT-039 | Review: label badges on the board, accuracy by phase, played-like rating | done |
| CT-040 | Explain move grades and walk through Stockfish's lines | done |

### M4: Openings

| ID | Title | Status |
|---|---|---|
| CT-022 | Repertoire storage as PGN | done |
| CT-023 | Repertoire builder with 1400–2000 stats | doing |
| CT-024 | Opening drills on spaced repetition | todo |
| CT-025 | Repertoire leak check on my games | todo |

### M5: Endgames

| ID | Title | Status |
|---|---|---|
| CT-026 | Endgame key positions list | todo |
| CT-027 | Play out endgames against the tablebase | todo |
| CT-028 | Endgame drills on spaced repetition | todo |

### M6: Lessons

| ID | Title | Status |
|---|---|---|
| CT-029 | Lesson format and validator | todo |
| CT-030 | Lesson player | todo |
| CT-031 | Gap check for pre-1400 basics | todo |
| CT-032 | Pawn-structure example miner | todo |
| CT-033 | Stage A lessons (1400–1600) | todo |
| CT-034 | Stage B lessons (1600–1800) | todo |
| CT-035 | Stage C lessons (1800–2000) | todo |
| CT-036 | Model games: guess the move | todo |

### M7: Daily loop and progress

| ID | Title | Status |
|---|---|---|
| CT-037 | Today page | todo |
| CT-038 | Progress dashboard | todo |

## Details

### CT-001: Project skeleton: web and server, one start command

Create `web/` as a Vite + React + TypeScript app and `server/` as a FastAPI app
on uv-managed Python 3.12. The system Python is 3.9, which is too old. Add one
command that starts both, such as a `Makefile` target or `dev.sh`, and a health
endpoint the web app calls on load. Every later feature plugs into these two
halves, and one start command keeps daily use painless.

### CT-002: Install Stockfish 19 and Maia-3, prove both answer from Python

Install Stockfish with Homebrew and confirm it reports version 19. Install
Maia-3 from a clone of CSSLab/maia3 into the server's environment and run
`maia3-cache` to download the weights. Add a script that asks both engines for
a move in the same position through python-chess's UCI support, with Maia at
three ratings. This proves the engines work from Python before any UI depends
on them.

### CT-003: Connect Chess.com: profile and ratings from my username

Add a Settings page where I enter my Chess.com username. The server then fetches
my profile and `stats` from the PubAPI: current and best ratings per time
control, my win/loss/draw record, and my highest and lowest puzzle ratings (the
PubAPI has no current puzzle rating). Store them in SQLite. No login is needed
because this data is public, and it gives the app my real starting point.

### CT-004: Import all my Chess.com games

Fetch `games/archives` and download every month's games into SQLite: PGN with
clock times, time control, both ratings, result and opening. Send one request at
a time and back off on HTTP 429. A re-sync skips any month fetched at least a
day after it ended, since past months never change. Variants and voided games
(such as double forfeits) are skipped, matching Chess.com's own record. My own
games are the best training data in the app: review, the mistake bank, the leak
check and the rating graph all read from this table.

### CT-005: Puzzle pipeline: Lichess puzzles into SQLite

Write a script that downloads `lichess_db_puzzle.csv.zst` into `data/`. It keeps
puzzles rated 1000–2600 with Popularity ≥ 90 and NbPlays ≥ 2000 (about 1.08M of
6.2M; the first guess of 80 and 500 kept 2.3M), and builds them into their own
file, `data/puzzles.db`, with a table for looking up themes by rating. Filtering
drops broken or disliked puzzles and keeps the database a sensible size. Every
puzzle feature reads from this table.

### CT-006: Opening names: chess-openings into SQLite

Import the lichess-org/chess-openings TSV files into `data/openings.db`, keyed
by position (EPD) rather than by move order and rebuilt by `make openings`. The
files on GitHub hold only the ECO code, name and moves, so the build replays
each line with python-chess to get the position. `find_opening` names a game
or position after its last named position, which also names a line reached in
an unusual move order. Pages that show games or boards add an endpoint for it.

### CT-007: Cached Lichess explorer and tablebase clients

Build small clients for the opening explorer (`explorer.lichess.org/lichess`,
filtered by rating group and speed), which needs a free token kept in a
git-ignored `.env`, and for the tablebase (`tablebase.lichess.org/standard`),
which needs none. Save every answer in `data/lichess_cache.db`, and serve a
saved answer when Lichess is down or has asked us to wait after a 429. Both
APIs are free but rate-limited and have had outages, so the cache makes repeat
lookups instant and keeps the app working without Lichess. `make lichess`
checks both and the token.

### CT-008: Board component (Chessground + chess.js)

Wrap Chessground in a React component, with chess.js supplying legal moves:
move dots, a promotion picker, flip, last-move highlight and arrows. Every page
that shows a board uses this component, so it has to be solid before anything
else in the UI.
The Board page (`#/board`) tries it out, and CT-009 grows that page into the
analysis board.

### CT-009: Analysis board with live Stockfish

Build a page that loads a FEN or PGN and shows a move tree with side
variations. It also shows an evaluation bar and Stockfish's top three lines,
streamed from the server over a WebSocket while I explore. This is the main
study tool and the base that game review builds on. python-chess reads pasted
PGN on the server, because chess.js keeps only the main line.

### CT-010: Play against Maia

Let me pick Maia's rating, my color and an optional clock, then play a full
game. The server keeps the game in SQLite as PGN after every move, so a reload
resumes it, and the end offers it on the analysis board until review exists.
Pass Maia a random `--seed`: with its fixed default, every game repeats the
same choices. Maia plays like a real person at its set rating, which makes it
far better sparring than a weakened Stockfish.

### CT-011: Calibrate Maia's rating against my Chess.com rapid

Maia's ratings use the Lichess scale, and it never runs short of time, so its
number alone doesn't say how even a game will be. The server works out my
level on Maia's scale from my newest timed games against it, with the Elo
formula, and the Play page suggests an even setting and one 100 points
stronger for training. Maia's weights are pinned to one version, since `make
install` would otherwise fetch newer ones that play differently.

### CT-012: Play from any position

From the analysis board or a lesson, start a game from the current position
against Maia or Stockfish. Both link to the Play page as
`#/play?fen=<FEN>&color=<my color>`, and Stockfish plays at full strength.
These games don't count toward my Maia level, since the position can favor
either side. Practicing a pawn structure or endgame against an opponent who
plays like a human is how lessons stick.

### CT-013: Rated puzzle trainer with my own puzzle rating

Serve puzzles near my rating and update that rating with Glicko-2 after each
one. Glicko-2 is the rating system Lichess uses; it also tracks how sure it is
of a rating. Play the first move automatically, because the puzzle starts after
the opponent's move, and accept any mating move in mate puzzles. Attempts live
in `data/app.db` and refer to puzzles by id only, since `make puzzles` rebuilds
`data/puzzles.db` from scratch. Puzzles come from 50 below my rating to 150
above. Only my first try at a puzzle counts, and showing the solution counts as
a miss. Daily tactics practice pays off the most between 1400 and 1800.

### CT-014: Themed puzzle practice

Let me pick one or more Lichess themes, such as fork, deflection or rook
endgame, and practice only those. Later the weakness report suggests themes.
Repeating one motif is the fastest way to stop missing it in games. Several
themes give puzzles with any of them. Themed puzzles are practice and leave my
rating alone, since knowing the theme is a hint. The picker lives at
`#/puzzles/themes`, so the weakness report can link to `#/puzzles?themes=fork`.

### CT-015: Calculation mode

Use the longest puzzles (themes `long` and `veryLong`). I enter the whole line,
the replies I expect included, before seeing any feedback, instead of being
corrected move by move. Above about 1600 the hard part is calculating, not
spotting the idea, and move-by-move feedback hides calculation errors. My
moves must match Lichess's, but its replies often have equals, so Stockfish
accepts a reply within a pawn of the best and judges the line from there. It's
practice, and each attempt records its mode so the Today page can tell when I
last did one.

### CT-016: Repetition sets (Woodpecker-style)

Build a fixed set of puzzles, solve it, then repeat the same set in cycles,
each with less time. Repeating the same patterns turns them into instant
recognition, which is the idea behind the Woodpecker method. Only the method is
borrowed: the puzzles are Lichess's, and nothing comes from the book. A set is
50, 100 or 200 puzzles rated up to 300 below my puzzle rating, none of them
seen in another trainer, and the other trainers skip them from then on. Each
cycle shows every puzzle once in a new order and aims for half the previous
cycle's solving time, a target rather than a limit. Only a cycle's first try
at a puzzle counts, and sets leave my rating alone. They live at
`#/puzzles/sets`.

### CT-017: Timed puzzle sprint

Solve as many puzzles as possible in three or five minutes, with difficulty
rising as I go. It trains speed under time pressure and works as a warm-up.
The first puzzle is 600 below my puzzle rating and each one after it 25
higher. Only puzzles with one or two moves of mine come up, since calculation
mode has the long ones. A miss takes 10 seconds off the clock, because
without a cost, guessing fast beats thinking. The page keeps the clock, and
the server judges each move and keeps each sprint's score, so the Today page
can tell when I last did one. Sprints leave my rating alone. They skip
puzzles I've seen in any trainer, and the other trainers skip sprint puzzles
from then on. The sprint lives at `#/puzzles/sprint`.

### CT-018: Game review with Stockfish

For any saved or imported game, a worker in the server scores each position
with Stockfish at a fixed node count and saves it as it goes, so the page shows
progress and a restart loses nothing. Each move gets one of Chess.com's labels,
from brilliant to blunder, mostly by how far it dropped the mover's win chance,
`win% = 50 + 50·(2/(1+e^(−0.00368208·cp)) − 1)`. The Review page shows the
labels, a count of each for both sides, a win chance graph, each side's
accuracy and my costliest moves as key moments. Finding my real mistakes is
what the whole training loop runs on.

### CT-019: Think-first review mode

Before the engine shows anything, I write my own notes at the key moments:
what I was thinking and what I'd play now. Then I compare them with Stockfish.
Reviewing with the engine first teaches very little; analyzing on my own first
builds the skill I actually use in games.

Stockfish reviews the game in the background and picks the moments: the key
moments, plus up to two of my great or brilliant moves, so a moment doesn't
give away that I went wrong there. Until I reveal the game, its page and the
game list show no grade, score, best move or accuracy. Stockfish scores the
move I'd play now when I save it, and the reveal grades it like a game move.
Revealing locks my notes. Games reviewed before this feature count as already
revealed.

### CT-020: Mistake bank on spaced repetition

Each mistake, miss or blunder from my games becomes a "find the better move"
card. FSRS (py-fsrs) schedules each card to come back just before I'd forget
it. My own errors are the most relevant puzzles there are, because I've
already shown I get them wrong.

A game's cards are made once its review is done and I've revealed it, so a
card can't give a think-first moment away. I play the move I'd choose now, and
Stockfish grades it like a game move: best, excellent or good is right. A
wrong answer, or a look at the answer, counts as "again". After a right one I
rate it hard, good or easy, which sets when the card comes back. Cards come
back in whole days, at most ten new ones start in a day, and I can remove a
card that isn't worth drilling. The bank lives at `#/review/mistakes`.

### CT-021: Weakness report

Show four things from my imported games:

- results by opening, named by `find_opening` rather than Chess.com's ECO
  code, which often follows move order
- mistakes by game phase
- time trouble, from the PGN clock times
- how often I leave pieces hanging

This report is what the Today page uses to decide what to train, so training
time goes to my actual leaks.

It covers my rated rapid games over the last 3 months, 12 months or all time,
at `#/review/weaknesses`. Openings and time trouble use every game. Each
game's opening and lowest clock are saved once in `data/game_facts.db`, since
reading thousands of PGNs on every visit takes seconds. Mistakes by phase and
hung pieces need Stockfish, so they use only the reviewed games I've revealed.
A hung piece is a mistake whose best reply wins two pawns' worth or more at
once.

### CT-022: Repertoire storage as PGN

Store my repertoire as three PGNs with side variations: White, Black against
1.e4, and Black against 1.d4 and everything else. Show it as a tree, with
import and export. PGN keeps the repertoire portable, so I can open it in
Lichess studies or any chess program.

Each PGN is a row in `data/app.db`, not a file: my repertoire is my own data,
and a file in git would tie it to whatever branch was checked out. Export
gives the file. Import merges every chapter of a study and only adds lines.
On the Openings page (`#/openings`), playing a move adds it, and a line can
be deleted or made the main one. Comments and annotations are kept through
all of it, though the page doesn't show them yet.

### CT-023: Repertoire builder with 1400–2000 stats

At any position, show what Lichess players rated 1400–2000 actually play in
rapid and blitz: frequency and results, from the cached explorer, plus
Stockfish's evaluation. One click adds a move to my repertoire. Preparing for
the moves real opponents at my level play beats memorizing grandmaster
theory they'll never reach.

The table is on the Openings page, with results from my side. Adding a move
keeps the board where it is, so I can add several replies in a row. Stockfish
scores every move in the table, not just its favorites, since a dubious move
that many people play is one I need an answer to. Those scores are quick and
rough, so the live Stockfish panel can be switched on for a closer look.

### CT-024: Opening drills on spaced repetition

Each of my repertoire moves becomes an FSRS card. The app plays the opponent's
replies, weighted by how often players at my level choose them. This is how
Chessable and Chessreps work, and spaced repetition beats re-reading lines.

### CT-025: Repertoire leak check on my games

Compare my imported games with my repertoire. Show where I left my preparation,
where the opponent surprised me, and my results in each line. This shows which
lines actually cost me games, so prep time goes there.

### CT-026: Endgame key positions list

Write the Stage A–C endgame positions from PLAN.md as content: FEN, goal (win
or draw, within N moves) and a one-line idea for each. Examples include the
Lucena, Philidor, Vancura, opposition, triangulation, queen vs pawn, rook vs
pawns, and bishop and knight mate. A small set of theory positions decides a
surprising number of club games.

### CT-027: Play out endgames against the tablebase

From a key position, I play and the opponent answers with tablebase-perfect
moves (7 or fewer pieces). I win if I reach the goal within the move limit.
Knowing a position isn't the same as winning it against the best defense, and
this tests the second.

### CT-028: Endgame drills on spaced repetition

Put each endgame position on an FSRS schedule so it comes back for another
play-out before I forget the technique. Endgame technique fades quickly
without review.

### CT-029: Lesson format and validator

Define lessons as YAML in `content/lessons/`. Step types:

- explain: board, arrows and text
- find-the-move: with feedback for common wrong moves
- multiple choice
- play-out: play from a position to reach a goal

Add a script that checks every FEN is valid and every move is legal, using
python-chess. Lessons stored as files are free and versioned in git, and the
validator makes AI-drafted lessons safe to use.

### CT-030: Lesson player

Build the page that plays a lesson step by step and records completion. It
renders all four step types from CT-029 using the shared board component.

### CT-031: Gap check for pre-1400 basics

Write a diagnostic of about 20 positions on the basics: basic mates, rule of
the square, opposition, quick forks/pins/skewers, back-rank awareness and
common traps. Anything I miss goes into the mistake bank. This finds holes in
my foundation without making me sit through beginner content.

### CT-032: Pawn-structure example miner

Write a pipeline script that scans a sample of Lichess games between
1800–2400 players and finds positions with a given structure: isolated queen's
pawn, hanging pawns, Carlsbad and others. Save the best examples for lessons.
Real examples come from the free data instead of being hand-picked.

### CT-033: Stage A lessons (1400–1600)

Write the Stage A lessons from PLAN.md. That's the blunder-check habit, the
middlegame basics (outposts, weak squares, open files, when to trade) and the
Stage A endgames. Draft them in Claude Code sessions and run the validator.
This is where my games are lost today, so it comes first.

### CT-034: Stage B lessons (1600–1800)

Write the Stage B lessons: calculation method, the pawn structures from my own
repertoire, prophylaxis, and the Stage B endgames. Tie the structure lessons to
the openings I actually play.

### CT-035: Stage C lessons (1800–2000)

Write the Stage C lessons: static vs dynamic advantages, turning one advantage
into another, defending worse positions, and the Stage C endgames. Leave this
until Stage B feels solid, since my own games will show what Stage C needs
most.

### CT-036: Model games: guess the move

Step through over-the-board games from Lichess broadcasts in my openings. I
guess each move for my side and score my guesses against what was played and
Stockfish's choice. Broadcasts are CC BY-SA 4.0, so credit the source on the
page. Model games in my own openings show the plans that the move lists in my
repertoire leave out.

### CT-037: Today page

Build the home page that assembles the day's training:

- due FSRS cards (mistakes, openings, endgames)
- puzzles at my rating
- one game to review
- one lesson

Weight the mix by the weakness report. One page that says what to do now is
what turns the features into a habit.

### CT-038: Progress dashboard

Chart my Chess.com rapid rating from imported rated games, my puzzle rating,
and my mistakes per game over time. Seeing whether the training works keeps it honest
and shows when to change the routine.

### CT-039: Review: label badges on the board, accuracy by phase, played-like rating

Show each move's label as a badge on the square it moved to, as Chess.com
does, and each side's accuracy in the opening, middlegame and endgame, split
the way Lichess splits a game. Estimate the rating each side's play looks like
from a straight line through accuracy and rating in my reviewed, rated rapid
Chess.com games; Chess.com doesn't publish its own method. These show at a
glance where a game went wrong and how far below my level I played.

### CT-040: Explain move grades and walk through Stockfish's lines

Start reviews at a move worth revisiting and explain its grade from the
mover's side. Compare the move played with Stockfish's choice and step through
both continuations on the board. Let me play a variation from any review
position, including a line preview, and return to the same graded move.
