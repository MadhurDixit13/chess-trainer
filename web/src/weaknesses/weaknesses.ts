import type { MoveCount, Phase, WeaknessReport, WeaknessWindow } from '../api.ts'

export const WEAKNESSES_PATH = '#/review/weaknesses'

export const WINDOW_NAMES: Record<WeaknessWindow, string> = {
  '3m': 'Last 3 months',
  '12m': 'Last 12 months',
  all: 'All time',
}

// Fewer moves than this in a phase say too little to call it the worst.
const MIN_PHASE_MOVES = 30

// Such as "43.7%". A dash without games.
export function scoreText(score: number | null): string {
  return score === null ? '–' : `${score.toFixed(1)}%`
}

// Mistakes per 100 of my moves. Null without moves.
export function per100(count: MoveCount): number | null {
  return count.moves === 0 ? null : (100 * count.mistakes) / count.moves
}

export function rateText(count: MoveCount): string {
  const rate = per100(count)
  return rate === null ? '–' : rate.toFixed(1)
}

// A share as a whole percent, such as "11%". A dash when there's no total.
export function shareText(part: number, total: number): string {
  return total === 0 ? '–' : `${Math.round((100 * part) / total)}%`
}

// An opening's points against my average, such as "−7.0" for points lost or
// "+2.5" for points gained.
export function costText(pointsLost: number): string {
  if (pointsLost === 0) return '0.0'
  const sign = pointsLost > 0 ? '−' : '+'
  return `${sign}${Math.abs(pointsLost).toFixed(1)}`
}

// A line's name without its family: "Two Knights Defense" for "Italian Game:
// Two Knights Defense". Games that left the book at the family's own
// position have no line.
export function variationName(family: string, name: string): string {
  if (name === family) return 'No named line'
  return name.startsWith(`${family}: `) ? name.slice(family.length + 2) : name
}

// The phase where I make the most mistakes per move. Null until some phase
// has enough moves to judge.
export function worstPhase(phases: WeaknessReport['reviewed']['phases']): Phase | null {
  let worst: Phase | null = null
  let worstRate = 0
  for (const count of phases) {
    const rate = per100(count)
    if (count.moves < MIN_PHASE_MOVES || rate === null || rate <= worstRate) continue
    worst = count.phase
    worstRate = rate
  }
  return worst
}

export function games(count: number): string {
  return `${count.toLocaleString()} ${count === 1 ? 'game' : 'games'}`
}
