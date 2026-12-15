import { Chess, DEFAULT_POSITION } from 'chess.js'
import { describe, expect, it } from 'vitest'
import {
  addLine,
  addMove,
  createTree,
  deleteMove,
  endOfLine,
  isMainLine,
  type MoveTree,
  makeMainLine,
  pathTo,
  ROOT,
  treeFromMainLine,
  treeFromPgn,
  treeTokens,
  uciMoves,
} from './tree.ts'

// Plays SAN moves in order from `fromId`. Returns the tree and the last node.
function play(
  tree: MoveTree,
  fromId: number,
  sans: string[],
): { tree: MoveTree; nodeId: number } {
  let result = { tree, nodeId: fromId }
  for (const san of sans) {
    const move = new Chess(result.tree[result.nodeId].fen).move(san)
    result = addMove(result.tree, result.nodeId, move)
  }
  return result
}

function text(tree: MoveTree): string {
  return treeTokens(tree)
    .map((token) =>
      token.kind === 'open' ? '(' : token.kind === 'close' ? ')' : token.label,
    )
    .join(' ')
    .replaceAll('( ', '(')
    .replaceAll(' )', ')')
}

// 1. e4 e5 (1... c5 2. Nf3 (2. c3 d5) 2... d6) 2. Nf3
function branchingTree() {
  const main = play(createTree(DEFAULT_POSITION), ROOT, ['e4', 'e5', 'Nf3'])
  const afterE4 = main.tree[ROOT].children[0]
  const sicilian = play(main.tree, afterE4, ['c5', 'Nf3', 'd6'])
  const afterC5 = sicilian.tree[afterE4].children[1]
  const alapin = play(sicilian.tree, afterC5, ['c3', 'd5'])
  return { tree: alapin.tree, afterE4, afterC5, sicilianEnd: sicilian.nodeId }
}

describe('addMove', () => {
  it('extends the line', () => {
    const { tree, nodeId } = play(createTree(DEFAULT_POSITION), ROOT, ['e4', 'e5'])

    expect(text(tree)).toBe('1. e4 e5')
    expect(tree[nodeId].fen).toBe(
      'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2',
    )
  })

  it('reuses a move already played from the same position', () => {
    const first = play(createTree(DEFAULT_POSITION), ROOT, ['e4'])
    const again = play(first.tree, ROOT, ['e4'])

    expect(again.nodeId).toBe(first.nodeId)
    expect(again.tree).toBe(first.tree)
  })

  it('leaves the old tree unchanged', () => {
    const start = createTree(DEFAULT_POSITION)
    play(start, ROOT, ['e4'])

    expect(start).toEqual(createTree(DEFAULT_POSITION))
  })
})

describe('addLine', () => {
  it('keeps the recorded game intact when exploring an alternative and reply', () => {
    const game = play(createTree(DEFAULT_POSITION), ROOT, ['e4', 'e5']).tree
    const board = new Chess(game[1].fen)
    const moves = [board.move('c5'), board.move('Nf3')]
    const { tree, nodeId } = addLine(game, 1, moves)

    expect(text(game)).toBe('1. e4 e5')
    expect(text(tree)).toBe('1. e4 e5 (1... c5 2. Nf3)')
    expect(uciMoves(tree, nodeId)).toEqual(['e2e4', 'c7c5', 'g1f3'])
    expect(addLine(tree, 1, moves).tree).toBe(tree)
    expect(text(deleteMove(tree, 3))).toBe(text(game))
  })

  it('reuses the actual move when exploring a reply from a preview', () => {
    const game = play(createTree(DEFAULT_POSITION), ROOT, ['e4', 'e5']).tree
    const board = new Chess()
    const moves = [board.move('e4'), board.move('c5')]
    const { tree, nodeId } = addLine(game, ROOT, moves)
    expect(tree[nodeId].parentId).toBe(1)
    expect(tree[1].children).toEqual([2, nodeId])
  })
})

