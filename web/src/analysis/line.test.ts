import { DEFAULT_POSITION } from 'chess.js'
import { describe, expect, it } from 'vitest'
import { advantage, describeMove, replay } from './line.ts'

// Positions and continuations checked with python-chess and Stockfish.
const BEFORE = 'r1bqkbnr/pppp1ppp/8/4p3/2BnP3/5N2/PPPP1PPP/RNBQK2R w KQkq - 4 4'

describe('line previews', () => {
  it('replays both choices and names the reply’s attack', () => {
    const [played, reply] = replay(BEFORE, [{ uci: 'f3e5' }, { uci: 'd8g5' }])
    const [best] = replay(BEFORE, [{ uci: 'f3d4' }])
    expect(played.before).toBe(best.before)
    expect(reply.before).toBe(played.after)
    expect(describeMove(reply)).toContain('attacking the knight on e5')
    expect(describeMove(best)).toBe('White’s knight takes the knight on d4.')
  })

  it('stops at the first illegal move', () => {
    const line = replay(DEFAULT_POSITION, [{ uci: 'f2f3' }, { uci: 'f3f4' }])
    expect(line.map((move) => move.san)).toEqual(['f3'])
  })

  it('recognizes the mating reply', () => {
    const line = replay(DEFAULT_POSITION, [
      { uci: 'f2f3' }, { uci: 'e7e5' }, { uci: 'g2g4' }, { uci: 'd8h4' },
    ])
    expect(describeMove(line[3])).toContain('for checkmate')
  })

  it('explains the score from White’s perspective', () => {
    expect(advantage({ centipawns: 0, mate: null })).toBe('Nearly equal')
    expect(advantage({ centipawns: -65, mate: null })).toBe('Black has the edge')
    expect(advantage({ centipawns: null, mate: -1 })).toBe('Black can force mate in 1')
  })
})
