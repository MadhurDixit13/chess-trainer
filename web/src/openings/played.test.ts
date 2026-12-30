import { describe, expect, it } from 'vitest'
import { gameCount, playedShare, resultShares } from './played.ts'

const RESULTS = { white: 520, draws: 40, black: 440 }

describe('playedShare', () => {
  it('rounds to whole percents', () => {
    expect(playedShare(gameCount(RESULTS), 2000)).toBe('50%')
    expect(playedShare(0, 0)).toBe('0%')
  })

  it('never shows a move that was played as 0%', () => {
    expect(playedShare(1, 5000)).toBe('<1%')
  })
})

describe('resultShares', () => {
  it('are from my side', () => {
    expect(resultShares(RESULTS, 'white')).toEqual({ win: 52, draw: 4, loss: 44 })
    expect(resultShares(RESULTS, 'black')).toEqual({ win: 44, draw: 4, loss: 52 })
  })

  it('add up to 100 when both sides round up', () => {
    expect(resultShares({ white: 101, draws: 0, black: 99 }, 'white')).toEqual({
      win: 51,
      draw: 0,
      loss: 49,
    })
  })

  it('are zero without games', () => {
    expect(resultShares({ white: 0, draws: 0, black: 0 }, 'white')).toEqual({
      win: 0,
      draw: 0,
      loss: 0,
    })
  })
})
