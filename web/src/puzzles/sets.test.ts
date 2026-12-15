import { describe, expect, it } from 'vitest'
import type { PuzzleSet, PuzzleSetCycle } from '../api.ts'
import {
  currentCycle,
  cycleProgress,
  isCycleOpen,
  solvedText,
  targetResult,
} from './sets.ts'

const FIRST_CYCLE: PuzzleSetCycle = {
  number: 1,
  started_at: 1_765_000_000,
  finished_at: 1_765_100_000,
  attempted: 100,
  solved: 92,
  milliseconds: 3_960_000,
  target_milliseconds: null,
}

const SECOND_CYCLE: PuzzleSetCycle = {
  number: 2,
  started_at: 1_765_200_000,
  finished_at: null,
  attempted: 41,
  solved: 40,
  milliseconds: 860_000,
  target_milliseconds: 1_980_000,
}

const SET: PuzzleSet = {
  id: 1,
  created_at: 1_765_000_000,
  size: 100,
  low_rating: 1629,
  high_rating: 1929,
  cycles: [FIRST_CYCLE, SECOND_CYCLE],
  next_target_milliseconds: null,
}

describe('currentCycle', () => {
  it('is the last cycle', () => {
    expect(currentCycle(SET)).toBe(SECOND_CYCLE)
    expect(isCycleOpen(SET)).toBe(true)
  })

  it('is closed once its finish time is set', () => {
    const finished = { ...SECOND_CYCLE, finished_at: 1_765_300_000 }

    expect(isCycleOpen({ ...SET, cycles: [FIRST_CYCLE, finished] })).toBe(false)
  })
})

describe('cycleProgress', () => {
  it('shows the time so far in the first cycle', () => {
    expect(cycleProgress(SET, { ...FIRST_CYCLE, attempted: 7 })).toBe(
      'Cycle 1 · 7 of 100 done · 1:06:00 so far',
    )
  })

  it('shows the time against the target after that', () => {
    expect(cycleProgress(SET, SECOND_CYCLE)).toBe(
      'Cycle 2 · 41 of 100 done · 14:20 of 33:00',
    )
  })
})

describe('solvedText', () => {
  it('rounds the share solved', () => {
    expect(solvedText({ ...SECOND_CYCLE, attempted: 3, solved: 2 })).toBe(
      '2 of 3 (67%)',
    )
  })

  it('says so before any puzzle is tried', () => {
    expect(solvedText({ ...SECOND_CYCLE, attempted: 0, solved: 0 })).toBe(
      'None tried',
    )
  })
})

describe('targetResult', () => {
  it('has none for the first cycle', () => {
    expect(targetResult(FIRST_CYCLE)).toBeNull()
  })

  it('says how far under or over the target a cycle came', () => {
    expect(targetResult({ ...SECOND_CYCLE, milliseconds: 1_850_000 })).toBe(
      '2:10 under',
    )
    expect(targetResult({ ...SECOND_CYCLE, milliseconds: 2_045_000 })).toBe(
      '1:05 over',
    )
    expect(targetResult({ ...SECOND_CYCLE, milliseconds: 1_980_000 })).toBe(
      '0:00 under',
    )
  })
})
