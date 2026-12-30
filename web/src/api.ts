export type Health = { status: 'ok' }

export type TimeClass = 'rapid' | 'blitz' | 'bullet' | 'daily'

export type Rating = {
  time_class: TimeClass
  rating: number
  rating_deviation: number | null
  best_rating: number | null
  best_rating_at: number | null
  wins: number
  losses: number
  draws: number
}

export type ChesscomAccount = {
  username: string
  name: string | null
  avatar_url: string | null
  country_code: string | null
  joined_at: number
  puzzle_rating_highest: number | null
  puzzle_rating_lowest: number | null
  fetched_at: number
  ratings: Rating[]
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(path, init)
  if (!response.ok) {
    throw new Error(await errorMessage(response))
  }
  // 204 No Content has no body to read.
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

// FastAPI puts its error message in "detail". Fall back to the status code.
async function errorMessage(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json()
    if (
      typeof body === 'object' &&
      body !== null &&
      'detail' in body &&
      typeof body.detail === 'string'
    ) {
      return body.detail
    }
  } catch {
    // The body wasn't JSON, such as the dev server's reply when FastAPI is down.
  }
  return `Request failed: HTTP ${response.status}`
}

export function fetchHealth(): Promise<Health> {
  return request('/api/health')
}

export function fetchChesscomAccount(): Promise<ChesscomAccount | null> {
  return request('/api/chesscom/account')
}

export function connectChesscom(username: string): Promise<ChesscomAccount> {
  return request('/api/chesscom/account', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ username }),
  })
}

export type Month = { year: number; month: number }

export type MonthImport = Month & { games_added: number; games_in_month: number }

export type GameSummary = {
  total: number
  by_time_class: Partial<Record<TimeClass, number>>
  newest_end_time: number | null
  last_synced_at: number | null
}

export type SyncProgress = { done: number; total: number }

export function fetchGameSummary(): Promise<GameSummary> {
  return request('/api/chesscom/games/summary')
}

export function fetchPendingMonths(): Promise<Month[]> {
  return request('/api/chesscom/games/pending-months')
}

export function importMonth({ year, month }: Month): Promise<MonthImport> {
  return request(`/api/chesscom/games/${year}/${month}`, { method: 'POST' })
}

// Imports one month per request, newest first, and waits for each before the
// next, so Chess.com sees one request at a time. Returns how many games are new.
// Each month is saved as it arrives, so a stopped sync resumes where it left off.
export async function syncGames(
  onProgress: (progress: SyncProgress) => void,
): Promise<number> {
  const months = await fetchPendingMonths()
  let added = 0
  for (const [index, month] of months.entries()) {
    onProgress({ done: index, total: months.length })
    added += (await importMonth(month)).games_added
  }
  onProgress({ done: months.length, total: months.length })
  return added
}

export type PgnMove = {
  // The index in PgnGame.moves of the move this one follows. Null for a first
  // move. A parent always comes before its children.
  parent: number | null
  uci: string
  san: string
}

export type PgnGame = { start_fen: string; moves: PgnMove[] }

export function parsePgn(pgn: string): Promise<PgnGame> {
  return request('/api/analysis/pgn', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ pgn }),
  })
}

// Live analysis talks over a WebSocket instead of request(). The messages
// below match server/chess_trainer/analysis/live.py.

// From White's side. Exactly one of the two is set.
export type Score = { centipawns: number | null; mate: number | null }

export type EngineLine = {
  rank: number
  depth: number
  score: Score
  moves: { uci: string; san: string }[]
}

export type AnalysisUpdate = {
  type: 'analysis'
  id: number
  depth: number
  lines: EngineLine[]
  done: boolean
}

export type AnalysisError = { type: 'error'; id: number | null; detail: string }

export type AnalysisRequest =
  | { type: 'analyse'; id: number; fen: string; moves: string[] }
  | { type: 'stop' }

export function liveAnalysisUrl(): string {
  const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
  return `${protocol}//${window.location.host}/api/analysis/live`
}

// Games against Maia or Stockfish. The server keeps the game in progress, so a
// reload picks it up again. The types match server/chess_trainer/play/routes.py.

export type PlayerColor = 'white' | 'black'

export type BotMove = {
  uci: string
  san: string
  // Time left after the move, increment included. Null without a clock.
  clock_ms: number | null
}

