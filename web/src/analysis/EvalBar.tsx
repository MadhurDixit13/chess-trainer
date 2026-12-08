import type { Color } from '@lichess-org/chessground/types'

type EvalBarProps = {
  // From 0 to 1.
  whiteChance: number
  label: string
  orientation: Color
}

// White's share grows from White's side of the board.
export function EvalBar({ whiteChance, label, orientation }: EvalBarProps) {
  return (
    <div
      className={orientation === 'black' ? 'eval-bar flipped' : 'eval-bar'}
      role="img"
      aria-label={`Evaluation ${label}`}
      title={label}
    >
      <div className="eval-bar-fill" style={{ flexBasis: `${whiteChance * 100}%` }} />
    </div>
  )
}
