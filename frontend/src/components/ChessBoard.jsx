import { useMemo, useState } from 'react'
import { Chess } from 'chess.js'

const FILES = 'abcdefgh'

function squareName(file, rank) {
  return `${FILES[file]}${rank + 1}`
}

function pieceColors(color) {
  return color === 'w'
    ? { fill: '#f8fafc', stroke: '#0f172a' }
    : { fill: '#0f172a', stroke: '#e2e8f0' }
}

function pieceProps(color) {
  const c = pieceColors(color)
  return {
    fill: c.fill,
    stroke: c.stroke,
    strokeWidth: 1.5,
    strokeLinecap: 'round',
    strokeLinejoin: 'round',
  }
}

const PIECE_ART = {
  p: (c) => (
    <>
      <path {...pieceProps(c)} d="M15.5 34h14l-2.2 5.5h-9.6z" />
      <path {...pieceProps(c)} d="M22.5 18c-4 0-7 3-7 7v8h14v-8c0-4-3-7-7-7z" />
      <circle {...pieceProps(c)} cx="22.5" cy="12.5" r="4.6" />
    </>
  ),
  r: (c) => (
    <>
      <path {...pieceProps(c)} d="M16 8h3v5h-3zM20.5 8h4v5h-4zM25 8h4v5h-4zM16 13h13v20H16z" />
      <path {...pieceProps(c)} d="M14 36h17l-2.2 5H16.2z" />
      <path d="M16 13h13M16 18h13M16 23h13M16 28h13M16 33h13" fill="none" stroke={pieceColors(c).stroke} strokeWidth="1" opacity="0.45" />
    </>
  ),
  n: (c) => (
    <>
      <path {...pieceProps(c)} d="M30 35c-1-6-4-10-9-13l2-6c-4-1-8 0-10 3l-1-4c-1-2-4-2-5 0l1 4c-3 1-5 3-5 6 0 3 2 5 5 5h17c3 0 5-1 6-3z" />
      <path d="M21 12l4 7M25 13l3 6" fill="none" stroke={pieceColors(c).stroke} strokeWidth="1.4" strokeLinecap="round" opacity="0.7" />
      <circle cx="30" cy="24" r="1.4" fill={pieceColors(c).stroke} />
    </>
  ),
  b: (c) => (
    <>
      <path {...pieceProps(c)} d="M15.5 35h14l-2.2 5h-9.6z" />
      <path {...pieceProps(c)} d="M22.5 6c-5.5 4.5-9 9.5-9 15 0 5.5 2.5 9 5 11h8c2.5-2 5-5.5 5-11 0-5.5-3.5-10.5-9-15z" />
      <path d="M18.5 20.5l8-3.8" fill="none" stroke={pieceColors(c).stroke} strokeWidth="2" strokeLinecap="round" />
    </>
  ),
  q: (c) => (
    <>
      <path {...pieceProps(c)} d="M12 23L14.5 13l4.5 7L22.5 9l3.5 11 4.5-7L33 23z" />
      <path {...pieceProps(c)} d="M16.5 27h12v6.5h-12z" />
      <path {...pieceProps(c)} d="M14.5 36h16l-2.2 5h-11.6z" />
      <circle cx="14.5" cy="12" r="1.6" {...pieceProps(c)} />
      <circle cx="30.5" cy="12" r="1.6" {...pieceProps(c)} />
      <circle cx="22.5" cy="7.5" r="1.6" {...pieceProps(c)} />
    </>
  ),
  k: (c) => (
    <>
      <path {...pieceProps(c)} d="M21 4h3v4h4v3h-4v4h-3v-4h-4V8h4z" />
      <path {...pieceProps(c)} d="M15 21l2.5-7 3.5 5L22.5 14l4 5 3.5-5L33 21z" />
      <path {...pieceProps(c)} d="M16 27h13v6.5H16z" />
      <path {...pieceProps(c)} d="M14.5 36h16l-2.2 5h-11.6z" />
    </>
  ),
}

function PieceIcon({ code }) {
  const color = code[0]
  const type = code[1]
  const art = PIECE_ART[type]
  if (!art) return null
  return (
    <svg viewBox="0 0 45 45" className={`piece-svg ${color}`} aria-hidden="true" focusable="false">
      {art(color)}
    </svg>
  )
}

