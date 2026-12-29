import type { RevealedNote, ThinkFirst, ThinkFirstMoment } from '../api.ts'
import { LABEL_NAMES, needsReview } from './review.ts'

// The longest note the server keeps.
export const MAX_NOTE_LENGTH = 2000

// What I've written and played at a moment.
export type Draft = {
  thinking: string
  moveNow: { uci: string; san: string } | null
}

export function draftOf(moment: ThinkFirstMoment): Draft {
  return { thinking: moment.thinking, moveNow: moment.move_now }
}

export function isSaved(moment: ThinkFirstMoment, draft: Draft): boolean {
  return (
    draft.thinking === moment.thinking &&
    (draft.moveNow?.uci ?? null) === (moment.move_now?.uci ?? null)
  )
}

export function hasNote(moment: ThinkFirstMoment): boolean {
  return moment.thinking !== '' || moment.move_now !== null
}

// True until Stockfish has picked the moments, or failed to.
export function isChoosing(state: ThinkFirst): boolean {
  return state.review_status !== 'done' && state.review_status !== 'failed'
}

export function choosingText(state: ThinkFirst): string {
  if (state.review_status === 'waiting') {
    const games = state.reviews_ahead === 1 ? 'game' : 'games'
    return `Stockfish picks the moments after it finishes ${state.reviews_ahead} ` +
      `other ${games}.`
  }
  if (state.review_status === 'reviewing') {
    return `Stockfish has checked ${state.positions_scored} of ` +
      `${state.position_count} positions.`
  }
  return 'Starting Stockfish…'
}

// Stockfish's grade for the move I said I'd play now.
export function gradeText(note: RevealedNote): string {
  const label = note.move_now_label
  if (label === null) return 'not graded yet'
  const drop = note.move_now_drop
  // A mate allowed or missed can cost nothing on the win chance scale.
  if (!needsReview(label) || drop === null || drop <= 0) return LABEL_NAMES[label]
  return `${LABEL_NAMES[label]} · −${drop.toFixed(1)} pts`
}