export type BotGame = {
  id: number
  engine: string
  engine_rating: number | null
  // Such as "Maia 1500" or "Stockfish".
  opponent: string
  color: PlayerColor
  // Chess.com's format, such as 600 or 900+10. Null for no clock.
  time_control: string | null
  start_fen: string
  fen: string
  moves: BotMove[]
  // Each side's time left now. Null without a clock.
  clocks: { white_ms: number; black_ms: number } | null
  // From my side. All three stay null while the game is in progress.
  result: 'win' | 'loss' | 'draw' | null
  result_reason: string | null
  ended_at: number | null
  started_at: number
  pgn: string
}

export type Opponent = 'maia' | 'stockfish'

export type BotGameSettings = {
  opponent: Opponent
  // Maia's rating. Null for Stockfish, which always plays its best.
  rating: number | null
  color: PlayerColor | 'random'
  time_control: string | null
  // The position to start from. Null for the usual start.
  fen: string | null
}

// A finished game without its moves, for the list of past games.
export type FinishedBotGame = Pick<
  BotGame,
  | 'id'
  | 'engine'
  | 'engine_rating'
  | 'opponent'
  | 'color'
  | 'time_control'
  | 'started_at'
> & {
  ended_at: number
  result: NonNullable<BotGame['result']>
  result_reason: string
  // True when the game started from a set position.
  from_position: boolean
}

// The newest 50 finished games first.
export function fetchFinishedBotGames(): Promise<FinishedBotGame[]> {
  return request('/api/play/games')
}

// My level on Maia's scale, from my newest timed games against it.
export type MaiaLevel = {
  rating: number
  // My real level is usually within this many points.
  uncertainty: number
  games: number
  // Maia settings the form offers, for an even game and for training.
  even_rating: number
  training_rating: number
}

export function fetchMaiaLevel(): Promise<MaiaLevel> {
  return request('/api/play/maia-level')
}

export function fetchCurrentBotGame(): Promise<BotGame | null> {
  return request('/api/play/games/current')
}

export function startBotGame(settings: BotGameSettings): Promise<BotGame> {
  return request('/api/play/games', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(settings),
  })
}

// Sends my move and returns the game after the engine's reply.
export function playBotMove(
  id: number,
  uci: string,
  clockMs: number | null,
): Promise<BotGame> {
  return request(`/api/play/games/${id}/moves`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ uci, clock_ms: clockMs }),
  })
}

export function endBotGame(
  id: number,
  reason: 'resigned' | 'timeout',
): Promise<BotGame> {
  return request(`/api/play/games/${id}/end`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reason }),
  })
}

// Only before my first move. The game is deleted, not scored.
export function abortBotGame(id: number): Promise<void> {
  return request(`/api/play/games/${id}`, { method: 'DELETE' })
}

// Game review. The server's worker reviews queued games one at a time, and the
// page polls a review until it's done. The types match
// server/chess_trainer/review/routes.py.

export type GameSource = 'chesscom' | 'bot'

// Chess.com's time classes, plus maia for games from the Play page.
export type GameKind = TimeClass | 'maia' | 'all'

// Chess.com's labels for moves, worked out on the server.
export type Label =
  | 'brilliant'
  | 'great'
  | 'best'
  | 'excellent'
  | 'good'
  | 'book'
  | 'inaccuracy'
  | 'mistake'
  | 'miss'
  | 'blunder'

export type GameInfo = {
  source: GameSource
  game_id: string
  kind: string
  ended_at: number
  time_control: string | null
  // Mine, and the result from my side.
  color: PlayerColor
  result: 'win' | 'loss' | 'draw'
  result_reason: string
  my_rating: number | null
  opponent: string
  opponent_rating: number | null
}

export type ListedGame = GameInfo & {
  review_status: 'pending' | 'done' | 'failed' | null
  // Null until I ask for Stockfish's verdict after thinking first.
  my_accuracy: number | null
  revealed: boolean
}

export type ReviewedPosition = {
  ply: number
  // From White's side. Null where the game is over, as after checkmate.
  score: Score | null
  white_win_percent: number
  best_line: { uci: string; san: string }[]
}

export type ReviewedMove = {
  // The position the move leads to. The first move leads to ply 1.
  ply: number
  label: Label
  // Set when the move allowed a forced mate or gave one up.
  mate: 'allowed' | 'missed' | null
  // How far the mover's win percent fell, out of 100. Negative when it rose.
  win_percent_drop: number
}

