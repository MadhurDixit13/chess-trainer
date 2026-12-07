import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  connectChesscom,
  fetchChesscomAccount,
  fetchHealth,
  type SyncProgress,
  syncGames,
} from './api.ts'

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status })
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('fetchHealth', () => {
  it('returns the server status', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ status: 'ok' }))
    vi.stubGlobal('fetch', fetchMock)

    await expect(fetchHealth()).resolves.toEqual({ status: 'ok' })
    expect(fetchMock).toHaveBeenCalledWith('/api/health', {})
  })

  it('throws with the status code when the body is not JSON', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(new Response('', { status: 502 })),
    )

    await expect(fetchHealth()).rejects.toThrow('HTTP 502')
  })
})

describe('fetchChesscomAccount', () => {
  it('returns null when no account is connected', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse(null)))

    await expect(fetchChesscomAccount()).resolves.toBeNull()
  })
})

describe('connectChesscom', () => {
  it('sends the username as JSON in a PUT', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValue(jsonResponse({ username: 'example_player' }))
    vi.stubGlobal('fetch', fetchMock)

    await connectChesscom('Example_Player')

    const [path, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(path).toBe('/api/chesscom/account')
    expect(init.method).toBe('PUT')
    expect(JSON.parse(init.body as string)).toEqual({
      username: 'Example_Player',
    })
  })

  it("throws the server's message when the player doesn't exist", async () => {
    vi.stubGlobal(
      'fetch',
      vi
        .fn()
        .mockResolvedValue(
          jsonResponse({ detail: 'No Chess.com player has that username.' }, 404),
        ),
    )

    await expect(connectChesscom('nobody')).rejects.toThrow(
      'No Chess.com player has that username.',
    )
  })
})

describe('syncGames', () => {
  function fakeServer(failOn?: string) {
    const calls: string[] = []
    const fetchMock = vi.fn(async (path: string, init: RequestInit = {}) => {
      calls.push(`${init.method ?? 'GET'} ${path}`)
      if (path.endsWith('/pending-months')) {
        return jsonResponse([
          { year: 2026, month: 12 },
          { year: 2026, month: 11 },
          { year: 2026, month: 10 },
        ])
      }
      if (path === failOn) {
        return jsonResponse({ detail: 'Chess.com answered with HTTP 500.' }, 502)
      }
      return jsonResponse({ games_added: 4, games_in_month: 9 })
    })
    vi.stubGlobal('fetch', fetchMock)
    return calls
  }

  it('imports each month in turn, newest first, and reports progress', async () => {
    const calls = fakeServer()
    const progress: SyncProgress[] = []

    const added = await syncGames((update) => progress.push(update))

    expect(added).toBe(12)
    expect(calls).toEqual([
      'GET /api/chesscom/games/pending-months',
      'POST /api/chesscom/games/2026/12',
      'POST /api/chesscom/games/2026/11',
      'POST /api/chesscom/games/2026/10',
    ])
    expect(progress).toEqual([
      { done: 0, total: 3 },
      { done: 1, total: 3 },
      { done: 2, total: 3 },
      { done: 3, total: 3 },
    ])
  })

  it('stops at the first month that fails', async () => {
    const calls = fakeServer('/api/chesscom/games/2026/11')

    await expect(syncGames(() => {})).rejects.toThrow('HTTP 500')
    expect(calls.at(-1)).toBe('POST /api/chesscom/games/2026/11')
  })
})
