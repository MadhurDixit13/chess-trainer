import { DEFAULT_POSITION } from 'chess.js'
import { describe, expect, it } from 'vitest'
import type { RevealedNote, ThinkFirst, ThinkFirstMoment } from '../api.ts'
import {
  choosingText,
  draftOf,
  gradeText,
  hasNote,
  isChoosing,
  isSaved,
} from './thinkFirst.ts'

const STATE: ThinkFirst = {
  source: 'bot',
  game_id: '7',
  kind: 'maia',
  ended_at: 1_766_000_000,
  time_control: '600',
  color: 'black',
  result: 'loss',
  result_reason: 'checkmated',
  my_rating: null,
  opponent: 'Maia',
  opponent_rating: 1500,
  start_fen: DEFAULT_POSITION,
  moves: [],
  revealed: false,
  review_status: 'reviewing',
  review_error: null,
  reviews_ahead: 0,
  positions_scored: 12,
  position_count: 76,
  moments: [],
}

const MOMENT: ThinkFirstMoment = {
  ply: 6,
  thinking: 'Develop.',
  move_now: { uci: 'g7g6', san: 'g6' },
}

function note(changes: Partial<RevealedNote>): RevealedNote {
  return {
    ply: 6,
    thinking: '',
    move_now: { uci: 'a7a6', san: 'a6' },
    move_now_label: 'blunder',
    move_now_drop: 50.3,
    ...changes,
  }
}

describe('drafts', () => {
  it('start as the saved note', () => {
    expect(isSaved(MOMENT, draftOf(MOMENT))).toBe(true)
  })

  it('differ once the text or the move changes', () => {
    expect(isSaved(MOMENT, { ...draftOf(MOMENT), thinking: 'Attack.' })).toBe(false)
    expect(isSaved(MOMENT, { ...draftOf(MOMENT), moveNow: null })).toBe(false)
  })

  it('count a note with only a move', () => {
    expect(hasNote({ ...MOMENT, thinking: '' })).toBe(true)
    expect(hasNote({ ...MOMENT, thinking: '', move_now: null })).toBe(false)
  })
})

describe('choosing the moments', () => {
  it('goes on until the review is done or fails', () => {
    expect(isChoosing({ ...STATE, review_status: null })).toBe(true)
    expect(isChoosing(STATE)).toBe(true)
    expect(isChoosing({ ...STATE, review_status: 'done' })).toBe(false)
    expect(isChoosing({ ...STATE, review_status: 'failed' })).toBe(false)
  })

  it('reports progress without any score', () => {
    expect(choosingText(STATE)).toBe('Stockfish has checked 12 of 76 positions.')
    expect(choosingText({ ...STATE, review_status: 'waiting', reviews_ahead: 1 }))
      .toBe('Stockfish picks the moments after it finishes 1 other game.')
    expect(choosingText({ ...STATE, review_status: null })).toBe('Starting Stockfish…')
  })
})

describe('gradeText', () => {
  it('names the label and what a slip cost', () => {
    expect(gradeText(note({}))).toBe('Blunder · −50.3 pts')
    expect(gradeText(note({ move_now_label: 'best', move_now_drop: 0 }))).toBe('Best')
  })

  it('leaves out a cost that a mate hides', () => {
    expect(gradeText(note({ move_now_drop: -0.2 }))).toBe('Blunder')
  })

  it('waits for the review', () => {
    expect(gradeText(note({ move_now_label: null, move_now_drop: null })))
      .toBe('not graded yet')
  })
})
