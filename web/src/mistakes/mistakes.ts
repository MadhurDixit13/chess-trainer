import type { Square } from 'chess.js'
import type { MistakeRating, MistakeSummary, MistakeVerdict } from '../api.ts'
import type { Arrow } from '../board/Board.tsx'
import { isSquare } from '../board/rules.ts'
import { formatDate } from '../format.ts'
import { uciArrow } from '../puzzles/puzzle.ts'

export const MISTAKES_PATH = '#/review/mistakes'

const DAY_SECONDS = 86_400

export const RATING_NAMES: Record<MistakeRating, string> = {
  hard: 'Hard',
  good: 'Good',
  easy: 'Easy',
}

function cards(count: number): string {
  return count === 1 ? 'card' : 'cards'
}

// The cards that wait for me today, such as "3 due · 10 new". Empty when
// none does.
export function waitingText(summary: MistakeSummary): string {
  const parts: string[] = []
  if (summary.due > 0) parts.push(`${summary.due} due`)
  if (summary.new > 0) parts.push(`${summary.new} new`)
  return parts.join(' · ')
}

// What's ahead once no card is left for today.
export function doneText(summary: MistakeSummary): string {
  const parts = ['That’s every card for today.']
  if (summary.new_later > 0) {
    const verb = summary.new_later === 1 ? 'waits' : 'wait'
    parts.push(
      `${summary.new_later} new ${cards(summary.new_later)} ${verb} for another day.`,
    )
  }
  if (summary.next_due !== null) {
    parts.push(`The next review is due on ${formatDate(summary.next_due)}.`)
  }
  return parts.join(' ')
}

// How long until a card comes back, such as "2 days" or "5 months". The
// schedule works in whole days. Both times are Unix seconds.
export function gapText(due: number, now: number): string {
  const days = Math.max(1, Math.round((due - now) / DAY_SECONDS))
  if (days === 1) return '1 day'
  if (days < 60) return `${days} days`
  if (days < 730) return `${Math.round(days / 30)} months`
  return `${(days / 365).toFixed(1)} years`
}

// Such as "tomorrow" or "in 3 days".
export function comesBackText(due: number, now: number): string {
  const gap = gapText(due, now)
  return gap === '1 day' ? 'tomorrow' : `in ${gap}`
}

// The squares of a move written as UCI, for the board's last-move highlight.
export function uciSquares(uci: string | null): [Square, Square] | undefined {
  if (uci === null) return undefined
  const from = uci.slice(0, 2)
  const to = uci.slice(2, 4)
  return isSquare(from) && isSquare(to) ? [from, to] : undefined
}

// Stockfish's move in green and my move in the game in red. My answer shows
// in blue when it's neither.
export function verdictArrows(verdict: MistakeVerdict): Arrow[] {
  const best = verdict.best_line.at(0)?.uci
  const played = verdict.played.move.uci
  const mine = verdict.answer?.move.uci
  const arrows = [
    best ? uciArrow(best, 'green') : null,
    uciArrow(played, 'red'),
    mine && mine !== best && mine !== played ? uciArrow(mine, 'blue') : null,
  ]
  return arrows.filter((arrow) => arrow !== null)
}
