import { DEFAULT_POSITION } from 'chess.js'
import { describe, expect, it } from 'vitest'
import { deleteMove, type MoveTree, treeFromPgn } from '../analysis/tree.ts'
import type { PgnMove, RepertoireImport } from '../api.ts'
import {
  exportFileName,
  firstMoveFits,
  importSummary,
  moveCount,
  movesAfter,
  myChoices,
  nodeAt,
  repertoireFromPath,
  repertoireHash,
} from './repertoire.ts'

// 1. e4 e5 (1... c5 2. Nf3 (2. c3)) 2. Nf3 Nc6
const MOVES: PgnMove[] = [
  { parent: null, uci: 'e2e4', san: 'e4' },
  { parent: 0, uci: 'e7e5', san: 'e5' },
  { parent: 0, uci: 'c7c5', san: 'c5' },
  { parent: 1, uci: 'g1f3', san: 'Nf3' },
  { parent: 2, uci: 'g1f3', san: 'Nf3' },
  { parent: 2, uci: 'c2c3', san: 'c3' },
  { parent: 3, uci: 'b8c6', san: 'Nc6' },
]

function tree(): MoveTree {
  return treeFromPgn({ start_fen: DEFAULT_POSITION, moves: MOVES })
}

function san(nodes: MoveTree, id: number): string {
  return nodes[id].move?.san ?? 'start'
}

const REPORT: RepertoireImport = {
  repertoire: {
    name: 'black-e4',
    color: 'black',
    start_fen: DEFAULT_POSITION,
    moves: [],
    pgn: '',
    updated_at: null,
  },
  chapters: 2,
  added: 14,
  unreadable: 0,
  other_start: 0,
  wrong_first_move: 0,
}

describe('repertoire paths', () => {
  it('give each repertoire its own', () => {
    expect(repertoireHash('black-e4')).toBe('#/openings/black-e4')
    expect(repertoireFromPath('#/openings/black-other')).toBe('black-other')
  })

  it('open White when they name no repertoire', () => {
    expect(repertoireFromPath('#/openings')).toBe('white')
    expect(repertoireFromPath('#/openings/nothing')).toBe('white')
  })

  it('name the exported file after the repertoire', () => {
    expect(exportFileName('white')).toBe('repertoire-white.pgn')
  })
})

describe('firstMoveFits', () => {
  it('splits first moves between the two Black repertoires', () => {
    expect(firstMoveFits('white', 'e2e4')).toBe(true)
    expect(firstMoveFits('black-e4', 'e2e4')).toBe(true)
    expect(firstMoveFits('black-e4', 'd2d4')).toBe(false)
    expect(firstMoveFits('black-other', 'e2e4')).toBe(false)
    expect(firstMoveFits('black-other', 'd2d4')).toBe(true)
  })
})

describe('nodeAt', () => {
  it('follows a line of moves to its node', () => {
    const nodes = tree()
    expect(san(nodes, nodeAt(nodes, ['e2e4', 'c7c5', 'c2c3']))).toBe('c3')
    expect(nodeAt(nodes, [])).toBe(0)
  })

  it('stops at the last move the tree still has', () => {
    const nodes = tree()
    expect(san(nodes, nodeAt(nodes, ['e2e4', 'd7d5', 'e4d5']))).toBe('e4')
  })
})

describe('movesAfter', () => {
  it('counts every move below one, side variations included', () => {
    const nodes = tree()
    expect(movesAfter(nodes, nodeAt(nodes, ['e2e4', 'c7c5']))).toBe(2)
    expect(movesAfter(nodes, nodeAt(nodes, ['e2e4']))).toBe(6)
    expect(moveCount(nodes)).toBe(7)
  })

  it('leaves out moves that were deleted', () => {
    const nodes = tree()
    const pruned = deleteMove(nodes, nodeAt(nodes, ['e2e4', 'c7c5']))
    expect(moveCount(pruned)).toBe(4)
  })
})

describe('myChoices', () => {
  it('finds the positions where I have more than one answer', () => {
    const nodes = tree()
    // After 1... c5, White has 2. Nf3 and 2. c3.
    expect(myChoices(nodes, 'white').map((id) => san(nodes, id))).toEqual(['c5'])
    // After 1. e4, Black has 1... e5 and 1... c5.
    expect(myChoices(nodes, 'black').map((id) => san(nodes, id))).toEqual(['e4'])
  })

  it('finds none in a single line', () => {
    const line = treeFromPgn({ start_fen: DEFAULT_POSITION, moves: MOVES.slice(0, 2) })
    expect(myChoices(line, 'white')).toEqual([])
    expect(myChoices(line, 'black')).toEqual([])
  })
})

describe('importSummary', () => {
  it('says how much was added', () => {
    expect(importSummary(REPORT)).toBe('Read 2 chapters and added 14 moves.')
    expect(importSummary({ ...REPORT, chapters: 1, added: 1 })).toBe(
      'Read 1 chapter and added 1 move.',
    )
  })

  it('says what was left out and why', () => {
    const report = { ...REPORT, chapters: 5, other_start: 1, unreadable: 2 }
    expect(importSummary(report)).toBe(
      'Read 5 chapters and added 14 moves. ' +
        'Left out 1 chapter that starts from another position. ' +
        'Left out 2 chapters with a move that isn’t legal.',
    )
    expect(importSummary({ ...REPORT, wrong_first_move: 3 })).toContain(
      'Left out 3 lines whose first move belong in another tab.',
    )
  })

  it('says when every move was already there', () => {
    expect(importSummary({ ...REPORT, added: 0 })).toBe(
      'Read 2 chapters and added nothing new. Every move was already here.',
    )
    expect(importSummary({ ...REPORT, chapters: 1, added: 0, other_start: 1 })).toBe(
      'Read 1 chapter and added nothing new. ' +
        'Left out 1 chapter that starts from another position.',
    )
  })
})
