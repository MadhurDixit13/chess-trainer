import type { Move, Square } from 'chess.js'
import type { PuzzleLineVerdict, PuzzleRating, PuzzleVerdict } from '../api.ts'
import type { Arrow, ArrowColor } from '../board/Board.tsx'
import { isSquare, moveLabel } from '../board/rules.ts'

// The theme picker, a part of the Puzzles page.
export const THEMES_PATH = '#/puzzles/themes'

// Calculation mode, another part of the Puzzles page. It uses Lichess's
// longest puzzles.
export const CALCULATION_PATH = '#/puzzles/calculation'
export const CALCULATION_THEMES = ['long', 'veryLong']

// A pause so I can see the opponent's first move before I answer it.
export const FIRST_MOVE_DELAY_MS = 600

export type Position = { fen: string; lastMove?: [Square, Square] }

export function positionAfter(move: Move): Position {
  return { fen: move.after, lastMove: [move.from, move.to] }
}

// Such as 1520, or 1520? while the rating is still a rough guess, as Lichess
// writes it.
export function ratingLabel(rating: PuzzleRating): string {
  return `${rating.rating}${rating.provisional ? '?' : ''}`
}

// How a finished puzzle moved my rating, such as +12 or −8.
export function ratingChange(
  change: NonNullable<PuzzleVerdict['rating']>,
  practice = false,
): string {
  if (practice) return "Practice: your rating doesn't change."
  if (!change.rated) return "Not rated: you'd tried this puzzle before."
  const difference = change.after - change.before
  if (difference === 0) return '±0'
  // A real minus sign, as in the review page's drops.
  return difference > 0 ? `+${difference}` : `−${-difference}`
}

// The themes in a URL such as #/puzzles?themes=fork,pin, each once.
export function parseThemes(param: string | null): string[] {
  if (!param) return []
  const themes = param.split(',').map((theme) => theme.trim())
  return [...new Set(themes.filter((theme) => theme !== ''))]
}

function withThemes(path: string, themes: string[]): string {
  if (themes.length === 0) return path
  return `${path}?themes=${themes.map(encodeURIComponent).join(',')}`
}

// The Puzzles page practicing these themes. With none, it's rated puzzles.
export function puzzlesHash(themes: string[]): string {
  return withThemes('#/puzzles', themes)
}

// The theme picker with these themes already chosen.
export function themesPageHash(themes: string[]): string {
  return withThemes(THEMES_PATH, themes)
}

// A line holds my moves and the replies between them, so it ends on mine.
// It's complete with all my moves, or once the game ends on the way.
export function isLineComplete(
  plies: number,
  movesToFind: number,
  gameOver: boolean,
): boolean {
  return gameOver || plies >= 2 * movesToFind - 1
}

// How many of my moves a line holds. Mine come first, then every other one.
export function myMoveCount(plies: number): number {
  return Math.ceil(plies / 2)
}

// A move of my line, with the position it was played from.
export type LineEntry = { san: string; fenBefore: string }

// What a checked line got right or wrong, such as "You expected 22. b3, but
// 22. Nxe6 defends better."
export function lineVerdictText(verdict: PuzzleLineVerdict, line: LineEntry[]): string {
  const { mistake, left_solution_at: leftAt } = verdict
  const label = (ply: number, san: string) => moveLabel(line[ply].fenBefore, san, true)
  if (verdict.status === 'solved') {
    if (leftAt === null) return 'Solved. Your whole line matches the puzzle.'
    return (
      `Solved. ${label(leftAt, line[leftAt].san)} defends as well as the ` +
      "puzzle's reply, so Stockfish checked the rest of your line."
    )
  }
  if (mistake === null) return 'Not solved. Step through the solution below.'
  const played = label(mistake.ply, line[mistake.ply].san)
  if (mistake.better === null) return `After ${played} the game ends without your win.`
  const better = label(mistake.ply, mistake.better.san)
  if (mistake.kind === 'defense') {
    return `You expected ${played}, but ${better} defends better.`
  }
  if (leftAt !== null && mistake.ply > leftAt) {
    return `${played} lets the win slip. Stockfish plays ${better}.`
  }
  return `The puzzle's move is ${better}, not ${played}.`
}

// The arrow for a move written as UCI, such as e2e4.
export function uciArrow(uci: string, color: ArrowColor): Arrow | null {
  const from = uci.slice(0, 2)
  const to = uci.slice(2, 4)
  if (!isSquare(from) || !isSquare(to)) return null
  return { from, to, color }
}

// Where a checked line went wrong: my move in red, the better one in green.
export function mistakeArrows(verdict: PuzzleLineVerdict, line: string[]): Arrow[] {
  const { mistake } = verdict
  if (mistake === null) return []
  const arrows = [uciArrow(line[mistake.ply], 'red')]
  if (mistake.better) arrows.push(uciArrow(mistake.better.uci, 'green'))
  return arrows.filter((arrow) => arrow !== null)
}
