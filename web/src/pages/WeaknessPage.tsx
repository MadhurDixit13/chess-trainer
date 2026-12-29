import { useEffect, useState } from 'react'
import {
  fetchWeaknessReport,
  type OpeningGroup,
  readGameFacts,
  type SyncProgress,
  type Tally,
  type WeaknessReport,
  type WeaknessWindow,
} from '../api.ts'
import { formatDate, messageOf } from '../format.ts'
import { puzzlesHash } from '../puzzles/puzzle.ts'
import { PHASE_NAMES } from '../review/review.ts'
import {
  costText,
  games,
  rateText,
  scoreText,
  shareText,
  variationName,
  WINDOW_NAMES,
  worstPhase,
} from '../weaknesses/weaknesses.ts'

// How many openings show before I ask for the rest.
const OPENINGS_SHOWN = 8

// The weakness report, at #/review/weaknesses: where my rated rapid games go
// wrong. Openings and time trouble come from every game. Mistakes by phase
// and hung pieces come from the reviewed games whose verdict I've seen.
export function WeaknessPage() {
  const [period, setPeriod] = useState<WeaknessWindow>('12m')
  // Set while the server reads games it hasn't seen yet.
  const [progress, setProgress] = useState<SyncProgress | null>(null)
  const [report, setReport] = useState<WeaknessReport | null>(null)
  const [error, setError] = useState<string | null>(null)
  // Bumped to try again after an error.
  const [attempt, setAttempt] = useState(0)

  useEffect(() => {
    let ignore = false
    async function load() {
      try {
        // The server reads a batch of games per request, so there's
        // progress to show. Later visits find nothing left to read.
        let read = await readGameFacts()
        while (!ignore && read.done < read.total) {
          setProgress(read)
          const next = await readGameFacts()
          // A batch that read nothing would never end the loop.
          if (next.done <= read.done) break
          read = next
        }
        if (ignore) return
        setProgress(null)
        const loaded = await fetchWeaknessReport(period)
        if (ignore) return
        setReport(loaded)
        setError(null)
      } catch (caught) {
        if (ignore) return
        setProgress(null)
        setError(messageOf(caught))
      }
    }
    void load()
    return () => {
      ignore = true
    }
  }, [period, attempt])

  return (
    <section className="study">
      <div className="study-heading">
        <div>
          <a className="breadcrumb" href="#/review">‹ All games</a>
          <h2>Weakness report</h2>
          <span className="muted">
            Where your rated rapid games go wrong
            {report && `, from ${games(report.games)}`}
            {report?.since != null && ` since ${formatDate(report.since)}`}.
          </span>
        </div>
        <select
          aria-label="Period"
          value={period}
          onChange={(event) => setPeriod(event.target.value as WeaknessWindow)}
        >
          {Object.entries(WINDOW_NAMES).map(([value, name]) => (
            <option key={value} value={value}>{name}</option>
          ))}
        </select>
      </div>
      {error && (
        <p className="error">
          {error}{' '}
          <button className="quiet" onClick={() => setAttempt(attempt + 1)}>
            Try again
          </button>
        </p>
      )}
      {progress && (
        <p className="review-progress">
          <progress value={progress.done} max={progress.total} /> Reading your
          games: {progress.done.toLocaleString()} of{' '}
          {progress.total.toLocaleString()}
        </p>
      )}
      {report === null ? (
        !error && !progress && <p className="muted">Loading…</p>
      ) : report.games === 0 ? (
        <section className="study-card">
          <h3>No games in this period</h3>
          <p>
            The report covers rated rapid games.{' '}
            <a href="#/settings">Import your Chess.com games</a> or pick a
            longer period.
          </p>
        </section>
      ) : (
        // The key resets "Show all" when the period changes.
        <ReportCards key={report.window} report={report} />
      )}
    </section>
  )
}

function ReportCards({ report }: { report: WeaknessReport }) {
  return (
    <>
      {report.missing_games > 0 && (
        <p className="muted">
          {games(report.missing_games)} couldn’t be read yet and are left out.
        </p>
      )}
      <OpeningsCard openings={report.openings} />
      <div className="report-grid">
        <TimeTroubleCard report={report} />
        <PhasesCard reviewed={report.reviewed} />
        <HungPiecesCard reviewed={report.reviewed} />
      </div>
    </>
  )
}

function OpeningsCard({ openings }: { openings: WeaknessReport['openings'] }) {
  const [showAll, setShowAll] = useState(false)
  const { white, black, groups } = openings
  const shown = showAll ? groups : groups.slice(0, OPENINGS_SHOWN)
  return (
    <section className="study-card">
      <h3>Openings</h3>
      <p>
        You score {scoreText(white.score)} with White and{' '}
        {scoreText(black.score)} with Black. The last column is how many
        points each opening cost you against that average, the costliest
        first.
      </p>
      {groups.length === 0 ? (
        <p className="muted">
          No opening has 10 games in this period yet. Pick a longer one.
        </p>
      ) : (
        <table className="report-table">
          <thead>
            <tr>
              <th />
              <th>Games</th>
              <th>Score</th>
              <th>Against average</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((group) => (
              <OpeningRow key={`${group.color} ${group.family}`} group={group} />
            ))}
          </tbody>
        </table>
      )}
      {groups.length > OPENINGS_SHOWN && (
        <button className="quiet" onClick={() => setShowAll(!showAll)}>
          {showAll ? 'Show fewer' : `Show all ${groups.length} openings`}
        </button>
      )}
      {openings.other_games > 0 && (
        <small className="muted">
          {games(openings.other_games)} in openings you’ve played fewer than
          10 times aren’t listed.
        </small>
      )}
    </section>
  )
}

