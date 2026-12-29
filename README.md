# chess-trainer

A personal chess trainer that runs locally. It's built to take one player from
1400 to 2000 Chess.com rapid using only free data and open-source engines:

- Imports your Chess.com games and reviews them with Stockfish.
- Turns your own mistakes into spaced-repetition cards.
- Trains with Lichess puzzles, opening drills and endgames played against the
  tablebase.
- Lets you spar against Maia-3, a bot that plays like a human at a chosen
  rating.

Status: early build. It imports a Chess.com account's profile, ratings and
games, loads about a million Lichess puzzles, and has an analysis board with
live Stockfish. Training features come next.
See [PLAN.md](PLAN.md) for the design, [ISSUES.md](ISSUES.md) for the work
list and [AGENTS.md](AGENTS.md) for how to work on the code.

## Run it

You need macOS with Homebrew, [uv](https://docs.astral.sh/uv/) and Node 24.

```bash
brew install stockfish zstd
make install   # server and web dependencies, plus Maia's weights
make puzzles   # the first run downloads about 300 MB from Lichess
make openings  # opening names, under 1 MB from GitHub
cp .env.example .env   # then paste a free Lichess token into it
make lichess   # checks the token, the opening explorer and the tablebase
make dev       # then open http://localhost:5173
```

Enter your Chess.com username under Settings, then import your games.

## Credits

- Puzzles, games and evaluations: [Lichess open database](https://database.lichess.org/) (CC0)
- Opening names: [lichess-org/chess-openings](https://github.com/lichess-org/chess-openings) (CC0)
- Opening statistics and endgame tablebase: [Lichess API](https://lichess.org/api)
- Engine: [Stockfish](https://stockfishchess.org/) (GPL-3)
- Human-like bots: [Maia-3](https://github.com/CSSLab/maia3) (AGPL-3)
- Spaced repetition: [py-fsrs](https://github.com/open-spaced-repetition/py-fsrs) (MIT)
- Board: [Chessground](https://github.com/lichess-org/chessground) (GPL-3),
  with Colin M.L. Burnett's pieces
- Move rules in the browser: [chess.js](https://github.com/jhlywa/chess.js) (BSD-2)

## License

[AGPL-3.0](LICENSE)
