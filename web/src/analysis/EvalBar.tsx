import type { Color } from '@lichess-org/chessground/types'

type EvalBarProps = {
  // From 0 to 1.
  whiteChance: number
  // The full score, read out and shown on hover.
  label: string
  // The short score written on the bar.
  barLabel: string
  orientation: Color
}

// White's share grows from White's side of the board. The score sits at the
// end of the side that's ahead.
export function EvalBar({ whiteChance, label, barLabel, orientation }: EvalBarProps) {
  const leader: Color = whiteChance >= 0.5 ? 'white' : 'black'
  return (
    <div
      className={orientation === 'black' ? 'eval-bar flipped' : 'eval-bar'}
      role="img"
      aria-label={`Evaluation ${label}`}
      title={label}
    >
      <div className="eval-bar-fill" style={{ flexBasis: `${whiteChance * 100}%` }} />
      <span className={`eval-bar-label ${leader}`}>{barLabel}</span>
    </div>
  )
}
