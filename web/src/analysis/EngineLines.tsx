import type { Move } from 'chess.js'
import type { AnalysisUpdate } from '../api.ts'
import { playUci } from '../board/rules.ts'
import { advantage, describeMove, type Preview, replay } from './line.ts'
import { formatScore } from './score.ts'

type EngineLinesProps = {
  fen: string
  analysis: AnalysisUpdate | null
  onPreview: (preview: Preview) => void
  onPlay: (moves: Move[]) => void
}

export function EngineLines({ fen, analysis, onPreview, onPlay }: EngineLinesProps) {
  if (analysis === null) return <p className="muted">Stockfish is thinking…</p>
  if (analysis.lines.length === 0) {
    return <p className="muted">The game is over.</p>
  }
  return (
    <div className="engine-lines">
      {analysis.lines.map((line) => {
        const first = line.moves[0] && playUci(fen, line.moves[0].uci)
        if (!first) return null
        const best = line.rank === 1
        const title = best ? 'Best move' : `Option ${line.rank}`
        function preview() {
          const moves = replay(fen, line.moves)
          if (moves.length) {
            onPreview({ title: `${title} · ${moves[0].san}`, moves, step: 1 })
          }
        }
        return (
          <div className={best ? 'candidate top-choice' : 'candidate'} key={line.rank}>
            <div className="study-row">
              <strong>{title} · {first.san}</strong>
              <span className="engine-score">
                {advantage(line.score)} · {formatScore(line.score)}
              </span>
            </div>
            <p>{describeMove(first)}</p>
            <div className="candidate-actions">
              <button className={best ? '' : 'quiet'} onClick={preview}>
                Preview line ›
              </button>
              <button className="link-button" onClick={() => onPlay([first])}>
                Play {first.san}
              </button>
            </div>
          </div>
        )
      })}
      <details className="score-guide">
        <summary>How to read the lines and scores</summary>
        <p>
          Each line is a possible sequence with both sides playing strong moves.
          Preview it one move at a time before adding it to your board.
        </p>
        <p>
          Positive scores favor White, negative scores favor Black. One point is
          about a pawn. #3 means White can force mate in three moves, #−3 means
          Black can. The order can change as Stockfish searches deeper.
        </p>
      </details>
    </div>
  )
}