export type ReviewStatus = 'waiting' | 'reviewing' | 'done' | 'failed'

export type Review = {
  status: ReviewStatus
  error: string | null
  reviews_ahead: number
  nodes: number
  // False for reviews from before great and brilliant moves were found.
  has_runner_ups: boolean
  position_count: number
  // Only the positions scored so far.
  positions: ReviewedPosition[]
  moves: ReviewedMove[]
  my_accuracy: number | null
  opponent_accuracy: number | null
  // Each phase the game reached, in order. Empty until every position has a
  // score.
  phases: PhaseAccuracy[]
  // Null until the review is done.
  played_like: PlayedLike | null
  // My costliest mistakes, misses and blunders, as plies in game order.
  key_moments: number[]
}

export type Phase = 'opening' | 'middlegame' | 'endgame'

export type PhaseAccuracy = {
  phase: Phase
  // Null when that side made no move in this phase.
  my_accuracy: number | null
  opponent_accuracy: number | null
}

export type RatingEstimate = {
  rating: number
  // Most players who play this accurately are rated in this range.
  low: number
  high: number
  // The estimate reads past the ratings my games cover, so it stops there.
  above_range: boolean
  below_range: boolean
}

// The Chess.com rapid rating each side's play looks like, our own estimate
// from accuracy.
export type PlayedLike = {
  // Both null until enough games are reviewed.
  me: RatingEstimate | null
  opponent: RatingEstimate | null
  // My reviewed, rated rapid Chess.com games behind the estimate.
  games: number
  games_needed: number
}

// My think-first note at one moment, next to Stockfish's grade.
export type RevealedNote = {
  // The position after my move.
  ply: number
  thinking: string
  move_now: { uci: string; san: string } | null
  // Graded like a game move. Null without a move, or until the review is done.
  move_now_label: Label | null
  // How far it drops my win percent, out of 100.
  move_now_drop: number | null
}

export type GameReview = GameInfo & {
  // Chess.com's own accuracy for me, for games reviewed there.
  chesscom_accuracy: number | null
  start_fen: string
  moves: { uci: string; san: string }[]
  review: Review | null
  // My think-first notes, in game order.
  notes: RevealedNote[]
}

// The newest 50 finished games after `offset`.
export function fetchReviewGames(kind: GameKind, offset: number): Promise<ListedGame[]> {
  const query = new URLSearchParams({ kind, offset: String(offset) })
  return request(`/api/review/games?${query}`)
}

function reviewPath(source: GameSource, gameId: string): string {
  return `/api/review/games/${source}/${encodeURIComponent(gameId)}`
}

export function fetchGameReview(source: GameSource, gameId: string): Promise<GameReview> {
  return request(reviewPath(source, gameId))
}

// Queues a review unless the game has one. A failed review starts over, and so
// does a finished one when `again` is set.
export function requestReview(
  source: GameSource,
  gameId: string,
  again = false,
): Promise<GameReview> {
  const query = again ? '?again=true' : ''
  return request(`${reviewPath(source, gameId)}/review${query}`, { method: 'POST' })
}

// Think-first review: my notes at a game's moments before Stockfish's verdict
// shows. The types match server/chess_trainer/review/think_first_routes.py.

export type ThinkFirstMoment = {
  // The position after my move, as in a review's key moments.
  ply: number
  thinking: string
  // Null until I pick one.
  move_now: { uci: string; san: string } | null
}

// Holds no grades, scores or best moves, so nothing gives the verdict away.
export type ThinkFirst = GameInfo & {
  start_fen: string
  moves: { uci: string; san: string }[]
  // True once I've asked for Stockfish's verdict. My notes are locked then.
  revealed: boolean
  // Null until the review that picks the moments is queued.
  review_status: ReviewStatus | null
  review_error: string | null
  reviews_ahead: number
  positions_scored: number
  position_count: number
  // In game order. Empty until the review is done, and once I've revealed it.
  moments: ThinkFirstMoment[]
}

function thinkFirstPath(source: GameSource, gameId: string): string {
  return `${reviewPath(source, gameId)}/think-first`
}

export function fetchThinkFirst(source: GameSource, gameId: string): Promise<ThinkFirst> {
  return request(thinkFirstPath(source, gameId))
}

