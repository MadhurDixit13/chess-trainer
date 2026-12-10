import type { MouseEvent } from 'react'
import type { Label, ReviewedPosition } from '../api.ts'
import { winGraphPoints } from './review.ts'

type WinGraphProps = {
  positions: ReviewedPosition[]
  // Every position in the game, scored or not, so the graph keeps its width
  // while a review runs.
  positionCount: number
  currentPly: number
  labels: ReadonlyMap<number, Label>
  onSelect: (ply: number) => void
}

// Moves the graph marks with a line. Inaccuracies would crowd it.
const MARKED_LABELS: ReadonlySet<Label> = new Set([
  'brilliant',
  'great',
  'mistake',
  'miss',
  'blunder',
])

// White's winning chances over the game. A click picks that position.
export function WinGraph({
  positions,
  positionCount,
  currentPly,
  labels,
  onSelect,
}: WinGraphProps) {
  const lastPly = Math.max(1, positionCount - 1)

  function select(event: MouseEvent<SVGSVGElement>) {
    const box = event.currentTarget.getBoundingClientRect()
    const ply = Math.round(((event.clientX - box.left) / box.width) * lastPly)
    onSelect(Math.min(Math.max(0, ply), positionCount - 1))
  }

  return (
    <svg
      className="win-graph"
      viewBox={`0 0 ${lastPly} 100`}
      // Stretches to the board's width. Lines keep their thickness in CSS.
      preserveAspectRatio="none"
      role="img"
      aria-label="White's winning chances over the game"
      onClick={select}
    >
      <polygon className="win-graph-white" points={winGraphPoints(positions)} />
      <line className="win-graph-middle" x1={0} y1={50} x2={lastPly} y2={50} />
      {[...labels]
        .filter(([, label]) => MARKED_LABELS.has(label))
        .map(([ply, label]) => (
          <line
            key={ply}
            className={`win-graph-mark label-${label}`}
            x1={ply}
            y1={0}
            x2={ply}
            y2={100}
          />
        ))}
      <line
        className="win-graph-current"
        x1={currentPly}
        y1={0}
        x2={currentPly}
        y2={100}
      />
    </svg>
  )
}
