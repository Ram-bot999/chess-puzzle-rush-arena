import { useEffect, useMemo, useRef, useState } from 'react'
import { Chess } from 'chess.js'
import ChessBoard from './ChessBoard'
import ReviewScreen from './ReviewScreen'
import { arenaSocketUrl, getSessionToken, toUci } from '../api'
import { sounds } from '../sound'
import { formatTime, getCapturedPieces } from '../utils'

export default function ArenaScreen({ player, puzzles, onExit, onPlayerUpdate }) {
  const [phase, setPhase] = useState('lobby')
  const [roomCode, setRoomCode] = useState('')
  const [joinCode, setJoinCode] = useState('')
  const [roomPlayers, setRoomPlayers] = useState([])
  const [isHost, setIsHost] = useState(false)
  const [status, setStatus] = useState('waiting')
  const [you, setYou] = useState(null)
  const [opponents, setOpponents] = useState([])
  const [puzzleIds, setPuzzleIds] = useState([])
  const [baseEndsAt, setBaseEndsAt] = useState(null)
  const [startsAt, setStartsAt] = useState(null)
  const [gameStarted, setGameStarted] = useState(false)
  const [lastMoveInfo, setLastMoveInfo] = useState(null)
  const [feedback, setFeedback] = useState(null)
  const [hint, setHint] = useState(null)
  const [timeLeft, setTimeLeft] = useState(180)
  const [gameOver, setGameOver] = useState(null)
  const [showReview, setShowReview] = useState(false)
  const [busy, setBusy] = useState(false)
  const [initialFen, setInitialFen] = useState('')
  const wsRef = useRef(null)
  const pendingMove = useRef(null)
  const lastTick = useRef(0)
  const feedbackTimer = useRef(null)

  const puzzle = useMemo(() => {
    if (!you || !puzzleIds.length) return null
    const id = puzzleIds[you.puzzle_index]
    return puzzles[id] || null
  }, [you, puzzleIds, puzzles])

  function flashFeedback(value) {
    setFeedback(value)
    window.clearTimeout(feedbackTimer.current)
    feedbackTimer.current = window.setTimeout(() => setFeedback(null), 1600)
  }

  useEffect(() => {
    if (!puzzle) return
    setInitialFen(puzzle.fen)
    setLastMoveInfo(null)
    setHint(null)
  }, [puzzle?.id, you?.puzzle_index])

  useEffect(() => {
    if (phase !== 'playing') return undefined
    const timer = window.setInterval(() => {
      const nowSeconds = Date.now() / 1000
      const deadline = you?.deadline || baseEndsAt
      if (!deadline) return
      let remaining
      if (startsAt && nowSeconds < startsAt) {
        remaining = startsAt - nowSeconds
        setTimeLeft(remaining)
      } else {
        setGameStarted(true)
        remaining = deadline - nowSeconds
        setTimeLeft(remaining)
      }
      if (remaining <= 10.5 && remaining > 0 && Date.now() - lastTick.current > 1000) {
        lastTick.current = Date.now()
        sounds.tick()
      }
    }, 200)
    return () => window.clearInterval(timer)
  }, [phase, you?.deadline, baseEndsAt, startsAt])

  useEffect(() => () => wsRef.current?.close(), [])

  function connect(action, code = '') {
    if (wsRef.current) wsRef.current.close()
    const ws = new WebSocket(arenaSocketUrl())
    wsRef.current = ws
    ws.onopen = () => {
      ws.send(JSON.stringify({
        type: action,
        player_id: player.id,
        token: getSessionToken(),
        room: code,
      }))
    }
    ws.onmessage = (event) => {
      const message = JSON.parse(event.data)
      handleMessage(message)
    }
    ws.onerror = () => setFeedback({ type: 'error', message: 'Arena connection failed' })
    ws.onclose = () => {
      if (phase === 'playing' || phase === 'lobby') setFeedback({ type: 'error', message: 'Disconnected from arena' })
    }
  }

  function handleMessage(message) {
    switch (message.type) {
      case 'created':
      case 'joined':
        setRoomCode(message.room)
        setRoomPlayers(message.players || [])
        setIsHost(Boolean(message.is_host))
        setStatus(message.status || 'waiting')
        setPhase('lobby')
        setGameOver(null)
        setYou(null)
        setOpponents([])
        break
      case 'opponent_joined':
        setRoomPlayers(message.players || [])
        setStatus(message.status || 'ready')
        break
      case 'start':
        setPuzzleIds(message.puzzle_ids || [])
        setBaseEndsAt(message.ends_at || null)
        setStartsAt(message.starts_at || null)
        setGameStarted(false)
        setPhase('playing')
        setGameOver(null)
        setShowReview(false)
        sounds.win()
        break
      case 'state':
        setYou(message.you)
        setOpponents(message.opponents || [])
        if (message.puzzle_ids) setPuzzleIds(message.puzzle_ids)
        if (message.base_ends_at) setBaseEndsAt(message.base_ends_at)
        setStatus(message.status || status)
        break
      case 'move_result': {
        const result = message.result || {}
        const attempt = pendingMove.current
        if (result.correct) {
          sounds.correct()
          const moves = []
          if (attempt?.uci) {
            moves.push({ from: attempt.uci.slice(0, 2), to: attempt.uci.slice(2, 4) })
            if (result.opponent_uci) {
              moves.push({ from: result.opponent_uci.slice(0, 2), to: result.opponent_uci.slice(2, 4) })
              sounds.move()
            }
            setLastMoveInfo({ puzzleId: attempt.puzzleId, moves })
          }
          flashFeedback({ type: 'correct', points: result.points, san: result.san })
        } else {
          sounds.wrong()
          flashFeedback({ type: 'wrong', mistakes: result.mistakes, illegal: result.illegal })
        }
        pendingMove.current = null
        setBusy(false)
        break
      }
      case 'hint':
        if (message.hint) {
          sounds.hint()
          setHint({ from: message.hint.uci.slice(0, 2), to: message.hint.uci.slice(2, 4), san: message.hint.san })
          window.setTimeout(() => setHint(null), 3500)
        }
        break
      case 'game_over':
        setGameOver(message)
        setPhase('over')
        setBusy(false)
        if (message.you?.rating_delta !== undefined) onPlayerUpdate?.({ rating: message.you.new_rating })
        if (message.winner_id === null) sounds.win()
        else if (message.you?.outcome === 'win') sounds.win()
        else sounds.lose()
        break
      case 'rematch_waiting':
        setPhase('lobby')
        setGameOver(null)
        setYou(null)
        setOpponents([])
        setPuzzleIds([])
        setStartsAt(null)
        setGameStarted(false)
        setLastMoveInfo(null)
        setHint(null)
        setFeedback(null)
        break
      case 'error':
        flashFeedback({ type: 'error', message: message.message || 'Arena error' })
        pendingMove.current = null
        setBusy(false)
        break
      default:
        break
    }
  }

  function send(payload) {
    wsRef.current?.send(JSON.stringify(payload))
  }

  function handleMoveAttempt(move) {
    if (busy || phase !== 'playing' || !you || you.finished || !puzzle || !gameStarted) return
    const chess = new Chess(you.fen || puzzle.fen)
    const legal = chess.moves({ verbose: true }).find((candidate) =>
      candidate.from === move.from && candidate.to === move.to && (candidate.promotion || '') === (move.promotion || ''),
    )
    if (!legal) return
    const uci = toUci(legal)
    pendingMove.current = { uci, puzzleId: puzzleIds[you.puzzle_index] }
    setBusy(true)
    send({ type: 'move', move: uci })
  }

  function handleHint() {
    if (busy || phase !== 'playing' || !you || timeLeft <= 10 || !gameStarted) return
    send({ type: 'hint' })
  }

  const captured = useMemo(() => {
    if (!initialFen || !you?.fen || you.fen === initialFen) return { byWhite: [], byBlack: [] }
    try {
      return getCapturedPieces(initialFen, you.fen)
    } catch {
      return { byWhite: [], byBlack: [] }
    }
  }, [initialFen, you?.fen])

  if (showReview && gameOver?.you?.result) {
    return <ReviewScreen results={gameOver.you.result} puzzles={puzzles} onClose={() => setShowReview(false)} />
  }

  if (phase === 'lobby') {
    return (
      <main className="arena-screen">
        <section className="panel lobby-panel">
          <span className="eyebrow">1v1 Live Arena</span>
          <h1>Race a rival through the same tactics</h1>
          <p>Create a room and share the six-character code, or join a friend.</p>
          {!roomCode ? (
            <div className="lobby-form">
              <button className="neon-button" onClick={() => connect('create')}>Create room</button>
              <div className="join-row">
                <input value={joinCode} onChange={(e) => setJoinCode(e.target.value.toUpperCase())} placeholder="ROOM CODE" maxLength={6} />
                <button className="ghost-button" onClick={() => connect('join', joinCode.trim())} disabled={joinCode.trim().length !== 6}>Join</button>
              </div>
            </div>
          ) : (
            <div className="room-lobby">
              <div className="room-code">{roomCode}</div>
              <p className="muted">Share this code with your opponent</p>
              <div className="player-list">
                {roomPlayers.map((p) => <div key={p.id} className="player-chip"><strong>{p.name}</strong><span>{p.rating}</span></div>)}
                {roomPlayers.length < 2 && <div className="player-chip waiting">Waiting for opponent…</div>}
              </div>
              {isHost && roomPlayers.length === 2 ? (
                <button className="neon-button" onClick={() => send({ type: 'start' })}>Start race</button>
              ) : !isHost ? (
                <p className="muted">Waiting for host to start…</p>
              ) : null}
              <button className="ghost-button" onClick={() => { wsRef.current?.close(); setRoomCode(''); setRoomPlayers([]); onExit?.() }}>Leave</button>
            </div>
          )}
          {feedback && <div className="feedback error">{feedback.message}</div>}
        </section>
      </main>
    )
  }

  if (phase === 'over' && gameOver) {
    const youWon = gameOver.you?.outcome === 'win'
    const drawn = gameOver.you?.outcome === 'draw'
    return (
      <main className="arena-screen">
        <section className="panel result-panel arena-result">
          <span className="eyebrow">Arena finished</span>
          <h1>{drawn ? 'Draw' : youWon ? 'Victory' : 'Defeat'}</h1>
          <p>{gameOver.you?.name} {gameOver.you?.score} pts vs {gameOver.opponent?.name} {gameOver.opponent?.score} pts</p>
          <div className="rating-line">
            <span>{gameOver.you?.name}: {gameOver.you?.rating_delta >= 0 ? '+' : ''}{gameOver.you?.rating_delta} → {gameOver.you?.new_rating}</span>
            <span>{gameOver.opponent?.name}: {gameOver.opponent?.rating_delta >= 0 ? '+' : ''}{gameOver.opponent?.rating_delta} → {gameOver.opponent?.new_rating}</span>
          </div>
          <div className="result-actions">
            <button className="neon-button" onClick={() => send({ type: 'rematch' })}>Rematch</button>
            <button className="ghost-button" onClick={() => setShowReview(true)}>Review misses</button>
            <button className="ghost-button" onClick={onExit}>Main menu</button>
          </div>
        </section>
      </main>
    )
  }

  const lives = Math.max(0, 3 - (you?.mistakes || 0))
  const lowTime = timeLeft <= 30
  const playerColor = puzzle?.fen?.split(' ')[1] === 'w' ? 'b' : 'w'
  const youCaptured = playerColor === 'w' ? captured.byWhite : captured.byBlack
  const opponentCaptured = playerColor === 'w' ? captured.byBlack : captured.byWhite
  const setupMove = you?.last_opponent?.uci
    ? { from: you.last_opponent.uci.slice(0, 2), to: you.last_opponent.uci.slice(2, 4) }
    : null
  const displayLastMoves = lastMoveInfo && lastMoveInfo.puzzleId === puzzleIds[you?.puzzle_index]
    ? lastMoveInfo.moves
    : setupMove ? [setupMove] : []

  return (
    <main className="game-screen arena-game">
      <header className="game-hud">
        <div className="hud-card timer-card">
          <span className="hud-label">Time</span>
          <strong className={lowTime ? 'danger' : ''}>{formatTime(timeLeft)}</strong>
        </div>
        <div className="hud-card"><span className="hud-label">Score</span><strong>{you?.score || 0}</strong></div>
        <div className="hud-card"><span className="hud-label">Streak</span><strong>{you?.streak || 0}</strong></div>
        <div className="hud-card lives-card"><span className="hud-label">Lives</span><strong>{'♥'.repeat(lives)}{'♡'.repeat(3 - lives)}</strong></div>
        <div className="hud-actions">
          <button className="neon-button small" onClick={handleHint} disabled={busy || !you || !gameStarted || timeLeft <= 10}>Hint −10s</button>
          <button className="ghost-button" onClick={onExit}>Leave</button>
        </div>
      </header>

      <section className="game-layout">
        <div className="board-column">
          <div className="puzzle-banner">
            {puzzle ? <><span className="puzzle-category">{puzzle.category}</span><span>{puzzle.rating} · Puzzle {(you?.puzzle_index || 0) + 1}/{puzzleIds.length}</span></> : <span>Synchronizing…</span>}
          </div>
          <div className="board-wrap">
            {you?.fen && puzzle ? (
              <ChessBoard
                fen={you.fen}
                orientation="turn"
                interactive={!you.finished && !busy && phase === 'playing' && gameStarted}
                lastMoves={displayLastMoves}
                hintMove={hint}
                onMoveAttempt={handleMoveAttempt}
              />
            ) : <div className="empty-board">Waiting for puzzle…</div>}
          </div>
          <div className="captured-row">
            <span>You captured {youCaptured.join(' ') || '—'}</span>
            <span>Opponent captured {opponentCaptured.join(' ') || '—'}</span>
          </div>
        </div>

        <aside className="side-panel">
          <div className="panel opponent-panel">
            <h3>Live opponent</h3>
            {opponents.map((opponent) => (
              <div key={opponent.id} className="opponent-card">
                <div className="opponent-top"><strong>{opponent.name}</strong><span>{opponent.solved}/{opponent.attempted} solved</span></div>
                <div className="progress-track"><div className="progress-fill" style={{ width: `${Math.min(100, ((opponent.puzzle_index || 0) / Math.max(1, puzzleIds.length)) * 100)}%` }} /></div>
                <div className="opponent-bottom">
                  <span>Score {opponent.score}</span>
                  <span>Lives {'♥'.repeat(opponent.lives ?? Math.max(0, 3 - opponent.mistakes))}</span>
                </div>
              </div>
            ))}
            {!opponents.length && <p className="muted">Opponent data will appear here.</p>}
          </div>
          <div className="panel">
            <h3>Arena control</h3>
            <p>Both players receive the same puzzle sequence in real time.</p>
            {feedback && <div className={`feedback ${feedback.type}`}>{feedback.message || feedback.san || `Strike ${feedback.mistakes}/3`}</div>}
            <div className="mini-stats">
              <div><span>Solved</span><strong>{you?.solved || 0}</strong></div>
              <div><span>Attempted</span><strong>{you?.attempted || 0}</strong></div>
              <div><span>Score lead</span><strong>{(you?.score || 0) - Math.max(0, ...opponents.map((o) => o.score || 0))}</strong></div>
            </div>
          </div>
        </aside>
      </section>
    </main>
  )
}
