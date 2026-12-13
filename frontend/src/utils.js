import { Chess } from 'chess.js'

const PIECE_ORDER = { q: 0, r: 1, b: 2, n: 3, p: 4 }
const GLYPHS = { k: '♚', q: '♛', r: '♜', b: '♝', n: '♞', p: '♟' }

export function fenTurn(fen) {
  return fen?.split(' ')[1] || 'w'
}

export function getCapturedPieces(initialFen, currentFen) {
  const before = new Chess(initialFen)
  const after = new Chess(currentFen)
  const captured = { w: [], b: [] }
  for (const color of ['w', 'b']) {
    for (const type of ['p', 'n', 'b', 'r', 'q', 'k']) {
      const beforeCount = before.board().flat().filter((p) => p?.color === color && p.type === type).length
      const afterCount = after.board().flat().filter((p) => p?.color === color && p.type === type).length
      const diff = Math.max(0, beforeCount - afterCount)
      for (let i = 0; i < diff; i += 1) captured[color].push(type)
    }
  }
  const sortTypes = (types) => types.sort((a, b) => PIECE_ORDER[a] - PIECE_ORDER[b]).map((type) => GLYPHS[type])
  return {
    byWhite: sortTypes(captured.b),
    byBlack: sortTypes(captured.w),
  }
}

export function moveToUci(move) {
  return `${move.from}${move.to}${move.promotion || ''}`
}

export function formatTime(seconds) {
  const safe = Math.max(0, Math.ceil(seconds))
  const minutes = Math.floor(safe / 60)
  const secs = safe % 60
  return `${minutes}:${String(secs).padStart(2, '0')}`
}
