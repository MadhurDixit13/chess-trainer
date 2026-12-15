import { GameList } from './ReviewPage.tsx'

const ACTIVITIES = [
  { name: 'Free analysis', hash: '#/review/board', piece: '♞',
    description: 'Start from a blank board or paste a game or position.' },
  { name: 'Puzzles', hash: '#/puzzles', piece: '♜',
    description: 'Solve a rated puzzle or practice a specific tactic.' },
  { name: 'Play', hash: '#/play', piece: '♚',
    description: 'Play a game against Maia or Stockfish.' },
]

export function HomePage() {
  return (
    <>
      <GameList recent />
      <div className="activities">
        {ACTIVITIES.map(({ name, hash, piece, description }) => (
          <a href={hash} key={name}>
            <span aria-hidden="true">{piece}</span>
            <strong>{name} ↗</strong>
            <p>{description}</p>
          </a>
        ))}
      </div>
    </>
  )
}
