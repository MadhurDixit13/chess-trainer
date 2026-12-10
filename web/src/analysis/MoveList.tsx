import { type ReactNode, useEffect, useMemo, useRef } from 'react'
import type { Label } from '../api.ts'
import { LABEL_MARKS } from '../review/review.ts'
import { type MoveTree, treeTokens } from './tree.ts'

type MoveListProps = {
  tree: MoveTree
  currentId: number
  onSelect: (nodeId: number) => void
  // A review's labels, keyed by node id. Labels with a symbol mark the move.
  labels?: ReadonlyMap<number, Label>
}

export function MoveList({ tree, currentId, onSelect, labels }: MoveListProps) {
  const tokens = useMemo(() => treeTokens(tree), [tree])
  const listRef = useRef<HTMLDivElement>(null)
  const currentRef = useRef<HTMLButtonElement>(null)

  // Scrolls the list, not the page, to keep the current move in view.
  useEffect(() => {
    const list = listRef.current
    const move = currentRef.current
    if (!list || !move) return
    if (move.offsetTop < list.scrollTop) {
      list.scrollTop = move.offsetTop
    } else {
      const moveBottom = move.offsetTop + move.offsetHeight
      if (moveBottom > list.scrollTop + list.clientHeight) {
        list.scrollTop = moveBottom - list.clientHeight
      }
    }
  }, [currentId, tokens])

  if (tokens.length === 0) {
    return <p className="move-list muted">No moves yet. Play one on the board.</p>
  }

  const items: ReactNode[] = []
  let variationDepth = 0
  for (const [index, token] of tokens.entries()) {
    if (token.kind === 'open') {
      variationDepth += 1
      items.push(<span key={index} className="variation-bracket">(</span>)
    } else if (token.kind === 'close') {
      variationDepth -= 1
      items.push(<span key={index} className="variation-bracket">)</span>)
    } else {
      const isCurrent = token.nodeId === currentId
      const label = labels?.get(token.nodeId)
      const mark = label && LABEL_MARKS[label]
      items.push(
        <button
          key={index}
          type="button"
          ref={isCurrent ? currentRef : undefined}
          className={[
            'tree-move',
            variationDepth > 0 ? 'in-variation' : '',
            isCurrent ? 'current' : '',
            mark ? `label-${label}` : '',
          ].join(' ')}
          aria-current={isCurrent ? 'step' : undefined}
          onClick={() => onSelect(token.nodeId)}
        >
          {token.label}
          {mark}
        </button>,
      )
    }
  }
  return (
    <div className="move-list" ref={listRef}>
      {items}
    </div>
  )
}