describe('treeTokens', () => {
  it('puts an alternative first move in brackets', () => {
    const main = play(createTree(DEFAULT_POSITION), ROOT, ['e4', 'e5'])
    const { tree } = play(main.tree, ROOT, ['d4', 'd5'])

    expect(text(tree)).toBe('1. e4 (1. d4 d5) 1... e5')
  })

  it('nests variations inside variations', () => {
    expect(text(branchingTree().tree)).toBe(
      '1. e4 e5 (1... c5 2. Nf3 (2. c3 d5) 2... d6) 2. Nf3',
    )
  })

  it('is empty for a new tree', () => {
    expect(treeTokens(createTree(DEFAULT_POSITION))).toEqual([])
  })

  it('numbers moves from a position with Black to move', () => {
    const fen = 'r1bqkbnr/pppp1ppp/2n5/1B2p3/4P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3'
    const { tree } = play(createTree(fen), ROOT, ['Nf6', 'O-O'])

    expect(text(tree)).toBe('3... Nf6 4. O-O')
  })
})

describe('paths', () => {
  it('lists the moves from the root as UCI', () => {
    const { tree, sicilianEnd } = branchingTree()

    expect(uciMoves(tree, sicilianEnd)).toEqual(['e2e4', 'c7c5', 'g1f3', 'd7d6'])
    expect(pathTo(tree, sicilianEnd)[0].id).toBe(ROOT)
  })

  it('finds the end of the main line', () => {
    const { tree } = branchingTree()

    expect(tree[endOfLine(tree, ROOT)].move?.san).toBe('Nf3')
    expect(uciMoves(tree, endOfLine(tree, ROOT))).toEqual(['e2e4', 'e7e5', 'g1f3'])
  })

  it('tells the main line from a variation', () => {
    const { tree, sicilianEnd } = branchingTree()

    expect(isMainLine(tree, endOfLine(tree, ROOT))).toBe(true)
    expect(isMainLine(tree, sicilianEnd)).toBe(false)
    expect(isMainLine(tree, ROOT)).toBe(true)
  })
})

describe('deleteMove', () => {
  it('removes the move and everything after it', () => {
    const { tree, afterC5 } = branchingTree()

    expect(text(deleteMove(tree, afterC5))).toBe('1. e4 e5 2. Nf3')
  })

  it('keeps the root', () => {
    const { tree } = branchingTree()

    expect(deleteMove(tree, ROOT)).toBe(tree)
  })
})

describe('makeMainLine', () => {
  it('moves every step of the path to the front', () => {
    const { tree, sicilianEnd } = branchingTree()

    expect(text(makeMainLine(tree, sicilianEnd))).toBe(
      '1. e4 c5 (1... e5 2. Nf3) 2. Nf3 (2. c3 d5) 2... d6',
    )
  })
})

describe('treeFromPgn', () => {
  it('rebuilds the variations the server read', () => {
    const tree = treeFromPgn({
      start_fen: DEFAULT_POSITION,
      moves: [
        { parent: null, uci: 'e2e4', san: 'e4' },
        { parent: 0, uci: 'e7e5', san: 'e5' },
        { parent: 0, uci: 'c7c5', san: 'c5' },
        { parent: 1, uci: 'g1f3', san: 'Nf3' },
        { parent: 2, uci: 'g1f3', san: 'Nf3' },
        { parent: 3, uci: 'b8c6', san: 'Nc6' },
        { parent: 3, uci: 'd7d6', san: 'd6' },
        { parent: 5, uci: 'f1b5', san: 'Bb5' },
      ],
    })

    expect(text(tree)).toBe(
      '1. e4 e5 (1... c5 2. Nf3) 2. Nf3 Nc6 (2... d6) 3. Bb5',
    )
  })

  it('throws when a move cannot be played', () => {
    expect(() =>
      treeFromPgn({
        start_fen: DEFAULT_POSITION,
        moves: [{ parent: null, uci: 'e2e5', san: 'e5' }],
      }),
    ).toThrow("The board couldn't play e5 from that PGN.")
  })
})

describe('treeFromMainLine', () => {
  it('numbers each node by its ply', () => {
    const tree = treeFromMainLine(DEFAULT_POSITION, [
      { uci: 'e2e4', san: 'e4' },
      { uci: 'e7e5', san: 'e5' },
    ])

    expect(text(tree)).toBe('1. e4 e5')
    expect(tree.map((node) => node.move?.san ?? null)).toEqual([null, 'e4', 'e5'])
    expect(tree[2].parentId).toBe(1)
  })
})
