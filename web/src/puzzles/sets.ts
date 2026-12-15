import type { PuzzleSet, PuzzleSetCycle } from '../api.ts'
import { formatDate, formatDuration } from '../format.ts'

export const SETS_PATH = '#/puzzles/sets'

export const SET_SIZES = [50, 100, 200]
export const DEFAULT_SET_SIZE = 100

// The cycle being solved, or the last one finished.
export function currentCycle(set: PuzzleSet): PuzzleSetCycle | null {
  return set.cycles.at(-1) ?? null
}

export function isCycleOpen(set: PuzzleSet): boolean {
  const cycle = currentCycle(set)
  return cycle !== null && cycle.finished_at === null
}

// Such as "100 puzzles rated 1629 to 1929, built Dec 15, 2026".
export function setDescription(set: PuzzleSet): string {
  return (
    `${set.size} puzzles rated ${set.low_rating} to ${set.high_rating},` +
    ` built ${formatDate(set.created_at)}`
  )
}

// Such as "Cycle 2 · 41 of 100 done · 14:20 of 33:00". The first cycle has
// no target, so it shows the time so far.
export function cycleProgress(set: PuzzleSet, cycle: PuzzleSetCycle): string {
  const time = formatDuration(cycle.milliseconds)
  const pace =
    cycle.target_milliseconds === null
      ? `${time} so far`
      : `${time} of ${formatDuration(cycle.target_milliseconds)}`
  return `Cycle ${cycle.number} · ${cycle.attempted} of ${set.size} done · ${pace}`
}

// Such as "92 of 100 (92%)".
export function solvedText(cycle: PuzzleSetCycle): string {
  if (cycle.attempted === 0) return 'None tried'
  const percent = Math.round((100 * cycle.solved) / cycle.attempted)
  return `${cycle.solved} of ${cycle.attempted} (${percent}%)`
}

// How a cycle's time compares with its target, such as "2:10 under".
export function targetResult(cycle: PuzzleSetCycle): string | null {
  if (cycle.target_milliseconds === null) return null
  const over = cycle.milliseconds - cycle.target_milliseconds
  if (over > 0) return `${formatDuration(over)} over`
  return `${formatDuration(-over)} under`
}
