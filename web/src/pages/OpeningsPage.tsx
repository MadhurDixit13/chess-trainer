import type { Move } from 'chess.js'
import { type ChangeEvent, type FormEvent, useEffect, useState } from 'react'
import { AnalysisPanel } from '../analysis/AnalysisPanel.tsx'
import type { Preview } from '../analysis/line.ts'
import { MoveList } from '../analysis/MoveList.tsx'
import { MoveControls, StudyBoard } from '../analysis/StudyBoard.tsx'
import { isMainLine, type MoveTree, treeFromPgn, uciMoves } from '../analysis/tree.ts'
import { useBoardAnalysis } from '../analysis/useBoardAnalysis.ts'
import {
  addRepertoireLine,
  deleteRepertoireLine,
  fetchRepertoire,
  importRepertoirePgn,
  promoteRepertoireLine,
  type Repertoire,
  type RepertoireName,
} from '../api.ts'
import { isGameOver, moveLabel } from '../board/rules.ts'
import { messageOf } from '../format.ts'
import { hashPath, useLocationHash } from '../location.ts'
import { MovesPlayed } from '../openings/MovesPlayed.tsx'
import {
  exportFileName,
  firstMoveFits,
  importSummary,
  moveCount,
  movesAfter,
  myChoices,
  nodeAt,
  REPERTOIRES,
  repertoireFromPath,
  repertoireHash,
} from '../openings/repertoire.ts'

// My opening repertoire, at #/openings. Each of its three parts has a path
// of its own, such as #/openings/black-e4, and is kept on the server as one
// PGN with side variations.
export function OpeningsPage() {
  const name = repertoireFromPath(hashPath(useLocationHash()))
  const [loaded, setLoaded] = useState<Repertoire | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let ignore = false
    fetchRepertoire(name).then(
      (repertoire) => {
        if (ignore) return
        setLoaded(repertoire)
        setError(null)
      },
      (caught: unknown) => {
        if (!ignore) setError(messageOf(caught))
      },
    )
    return () => {
      ignore = true
    }
  }, [name])

  return (
    <section className="study">
      <div className="study-heading">
        <div>
          <h2>Openings</h2>
          <span className="muted">
            The lines you’ve chosen to play, kept as PGN so any chess program
            can open them.
          </span>
        </div>
      </div>
      <div className="study-tabs repertoire-tabs">
        {REPERTOIRES.map((repertoire) => (
          <button
            key={repertoire.name}
            aria-pressed={repertoire.name === name}
            onClick={() => {
              window.location.hash = repertoireHash(repertoire.name)
            }}
          >
            {repertoire.title}
          </button>
        ))}
      </div>
      {error && <p className="error">{error}</p>}
      {loaded === null || loaded.name !== name ? (
        !error && <p className="muted">Loading…</p>
      ) : (
        // The key starts each repertoire with fresh state.
        <RepertoireView key={name} name={name} initial={loaded} />
      )}
    </section>
  )
}

