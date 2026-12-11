import {
  type Evaluation,
  resultEvaluation,
  scoreEvaluation,
  UNKNOWN_EVALUATION,
} from '../analysis/score.ts'
import type {
  GameInfo,
  GameKind,
  GameReview,
  Label,
  Phase,
  PlayerColor,
  RatingEstimate,
  ReviewedMove,
  ReviewedPosition,
} from '../api.ts'

// The usual annotation symbols. Labels without one go unmarked in move lists.
export const LABEL_MARKS: Partial<Record<Label, string>> = {
  brilliant: '!!',
  great: '!',
  inaccuracy: '?!',
  mistake: '?',
  miss: '?',
  blunder: '??',
}

export const LABEL_NAMES: Record<Label, string> = {
  brilliant: 'Brilliant',
  great: 'Great',
  best: 'Best',
  excellent: 'Excellent',
  good: 'Good',
  book: 'Book',
  inaccuracy: 'Inaccuracy',
  mistake: 'Mistake',
  miss: 'Miss',
  blunder: 'Blunder',
}

// From the best label to the worst, the order a summary lists them in.
export const LABEL_ORDER: Label[] = [
  'brilliant',
  'great',
  'best',
  'excellent',
  'good',
  'book',
  'inaccuracy',
  'mistake',
  'miss',
  'blunder',
]

// Each label's symbol in its badge on the board. Our own plain marks, not
// Chess.com's icons. Book draws a small open book instead.
const BADGE_SYMBOLS: Record<Exclude<Label, 'book'>, string> = {
  brilliant: '!!',
  great: '!',
  best: '★',
  excellent: '✓',
  good: '✓',
  inaccuracy: '?!',
  mistake: '?',
  miss: '✗',
  blunder: '??',
}

// Two pages, around the badge's center.
const BOOK_ICON =
  '<path d="M68 12 L79 15 L79 30 L68 27 Z M92 12 L81 15 L81 30 L92 27 Z" fill="#fff"/>'

// A colored circle in the top-right corner of a square, as SVG for Board's
// marks. Labels come from a fixed list, so the markup never holds user input.
export function labelBadge(label: Label): string {
  const circle =
    '<circle cx="80" cy="20" r="18" stroke="#fff" stroke-width="3" ' +
    `style="fill: var(--badge-${label})"/>`
  if (label === 'book') return circle + BOOK_ICON
  const symbol = BADGE_SYMBOLS[label]
  const fontSize = symbol.length > 1 ? 18 : 22
  return (
    circle +
    '<text x="80" y="20" text-anchor="middle" dominant-baseline="central" ' +
    `font-size="${fontSize}" font-weight="700" ` +
    `font-family="system-ui, sans-serif" fill="#fff">${symbol}</text>`
  )
}

export const PHASE_NAMES: Record<Phase, string> = {
  opening: 'Opening',
  middlegame: 'Middlegame',
  endgame: 'Endgame',
}

// Such as "about 1350, usually 1100–1600".
export function ratingText(estimate: RatingEstimate): string {
  if (estimate.above_range) return `above ${estimate.rating}`
  if (estimate.below_range) return `below ${estimate.rating}`
  return `about ${estimate.rating}, usually ${estimate.low}–${estimate.high}`
}

export const KIND_LABELS: Record<GameKind, string> = {
  rapid: 'Chess.com rapid',
  blitz: 'Chess.com blitz',
  bullet: 'Chess.com bullet',
  daily: 'Chess.com daily',
  maia: 'Against Maia or Stockfish',
  all: 'All games',
}

export function isPending(game: GameReview): boolean {
  const status = game.review?.status
  return status === 'waiting' || status === 'reviewing'
}

// Keyed by ply, so a move list can mark each move.
export function labelsByPly(moves: ReviewedMove[]): Map<number, Label> {
  return new Map(moves.map((move) => [move.ply, move.label]))
}

export type LabelCounts = Record<Label, number>

