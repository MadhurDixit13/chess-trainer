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