// Saves text as a file, the way a download link would.
function download(fileName: string, text: string) {
  const url = URL.createObjectURL(new Blob([text], { type: 'application/x-chess-pgn' }))
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  link.click()
  // Some browsers drop the download if the link goes away at once.
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

type ViewProps = { name: RepertoireName; initial: Repertoire }

// One repertoire as a board and a tree. Playing a move adds it. The server
// makes every change and sends the repertoire back, so the tree on screen is
// always what's saved.
function RepertoireView({ name, initial }: ViewProps) {
  const [repertoire, setRepertoire] = useState(initial)
  const [tree, setTree] = useState<MoveTree>(() => treeFromPgn(initial))
  const [currentId, setCurrentId] = useState(0)
  const [preview, setPreview] = useState<Preview | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // What the last import did.
  const [notice, setNotice] = useState<string | null>(null)
  const [importText, setImportText] = useState('')
  // Live Stockfish starts off, since the table already has a score for each
  // move.
  const analysis = useBoardAnalysis(tree, currentId, true, preview, select, false)

  const node = tree[currentId]
  const path = uciMoves(tree, currentId)
  const total = moveCount(tree)
  const choices = myChoices(tree, repertoire.color)

  function select(id: number) {
    setPreview(null)
    setCurrentId(id)
  }

  // A rebuilt tree has new node ids, so the board's place is found again by
  // its moves.
  function show(next: Repertoire, at: string[]) {
    const nextTree = treeFromPgn(next)
    setRepertoire(next)
    setTree(nextTree)
    select(nodeAt(nextTree, at))
  }

  async function change(request: Promise<Repertoire>, at: string[]) {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      show(await request, at)
    } catch (caught) {
      setError(messageOf(caught))
    } finally {
      setBusy(false)
    }
  }

  // Follows moves from here, and saves any that are new.
  function play(moves: Move[]) {
    if (busy || moves.length === 0) return
    const line = [...path, ...moves.map((move) => move.lan)]
    const reached = nodeAt(tree, line)
    if (uciMoves(tree, reached).length === line.length) {
      select(reached)
      return
    }
    void change(addRepertoireLine(name, line), line)
  }

  // Adds a move and stays here, so several replies can be added in a row.
  function addFromTable(move: Move) {
    void change(addRepertoireLine(name, [...path, move.lan]), path)
  }

  function remove() {
    if (!node.move) return
    const after = movesAfter(tree, currentId)
    const label = moveLabel(node.move.before, node.move.san, true)
    const question =
      after === 0
        ? `Delete ${label}?`
        : `Delete ${label} and the ${after} ${after === 1 ? 'move' : 'moves'} after it?`
    if (!window.confirm(question)) return
    void change(deleteRepertoireLine(name, path), path.slice(0, -1))
  }

  async function importPgn(text: string) {
    setBusy(true)
    setError(null)
    setNotice(null)
    try {
      const report = await importRepertoirePgn(name, text)
      show(report.repertoire, path)
      setNotice(importSummary(report))
      setImportText('')
    } catch (caught) {
      setError(messageOf(caught))
    } finally {
      setBusy(false)
    }
  }

  async function importFile(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    // Cleared, so choosing the same file again still counts as a change.
    event.target.value = ''
    if (file) await importPgn(await file.text())
  }

  function submitImport(event: FormEvent) {
    event.preventDefault()
    void importPgn(importText)
  }

  return (
    <div className="analysis-page">
      <div className="study-position">
        <StudyBoard
          node={node}
          orientation={repertoire.color}
          evaluation={analysis.evaluation}
          suggestion={analysis.suggestion}
          preview={preview}
          onMove={(move) =>
            play([...(preview?.moves.slice(0, preview.step) ?? []), move])
          }
        />
        {!preview && <MoveControls {...analysis.controls} />}
        <small className="muted board-hint">
          Play a move to add it. ← and → step through the line.
        </small>
      </div>
      <div className="study-panel">
        <section className="study-card">
          <div className="study-row">
            <strong>
              {total === 0 ? 'No lines yet' : `${total} ${total === 1 ? 'move' : 'moves'}`}
            </strong>
            <button
              className="link-button"
              disabled={total === 0}
              onClick={() => download(exportFileName(name), repertoire.pgn)}
            >
              Export PGN
            </button>
          </div>
          {total === 0 ? (
            <p className="muted">
              Play a move on the board to start a line, or import a PGN below.
              A Lichess study works, with all its chapters.
            </p>
          ) : (
            <MoveList tree={tree} currentId={currentId} onSelect={select} />
          )}
          {node.move && (
            <div className="study-actions">
              <button
                className="quiet"
                disabled={busy || isMainLine(tree, currentId)}
                onClick={() => void change(promoteRepertoireLine(name, path), path)}
              >
                Make main line
              </button>
              <button className="quiet" disabled={busy} onClick={remove}>
                Delete from here
              </button>
            </div>
          )}
          {error && <p className="error">{error}</p>}
        </section>
        {!preview && !isGameOver(node.fen) && (
          <MovesPlayed
            fen={node.fen}
            color={repertoire.color}
            known={node.children.flatMap((id) => tree[id].move?.lan ?? [])}
            fits={(uci) => path.length > 0 || firstMoveFits(name, uci)}
            busy={busy}
            onAdd={addFromTable}
            onOpen={(move) => play([move])}
          />
        )}
        <AnalysisPanel
          fen={node.fen}
          analysis={analysis}
          preview={preview}
          onPreview={setPreview}
          onPlay={play}
          addTo="repertoire"
        />
        {choices.length > 0 && (
          <section className="study-card">
            <strong>More than one answer</strong>
            <p className="muted">
              In {choices.length === 1 ? 'this position' : 'these positions'} it’s
              your move and the repertoire has two or more. Drills will need
              one.
            </p>
            <div className="study-actions">
              {choices.map((id) => {
                const move = tree[id].move
                return (
                  <button key={id} className="quiet" onClick={() => select(id)}>
                    {move ? `After ${moveLabel(move.before, move.san, true)}` : 'At the start'}
                  </button>
                )
              })}
            </div>
          </section>
        )}
        <section className="study-card">
          <strong>Import</strong>
          <p className="muted">
            Importing adds lines and never removes any.
          </p>
          <form className="load-form" onSubmit={submitImport}>
            <textarea
              aria-label="PGN to import"
              placeholder="Paste a PGN"
              rows={2}
              value={importText}
              onChange={(event) => setImportText(event.target.value)}
            />
            <button type="submit" disabled={busy || importText.trim() === ''}>
              Import
            </button>
          </form>
          <label className="file-import">
            or choose a .pgn file{' '}
            <input
              type="file"
              accept=".pgn,text/plain"
              disabled={busy}
              onChange={(event) => void importFile(event)}
            />
          </label>
          {notice && <p>{notice}</p>}
        </section>
      </div>
    </div>
  )
}
