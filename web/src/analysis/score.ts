import { Chess } from 'chess.js'
import type { Score } from '../api.ts'

// Lichess's curve: win% = 50 + 50·(2/(1+e^(−0.00368208·cp)) − 1), which
// simplifies to 1/(1+e^(−0.00368208·cp)) as a fraction. Game review uses the
// same curve, so the bar and the review agree.
export function whiteWinChance(score: Score): number {
  if (score.mate !== null) return score.mate > 0 ? 1 : 0
  return 1 / (1 + Math.exp(-0.00368208 * (score.centipawns ?? 0)))
}

// "+0.34" or "−1.20" in pawns, and "#3" or "#−3" for a mate in that many moves.
export function formatScore(score: Score): string {
  if (score.mate !== null) {
    return score.mate > 0 ? `#${score.mate}` : `#−${-score.mate}`
  }
  const pawns = (score.centipawns ?? 0) / 100
  if (pawns > 0) return `+${pawns.toFixed(2)}`
  if (pawns < 0) return `−${(-pawns).toFixed(2)}`
  return '0.00'
}

// A short score for the narrow evaluation bar, such as "1.2" or "#3". It has
// no sign, since it sits at the end of the side that's ahead. From 10 pawns
// up it drops the decimal, so it still fits.
export function barLabel(score: Score): string {
  if (score.mate !== null) return `#${Math.abs(score.mate)}`
  const pawns = Math.abs(score.centipawns ?? 0) / 100
  return pawns.toFixed(pawns < 10 ? 1 : 0)
}

// What the evaluation bar shows. `barLabel` is the shorter text written on it.
export type Evaluation = { whiteChance: number; label: string; barLabel: string }

function fixedEvaluation(whiteChance: number, label: string): Evaluation {
  return { whiteChance, label, barLabel: label }
}

export const UNKNOWN_EVALUATION = fixedEvaluation(0.5, '…')

export function scoreEvaluation(score: Score): Evaluation {
  return {
    whiteChance: whiteWinChance(score),
    label: formatScore(score),
    barLabel: barLabel(score),
  }
}

// The result where the game is over, or null where it goes on.
export function resultEvaluation(fen: string): Evaluation | null {
  const chess = new Chess(fen)
  if (chess.isCheckmate()) {
    return chess.turn() === 'w' ? fixedEvaluation(0, '0-1') : fixedEvaluation(1, '1-0')
  }
  if (
    chess.isStalemate() ||
    chess.isInsufficientMaterial() ||
    chess.isDrawByFiftyMoves()
  ) {
    return fixedEvaluation(0.5, '½-½')
  }
  return null
}
