import type { AnalysisUpdate } from '../api.ts'
import { lineLabels } from '../board/rules.ts'
import { formatScore } from './score.ts'

// Stockfish's lines run long. The first moves are the ones worth reading.
const MOVES_SHOWN = 12

type EngineLinesProps = {
  fen: string
  analysis: AnalysisUpdate | null
  // Plays the line up to the clicked move, as UCI moves.
  onPlay: (moves: string[]) => void
}

export function EngineLines({ fen, analysis, onPlay }: EngineLinesProps) {
  if (analysis === null) {
    return <p className="engine-lines muted">Stockfish is thinking…</p>
  }
  if (analysis.lines.length === 0) {
    return (
      <p className="engine-lines muted">
        The game is over, so there's nothing to analyze.
      </p>
    )
  }
  return (
    <div className="engine-lines">
      <p className="engine-depth muted">
        Depth {analysis.depth}
        {analysis.done ? ', finished' : '…'}
      </p>
      {analysis.lines.map((line) => {
        const labels = lineLabels(
          fen,
          line.moves.map((move) => move.san),
        )
        return (
          <div className="engine-line" key={line.rank}>
            <span className="engine-score">{formatScore(line.score)}</span>
            {line.moves.slice(0, MOVES_SHOWN).map((move, index) => (
              <button
                type="button"
                className="line-move"
                key={`${index}-${move.uci}`}
                onClick={() =>
                  onPlay(line.moves.slice(0, index + 1).map((step) => step.uci))
                }
              >
                {labels[index]}
              </button>
            ))}
          </div>
        )
      })}
    </div>
  )
}