// Queues the review that picks the moments, unless the game has one. A failed
// review starts over.
export function startThinkFirst(source: GameSource, gameId: string): Promise<ThinkFirst> {
  return request(thinkFirstPath(source, gameId), { method: 'POST' })
}

// An empty note is removed. `moveNow` is UCI.
export function saveThinkFirstNote(
  source: GameSource,
  gameId: string,
  ply: number,
  thinking: string,
  moveNow: string | null,
): Promise<ThinkFirst> {
  return request(`${thinkFirstPath(source, gameId)}/notes/${ply}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ thinking, move_now: moveNow }),
  })
}

// Shows Stockfish's verdict from now on, and locks my notes.
export function revealThinkFirst(source: GameSource, gameId: string): Promise<ThinkFirst> {
  return request(`${thinkFirstPath(source, gameId)}/reveal`, { method: 'POST' })
}

// The mistake bank: my mistakes from reviewed games, as cards that come back
// on a spaced-repetition schedule. The types match
// server/chess_trainer/mistakes/routes.py.

export type MistakeSummary = {
  // Cards I've answered before that are due today.
  due: number
  // New cards I can still start today.
  new: number
  // New cards that wait for another day.
  new_later: number
  // Every card in the bank.
  total: number
  // When the next card I've answered comes due after today. Null without one.
  next_due: number | null
}

// Holds neither the move I played nor Stockfish's, so nothing gives the
// answer away.
export type MistakeCard = {
  id: number
  game: GameInfo
  // The position after my move in that game, for a link to its review.
  ply: number
  // The position before my move.
  fen: string
  // The side I play.
  color: PlayerColor
  // The opponent's move that led there, as UCI. Null when the game started
  // there.
  opponent_move: string | null
  // True until my first rated answer.
  new: boolean
}

export type GradedMove = {
  move: { uci: string; san: string }
  label: Label
  // How far it drops my win percent, out of 100.
  win_percent_drop: number
}

// What I can rate a right answer. A wrong one always counts as "again".
export type MistakeRating = 'hard' | 'good' | 'easy'

export type MistakeVerdict = {
  right: boolean
  // Graded like a game move. Null when I asked to see the answer.
  answer: GradedMove | null
  // The move I played in the game.
  played: GradedMove
  // Stockfish's line from the position.
  best_line: { uci: string; san: string }[]
  // When the card comes back. Null for a right answer, which waits for my
  // rating.
  due: number | null
  // When each rating would bring the card back. Empty for a wrong answer.
  choices: { rating: MistakeRating; due: number }[]
  summary: MistakeSummary
}

// Also banks any game I've revealed since the last visit.
export function fetchMistakeSummary(): Promise<MistakeSummary> {
  return request('/api/mistakes')
}

// Null once I'm done for the day.
export function fetchNextMistake(): Promise<MistakeCard | null> {
  return request('/api/mistakes/next')
}

// `move` is UCI. Null asks to see the answer, which counts as a wrong one.
export function answerMistake(
  cardId: number,
  move: string | null,
): Promise<MistakeVerdict> {
  return request(`/api/mistakes/cards/${cardId}/answer`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ move }),
  })
}

// Rates the right answer I just gave, which sets when the card comes back.
export function rateMistake(
  cardId: number,
  rating: MistakeRating,
): Promise<{ due: number; summary: MistakeSummary }> {
  return request(`/api/mistakes/cards/${cardId}/rating`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ rating }),
  })
}

// Takes a card out of the bank for good.
export function removeMistake(cardId: number): Promise<MistakeSummary> {
  return request(`/api/mistakes/cards/${cardId}`, { method: 'DELETE' })
}

// The weakness report: where my rated rapid games go wrong. The types match
// server/chess_trainer/weaknesses/report.py.

// How far back the report looks.
export type WeaknessWindow = '3m' | '12m' | 'all'

export type Tally = {
  games: number
  wins: number
  draws: number
  losses: number
  // Points out of 100, with a win as one and a draw as a half. Null without
  // games.
  score: number | null
}

export type OpeningGroup = Tally & {
  // The color I played.
  color: PlayerColor
  // Such as "Italian Game".
  family: string
  // How many points it cost me against my average with that color. Negative
  // for an opening I do better in.
  points_lost: number
  // Its lines with enough games, most played first, under their full names.
  variations: (Tally & { name: string })[]
}

// My moves, and how many of them were mistakes, misses or blunders.
export type MoveCount = { moves: number; mistakes: number }

export type WeaknessReport = {
  window: WeaknessWindow
  // Where the window starts. Null for all time.
  since: number | null
  // My rated rapid games in the window.
  games: number
  // Games of mine the server hasn't read yet, which the report leaves out.
  missing_games: number
  openings: {
    // My results with each color, over every game in the window.
    white: Tally
    black: Tally
    // The costliest first.
    groups: OpeningGroup[]
    // Games in openings too rare to list.
    other_games: number
  }
  time_trouble: {
    // Games where my clock fell under a tenth of its starting time.
    low: Tally
    // Games where it never did.
    rest: Tally
    lost_on_time: number
  }
  // What Stockfish found in the reviewed games whose verdict I've seen.
  reviewed: {
    games: number
    // Each phase I made a move in, in game order.
    phases: (MoveCount & { phase: Phase })[]
    // My moves with under a tenth of the clock left, and with more.
    low_clock: MoveCount
    enough_clock: MoveCount
    // All my mistakes, and those where the reply wins material at once.
    mistakes: number
    hung: number
  }
}

// Reads the next batch of games the report hasn't seen, and says how many
// are done. Call it until `done` reaches `total`.
export function readGameFacts(): Promise<SyncProgress> {
  return request('/api/weaknesses/facts', { method: 'POST' })
}

export function fetchWeaknessReport(window: WeaknessWindow): Promise<WeaknessReport> {
  return request(`/api/weaknesses?window=${window}`)
}

// My opening repertoire: three PGNs with side variations. Each change names
// a line by its moves from the start, as UCI. The types match
// server/chess_trainer/repertoire/routes.py.

export type RepertoireName = 'white' | 'black-e4' | 'black-other'

// Its moves have the shape of a parsed PGN, so treeFromPgn builds its tree.
export type Repertoire = PgnGame & {
  name: RepertoireName
  // The color I play.
  color: PlayerColor
  // The whole repertoire as PGN, for export.
  pgn: string
  // Null for a repertoire I never changed.
  updated_at: number | null
}

export type RepertoireImport = {
  repertoire: Repertoire
  // Games in the PGN that have moves. A Lichess study has one per chapter.
  chapters: number
  // Moves that weren't in the repertoire before.
  added: number
  // Chapters left out: one with an error in it, or one that starts from
  // another position.
  unreadable: number
  other_start: number
  // Lines left out because their first move belongs in another repertoire.
  wrong_first_move: number
}

function repertoirePost<T>(name: RepertoireName, path: string, body: object): Promise<T> {
  return request(`/api/repertoires/${name}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

export function fetchRepertoire(name: RepertoireName): Promise<Repertoire> {
  return request(`/api/repertoires/${name}`)
}

// Moves that are already there are followed, not added twice.
export function addRepertoireLine(
  name: RepertoireName,
  moves: string[],
): Promise<Repertoire> {
  return repertoirePost(name, '/lines', { moves })
}

// Removes the line's last move and everything after it.
export function deleteRepertoireLine(
  name: RepertoireName,
  moves: string[],
): Promise<Repertoire> {
  return repertoirePost(name, '/lines/delete', { moves })
}

// Makes the line the first choice at each of its moves.
export function promoteRepertoireLine(
  name: RepertoireName,
  moves: string[],
): Promise<Repertoire> {
  return repertoirePost(name, '/lines/promote', { moves })
}

// Merges every game of a PGN into the repertoire. It only adds lines.
export function importRepertoirePgn(
  name: RepertoireName,
  pgn: string,
): Promise<RepertoireImport> {
  return repertoirePost(name, '/import', { pgn })
}

// What players around my level play in a position. The types match
// server/chess_trainer/repertoire/explorer_routes.py.

// Games by result: White's wins, draws and Black's wins.
export type GameResults = { white: number; draws: number; black: number }

export type PlayedMove = GameResults & { uci: string; san: string }

export type PlayedMoves = GameResults & {
  // Most played first. Lichess leaves out the rarest.
  moves: PlayedMove[]
  // When Lichess sent these numbers.
  fetched_at: number
}

export function fetchPlayedMoves(fen: string): Promise<PlayedMoves> {
  return request(`/api/explorer/moves?${new URLSearchParams({ fen })}`)
}

// Stockfish's score for each of those moves, keyed by UCI. The first time
// takes a second or two.
export function fetchMoveScores(
  fen: string,
): Promise<{ scores: Record<string, Score> }> {
  return request(`/api/explorer/scores?${new URLSearchParams({ fen })}`)
}

// Rated puzzles. The server checks each move and keeps my rating. The types
// match server/chess_trainer/puzzles/routes.py.

// The trainer an attempt came from. Only rated puzzles change my rating.
export type PuzzleMode = 'rated' | 'themes' | 'calculation'

export type PuzzleRating = {
  rating: number
  deviation: number
  // Puzzles it comes from.
  attempts: number
  // True while the rating is still a rough guess.
  provisional: boolean
}

export type PuzzleToSolve = {
  id: string
  // The position before the opponent's first move.
  fen: string
  // The opponent's move, which the page plays before I start.
  first_move: { uci: string; san: string }
  // The side I play.
  color: PlayerColor
  // How many moves of mine the solution has.
  moves_to_find: number
}

export type PuzzleVerdict = {
  status: 'correct' | 'solved' | 'failed'
  // The opponent's answer to a correct move. Null otherwise.
  reply: { uci: string; san: string } | null
  // The rest are set once the puzzle ends. The solution starts after the
  // opponent's first move.
  solution: { uci: string; san: string }[] | null
  puzzle: { rating: number; themes: string[]; game_url: string } | null
  // `rated` is false for a puzzle I'd tried before.
  rating: { before: number; after: number; rated: boolean } | null
}

// Where a calculated line went wrong.
export type LineMistake = {
  // Its place in my line, counted from 0.
  ply: number
  // "move" is one of my moves, "defense" a reply I expected.
  kind: 'move' | 'defense'
  // What to play there instead. Null when no move there saves the line.
  better: { uci: string; san: string } | null
}

export type PuzzleLineVerdict = PuzzleVerdict & {
  status: 'solved' | 'failed'
  mistake: LineMistake | null
  // Where my line left Lichess's with a reply that defends as well. Stockfish
  // judged the rest. Null if it never did.
  left_solution_at: number | null
}

export function fetchPuzzleRating(): Promise<PuzzleRating> {
  return request('/api/puzzles/rating')
}

// A random puzzle near my rating that I haven't tried. With themes, one that
// has at least one of them.
export function fetchNextPuzzle(themes: string[] = []): Promise<PuzzleToSolve> {
  const query = new URLSearchParams(themes.map((theme) => ['themes', theme]))
  const queryText = themes.length > 0 ? `?${query}` : ''
  return request(`/api/puzzles/next${queryText}`)
}

// Sends every move I've played in the puzzle so far. Practice, such as themed
// puzzles, leaves my rating alone.
export function playPuzzleMoves(
  id: string,
  moves: string[],
  milliseconds: number,
  mode: 'rated' | 'themes',
): Promise<PuzzleVerdict> {
  return request(`/api/puzzles/${encodeURIComponent(id)}/moves`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ moves, milliseconds, mode }),
  })
}

