import type { Color } from '@lichess-org/chessground/types'
import { DEFAULT_POSITION, type Move, validateFen } from 'chess.js'
import { type FormEvent, useState } from 'react'
import { Board } from '../board/Board.tsx'
import { formatMoves, positionStatus } from '../board/rules.ts'

// A free board for trying moves. The analysis board will grow from it.
export function BoardPage() {
  const [startFen, setStartFen] = useState(DEFAULT_POSITION)
  const [moves, setMoves] = useState<Move[]>([])
  const [orientation, setOrientation] = useState<Color>('white')
  const [fenInput, setFenInput] = useState('')
  const [fenError, setFenError] = useState<string | null>(null)

  const lastMove = moves.at(-1)
  const fen = lastMove?.after ?? startFen

  function startFrom(newFen: string) {
    setStartFen(newFen)
    setMoves([])
    setFenError(null)
  }

  function loadFen(event: FormEvent) {
    event.preventDefault()
    const candidate = fenInput.trim()
    const check = validateFen(candidate)
    if (!check.ok) {
      setFenError(check.error ?? 'That FEN is not valid.')
      return
    }
    startFrom(candidate)
  }

  return (
    <section className="board-page">
      <Board
        fen={fen}
        orientation={orientation}
        lastMove={lastMove && [lastMove.from, lastMove.to]}
        onMove={(move) => setMoves((previous) => [...previous, move])}
      />
      <div className="board-panel">
        <p className="board-status">{positionStatus(fen)}</p>
        <div className="board-buttons">
          <button
            type="button"
            onClick={() =>
              setOrientation(orientation === 'white' ? 'black' : 'white')
            }
          >
            Flip
          </button>
          <button
            type="button"
            disabled={moves.length === 0}
            onClick={() => setMoves(moves.slice(0, -1))}
          >
            Take back
          </button>
          <button type="button" onClick={() => startFrom(DEFAULT_POSITION)}>
            Start position
          </button>
        </div>
        <p className="move-list">{formatMoves(moves) || 'No moves yet.'}</p>
        <form className="fen-form" onSubmit={loadFen}>
          <input
            aria-label="FEN"
            placeholder="Paste a FEN"
            value={fenInput}
            onChange={(event) => setFenInput(event.target.value)}
          />
          <button type="submit" disabled={fenInput.trim() === ''}>
            Load
          </button>
        </form>
        {fenError && <p className="error">{fenError}</p>}
        <p className="muted">
          Right-click and drag to draw an arrow. Right-click a square to circle
          it. Hold Shift or Alt for other colors.
        </p>
      </div>
    </section>
  )
}
