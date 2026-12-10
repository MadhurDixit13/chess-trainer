import { describe, expect, it } from 'vitest'
import { barLabel, formatScore, whiteWinChance } from './score.ts'

const centipawns = (value: number) => ({ centipawns: value, mate: null })
const mate = (moves: number) => ({ centipawns: null, mate: moves })

describe('whiteWinChance', () => {
  it('is even at 0.00', () => {
    expect(whiteWinChance(centipawns(0))).toBe(0.5)
  })

  it('follows the Lichess curve', () => {
    // 50 + 50·(2/(1+e^(−0.368208)) − 1) = 59.10%
    expect(whiteWinChance(centipawns(100))).toBeCloseTo(0.591, 3)
    expect(whiteWinChance(centipawns(-100))).toBeCloseTo(0.409, 3)
  })

  it('is certain for a mate', () => {
    expect(whiteWinChance(mate(3))).toBe(1)
    expect(whiteWinChance(mate(-2))).toBe(0)
  })
})

describe('formatScore', () => {
  it.each([
    [centipawns(34), '+0.34'],
    [centipawns(-120), '−1.20'],
    [centipawns(0), '0.00'],
    [mate(3), '#3'],
    [mate(-2), '#−2'],
  ])('writes %j as %s', (score, label) => {
    expect(formatScore(score)).toBe(label)
  })
})

describe('barLabel', () => {
  it.each([
    [centipawns(34), '0.3'],
    [centipawns(-120), '1.2'],
    [centipawns(0), '0.0'],
    [centipawns(994), '9.9'],
    [centipawns(1234), '12'],
    [mate(3), '#3'],
    [mate(-2), '#2'],
  ])('writes %j as %s', (score, label) => {
    expect(barLabel(score)).toBe(label)
  })
})