// How many moves of each label each side made. Odd plies are moves by the
// side that moved first.
export function labelCounts(
  moves: ReviewedMove[],
  startFen: string,
): Record<PlayerColor, LabelCounts> {
  const empty = () =>
    Object.fromEntries(LABEL_ORDER.map((label) => [label, 0])) as LabelCounts
  const counts = { white: empty(), black: empty() }
  const firstMover: PlayerColor = startFen.split(' ')[1] === 'b' ? 'black' : 'white'
  const secondMover: PlayerColor = firstMover === 'white' ? 'black' : 'white'
  for (const move of moves) {
    counts[move.ply % 2 === 1 ? firstMover : secondMover][move.label] += 1
  }
  return counts
}

// The bar's reading at a position. A finished game shows its result.
export function positionEvaluation(
  fen: string,
  position: ReviewedPosition | undefined,
): Evaluation {
  const result = resultEvaluation(fen)
  if (result) return result
  return position?.score ? scoreEvaluation(position.score) : UNKNOWN_EVALUATION
}

// What to say about the move that led to `ply`, such as "Blunder (−25.7%).
// Nf3 was best." Null until both positions around it have scores.
export function moveComment(
  ply: number,
  moves: ReviewedMove[],
  positions: ReviewedPosition[],
): string | null {
  const move = moves.find((reviewed) => reviewed.ply === ply)
  if (!move) return null
  if (move.label === 'book') return 'Book: a named opening position.'
  if (move.label === 'best') return 'Best move.'
  if (move.label === 'great') return 'Great: the only good move here.'
  if (move.label === 'brilliant') return 'Brilliant: a piece sacrifice that works.'

  const name = LABEL_NAMES[move.label]
  const drop =
    move.win_percent_drop > 0 ? ` (−${move.win_percent_drop.toFixed(1)}%)` : ''
  let comment = `${name}${drop}.`
  // A drop near the end of a decided game can be tiny, so say why it counts.
  if (move.mate === 'allowed') comment = `${name}: it allows a forced mate.`
  else if (move.mate === 'missed') comment = `${name}: it gives up a forced mate.`
  else if (move.label === 'miss') {
    comment = `${name}${drop}: it lets the last mistake go unpunished.`
  }
  const best = positions.find((position) => position.ply === ply - 1)?.best_line[0]
  return best ? `${comment} ${best.san} was best.` : comment
}

// The white area of the win graph, as SVG polygon points in a box one unit
// wide per ply and 100 tall. White's share rises from the bottom.
export function winGraphPoints(positions: ReviewedPosition[]): string {
  if (positions.length === 0) return ''
  const line = positions.map(
    (position) => `${position.ply},${(100 - position.white_win_percent).toFixed(1)}`,
  )
  const lastPly = positions[positions.length - 1].ply
  return ['0,100', ...line, `${lastPly},100`].join(' ')
}

const WIN_REASONS: Record<string, string> = {
  checkmated: 'by checkmate',
  resigned: 'by resignation',
  timeout: 'on time',
  abandoned: 'by abandonment',
}

const DRAW_REASONS: Record<string, string> = {
  repetition: 'by repetition',
  insufficient: 'by insufficient material',
  stalemate: 'by stalemate',
  agreed: 'by agreement',
  timevsinsufficient: 'on time vs. insufficient material',
  '50move': 'by the 50-move rule',
}

// Such as "Won by checkmate" or "Draw by repetition", from my side.
export function resultLabel(game: Pick<GameInfo, 'result' | 'result_reason'>): string {
  if (game.result === 'draw') {
    const reason = DRAW_REASONS[game.result_reason]
    return reason ? `Draw ${reason}` : 'Draw'
  }
  const verb = game.result === 'win' ? 'Won' : 'Lost'
  const reason = WIN_REASONS[game.result_reason]
  return reason ? `${verb} ${reason}` : verb
}

export function opponentLabel(game: Pick<GameInfo, 'opponent' | 'opponent_rating'>) {
  return game.opponent_rating === null
    ? game.opponent
    : `${game.opponent} (${game.opponent_rating})`
}

// Where the analysis board opens this game, at a position.
export function analysisHash(game: Pick<GameInfo, 'source' | 'game_id'>, ply: number) {
  const query = new URLSearchParams({
    source: game.source,
    game: game.game_id,
    ply: String(ply),
  })
  return `#/analysis?${query}`
}

export function reviewHash(game: Pick<GameInfo, 'source' | 'game_id'>) {
  const query = new URLSearchParams({ source: game.source, game: game.game_id })
  return `#/review?${query}`
}
