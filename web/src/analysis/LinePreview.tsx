import { useEffect, useMemo, useRef } from 'react'
import { moveLabel, positionStatus } from '../board/rules.ts'
import { describeMove, type Preview } from './line.ts'

type Props = {
  preview: Preview
  onChange: (preview: Preview | null) => void
  onAdd?: () => void
  // Where onAdd puts the moves.
  addTo?: string
}

export function LinePreview({ preview, onChange, onAdd, addTo = 'analysis' }: Props) {
  const { title, step, moves } = preview
  const descriptions = useMemo(() => moves.map(describeMove), [moves])
  const steps = useRef<HTMLDivElement>(null)
  useEffect(() => {
    const strip = steps.current
    const button = strip?.children[step]
    if (!strip || !(button instanceof HTMLElement)) return
    if (button.offsetTop < strip.scrollTop) strip.scrollTop = button.offsetTop
    const bottom = button.offsetTop + button.offsetHeight
    if (bottom > strip.scrollTop + strip.clientHeight) {
      strip.scrollTop = bottom - strip.clientHeight
    }
  }, [step])
  const next = moves[step]

  useEffect(() => {
    function navigate(event: KeyboardEvent) {
      if (event.key === 'Escape') {
        onChange(null)
        return
      }
      let target: number
      if (event.key === 'ArrowLeft') target = Math.max(0, step - 1)
      else if (event.key === 'ArrowRight') target = Math.min(moves.length, step + 1)
      else if (event.key === 'Home') target = 0
      else if (event.key === 'End') target = moves.length
      else return
      event.preventDefault()
      onChange({ ...preview, step: target })
    }
    window.addEventListener('keydown', navigate)
    return () => window.removeEventListener('keydown', navigate)
  }, [preview, step, moves.length, onChange])

  return (
    <section className="study-card preview">
      <div className="study-row">
        <span className="eyebrow">Line preview</span>
        <button className="link-button" onClick={() => onChange(null)}>
          {onAdd ? 'Back to analysis' : 'Back to game'} ×
        </button>
      </div>
      <h3>{title}</h3>
      <div aria-live="polite" className="step-description">
        {descriptions[step - 1] ?? positionStatus(moves[0].before)}
      </div>
      <div className="preview-controls">
        <button
          className="quiet"
          disabled={!step}
          onClick={() => onChange({ ...preview, step: step - 1 })}
        >
          ‹ Back
        </button>
        <span>{step} / {moves.length}</span>
        <button
          disabled={!next}
          onClick={() => onChange({ ...preview, step: step + 1 })}
        >
          {next ? `Next · ${next.san} ›` : 'End of line'}
        </button>
      </div>
      <div className="line-steps" ref={steps}>
        <button
          aria-pressed={step === 0}
          onClick={() => onChange({ ...preview, step: 0 })}
        >
          Start
        </button>
        {moves.map((move, index) => (
          <button
            key={index}
            aria-pressed={step === index + 1}
            onClick={() => onChange({ ...preview, step: index + 1 })}
            title={descriptions[index]}
          >
            {moveLabel(move.before, move.san, index === 0)}
          </button>
        ))}
      </div>
      {onAdd && (
        <button disabled={!step} onClick={onAdd}>
          Add {step === 1 ? 'this move' : `these ${step} moves`} to {addTo}
        </button>
      )}
      <small className="muted">
        {onAdd ? 'Previewing leaves your moves unchanged. ' :
          'Stockfish shows one possible continuation. '}
        Use ← and → to step through it. Esc closes the preview.
      </small>
    </section>
  )
}
