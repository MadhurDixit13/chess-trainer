import type { Color } from '@lichess-org/chessground/types'
import { Chess, DEFAULT_POSITION, type Move, validateFen } from 'chess.js'
import { type FormEvent, useEffect, useMemo, useState } from 'react'
import { type AnalysisUpdate, fetchGameReview, parsePgn } from '../api.ts'
import { EngineLines } from '../analysis/EngineLines.tsx'
import { EvalBar } from '../analysis/EvalBar.tsx'
import { MoveList } from '../analysis/MoveList.tsx'
import {
  type Evaluation,
  resultEvaluation,
  scoreEvaluation,
  UNKNOWN_EVALUATION,
} from '../analysis/score.ts'
import {
  addMove,
  createTree,
  deleteMove,
  endOfLine,
  isMainLine,
  type MoveTree,
  makeMainLine,
  ROOT,
  treeFromMainLine,
  treeFromPgn,
  uciMoves,
} from '../analysis/tree.ts'
import { useLiveAnalysis } from '../analysis/useLiveAnalysis.ts'
import { type Arrow, Board } from '../board/Board.tsx'
import { isSquare, playUci, positionStatus } from '../board/rules.ts'
import { messageOf } from '../format.ts'
import { hashParam, useLocationHash } from '../location.ts'
import { playHash } from '../play/game.ts'

// A finished game has a result. Otherwise the best line decides, if there is one.
function evaluate(fen: string, analysis: AnalysisUpdate | null): Evaluation {
  const best = analysis?.lines[0]
  return (
    resultEvaluation(fen) ?? (best ? scoreEvaluation(best.score) : UNKNOWN_EVALUATION)
  )
}

// The first move of each line, brightest for the best.
function engineArrows(analysis: AnalysisUpdate | null): Arrow[] {
  const arrows: Arrow[] = []
  for (const line of analysis?.lines ?? []) {
    const uci = line.moves[0]?.uci ?? ''
    const from = uci.slice(0, 2)
    const to = uci.slice(2, 4)
    if (isSquare(from) && isSquare(to)) {
      arrows.push({ from, to, color: line.rank === 1 ? 'blue' : 'paleBlue' })
    }
  }
  return arrows
}

// A FEN has eight ranks split by slashes and no PGN tags.
function looksLikeFen(text: string): boolean {
  return !text.includes('[') && text.split('/').length === 8
}

