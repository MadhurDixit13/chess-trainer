import { useCallback, useEffect, useMemo, useState } from 'react'
import type { Preview } from './line.ts'
import { resultEvaluation, scoreEvaluation, UNKNOWN_EVALUATION } from './score.ts'
import { endOfLine, type MoveTree, pathTo, ROOT, uciMoves } from './tree.ts'
import { useLiveAnalysis } from './useLiveAnalysis.ts'

// A review uses saved scores until the player starts exploring.
export function useBoardAnalysis(
  tree: MoveTree,
  currentId: number,
  active: boolean,
  preview: Preview | null,
  select: (id: number) => void,
  startOn = true,
) {
  const [engineOn, setEngineOn] = useState(startOn)
  const moves = useMemo(() => uciMoves(tree, currentId), [tree, currentId])
  const live = useLiveAnalysis(tree[ROOT].fen, moves, active && engineOn)
  const best = live.current?.lines[0]
  const fen = tree[currentId].fen
  const result = useMemo(() => resultEvaluation(fen), [fen])
  const evaluation =
    result ?? (best ? scoreEvaluation(best.score) : UNKNOWN_EVALUATION)

  // After stepping back across a fork, Next should retrace the variation.
  const [trail, setTrail] = useState<{ tree: MoveTree; ids: number[] } | null>(null)
  const ids = active && trail?.tree === tree ? trail.ids : []
  const index = ids.indexOf(currentId)
  const nextId = index < 0 ? tree[currentId].children[0] : ids[index + 1]
  const lastId = index < 0 ? endOfLine(tree, currentId) : ids[ids.length - 1]
  const navigate = useCallback((id: number) => {
    if (active && index < 0) {
      setTrail({ tree, ids: pathTo(tree, lastId).map((node) => node.id) })
    }
    select(id)
  }, [active, index, tree, lastId, select])

  useEffect(() => {
    if (preview) return
    function step(event: KeyboardEvent) {
      const target = event.target
      if (
        target instanceof HTMLTextAreaElement ||
        (target instanceof HTMLInputElement && target.type !== 'checkbox')
      ) return

      let next: number | null
      if (event.key === 'ArrowLeft') next = tree[currentId].parentId
      else if (event.key === 'ArrowRight') next = nextId ?? null
      else if (event.key === 'Home') next = ROOT
      else if (event.key === 'End') next = lastId
      else return
      event.preventDefault()
      if (next !== null) navigate(next)
    }
    window.addEventListener('keydown', step)
    return () => window.removeEventListener('keydown', step)
  }, [tree, currentId, preview, nextId, lastId, navigate])

  return {
    controls: {
      previous: tree[currentId].parentId,
      next: nextId,
      last: lastId,
      select: navigate,
    },
    engineOn,
    setEngineOn,
    live,
    evaluation: engineOn ? evaluation : undefined,
    suggestion: best?.moves[0],
  }
}