function OpeningRow({ group }: { group: OpeningGroup }) {
  const cost = group.points_lost
  return (
    <tr>
      <th scope="row">
        <span className="side-piece" aria-hidden="true">
          {group.color === 'white' ? '♙' : '♟'}
        </span>{' '}
        {group.family}{' '}
        <span className="muted">as {group.color === 'white' ? 'White' : 'Black'}</span>
        {group.variations.slice(0, 3).map((line) => (
          <small key={line.name}>
            {variationName(group.family, line.name)}: {games(line.games)},{' '}
            {scoreText(line.score)}
          </small>
        ))}
      </th>
      <td>{group.games}</td>
      <td>{scoreText(group.score)}</td>
      <td className={cost > 0 ? 'loss' : cost < 0 ? 'gain' : undefined}>
        {costText(cost)} pts
      </td>
    </tr>
  )
}

function TallyRow({ name, tally }: { name: string; tally: Tally }) {
  return (
    <tr>
      <th scope="row">{name}</th>
      <td>{tally.games}</td>
      <td>{scoreText(tally.score)}</td>
    </tr>
  )
}

function TimeTroubleCard({ report }: { report: WeaknessReport }) {
  const { low, rest, lost_on_time: lostOnTime } = report.time_trouble
  const { low_clock: lowClock, enough_clock: enoughClock } = report.reviewed
  const timed = low.games + rest.games
  return (
    <section className="study-card">
      <h3>Time trouble</h3>
      <p>
        Your clock fell under a tenth of its starting time in{' '}
        <strong>{shareText(low.games, timed)}</strong> of your games.
      </p>
      <table className="report-table">
        <thead>
          <tr>
            <th />
            <th>Games</th>
            <th>Score</th>
          </tr>
        </thead>
        <tbody>
          <TallyRow name="Clock ran low" tally={low} />
          <TallyRow name="Time in hand" tally={rest} />
        </tbody>
      </table>
      <p>You lost {games(lostOnTime)} on time.</p>
      {lowClock.moves > 0 && (
        <small className="muted">
          In your reviewed games you made {rateText(lowClock)} mistakes per 100
          moves with the clock low, and {rateText(enoughClock)} with time in
          hand.
        </small>
      )}
    </section>
  )
}

type ReviewedProps = { reviewed: WeaknessReport['reviewed'] }

// Says where the Stockfish parts come from, or how to get them.
function ReviewedSource({ reviewed }: ReviewedProps) {
  if (reviewed.games === 0) {
    return (
      <p className="muted">
        This needs Stockfish. <a href="#/review">Review a game</a> from this
        period and see its verdict to fill it in.
      </p>
    )
  }
  return (
    <small className="muted">
      From {games(reviewed.games)} you’ve reviewed. More reviews make this
      steadier.
    </small>
  )
}

function PhasesCard({ reviewed }: ReviewedProps) {
  const worst = worstPhase(reviewed.phases)
  return (
    <section className="study-card">
      <h3>Mistakes by phase</h3>
      {reviewed.games > 0 && (
        <table className="report-table">
          <thead>
            <tr>
              <th />
              <th>Mistakes</th>
              <th>Your moves</th>
              <th>Per 100</th>
            </tr>
          </thead>
          <tbody>
            {reviewed.phases.map((count) => (
              <tr key={count.phase}>
                <th scope="row">{PHASE_NAMES[count.phase]}</th>
                <td>{count.mistakes}</td>
                <td>{count.moves}</td>
                <td className={count.phase === worst ? 'loss' : undefined}>
                  {rateText(count)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {worst && (
        <p>
          <a href={puzzlesHash([worst])}>
            Practice {PHASE_NAMES[worst].toLowerCase()} puzzles →
          </a>
        </p>
      )}
      <ReviewedSource reviewed={reviewed} />
    </section>
  )
}

function HungPiecesCard({ reviewed }: ReviewedProps) {
  const { hung, mistakes } = reviewed
  return (
    <section className="study-card">
      <h3>Hung pieces</h3>
      {reviewed.games > 0 && (
        <>
          <p>
            <strong>{hung}</strong> of your {mistakes}{' '}
            {mistakes === 1 ? 'mistake' : 'mistakes'} (
            {shareText(hung, mistakes)}) lost material to the very next move.
          </p>
          <small className="muted">
            That’s two pawns’ worth or more, such as a piece for a pawn, which
            you couldn’t win straight back.
          </small>
          {hung > 0 && (
            <p>
              <a href={puzzlesHash(['hangingPiece'])}>
                Practice hanging-piece puzzles →
              </a>
            </p>
          )}
        </>
      )}
      <ReviewedSource reviewed={reviewed} />
    </section>
  )
}
