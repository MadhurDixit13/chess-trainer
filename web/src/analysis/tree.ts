import type { Move } from 'chess.js'
import type { PgnGame } from '../api.ts'
import { moveLabel, playUci } from '../board/rules.ts'

export type TreeNode = {
  id: number
  parentId: number | null
  // Null for the root, the position before any move.
  move: Move | null
  fen: string
  // The first child continues this line. Later children are side variations.
  children: number[]
}

// A node's id is its index. Deleting a move only unlinks it, so ids never
// change. Every change returns a new array, as React state needs.
export type MoveTree = TreeNode[]

export const ROOT = 0

export function createTree(fen: string): MoveTree {
  return [{ id: ROOT, parentId: null, move: null, fen, children: [] }]
}

// Playing a move that was already played from here returns the existing node.
export function addMove(
  tree: MoveTree,
  parentId: number,
  move: Move,
): { tree: MoveTree; nodeId: number } {
  const parent = tree[parentId]
  const existing = parent.children.find(
    (childId) => tree[childId].move?.lan === move.lan,
  )
  if (existing !== undefined) return { tree, nodeId: existing }
  const nodeId = tree.length
  const next = tree.slice()
  next[parentId] = { ...parent, children: [...parent.children, nodeId] }
  next.push({ id: nodeId, parentId, move, fen: move.after, children: [] })
  return { tree: next, nodeId }
}

// Add a preview or a board move to a copy of the game, keeping its history.
export function addLine(tree: MoveTree, fromId: number, moves: Move[]) {
  let result = { tree, nodeId: fromId }
  for (const move of moves) {
    const fen = result.tree[result.nodeId].fen
    // A pasted FEN may spell a position differently from chess.js.
    const legal = move.before === fen ? move : playUci(fen, move.lan)
    if (!legal) break
    result = addMove(result.tree, result.nodeId, legal)
  }
  return result
}

// The nodes from the root down to `nodeId`.
export function pathTo(tree: MoveTree, nodeId: number): TreeNode[] {
  const path: TreeNode[] = []
  let node: TreeNode | undefined = tree[nodeId]
  while (node !== undefined) {
    path.unshift(node)
    node = node.parentId === null ? undefined : tree[node.parentId]
  }
  return path
}

export function uciMoves(tree: MoveTree, nodeId: number): string[] {
  return pathTo(tree, nodeId).flatMap((node) => (node.move ? [node.move.lan] : []))
}

// Follows the first child to the end of the line.
export function endOfLine(tree: MoveTree, nodeId: number): number {
  let id = nodeId
  while (tree[id].children.length > 0) id = tree[id].children[0]
  return id
}

export function isMainLine(tree: MoveTree, nodeId: number): boolean {
  return pathTo(tree, nodeId).every(
    (node) => node.parentId === null || tree[node.parentId].children[0] === node.id,
  )
}

// Removes the move and everything after it. The root stays.
export function deleteMove(tree: MoveTree, nodeId: number): MoveTree {
  const parentId = tree[nodeId].parentId
  if (parentId === null) return tree
  const parent = tree[parentId]
  const next = tree.slice()
  next[parentId] = {
    ...parent,
    children: parent.children.filter((childId) => childId !== nodeId),
  }
  return next
}

// Moves each step of the path to the front of its parent's children.
export function makeMainLine(tree: MoveTree, nodeId: number): MoveTree {
  const next = tree.slice()
  for (const node of pathTo(tree, nodeId)) {
    if (node.parentId === null) continue
    const parent = next[node.parentId]
    next[parent.id] = {
      ...parent,
      children: [node.id, ...parent.children.filter((id) => id !== node.id)],
    }
  }
  return next
}

export function treeFromPgn(game: PgnGame): MoveTree {
  let tree = createTree(game.start_fen)
  // Where each PGN move landed in the tree, by its index in game.moves.
  const nodeIds: number[] = []
  for (const pgnMove of game.moves) {
    const parentId = pgnMove.parent === null ? ROOT : nodeIds[pgnMove.parent]
    const move = playUci(tree[parentId].fen, pgnMove.uci)
    // The server checked every move with python-chess, so this would mean the
    // two rule books disagree.
    if (move === null) {
      throw new Error(`The board couldn't play ${pgnMove.san} from that PGN.`)
    }
    const added = addMove(tree, parentId, move)
    tree = added.tree
    nodeIds.push(added.nodeId)
  }
  return tree
}

// A game without variations. Each node's id is then its ply, the number of
// half-moves played to reach it.
export function treeFromMainLine(
  startFen: string,
  moves: { uci: string; san: string }[],
): MoveTree {
  return treeFromPgn({
    start_fen: startFen,
    moves: moves.map((move, index) => ({
      parent: index === 0 ? null : index - 1,
      uci: move.uci,
      san: move.san,
    })),
  })
}

export type TreeToken =
  | { kind: 'move'; nodeId: number; label: string }
  | { kind: 'open' }
  | { kind: 'close' }

// Lays the tree out as PGN does: "1. e4 e5 (1... c5 2. Nf3) 2. Nf3". Side
// variations follow the move they replace, in brackets.
export function treeTokens(tree: MoveTree): TreeToken[] {
  const tokens: TreeToken[] = []

  function moveToken(nodeId: number, numberBlack: boolean): TreeToken {
    const move = tree[nodeId].move
    const label = move ? moveLabel(move.before, move.san, numberBlack) : ''
    return { kind: 'move', nodeId, label }
  }

  // Recurses once per variation, not per move, so long games stay shallow.
  function writeLine(fromId: number, numberFirst: boolean) {
    let parent = tree[fromId]
    let numberBlack = numberFirst
    while (parent.children.length > 0) {
      const [mainId, ...sideIds] = parent.children
      tokens.push(moveToken(mainId, numberBlack))
      numberBlack = false
      for (const sideId of sideIds) {
        tokens.push({ kind: 'open' }, moveToken(sideId, true))
        writeLine(sideId, false)
        tokens.push({ kind: 'close' })
        // After a variation, the next Black move needs its number again.
        numberBlack = true
      }
      parent = tree[mainId]
    }
  }

  writeLine(ROOT, true)
  return tokens
}
