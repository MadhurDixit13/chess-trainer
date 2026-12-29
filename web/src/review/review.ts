import { favoredSide } from '../analysis/line.ts'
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
  Score,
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

// Include smaller slips even when they didn't make the five key moments.
export function needsReview(label: Label): boolean {
  return ['inaccuracy', 'mistake', 'blunder', 'miss'].includes(label)
}

// My slips, and any move of mine I wrote a think-first note on.
export function toRevisit(
  moves: ReviewedMove[],
  startFen: string,
  color: PlayerColor,
  notedPlies: ReadonlySet<number> = new Set(),
): ReviewedMove[] {
  const firstIsMine = (startFen.split(' ')[1] === 'w') === (color === 'white')
  return moves.filter(({ ply, label }) =>
    (ply % 2 === 1) === firstIsMine &&
    (needsReview(label) || notedPlies.has(ply)),
  )
}

export function winChance(position: ReviewedPosition, white: boolean): string {
  const chance = position.white_win_percent
  return (white ? chance : 100 - chance).toFixed(1) + '%'
}

// The score before the decision assumes Stockfish's best continuation.
export function compareChoices(
  played: string,
  best: string,
  before: Score,
  after: Score,
): string {
  const start = before.centipawns
  const end = after.centipawns
  if (start === null || end === null) return ''
  const first = favoredSide(start)
  const second = favoredSide(end)
  if (first === null && second === null) return ''
  if (first === second) {
    const stronger = Math.abs(start) > Math.abs(end)
    return stronger
      ? `${best} keeps more of ${first}’s advantage than ${played}.`
      : `${played} gives ${second} a bigger advantage than ${best}.`
  }
  const preferable = first
    ? `${best} keeps ${first} ahead.`
    : `${best} keeps the game close to even.`
  const outcome = second
    ? `${played} gives ${second} the advantage.`
    : `${played} brings the game back to near equality.`
  return `${preferable} ${outcome}`
}

// The server grades before rounding and can raise a grade's severity for mate.
// Always explain its verdict instead of reclassifying the displayed numbers.
export function gradeReason(move: ReviewedMove): string {
  switch (move.label) {
    case 'book':
      return 'This follows a known opening sequence.'
    case 'great':
      return 'Every other move costs at least 10 points of win chance.'
    case 'best':
      return 'This is a top choice for the position.'
    case 'brilliant':
      return 'This offers a piece and keeps at least an equal position.'
  }
  if (move.mate === 'allowed') {
    return 'This lets the other side force checkmate. That can make a move costly ' +
      'even when the change in win chance is small.'
  }
  if (move.mate === 'missed') {
    return 'There was a forced checkmate. This move gives it up.'
  }
  switch (move.label) {
    case 'miss':
      return 'The previous move offered a chance to improve. This move misses it.'
    case 'excellent':
      return 'This keeps the estimated win chance within 2 points of its earlier ' +
        'value or improves it.'
    case 'good':
      return 'Good moves cost at least 2 but less than 5 points of win chance.'
    case 'inaccuracy':
      return 'An inaccuracy costs at least 5 but less than 10 percentage points.'
    case 'mistake':
      return 'A mistake costs at least 10 but less than 20 percentage points.'
    case 'blunder':
      return 'A blunder costs at least 20 percentage points of win chance.'
  }
}

// A label with what the move cost, such as "Blunder · −50.3 pts". A move
// that's fine shows its label alone.
export function labelText(label: Label, drop: number | null): string {
  // A mate allowed or missed can cost nothing on the win chance scale.
  if (!needsReview(label) || drop === null || drop <= 0) return LABEL_NAMES[label]
  return `${LABEL_NAMES[label]} · −${drop.toFixed(1)} pts`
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

export function reviewHash(
  game: Pick<GameInfo, 'source' | 'game_id'>,
  ply?: number,
) {
  const query = new URLSearchParams({ source: game.source, game: game.game_id })
  if (ply !== undefined) query.set('ply', String(ply))
  return `#/review?${query}`
}
