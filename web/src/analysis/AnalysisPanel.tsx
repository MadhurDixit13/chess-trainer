import type { Move } from 'chess.js'
import { EngineLines } from './EngineLines.tsx'
import type { Preview } from './line.ts'
import { LinePreview } from './LinePreview.tsx'
import type { useBoardAnalysis } from './useBoardAnalysis.ts'

type Props = {
  fen: string
  analysis: ReturnType<typeof useBoardAnalysis>
  preview: Preview | null
  onPreview: (preview: Preview | null) => void
  onPlay: (moves: Move[]) => void
  // Where a previewed line goes when it's added.
  addTo?: string
}

export function AnalysisPanel({
  fen, analysis, preview, onPreview, onPlay, addTo,
}: Props) {
  const { engineOn, setEngineOn, live } = analysis
  if (preview) {
    return (
      <LinePreview
        preview={preview}
        onChange={onPreview}
        onAdd={() => onPlay(preview.moves.slice(0, preview.step))}
        addTo={addTo}
      />
    )
  }
  return (
    <section className="study-card">
      <div className="study-row">
        <label className="engine-toggle">
          <input
            type="checkbox"
            checked={engineOn}
            onChange={(event) => setEngineOn(event.target.checked)}
          />
          Stockfish
        </label>
        {engineOn && live.current && (
          <small className="muted">
            Depth {live.current.depth}{live.current.done ? ' · Done' : '…'}
          </small>
        )}
      </div>
      {engineOn && (live.error ? (
        <p className="error">{live.error}</p>
      ) : (
        <EngineLines
          fen={fen}
          analysis={live.current}
          onPreview={onPreview}
          onPlay={onPlay}
        />
      ))}
    </section>
  )
}
