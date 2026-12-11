import { Chessground } from '@lichess-org/chessground'
import type { Api } from '@lichess-org/chessground/api'
import type { Config } from '@lichess-org/chessground/config'
import type { Color, Key, Role } from '@lichess-org/chessground/types'
import { Chess, type Move, type Square } from 'chess.js'
import { useEffect, useMemo, useRef, useState } from 'react'
import '@lichess-org/chessground/assets/chessground.base.css'
import '@lichess-org/chessground/assets/chessground.brown.css'
import '@lichess-org/chessground/assets/chessground.cburnett.css'
import './board.css'
import {
  castlingDestination,
  isPromotion,
  isSquare,
  legalDestinations,
  PROMOTION_ROLES,
  type PromotionPiece,
  playMove,
  promotionPickerSquares,
  sideToMove,
} from './rules.ts'

export type ArrowColor = 'green' | 'red' | 'blue' | 'yellow' | 'paleBlue'

export type Arrow = { from: Square; to: Square; color?: ArrowColor }

// A picture over one square, such as a review label's badge. `svg` draws in a
// 100 by 100 box that covers the square. Chessground inserts it as HTML, so it
// must never hold user input.
export type SquareMark = { square: Square; svg: string }

type BoardProps = {
  // chess.js throws on a bad FEN, so check outside input with validateFen.
  fen: string
  orientation?: Color
  lastMove?: [Square, Square]
  arrows?: Arrow[]
  marks?: SquareMark[]
  // The side the user may move. 'both' means whichever side is to move.
  player?: Color | 'both'
  // Without it the board only shows the position.
  onMove?: (move: Move) => void
}

type PendingPromotion = { fen: string; from: Square; to: Square }

// The page owns the game. The board shows `fen` and reports each legal move,
// and the page answers by passing the next FEN, or the same one to refuse.
export function Board({
  fen,
  orientation = 'white',
  lastMove,
  arrows = [],
  marks = [],
  player = 'both',
  onMove,
}: BoardProps) {
  const elementRef = useRef<HTMLDivElement>(null)
  const groundRef = useRef<Api | null>(null)
  const [pendingPromotion, setPendingPromotion] =
    useState<PendingPromotion | null>(null)
  // Counts moves made on the board. Bumping it re-renders the board, so the
  // pieces go back to `fen` when the page refuses a move.
  const [, setBoardMoveCount] = useState(0)
  const chess = useMemo(() => new Chess(fen), [fen])
  // A promotion started in an older position no longer applies. Clearing it
  // stops it from coming back if the page returns to that position.
  if (pendingPromotion !== null && pendingPromotion.fen !== fen) {
    setPendingPromotion(null)
  }
  const promotion = pendingPromotion?.fen === fen ? pendingPromotion : null

  function handleBoardMove(from: Key, dropped: Key) {
    if (!isSquare(from) || !isSquare(dropped)) return
    // Chessground has already moved the rook beside the king.
    const to = castlingDestination(chess, from, dropped)
    setBoardMoveCount((count) => count + 1)
    if (isPromotion(chess, from, to)) {
      setPendingPromotion({ fen, from, to })
      return
    }
    const move = playMove(fen, from, to)
    if (move) onMove?.(move)
  }

  function choosePromotion(piece: PromotionPiece) {
    if (!promotion) return
    setPendingPromotion(null)
    const move = playMove(fen, promotion.from, promotion.to, piece)
    if (move) onMove?.(move)
  }

  // Chessground empties this element, so React never renders into it.
  useEffect(() => {
    const element = elementRef.current
    if (!element) return
    const ground = Chessground(element, {
      fen,
      orientation,
      disableContextMenu: true,
      premovable: { enabled: false },
      movable: { free: false, showDests: true },
    })
    groundRef.current = ground
    return () => {
      ground.destroy()
      groundRef.current = null
    }
    // Only the first position. The effect below applies every later change.
  }, []) // eslint-disable-line react-hooks/exhaustive-deps

  // Runs after every render, since Chessground keeps its own copy of the state.
  useEffect(() => {
    const ground = groundRef.current
    if (!ground) return
    const turn = sideToMove(chess)
    const canMove =
      onMove !== undefined &&
      promotion === null &&
      (player === 'both' || player === turn)
    const config: Config = {
      orientation,
      turnColor: turn,
      check: chess.inCheck(),
      lastMove,
      movable: {
        color: canMove ? turn : undefined,
        dests: canMove ? legalDestinations(chess) : new Map(),
        events: { after: handleBoardMove },
      },
      drawable: {
        autoShapes: [
          ...arrows.map((arrow) => ({
            orig: arrow.from,
            dest: arrow.to,
            brush: arrow.color ?? 'green',
          })),
          ...marks.map((mark) => ({
            orig: mark.square,
            customSvg: { html: mark.svg },
          })),
        ],
      },
    }
    // A FEN makes Chessground erase the user's arrows, so send one only when
    // the pieces differ. Castling, en passant and promotion all need it.
    // During a promotion the pawn waits on its new square.
    if (promotion === null && fen.split(' ')[0] !== ground.getFen()) {
      config.fen = fen
    }
    ground.set(config)
  })

  return (
    <div className="board">
      <div ref={elementRef} className="board-ground" />
      {promotion && (
        <PromotionPicker
          to={promotion.to}
          color={sideToMove(chess)}
          orientation={orientation}
          onChoose={choosePromotion}
          onCancel={() => setPendingPromotion(null)}
        />
      )}
    </div>
  )
}

type PromotionPickerProps = {
  to: Square
  color: Color
  orientation: Color
  onChoose: (piece: PromotionPiece) => void
  onCancel: () => void
}

function PromotionPicker({
  to,
  color,
  orientation,
  onChoose,
  onCancel,
}: PromotionPickerProps) {
  useEffect(() => {
    const cancelOnEscape = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onCancel()
    }
    window.addEventListener('keydown', cancelOnEscape)
    return () => window.removeEventListener('keydown', cancelOnEscape)
  }, [onCancel])

  return (
    // A click anywhere but a choice puts the pawn back.
    <div className="promotion-picker cg-wrap" onClick={onCancel}>
      {promotionPickerSquares(to, orientation).map(({ piece, column, row }) => (
        <button
          key={piece}
          type="button"
          className="promotion-choice"
          style={{ left: `${column * 12.5}%`, top: `${row * 12.5}%` }}
          aria-label={`Promote to ${PROMOTION_ROLES[piece]}`}
          onClick={(event) => {
            event.stopPropagation()
            onChoose(piece)
          }}
        >
          <PieceImage role={PROMOTION_ROLES[piece]} color={color} />
        </button>
      ))}
    </div>
  )
}

// Chessground's piece images only match a <piece> tag, and React warns about
// unknown tags. Role and color come from fixed lists, never from user input.
function PieceImage({ role, color }: { role: Role; color: Color }) {
  return (
    <span
      className="piece-image"
      dangerouslySetInnerHTML={{ __html: `<piece class="${role} ${color}"></piece>` }}
    />
  )
}
