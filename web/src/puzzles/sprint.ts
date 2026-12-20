import type {
  PuzzleSprint,
  SprintBestScore,
  SprintResult,
  SprintSeconds,
} from '../api.ts'

// The sprint, another part of the Puzzles page.
export const SPRINT_PATH = '#/puzzles/sprint'

export const SPRINT_LENGTHS: SprintSeconds[] = [180, 300]
export const DEFAULT_SPRINT_LENGTH: SprintSeconds = 180

// A miss takes this off the clock, so guessing fast doesn't pay.
export const MISS_PENALTY_MS = 10_000

// Shorter pauses than the other trainers, since they come out of my time.
// They're still long enough to see the opponent's move.
export const SPRINT_FIRST_MOVE_DELAY_MS = 300
export const SPRINT_REPLY_DELAY_MS = 200

// Such as "3 minutes".
export function sprintLengthLabel(seconds: SprintSeconds): string {
  return `${seconds / 60} minutes`
}

// What's left on the clock: the countdown, less the time my misses cost.
export function timeLeft(countdownMs: number, misses: number): number {
  return countdownMs - misses * MISS_PENALTY_MS
}

// When the clock reaches zero, as a performance.now() time. Each miss brings
// it closer.
export function clockDeadline(
  startedAt: number,
  seconds: SprintSeconds,
  misses: number,
): number {
  return startedAt + timeLeft(seconds * 1000, misses)
}

// Such as "21 solved · 3 missed".
export function scoreText(sprint: Pick<PuzzleSprint, 'solved' | 'missed'>): string {
  return `${sprint.solved} solved · ${sprint.missed} missed`
}

export function bestFor(
  best: SprintBestScore[],
  seconds: SprintSeconds,
): number | null {
  return best.find((score) => score.seconds === seconds)?.solved ?? null
}

// How a finished sprint compares with my best at the same clock time.
export function bestComparison(result: SprintResult): string {
  const { sprint, previous_best: previous } = result
  if (previous === null) return `Your first ${sprint.seconds / 60}-minute sprint.`
  if (sprint.solved > previous) return `A new best! It was ${previous}.`
  if (sprint.solved === previous) return 'That ties your best.'
  return `Your best at ${sprintLengthLabel(sprint.seconds)} is ${previous}.`
}

// The puzzle to show first after a sprint: the first one I missed, since
// that's the one worth a look. Null when there are none.
export function firstToReview(result: SprintResult): number | null {
  if (result.puzzles.length === 0) return null
  const missed = result.puzzles.findIndex((puzzle) => !puzzle.solved)
  return missed === -1 ? 0 : missed
}

// Such as "24 in 3 minutes · 31 in 5 minutes".
export function bestText(best: SprintBestScore[]): string {
  if (best.length === 0) return 'none yet'
  return best
    .map((score) => `${score.solved} in ${sprintLengthLabel(score.seconds)}`)
    .join(' · ')
}
