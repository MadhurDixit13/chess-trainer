import { Chess, DEFAULT_POSITION } from 'chess.js'
import { describe, expect, it } from 'vitest'
import type { BotGame, PlayerColor } from '../api.ts'
import { haveMoved, isMyTurn, resultText, treeFromBotGame } from './game.ts'

// Plays the moves with chess.js, so every FEN and SAN is real.
function botGame(color: PlayerColor, ucis: string[]): BotGame {
  const chess = new Chess()
  const moves = ucis.map((uci) => {
    const move = chess.move(uci)
    return { uci, san: move.san, clock_ms: null }
  })
  return {
    id: 1,
    engine: 'maia3-5m',
    engine_rating: 1500,
    color,
    time_control: null,
    start_fen: DEFAULT_POSITION,
    fen: chess.fen(),
    moves,
    clocks: null,
    result: null,
    result_reason: null,
    started_at: 0,
    ended_at: null,
    pgn: '',
  }
}

describe('treeFromBotGame', () => {
  it('puts each move after the one before', () => {
    const game = botGame('white', ['e2e4', 'e7e5', 'g1f3'])

    const tree = treeFromBotGame(game)

    expect(tree.map((node) => node.move?.san ?? null)).toEqual([
      null,
      'e4',
      'e5',
      'Nf3',
    ])
    expect(tree[3].parentId).toBe(2)
    expect(tree[3].fen).toBe(game.fen)
  })
})

describe('isMyTurn', () => {
  it('follows the side to move', () => {
    expect(isMyTurn(botGame('white', []))).toBe(true)
    expect(isMyTurn(botGame('black', []))).toBe(false)
    expect(isMyTurn(botGame('black', ['e2e4']))).toBe(true)
  })
})

describe('haveMoved', () => {
  it('counts only my own moves', () => {
    expect(haveMoved(botGame('white', []))).toBe(false)
    expect(haveMoved(botGame('white', ['e2e4']))).toBe(true)
    expect(haveMoved(botGame('black', ['e2e4']))).toBe(false)
    expect(haveMoved(botGame('black', ['e2e4', 'e7e5']))).toBe(true)
  })
})

describe('resultText', () => {
  it('is null while the game goes on', () => {
    expect(resultText(botGame('white', []))).toBeNull()
  })

  it.each([
    ['win', 'checkmated', 'You won by checkmate.'],
    ['loss', 'timeout', 'You ran out of time.'],
    ['draw', 'repetition', 'Draw by repetition.'],
    ['loss', 'something new', 'Maia won.'],
  ] as const)('describes %s by %s', (result, reason, text) => {
    const game = { ...botGame('white', []), result, result_reason: reason }
    expect(resultText(game)).toBe(text)
  })
})
