import type { Move } from 'chess.js'
import { LinePreview } from '../analysis/LinePreview.tsx'
import { advantage, describeMove, type Preview, replay } from '../analysis/line.ts'
import type { PlayerColor, Review } from '../api.ts'
import { moveLabel, positionStatus } from '../board/rules.ts'
import {
  compareChoices,
  gradeReason,
  LABEL_MARKS,
  LABEL_NAMES,
  needsReview,
  winChance,
} from './review.ts'

type Props = {
  review: Review
  color: PlayerColor
  ply: number
  move: Move | null
  fen: string
  preview: Preview | null
  onPreview: (preview: Preview | null) => void
}

export function MoveCoach({
  review, color, ply, move, fen, preview, onPreview,
}: Props) {
  const grade = review.moves.find((entry) => entry.ply === ply)
  const before = review.positions.find((position) => position.ply === ply - 1)
  const after = review.positions.find((position) => position.ply === ply)
  if (!move || !grade || !before || !after) {
    const first = after?.best_line[0]
    return (
      <section className="study-card">
        <h3>{move ? moveLabel(move.before, move.san, true) : 'Starting position'}</h3>
        <p>{positionStatus(fen)}</p>
        {first && <p>Stockfish suggests <strong>{first.san}</strong>.</p>}
        <p className="muted">
          {move ? 'This move hasn’t been scored yet.' :
            'Step forward or select a move to see its grade and alternatives.'}
        </p>
      </section>
    )
  }

  const white = move.color === 'w'
  const mine = white === (color === 'white')
  const side = white ? 'White' : 'Black'
  const replySide = white ? 'Black' : 'White'
  const best = replay(move.before, before.best_line)
  const replies = replay(fen, after.best_line)
  const alternative = best[0] && best[0].lan !== move.lan
  const playedTitle = `After ${move.san}`
  const drop = grade.win_percent_drop
  const played = [move, ...replies]
  const bestTitle = alternative ? `Instead · ${best[0].san}` : ''
  const comparison = alternative && !grade.mate && before.score && after.score &&
    needsReview(grade.label)
    ? compareChoices(move.san, best[0].san, before.score, after.score)
    : ''
  const mateScore = grade.mate === 'allowed' ? after.score : before.score
  const lines: Preview[] = []
  if (replies.length) lines.push({ title: playedTitle, moves: played, step: 2 })
  if (alternative) lines.push({ title: bestTitle, moves: best, step: 1 })

  if (preview) {
    return (
      <>
        <LinePreview preview={preview} onChange={onPreview} />
        {lines.length > 1 && (
          <div className="line-switch">
            {lines.map((line) => (
              <button
                key={line.title}
                aria-pressed={preview.title === line.title}
                onClick={() => onPreview({ ...line, step: 1 })}
              >
                {line.title}
              </button>
            ))}
          </div>
        )}
      </>
    )
  }

  return (
    <section className="study-card coach">
      <div className="study-row">
        <h3>{mine ? 'You' : side} played {moveLabel(move.before, move.san, true)}</h3>
        <strong className={`grade label-${grade.label}`}>
          {LABEL_MARKS[grade.label]} {LABEL_NAMES[grade.label]}
        </strong>
      </div>
      {comparison && <p className="comparison">{comparison}</p>}
      {grade.mate && mateScore?.mate != null && (
        <p>
          {advantage(mateScore)}
          {grade.mate === 'allowed' ? ` after ${move.san}` :
            alternative ? ` with ${best[0].san}` : ' before this move'}.
        </p>
      )}
      {after.score && (
        <div className="chances">
          <span>{mine ? 'Your' : side + '’s'} estimated win chance</span>
          <b>{winChance(before, white)} → {winChance(after, white)}</b>
          {drop !== 0 && (
            <span className={drop > 0 ? 'loss' : 'gain'}>
              {drop > 0 ? '−' : '+'}{Math.abs(drop).toFixed(1)} pts
            </span>
          )}
        </div>
      )}
      <p className="grade-reason">
        {move.san.endsWith('#') ? 'Checkmate ends the game.' : gradeReason(grade)}
      </p>
      {lines.map((line) => {
        const reply = line.title === playedTitle
        const first = line.moves[line.step - 1]
        const heading = reply ? `${replySide}’s best reply` :
          grade.label === 'best' ? 'Another mate' : 'Best move instead'
        return (
          <button
            className={`line-choice ${reply ? 'reply' : 'best'}`}
            key={line.title}
            onClick={() => onPreview(line)}
          >
            <span>
              <strong>{heading} · {first.san}</strong>
              <span>{describeMove(first)}</span>
            </span>
            <span className="preview-action">Show line ›</span>
          </button>
        )
      })}
      {lines.length > 0 && (
        <small className="muted">
          A line is one way the game could continue with both sides playing well.
        </small>
      )}
    </section>
  )
}
