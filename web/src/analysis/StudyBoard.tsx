import type { Color } from '@lichess-org/chessground/types'
import type { Move } from 'chess.js'
import { useLayoutEffect, useRef } from 'react'
import type { Label } from '../api.ts'
import { Board } from '../board/Board.tsx'
import { isSquare } from '../board/rules.ts'
import { labelBadge } from '../review/review.ts'
import { EvalBar } from './EvalBar.tsx'
import type { Preview } from './line.ts'
import type { Evaluation } from './score.ts'
import type { TreeNode } from './tree.ts'

type Props = {
  node: TreeNode
  reviewing?: boolean
  orientation: Color
  evaluation?: Evaluation
  preview: Preview | null
  label?: Label
  suggestion?: { uci: string; san: string }
  onMove?: (move: Move) => void
}

export function StudyBoard({
  node, reviewing, orientation, evaluation, preview, label, suggestion, onMove,
}: Props) {
  const board = useRef<HTMLDivElement>(null)
  const previewing = preview !== null
  useLayoutEffect(() => {
    const element = board.current
    if (!element || !window.matchMedia('(max-width: 800px)').matches) return
    if (previewing || element.getBoundingClientRect().top < 0) {
      element.scrollIntoView({ block: 'start' })
    }
  }, [node.id, previewing, reviewing])

  const move = preview ? preview.moves[preview.step - 1] : node.move
  const fen = preview ? move?.after ?? preview.moves[0].before : node.fen
  const next = preview ? preview.moves[preview.step] : suggestion
  const uci = next && ('uci' in next ? next.uci : next.lan)
  const from = uci?.slice(0, 2) ?? ''
  const to = uci?.slice(2, 4) ?? ''
  const arrow = isSquare(from) && isSquare(to)
  const side = fen.split(' ')[1] === 'w' ? 'White' : 'Black'
  const hint = preview ? 'Next in line' : label ? 'Best reply' : 'Best move'
  return (
    <>
      <div className="analysis-board" ref={board}>
        {evaluation && !preview ? (
          <EvalBar {...evaluation} orientation={orientation} />
        ) : (
          <div className="bar-space" />
        )}
        <Board
          fen={fen}
          orientation={orientation}
          lastMove={move ? [move.from, move.to] : undefined}
          arrows={arrow ? [{ from, to, color: 'blue' }] : []}
          marks={
            !preview && label && move
              ? [{ square: move.to, svg: labelBadge(label) }]
              : []
          }
          onMove={onMove}
        />
      </div>
      <div className="arrow-caption">
        {arrow && next ? (
          <>
            <span aria-hidden="true">↗</span> {hint} for {side} · <b>{next.san}</b>
          </>
        ) : preview ? 'End of the suggested line' : null}
      </div>
    </>
  )
}

type NavigationProps = {
  previous: number | null
  next: number | undefined
  last: number
  select: (id: number) => void
}

export function MoveControls({ previous, next, last, select }: NavigationProps) {
  return (
    <div className="move-controls" role="group" aria-label="Game moves">
      <button
        aria-label="First move"
        disabled={previous === null}
        onClick={() => select(0)}
      >
        «
      </button>
      <button
        aria-label="Previous move"
        disabled={previous === null}
        onClick={() => previous !== null && select(previous)}
      >
        ‹ Previous
      </button>
      <button
        aria-label="Next move"
        disabled={next === undefined}
        onClick={() => next !== undefined && select(next)}
      >
        Next ›
      </button>
      <button
        aria-label="Last move"
        disabled={next === undefined}
        onClick={() => select(last)}
      >
        »
      </button>
    </div>
  )
}
