import type { MoveTree } from '../analysis/tree.ts'
import { ROOT } from '../analysis/tree.ts'
import type { PlayerColor, RepertoireImport, RepertoireName } from '../api.ts'

export const OPENINGS_PATH = '#/openings'

export const REPERTOIRES: { name: RepertoireName; title: string }[] = [
  { name: 'white', title: 'White' },
  { name: 'black-e4', title: 'Black vs 1. e4' },
  { name: 'black-other', title: 'Black vs 1. d4 and others' },
]

// Each repertoire has its own path, such as #/openings/black-e4.
export function repertoireHash(name: RepertoireName): string {
  return `${OPENINGS_PATH}/${name}`
}

// The repertoire a path names. White when it names none.
export function repertoireFromPath(path: string): RepertoireName {
  const found = REPERTOIRES.find(({ name }) => path === repertoireHash(name))
  return found?.name ?? 'white'
}

// Whether a first move belongs in a repertoire. The server has the same rule.
export function firstMoveFits(name: RepertoireName, uci: string): boolean {
  if (name === 'black-e4') return uci === 'e2e4'
  if (name === 'black-other') return uci !== 'e2e4'
  return true
}

export function exportFileName(name: RepertoireName): string {
  return `repertoire-${name}.pgn`
}

// The node a line of UCI moves leads to. When the tree lacks one of the
// moves, as after a delete, it's the last node the line still reaches.
export function nodeAt(tree: MoveTree, moves: string[]): number {
  let id = ROOT
  for (const uci of moves) {
    const next = tree[id].children.find((child) => tree[child].move?.lan === uci)
    if (next === undefined) break
    id = next
  }
  return id
}

// How many moves follow this one, side variations included.
export function movesAfter(tree: MoveTree, nodeId: number): number {
  let count = 0
  const pending = [...tree[nodeId].children]
  while (pending.length > 0) {
    const id = pending.pop() as number
    count += 1
    pending.push(...tree[id].children)
  }
  return count
}

// How many moves the tree holds. Deleted nodes stay in the array, so its
// length would count them too.
export function moveCount(tree: MoveTree): number {
  return movesAfter(tree, ROOT)
}

// The positions where it's my move and the repertoire has more than one
// answer, as node ids in tree order. A drill needs one answer for each.
export function myChoices(tree: MoveTree, color: PlayerColor): number[] {
  const mine = color === 'white' ? 'w' : 'b'
  const found: number[] = []
  const pending = [ROOT]
  while (pending.length > 0) {
    const id = pending.shift() as number
    const node = tree[id]
    if (node.children.length > 1 && node.fen.split(' ')[1] === mine) found.push(id)
    pending.push(...node.children)
  }
  return found
}

function count(amount: number, one: string, many: string): string {
  return `${amount} ${amount === 1 ? one : many}`
}

// What an import did, such as "Read 2 chapters and added 14 moves." It also
// says what was left out and why.
export function importSummary(report: RepertoireImport): string {
  const read = `Read ${count(report.chapters, 'chapter', 'chapters')}`
  const parts = [
    report.added === 0
      ? `${read} and added nothing new.`
      : `${read} and added ${count(report.added, 'move', 'moves')}.`,
  ]
  if (report.other_start > 0) {
    const chapters = count(report.other_start, 'chapter', 'chapters')
    const verb = report.other_start === 1 ? 'starts' : 'start'
    parts.push(`Left out ${chapters} that ${verb} from another position.`)
  }
  if (report.unreadable > 0) {
    const chapters = count(report.unreadable, 'chapter', 'chapters')
    parts.push(`Left out ${chapters} with a move that isn’t legal.`)
  }
  if (report.wrong_first_move > 0) {
    const lines = count(report.wrong_first_move, 'line', 'lines')
    const verb = report.wrong_first_move === 1 ? 'belongs' : 'belong'
    parts.push(`Left out ${lines} whose first move ${verb} in another tab.`)
  }
  if (report.added === 0 && parts.length === 1) {
    parts.push('Every move was already here.')
  }
  return parts.join(' ')
}