// Sends the whole line I calculated, both sides' moves, for calculation mode.
// It's practice, so my rating stays as it is.
export function checkPuzzleLine(
  id: string,
  moves: string[],
  milliseconds: number,
): Promise<PuzzleLineVerdict> {
  return request(`/api/puzzles/${encodeURIComponent(id)}/line`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ moves, milliseconds }),
  })
}

// Shows the solution. It counts as a miss.
export function giveUpPuzzle(
  id: string,
  milliseconds: number,
  mode: PuzzleMode,
): Promise<PuzzleVerdict> {
  return request(`/api/puzzles/${encodeURIComponent(id)}/give-up`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ milliseconds, mode }),
  })
}

// Repetition sets: a fixed set of puzzles, solved again in faster cycles.
// The types match server/chess_trainer/puzzles/sets.py.

export type PuzzleSetCycle = {
  // Counts from 1.
  number: number
  started_at: number
  // Null until no puzzle in the set is left to try.
  finished_at: number | null
  attempted: number
  solved: number
  // Time spent on this cycle's puzzles, added up.
  milliseconds: number
  // A share of the previous cycle's time. Null for the first cycle.
  target_milliseconds: number | null
}

export type PuzzleSet = {
  id: number
  created_at: number
  size: number
  // The puzzle ratings it was built from.
  low_rating: number
  high_rating: number
  // Oldest first. The last is the current one.
  cycles: PuzzleSetCycle[]
  // The next cycle's target, once the current one is finished.
  next_target_milliseconds: number | null
}