export function AnalysisPage() {
  const [tree, setTree] = useState<MoveTree>(() => createTree(DEFAULT_POSITION))
  const [currentId, setCurrentId] = useState(ROOT)
  const [orientation, setOrientation] = useState<Color>('white')
  const [engineOn, setEngineOn] = useState(true)
  const [loadText, setLoadText] = useState('')
  const [loadError, setLoadError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  // A saved game, as in #/analysis?game=12 for one from the Play page, or
  // #/analysis?source=chesscom&game=<uuid>&ply=14 to start at a position.
  const hash = useLocationHash()
  const gameParam = hashParam(hash, 'game')
  const sourceParam = hashParam(hash, 'source') === 'chesscom' ? 'chesscom' : 'bot'
  const plyParam = Number(hashParam(hash, 'ply') ?? ROOT)

  useEffect(() => {
    if (gameParam === null) return
    let ignore = false
    fetchGameReview(sourceParam, gameParam)
      .then((game) => {
        if (ignore) return
        const loaded = treeFromMainLine(game.start_fen, game.moves)
        setTree(loaded)
        // A node's id is its ply in a game without variations.
        setCurrentId(Number.isInteger(plyParam) && loaded[plyParam] ? plyParam : ROOT)
        setOrientation(game.color)
        setLoadError(null)
      })
      .catch((caught: unknown) => {
        if (!ignore) setLoadError(messageOf(caught))
      })
    return () => {
      ignore = true
    }
  }, [gameParam, sourceParam, plyParam])

  const node = tree[currentId]
  const moves = useMemo(() => uciMoves(tree, currentId), [tree, currentId])
  const live = useLiveAnalysis(tree[ROOT].fen, moves, engineOn)
  const evaluation = evaluate(node.fen, live.current ?? live.latest)
  const gameOver = useMemo(() => new Chess(node.fen).isGameOver(), [node.fen])

  function startFrom(newTree: MoveTree) {
    setTree(newTree)
    setCurrentId(ROOT)
    setLoadError(null)
  }

  function play(move: Move) {
    const added = addMove(tree, currentId, move)
    setTree(added.tree)
    setCurrentId(added.nodeId)
  }

  function playLine(line: string[]) {
    let next = tree
    let nodeId = currentId
    for (const uci of line) {
      const move = playUci(next[nodeId].fen, uci)
      if (move === null) break
      const added = addMove(next, nodeId, move)
      next = added.tree
      nodeId = added.nodeId
    }
    setTree(next)
    setCurrentId(nodeId)
  }

  function removeCurrentMove() {
    if (node.parentId === null) return
    setTree(deleteMove(tree, currentId))
    setCurrentId(node.parentId)
  }

  // Arrow keys step through the moves, unless the user is typing.
  useEffect(() => {
    function step(event: KeyboardEvent) {
      const target = event.target
      const typing =
        target instanceof HTMLTextAreaElement ||
        (target instanceof HTMLInputElement && target.type !== 'checkbox')
      if (typing) return
      const current = tree[currentId]
      let nextId: number | null = null
      if (event.key === 'ArrowLeft') nextId = current.parentId
      else if (event.key === 'ArrowRight') nextId = current.children[0] ?? null
      else if (event.key === 'Home') nextId = ROOT
      else if (event.key === 'End') nextId = endOfLine(tree, currentId)
      if (nextId === null) return
      event.preventDefault()
      setCurrentId(nextId)
    }
    window.addEventListener('keydown', step)
    return () => window.removeEventListener('keydown', step)
  }, [tree, currentId])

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
    <section className="analysis-page">
      <div className="analysis-board">
        {engineOn && (
          <EvalBar
            whiteChance={evaluation.whiteChance}
            label={evaluation.label}
            barLabel={evaluation.barLabel}
            orientation={orientation}
          />
        )}
        <Board
          fen={node.fen}
          orientation={orientation}
          lastMove={node.move ? [node.move.from, node.move.to] : undefined}
          arrows={engineOn ? engineArrows(live.current) : []}
          onMove={play}
        />
      </div>
      <div className="analysis-panel">
        <p className="board-status">
          {engineOn && <span className="eval-label">{evaluation.label}</span>}
          {positionStatus(node.fen)}
        </p>
        <div className="board-buttons">
          <button
            type="button"
            aria-label="First move"
            onClick={() => setCurrentId(ROOT)}
          >
            ⏮
          </button>
          <button
            type="button"
            aria-label="Previous move"
            disabled={node.parentId === null}
            onClick={() => node.parentId !== null && setCurrentId(node.parentId)}
          >
            ◀
          </button>
          <button
            type="button"
            aria-label="Next move"
            disabled={node.children.length === 0}
            onClick={() => setCurrentId(node.children[0])}
          >
            ▶
          </button>
          <button
            type="button"
            aria-label="Last move"
            onClick={() => setCurrentId(endOfLine(tree, currentId))}
          >
            ⏭
          </button>
          <button
            type="button"
            onClick={() =>
              setOrientation(orientation === 'white' ? 'black' : 'white')
            }
          >
            Flip
          </button>
        </div>

        <label className="engine-toggle">
          <input
            type="checkbox"
            checked={engineOn}
            onChange={(event) => setEngineOn(event.target.checked)}
          />
          Stockfish
        </label>
        {engineOn &&
          (live.error ? (
            <p className="engine-lines error">{live.error}</p>
          ) : (
            <EngineLines fen={node.fen} analysis={live.current} onPlay={playLine} />
          ))}

        <MoveList tree={tree} currentId={currentId} onSelect={setCurrentId} />
        <div className="board-buttons">
          <button
            type="button"
            disabled={isMainLine(tree, currentId)}
            onClick={() => setTree(makeMainLine(tree, currentId))}
          >
            Make main line
          </button>
          <button
            type="button"
            disabled={node.parentId === null}
            onClick={removeCurrentMove}
          >
            Delete from here
          </button>
          <button type="button" onClick={() => startFrom(createTree(DEFAULT_POSITION))}>
            New board
          </button>
        </div>
        {!gameOver && (
          <div className="board-buttons">
            {/* I play the side at the bottom of the board. */}
            <a className="button-link" href={playHash(node.fen, orientation)}>
              Play from here
            </a>
          </div>
        )}

        <form className="load-form" onSubmit={load}>
          <textarea
            aria-label="FEN or PGN"
            placeholder="Paste a FEN or a PGN"
            rows={3}
            value={loadText}
            onChange={(event) => setLoadText(event.target.value)}
          />
          <button type="submit" disabled={loading || loadText.trim() === ''}>
            {loading ? 'Loading…' : 'Load'}
          </button>
        </form>
        {loadError && <p className="error">{loadError}</p>}
        <p className="muted">
          ← and → step through the moves. Right-click and drag to draw an arrow.
        </p>
      </div>
    </section>
  )
}