export default function ChessBoard({
  fen,
  lastMoves = [],
  hintMove = null,
  interactive = true,
  orientation = 'turn',
  onMoveAttempt,
}) {
  const [selected, setSelected] = useState(null)
  const [dragSquare, setDragSquare] = useState(null)
  const chess = useMemo(() => new Chess(fen), [fen])
  const boardOrientation = orientation === 'turn' ? chess.turn() : orientation

  const files = boardOrientation === 'white' ? [...FILES] : [...FILES].reverse()
  const ranks = boardOrientation === 'white' ? [7, 6, 5, 4, 3, 2, 1, 0] : [0, 1, 2, 3, 4, 5, 6, 7]

  const legalTargets = useMemo(() => {
    if (!selected || !interactive) return new Map()
    try {
      const moves = chess.moves({ square: selected, verbose: true })
      return new Map(moves.map((move) => [move.to, move]))
    } catch {
      return new Map()
    }
  }, [chess, selected, interactive])

  const lastMoveSet = useMemo(() => {
    const set = new Set()
    lastMoves.forEach((move) => {
      if (move?.from) set.add(move.from)
      if (move?.to) set.add(move.to)
    })
    return set
  }, [lastMoves])

  const checkedSquare = useMemo(() => {
    if (!chess.inCheck()) return null
    const turn = chess.turn()
    for (const rank of [8, 7, 6, 5, 4, 3, 2, 1]) {
      for (const file of FILES) {
        const square = `${file}${rank}`
        const piece = chess.get(square)
        if (piece?.type === 'k' && piece.color === turn) return square
      }
    }
    return null
  }, [chess])

  function isPromotion(from, to) {
    const piece = chess.get(from)
    return piece?.type === 'p' && (to[1] === '8' || to[1] === '1')
  }

  function attemptMove(from, to) {
    if (!interactive || !onMoveAttempt) return
    const promotion = isPromotion(from, to) ? 'q' : undefined
    onMoveAttempt({ from, to, promotion })
    setSelected(null)
  }

  function handleSquareClick(square) {
    if (!interactive) return
    const piece = chess.get(square)
    const turn = chess.turn()

    if (selected) {
      if (square === selected) {
        setSelected(null)
        return
      }
      if (legalTargets.has(square)) {
        attemptMove(selected, square)
        return
      }
    }

    if (piece && piece.color === turn) {
      setSelected(square)
    } else {
      setSelected(null)
    }
  }

  function handleDrop(event, square) {
    event.preventDefault()
    const from = event.dataTransfer.getData('text/plain') || dragSquare
    setDragSquare(null)
    if (!from || from === square) return
    const piece = chess.get(from)
    if (!piece || piece.color !== chess.turn()) return
    const promotion = isPromotion(from, square) ? 'q' : ''
    const legal = chess.moves({ square: from, verbose: true }).some(
      (move) => move.to === square && (move.promotion || '') === promotion,
    )
    if (!legal) return
    attemptMove(from, square)
  }

  return (
    <div className={`chess-board orientation-${boardOrientation}`}>
      {ranks.map((rank) =>
        files.map((file, fileIndex) => {
          const square = squareName(fileIndex, rank)
          const piece = chess.get(square)
          const isLight = (fileIndex + rank) % 2 === 1
          const isSelected = selected === square
          const isLegalTarget = legalTargets.has(square)
          const isLastMove = lastMoveSet.has(square)
          const isHint = hintMove && (hintMove.from === square || hintMove.to === square)
          const pieceCode = piece ? `${piece.color}${piece.type}` : ''
          const canDrag = interactive && piece && piece.color === chess.turn()

          return (
            <div
              key={square}
              className={`square ${isLight ? 'light' : 'dark'} ${isSelected ? 'selected' : ''} ${isLastMove ? 'last-move' : ''} ${isHint ? 'hint-square' : ''} ${checkedSquare === square ? 'check' : ''}`}
              onClick={() => handleSquareClick(square)}
              onDragOver={(event) => event.preventDefault()}
              onDrop={(event) => handleDrop(event, square)}
            >
              {fileIndex === 0 && <span className="coordinate rank">{rank + 1}</span>}
              {rank === ranks[ranks.length - 1] && <span className="coordinate file">{file}</span>}
              {piece && (
                <span
                  className={`piece ${piece.color} ${canDrag ? 'draggable' : ''}`}
                  draggable={Boolean(canDrag)}
                  onDragStart={(event) => {
                    if (!canDrag) return
                    setDragSquare(square)
                    setSelected(square)
                    event.dataTransfer.setData('text/plain', square)
                    event.dataTransfer.effectAllowed = 'move'
                  }}
                  onDragEnd={() => setDragSquare(null)}
                >
                  <PieceIcon code={pieceCode} />
                </span>
              )}
              {isLegalTarget && <span className={`move-dot ${legalTargets.get(square)?.flags?.includes('c') ? 'capture' : ''}`} />}
            </div>
          )
        }),
      )}
    </div>
  )
}