// The newest set, or null before I've built one.
export function fetchCurrentPuzzleSet(): Promise<PuzzleSet | null> {
  return request('/api/puzzle-sets/current')
}

// Builds a set a little below my rating and starts its first cycle.
export function buildPuzzleSet(size: number): Promise<PuzzleSet> {
  return request('/api/puzzle-sets', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ size }),
  })
}

export function startNextCycle(setId: number): Promise<PuzzleSet> {
  return request(`/api/puzzle-sets/${setId}/cycles`, { method: 'POST' })
}

// A puzzle of the current cycle I haven't tried yet. Null once it's finished.
export function fetchNextSetPuzzle(setId: number): Promise<PuzzleToSolve | null> {
  return request(`/api/puzzle-sets/${setId}/next`)
}

export function playSetPuzzleMoves(
  setId: number,
  puzzleId: string,
  moves: string[],
  milliseconds: number,
): Promise<PuzzleVerdict> {
  const path = `/api/puzzle-sets/${setId}/puzzles/${encodeURIComponent(puzzleId)}`
  return request(`${path}/moves`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ moves, milliseconds }),
  })
}

export function giveUpSetPuzzle(
  setId: number,
  puzzleId: string,
  milliseconds: number,
): Promise<PuzzleVerdict> {
  const path = `/api/puzzle-sets/${setId}/puzzles/${encodeURIComponent(puzzleId)}`
  return request(`${path}/give-up`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ milliseconds }),
  })
}

