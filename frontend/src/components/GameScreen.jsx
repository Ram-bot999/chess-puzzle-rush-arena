import { useEffect, useMemo, useRef, useState } from 'react'
import { Chess } from 'chess.js'
import ChessBoard from './ChessBoard'
import ReviewScreen from './ReviewScreen'
import { api, toUci } from '../api'
import { sounds } from '../sound'
import { formatTime, getCapturedPieces } from '../utils'

export default function GameScreen({ run: initialRun, puzzles, onExit, onPlayerUpdate }) {
  const [run, setRun] = useState(initialRun)
  const [puzzle, setPuzzle] = useState(initialRun.puzzle)
  const [lastMoveInfo, setLastMoveInfo] = useState(null)
  const [feedback, setFeedback] = useState(null)
  const [hint, setHint] = useState(null)
  const [timeLeft, setTimeLeft] = useState(initialRun.duration_seconds)
  const [showReview, setShowReview] = useState(false)
  const [busy, setBusy] = useState(false)
  const [initialFen, setInitialFen] = useState(initialRun.puzzle?.fen || '')
  const finishCalled = useRef(false)
  const lastTick = useRef(0)
  const feedbackTimer = useRef(null)
  const onPlayerUpdateRef = useRef(onPlayerUpdate)

  useEffect(() => {
    onPlayerUpdateRef.current = onPlayerUpdate
  }, [onPlayerUpdate])

  const state = run.state || {}
  const bot = state.bot || null
  const isBotRun = Boolean(run.mode?.startsWith('bot_'))
  const isDaily = run.mode === 'daily'
  const finished = run.status === 'completed' || state.finished

  function showFeedback(value) {
    setFeedback(value)
    window.clearTimeout(feedbackTimer.current)
    feedbackTimer.current = window.setTimeout(() => setFeedback(null), 1600)
  }

  useEffect(() => {
    if (!puzzle) return
    setInitialFen(puzzle.fen)
    setLastMoveInfo(null)
    setHint(null)
  }, [puzzle?.id])

  useEffect(() => {
    if (!isBotRun || finished) return undefined
    const timer = window.setInterval(() => {
      api.botState(run.run_id)
        .then((data) => {
          setRun(data)
          setPuzzle(data.puzzle)
        })
        .catch(() => {})
    }, 500)
    return () => window.clearInterval(timer)
  }, [run.run_id, run.mode, isBotRun, finished])

  useEffect(() => {
    if (finished) return undefined
    const timer = window.setInterval(() => {
      const penalty = (run.state?.hint_penalty || 0) * 1000
      const deadline = run.started_at * 1000 + run.duration_seconds * 1000 - penalty
      const remaining = (deadline - Date.now()) / 1000
      setTimeLeft(remaining)
      if (remaining <= 10.5 && remaining > 0 && Date.now() - lastTick.current > 1000) {
        lastTick.current = Date.now()
        sounds.tick()
      }
      if (remaining <= 0 && !finishCalled.current) {
        finishCalled.current = true
        api.finishRun(run.run_id, 'timeout')
          .then((data) => {
            setRun(data)
            setPuzzle(data.puzzle)
            if (data.new_rating) onPlayerUpdateRef.current?.({ rating: data.new_rating })
          })
          .catch(() => {})
      }
    }, 200)
    return () => window.clearInterval(timer)
  }, [run.run_id, run.started_at, run.duration_seconds, run.state?.hint_penalty, finished])

  const captured = useMemo(() => {
    if (!initialFen || !state.fen || state.fen === initialFen) return { byWhite: [], byBlack: [] }
    try {
      return getCapturedPieces(initialFen, state.fen)
    } catch {
      return { byWhite: [], byBlack: [] }
    }
  }, [initialFen, state.fen])

  async function handleMoveAttempt(move) {
    if (busy || finished || !puzzle) return
    const chess = new Chess(state.fen || puzzle.fen)
    const legal = chess.moves({ verbose: true }).find((candidate) =>
      candidate.from === move.from && candidate.to === move.to && (candidate.promotion || '') === (move.promotion || ''),
    )
    if (!legal) return

    setBusy(true)
    try {
      const data = await api.submitMove(run.run_id, toUci(legal))
      const result = data.last_move || {}
      setRun(data)
      setPuzzle(data.puzzle)
      if (data.new_rating) onPlayerUpdateRef.current?.({ rating: data.new_rating })

      if (result.correct) {
        sounds.correct()
        const moves = [{ from: legal.from, to: legal.to }]
        if (result.opponent_uci) {
          moves.push({ from: result.opponent_uci.slice(0, 2), to: result.opponent_uci.slice(2, 4) })
          sounds.move()
        }
        setLastMoveInfo({ puzzleId: puzzle.id, moves })
        showFeedback({ type: 'correct', points: result.points, san: result.san })
      } else {
        sounds.wrong()
        setLastMoveInfo(null)
        showFeedback({
          type: 'wrong',
          mistakes: result.mistakes,
          illegal: result.illegal,
          expected: result.expected_uci,
        })
      }
    } catch (error) {
      showFeedback({ type: 'error', message: error.message })
    } finally {
      setBusy(false)
    }
  }

  async function handleHint() {
    if (busy || finished || timeLeft <= 10 || !puzzle) return
    try {
      const data = await api.hint(run.run_id)
      sounds.hint()
      setHint({ from: data.uci.slice(0, 2), to: data.uci.slice(2, 4), san: data.san })
      setRun((prev) => ({ ...prev, state: { ...prev.state, hint_penalty: data.hint_penalty } }))
      window.setTimeout(() => setHint(null), 3500)
    } catch {
      showFeedback({ type: 'error', message: 'No hint available' })
    }
  }

  if (showReview) {
    return <ReviewScreen results={state.results || []} puzzles={puzzles} onClose={() => setShowReview(false)} />
  }

  const lives = Math.max(0, 3 - (state.mistakes || 0))
  const botLives = bot ? Math.max(0, 3 - (bot.mistakes || 0)) : 0
  const lowTime = timeLeft <= 30 && !finished
  const playerColor = puzzle?.fen?.split(' ')[1] === 'w' ? 'b' : 'w'
  const youCaptured = playerColor === 'w' ? captured.byWhite : captured.byBlack
  const opponentCaptured = playerColor === 'w' ? captured.byBlack : captured.byWhite
  const setupMove = state.last_opponent?.uci
    ? { from: state.last_opponent.uci.slice(0, 2), to: state.last_opponent.uci.slice(2, 4) }
    : null
  const displayLastMoves = lastMoveInfo && lastMoveInfo.puzzleId === puzzle?.id
    ? lastMoveInfo.moves
    : setupMove ? [setupMove] : []
  const botProgress = bot ? Math.min(100, ((bot.puzzle_index || 0) / Math.max(1, run.puzzle_ids.length)) * 100) : 0
  const botOutcome = bot ? ((state.score || 0) > (bot.score || 0) ? 'win' : (state.score || 0) < (bot.score || 0) ? 'loss' : 'draw') : null

  return (
    <main className="game-screen">
      <header className="game-hud">
        <div className="hud-card timer-card">
          <span className="hud-label">Time</span>
          <strong className={lowTime ? 'danger' : ''}>{formatTime(timeLeft)}</strong>
        </div>
        <div className="hud-card">
          <span className="hud-label">Score</span>
          <strong>{state.score || 0}</strong>
        </div>
        <div className="hud-card">
          <span className="hud-label">Streak</span>
          <strong>{state.streak || 0}</strong>
        </div>
        <div className="hud-card lives-card">
          <span className="hud-label">Lives</span>
          <strong>{'♥'.repeat(lives)}{'♡'.repeat(3 - lives)}</strong>
        </div>
        <div className="hud-actions">
          <button className="neon-button small" onClick={handleHint} disabled={busy || finished || timeLeft <= 10}>
            Hint −10s
          </button>
          <button className="ghost-button" onClick={onExit}>Leave</button>
        </div>
      </header>

      <section className="game-layout">
        <div className="board-column">
          <div className="puzzle-banner">
            {puzzle ? (
              <>
                <span className="puzzle-category">{isDaily ? 'Daily Challenge' : puzzle.category}</span>
                <span>{isDaily ? '1 puzzle · streak rewarded once' : `${puzzle.rating} · Puzzle ${(state.puzzle_index || 0) + 1}/${run.puzzle_ids.length}`}</span>
              </>
            ) : <span>{isDaily ? 'Daily complete' : 'Run complete'}</span>}
          </div>
          <div className="board-wrap">
            {puzzle ? (
              <ChessBoard
                fen={state.fen || puzzle.fen}
                orientation="turn"
                interactive={!finished && !busy}
                lastMoves={displayLastMoves}
                hintMove={hint}
                onMoveAttempt={handleMoveAttempt}
              />
            ) : (
              <div className="empty-board">No active puzzle</div>
            )}
          </div>
          <div className="captured-row">
            <span>You captured {youCaptured.join(' ') || '—'}</span>
            <span>Opponent captured {opponentCaptured.join(' ') || '—'}</span>
          </div>
        </div>

        <aside className="side-panel">
          {isBotRun && bot && (
            <div className="panel opponent-panel">
              <h3>Live opponent</h3>
              <div className="opponent-card">
                <div className="opponent-top">
                  <strong>{bot.label || 'Bot'}</strong>
                  <span>{bot.solved || 0}/{bot.attempted || 0} solved</span>
                </div>
                <div className="progress-track"><div className="progress-fill" style={{ width: `${botProgress}%` }} /></div>
                <div className="opponent-bottom">
                  <span>Score {bot.score || 0}</span>
                  <span>Streak {bot.streak || 0}</span>
                  <span>Lives {'♥'.repeat(botLives)}{'♡'.repeat(3 - botLives)}</span>
                </div>
              </div>
            </div>
          )}

          <div className="panel">
            <h3>{isDaily ? 'Daily control' : 'Rush control'}</h3>
            <p>{isDaily ? 'Solve today’s puzzle once to extend your daily streak.' : 'Solve fast, chain streaks, and avoid three strikes.'}</p>
            {feedback && (
              <div className={`feedback ${feedback.type}`}>
                {feedback.type === 'correct' && <>+{feedback.points} pts · {feedback.san}</>}
                {feedback.type === 'wrong' && <>Strike {feedback.mistakes}/3{feedback.illegal ? ' · illegal move' : ''}</>}
                {feedback.type === 'error' && feedback.message}
              </div>
            )}
            <div className="mini-stats">
              <div><span>Solved</span><strong>{state.solved || 0}</strong></div>
              <div><span>Attempted</span><strong>{state.attempted || 0}</strong></div>
              <div><span>Accuracy</span><strong>{state.attempted ? Math.round(((state.solved || 0) / state.attempted) * 100) : 0}%</strong></div>
            </div>
          </div>

          {finished && (
            <div className="panel result-panel">
              <span className="eyebrow">Run finished</span>
              <h2>{state.finish_reason === 'timeout' ? 'Time expired' : state.finish_reason === 'three_strikes' ? 'Three strikes' : 'Sequence complete'}</h2>
              <div className="final-score">{state.score || 0} pts</div>
              {isBotRun && bot && (
                <p className={botOutcome === 'win' ? 'positive' : botOutcome === 'loss' ? 'negative' : ''}>
                  {botOutcome === 'win' ? 'You beat' : botOutcome === 'loss' ? 'You lost to' : 'You drew with'} {bot.label || 'the bot'} ({bot.score || 0} pts)
                </p>
              )}
              {isDaily && run.daily?.completed && (
                <p className="positive">Daily streak {run.daily.streak || 1} · comes back tomorrow</p>
              )}
              {isDaily && run.daily && !run.daily.completed && (
                <p className="negative">Daily puzzle not solved — no streak progress</p>
              )}
              <p>{state.solved || 0} solved · {state.best_streak || 0} best streak</p>
              {run.rating_delta !== undefined && run.rating_delta !== null && (
                <p className={run.rating_delta >= 0 ? 'positive' : 'negative'}>
                  Rating {run.rating_delta >= 0 ? '+' : ''}{run.rating_delta} → {run.new_rating}
                </p>
              )}
              <div className="result-actions">
                <button className="neon-button" onClick={() => setShowReview(true)}>Review misses</button>
                <button className="ghost-button" onClick={onExit}>Main menu</button>
              </div>
            </div>
          )}
        </aside>
      </section>
    </main>
  )
}
