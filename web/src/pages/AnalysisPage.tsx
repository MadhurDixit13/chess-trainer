import type { Color } from '@lichess-org/chessground/types'
import { DEFAULT_POSITION, type Move, validateFen } from 'chess.js'
import { type FormEvent, useState } from 'react'
import { AnalysisPanel } from '../analysis/AnalysisPanel.tsx'
import type { Preview } from '../analysis/line.ts'
import { MoveList } from '../analysis/MoveList.tsx'
import { MoveControls, StudyBoard } from '../analysis/StudyBoard.tsx'
import {
  addLine,
  createTree,
  deleteMove,
  isMainLine,
  makeMainLine,
  type MoveTree,
  ROOT,
  treeFromPgn,
} from '../analysis/tree.ts'
import { useBoardAnalysis } from '../analysis/useBoardAnalysis.ts'
import { parsePgn } from '../api.ts'
import { isGameOver, positionStatus } from '../board/rules.ts'
import { messageOf } from '../format.ts'
import { playHash } from '../play/game.ts'

// A FEN has eight ranks split by slashes and no PGN tags.
function looksLikeFen(text: string): boolean {
  return !text.includes('[') && text.split('/').length === 8
}

// A blank board or a pasted game. Saved games use the same tools in Review.
export function AnalysisPage() {
  const [tree, setTree] = useState<MoveTree>(() => createTree(DEFAULT_POSITION))
  const [currentId, setCurrentId] = useState(ROOT)
  const [orientation, setOrientation] = useState<Color>('white')
  const [preview, setPreview] = useState<Preview | null>(null)
  const [loadText, setLoadText] = useState('')
  const [loadError, setLoadError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const node = tree[currentId]
  const analysis = useBoardAnalysis(tree, currentId, true, preview, setCurrentId)

  function startFrom(newTree: MoveTree) {
    setPreview(null)
    setTree(newTree)
    setCurrentId(ROOT)
    setLoadError(null)
  }

  function play(moves: Move[]) {
    const added = addLine(tree, currentId, moves)
    setPreview(null)
    setTree(added.tree)
    setCurrentId(added.nodeId)
  }

  function removeCurrentMove() {
    if (node.parentId === null) return
    setTree(deleteMove(tree, currentId))
    setCurrentId(node.parentId)
  }

  async function load(event: FormEvent) {
    event.preventDefault()
    const text = loadText.trim()
    if (looksLikeFen(text)) {
      const check = validateFen(text)
      if (check.ok) startFrom(createTree(text))
      else setLoadError(check.error ?? 'That FEN is not valid.')
      return
    }
    setLoading(true)
    try {
      startFrom(treeFromPgn(await parsePgn(text)))
    } catch (caught) {
      setLoadError(messageOf(caught))
    } finally {
      setLoading(false)
    }
  }

  return (
    <section className="study">
      <div className="study-heading">
        <div>
          <a className="breadcrumb" href="#/review">‹ All games</a>
          <h2>Free analysis</h2>
          <span className="muted">
            {preview ? 'Previewing a Stockfish line' : positionStatus(node.fen)}
          </span>
        </div>
        <div className="study-actions">
          <button
            className="quiet"
            onClick={() => setOrientation(orientation === 'white' ? 'black' : 'white')}
          >
            Flip board
          </button>
          {!preview && !isGameOver(node.fen) && (
            <a className="button-link" href={playHash(node.fen, orientation)}>
              Play from here
            </a>
          )}
        </div>
      </div>
      {loadError && <p className="error">{loadError}</p>}
      <div className="analysis-page">
        <div className="study-position">
          <StudyBoard
            node={node}
            orientation={orientation}
            evaluation={analysis.evaluation}
            preview={preview}
            suggestion={analysis.suggestion}
            onMove={(move) => {
              const prefix = preview?.moves.slice(0, preview.step) ?? []
              play([...prefix, move])
            }}
          />
          {!preview && (
            <>
              <MoveControls {...analysis.controls} />
              <small className="muted board-hint">
                ← and → step through moves. Right-click and drag to draw an arrow.
              </small>
            </>
          )}
        </div>
        <div className="study-panel">
          <AnalysisPanel
            fen={node.fen}
            analysis={analysis}
            preview={preview}
            onPreview={setPreview}
            onPlay={play}
          />
          {!preview && (
            <section className="study-card">
              <div className="study-row">
                <strong>Board moves</strong>
                <button
                  className="link-button"
                  onClick={() => startFrom(createTree(DEFAULT_POSITION))}
                >
                  New board
                </button>
              </div>
              <MoveList tree={tree} currentId={currentId} onSelect={setCurrentId} />
              {node.move && (
                <div className="study-actions">
                  <button
                    className="quiet"
                    disabled={isMainLine(tree, currentId)}
                    onClick={() => setTree(makeMainLine(tree, currentId))}
                  >
                    Make main line
                  </button>
                  <button className="quiet" onClick={removeCurrentMove}>
                    Delete from here
                  </button>
                </div>
              )}
              <form className="load-form" onSubmit={load}>
                <textarea
                  aria-label="FEN or PGN"
                  placeholder="Paste a position (FEN) or game (PGN)"
                  rows={2}
                  value={loadText}
                  onChange={(event) => setLoadText(event.target.value)}
                />
                <button type="submit" disabled={loading || loadText.trim() === ''}>
                  {loading ? 'Loading…' : 'Load'}
                </button>
              </form>
            </section>
          )}
        </div>
      </div>
    </section>
  )
}