// Timed sprints: short puzzles against the clock, each a little harder. The
// page keeps the clock. The types match
// server/chess_trainer/puzzles/sprints.py and sprint_routes.py.

// The clock's starting time: three or five minutes.
export type SprintSeconds = 180 | 300

export type PuzzleSprint = {
  id: number
  started_at: number
  seconds: SprintSeconds
  // My puzzle rating at the start. The puzzles climb from below it.
  rating: number
  // Null until the clock runs out.
  finished_at: number | null
  solved: number
  missed: number
  // The highest rated puzzle I solved. Null before the first.
  top_rating: number | null
}

export type SprintBestScore = { seconds: SprintSeconds; solved: number }

export type SprintHistory = {
  // One for each clock time I've finished a sprint at.
  best: SprintBestScore[]
  // Newest first.
  recent: PuzzleSprint[]
}

// A puzzle I finished in a sprint, with its solution to step through.
export type SprintPuzzle = {
  puzzle: PuzzleToSolve
  rating: number
  solved: boolean
  milliseconds: number
  // Starts after the opponent's first move.
  solution: { uci: string; san: string }[]
}

export type SprintResult = {
  sprint: PuzzleSprint
  // The most I'd solved at this clock time before this sprint. Null for my
  // first.
  previous_best: number | null
  // In the order I met them.
  puzzles: SprintPuzzle[]
}

export function fetchSprintHistory(): Promise<SprintHistory> {
  return request('/api/puzzle-sprints')
}

export function startSprint(seconds: SprintSeconds): Promise<PuzzleSprint> {
  return request('/api/puzzle-sprints', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ seconds }),
  })
}

// A new short puzzle, a step harder for each one I've finished.
export function fetchNextSprintPuzzle(sprintId: number): Promise<PuzzleToSolve> {
  return request(`/api/puzzle-sprints/${sprintId}/next`)
}

export function playSprintPuzzleMoves(
  sprintId: number,
  puzzleId: string,
  moves: string[],
  milliseconds: number,
): Promise<PuzzleVerdict> {
  const path = `/api/puzzle-sprints/${sprintId}/puzzles/${encodeURIComponent(puzzleId)}`
  return request(`${path}/moves`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ moves, milliseconds }),
  })
}

// Ends the sprint once the clock runs out. Ending it again gives the same
// result.
export function finishSprint(sprintId: number): Promise<SprintResult> {
  return request(`/api/puzzle-sprints/${sprintId}/finish`, { method: 'POST' })
}
