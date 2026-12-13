import { useEffect, useMemo, useState } from 'react'
import { Chess } from 'chess.js'
import ChessBoard from './ChessBoard'
import { api } from '../api'
import { sounds } from '../sound'

export default function ReviewScreen({ results = [], puzzles = {}, onClose }) {
  const reviewItems = results.filter((result) => result.status !== 'solved')
  const [index, setIndex] = useState(0)
  const [step, setStep] = useState(0)
  const [solutions, setSolutions] = useState({})
  const [loading, setLoading] = useState(false)

  const current = reviewItems[index]
  const puzzle = current ? puzzles[current.puzzle_id] : null
  const solution = current ? solutions[current.puzzle_id] : null

  useEffect(() => {
    setStep(0)
  }, [index])

  useEffect(() => {
    if (!current || solutions[current.puzzle_id]) return
    let cancelled = false
    setLoading(true)
    api.puzzleSolution(current.puzzle_id)
      .then((data) => {
        if (!cancelled) setSolutions((prev) => ({ ...prev, [current.puzzle_id]: data }))
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [current, solutions])

  const replay = useMemo(() => {
    if (!puzzle || !solution) return { fen: puzzle?.fen || '8/8/8/8/8/8/8/8 w - - 0 1', sans: [] }
    const chess = new Chess(puzzle.fen)
    const sans = []
    solution.moves.slice(0, step).forEach((uci) => {
      const move = chess.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci[4] || undefined })
      sans.push(move?.san || uci)
    })
    return { fen: chess.fen(), sans }
  }, [puzzle, solution, step])

  const maxStep = solution?.moves?.length || 0
  const orientation = puzzle?.fen?.split(' ')[1] === 'w' ? 'black' : 'white'

  if (!reviewItems.length) {
    return (
      <div className="review-screen">
        <div className="panel review-panel">
          <h2>No missed puzzles</h2>
          <p>You solved everything attempted. Nice work.</p>
          <button className="neon-button" onClick={onClose}>Back to results</button>
        </div>
      </div>
    )
  }

  return (
    <div className="review-screen">
      <div className="panel review-panel">
        <div className="review-header">
          <div>
            <span className="eyebrow">Post-game review</span>
            <h2>Puzzle {index + 1} of {reviewItems.length}</h2>
            {puzzle && <p>{puzzle.category} · {puzzle.rating} rating</p>}
          </div>
          <button className="ghost-button" onClick={onClose}>Close</button>
        </div>

        <div className="review-layout">
          <div className="review-board">
            <ChessBoard fen={replay.fen} orientation={orientation} interactive={false} />
          </div>
          <div className="review-side">
            <div className="review-status">{current?.status === 'illegal' ? 'Illegal move' : 'Missed tactic'}</div>
            {loading && <p>Loading solution…</p>}
            {solution && (
              <>
                <div className="solution-line">
                  {solution.solution_san.map((san, i) => (
                    <span key={`${current?.puzzle_id}-${i}`} className={i < step ? 'played' : ''}>{i + 1}. {san || '—'}</span>
                  ))}
                </div>
                <div className="review-controls">
                  <button className="ghost-button" disabled={step === 0} onClick={() => { setStep((s) => s - 1); sounds.select() }}>Prev</button>
                  <button className="ghost-button" disabled={step >= maxStep} onClick={() => { setStep((s) => Math.min(maxStep, s + 1)); sounds.move() }}>Next</button>
                </div>
              </>
            )}
            <div className="review-nav">
              <button className="ghost-button" disabled={index === 0} onClick={() => setIndex((i) => i - 1)}>Previous puzzle</button>
              <button className="ghost-button" disabled={index >= reviewItems.length - 1} onClick={() => setIndex((i) => i + 1)}>Next puzzle</button>
            </div>
          </div>
        </div>
      </div>
    </div>
  )
}
