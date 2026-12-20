import { describe, expect, it } from 'vitest'
import type { PuzzleSprint, SprintPuzzle, SprintResult } from '../api.ts'
import {
  bestComparison,
  bestFor,
  bestText,
  clockDeadline,
  firstToReview,
  scoreText,
  sprintLengthLabel,
  timeLeft,
} from './sprint.ts'

const SPRINT: PuzzleSprint = {
  id: 3,
  started_at: 1_766_000_000,
  seconds: 180,
  rating: 1929,
  finished_at: 1_766_000_190,
  solved: 21,
  missed: 3,
  top_rating: 1810,
}

function sprintPuzzle(id: string, solved: boolean): SprintPuzzle {
  return {
    puzzle: {
      id,
      fen: '3r3r/pQNk1ppp/1qnb1n2/1B6/8/8/PPP3PP/3R1R1K w - - 5 19',
      first_move: { uci: 'd1d6', san: 'Rxd6' },
      color: 'black',
      moves_to_find: 2,
    },
    rating: 1400,
    solved,
    milliseconds: 4000,
    solution: [],
  }
}

function result(previousBest: number | null, solved = 21): SprintResult {
  return {
    sprint: { ...SPRINT, solved },
    previous_best: previousBest,
    puzzles: [],
  }
}

describe('timeLeft', () => {
  it('takes ten seconds off for each miss', () => {
    expect(timeLeft(120_000, 0)).toBe(120_000)
    expect(timeLeft(120_000, 3)).toBe(90_000)
  })

  it('can go below zero, which ends the sprint', () => {
    expect(timeLeft(5_000, 1)).toBe(-5_000)
  })
})

describe('clockDeadline', () => {
  it('comes ten seconds sooner for each miss', () => {
    expect(clockDeadline(1_000, 180, 0)).toBe(181_000)
    expect(clockDeadline(1_000, 180, 2)).toBe(161_000)
  })
})

describe('sprint text', () => {
  it('names the clock time in minutes', () => {
    expect(sprintLengthLabel(180)).toBe('3 minutes')
    expect(sprintLengthLabel(300)).toBe('5 minutes')
  })

  it('counts solved and missed puzzles', () => {
    expect(scoreText(SPRINT)).toBe('21 solved · 3 missed')
  })
})

describe('best scores', () => {
  const best = [{ seconds: 180 as const, solved: 24 }]

  it('finds the best at a clock time, or none yet', () => {
    expect(bestFor(best, 180)).toBe(24)
    expect(bestFor(best, 300)).toBeNull()
  })

  it('lists the best at each clock time', () => {
    expect(bestText([...best, { seconds: 300, solved: 31 }])).toBe(
      '24 in 3 minutes · 31 in 5 minutes',
    )
    expect(bestText([])).toBe('none yet')
  })

  it('compares a sprint with the best before it', () => {
    expect(bestComparison(result(null))).toBe('Your first 3-minute sprint.')
    expect(bestComparison(result(18))).toBe('A new best! It was 18.')
    expect(bestComparison(result(21))).toBe('That ties your best.')
    expect(bestComparison(result(24))).toBe('Your best at 3 minutes is 24.')
  })
})

describe('firstToReview', () => {
  it('starts with the first miss', () => {
    const puzzles = [sprintPuzzle('a', true), sprintPuzzle('b', false)]
    expect(firstToReview({ ...result(null), puzzles })).toBe(1)
  })

  it('starts with the first puzzle when none was missed', () => {
    const puzzles = [sprintPuzzle('a', true), sprintPuzzle('b', true)]
    expect(firstToReview({ ...result(null), puzzles })).toBe(0)
  })

  it('has nothing to show when no puzzle was finished', () => {
    expect(firstToReview(result(null))).toBeNull()
  })
})
