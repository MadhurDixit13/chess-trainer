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

// Games against Maia. The server keeps the game in progress, so a reload
// picks it up again. The types match server/chess_trainer/play/routes.py.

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

export type BotGameSettings = {
  rating: number
  color: PlayerColor | 'random'
  time_control: string | null
}

// A finished game without its moves, for the list of past games.
export type FinishedBotGame = Pick<
  BotGame,
  'id' | 'engine' | 'engine_rating' | 'color' | 'time_control' | 'started_at'
> & {
  ended_at: number
  result: NonNullable<BotGame['result']>
  result_reason: string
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

export function fetchBotGame(id: number): Promise<BotGame> {
  return request(`/api/play/games/${id}`)
}

export function startBotGame(settings: BotGameSettings): Promise<BotGame> {
  return request('/api/play/games', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(settings),
  })
}

// Sends my move and returns the game after Maia's reply.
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
