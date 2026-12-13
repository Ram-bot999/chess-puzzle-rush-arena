import { useEffect, useMemo, useState } from 'react'
import { api, clearSessionToken, getSessionToken, setSessionToken } from './api'
import { initAudio, sounds } from './sound'
import GameScreen from './components/GameScreen'
import ArenaScreen from './components/ArenaScreen'

const BOT_MODES = [
  { id: 'bot_rookie', label: 'Rookie', detail: '~18–25s per puzzle · occasional mistakes' },
  { id: 'bot_club', label: 'Club', detail: '~10–15s per puzzle · rare mistakes' },
  { id: 'bot_gm', label: 'Grandmaster', detail: '~4–7s per puzzle · almost never misses' },
]

export default function App() {
  const [player, setPlayer] = useState(null)
  const [authMode, setAuthMode] = useState('login')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [screen, setScreen] = useState('menu')
  const [rushMode, setRushMode] = useState('rush3')
  const [botMode, setBotMode] = useState('bot_club')
  const [run, setRun] = useState(null)
  const [puzzles, setPuzzles] = useState({})
  const [leaderboard, setLeaderboard] = useState([])
  const [daily, setDaily] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    api.puzzles()
      .then((data) => setPuzzles(Object.fromEntries((data.puzzles || []).map((puzzle) => [puzzle.id, puzzle]))))
      .catch(() => setError('Could not load puzzle catalog'))
    refreshLeaderboard()
    bootstrapSession()
  }, [])

  async function bootstrapSession() {
    if (!getSessionToken()) {
      refreshDaily()
      return
    }
    try {
      const data = await api.me()
      setPlayer(data.player)
    } catch {
      clearSessionToken()
      setPlayer(null)
    } finally {
      refreshDaily()
    }
  }

  function refreshLeaderboard() {
    api.leaderboard(20)
      .then((data) => setLeaderboard(data.players || []))
      .catch(() => {})
  }

  function refreshDaily() {
    api.daily()
      .then(setDaily)
      .catch(() => {})
  }

  async function handleAuth() {
    initAudio()
    sounds.select()
    const cleanUsername = username.trim()
    if (!cleanUsername || !password) {
      setError('Enter username and password')
      return
    }
    setLoading(true)
    setError('')
    try {
      const data = authMode === 'signup' ? await api.signup(cleanUsername, password) : await api.login(cleanUsername, password)
      setSessionToken(data.token)
      setPlayer(data.player)
      setPassword('')
      sounds.correct()
      refreshDaily()
      refreshLeaderboard()
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  async function playAsGuest() {
    initAudio()
    sounds.select()
    setLoading(true)
    setError('')
    try {
      const data = await api.guest()
      setSessionToken(data.token)
      setPlayer(data.player)
      sounds.correct()
      refreshDaily()
    } catch (err) {
      setError(err.message)
    } finally {
      setLoading(false)
    }
  }

  async function logout() {
    initAudio()
    sounds.select()
    try {
      await api.logout()
    } catch {
      // ignore logout failures and clear locally
    }
    clearSessionToken()
    setPlayer(null)
    setRun(null)
    setScreen('menu')
    refreshDaily()
    refreshLeaderboard()
  }

  async function startRun(mode) {
    initAudio()
    sounds.select()
    if (!player?.id) {
      setError('Sign in or play as guest first')
      return
    }
    setLoading(true)
    setError('')
    try {
      const data = await api.startRun(mode)
      setRun(data)
      setScreen('solo')
    } catch (err) {
      setError(err.message)
      refreshDaily()
    } finally {
      setLoading(false)
    }
  }

  function handlePlayerUpdate(update) {
    setPlayer((prev) => (prev ? { ...prev, ...update } : prev))
    window.setTimeout(() => {
      refreshLeaderboard()
      refreshDaily()
    }, 500)
  }

  function exitToMenu() {
    setScreen('menu')
    setRun(null)
    refreshLeaderboard()
    refreshDaily()
  }

  const puzzleCount = useMemo(() => Object.keys(puzzles).length, [puzzles])
  const dailyPuzzle = daily?.puzzle
  const dailyBlocked = !player || player.is_guest || daily?.requires_account
  const dailyButtonLabel = !player
    ? 'Sign in to play'
    : player.is_guest
      ? 'Register to save streak'
      : daily?.completed
        ? 'Completed today'
        : 'Play daily puzzle'

  if (screen === 'solo' && run) {
    return (
      <GameScreen
        run={run}
        puzzles={puzzles}
        onExit={exitToMenu}
        onPlayerUpdate={handlePlayerUpdate}
      />
    )
  }

  if (screen === 'arena' && player?.id) {
    return (
      <ArenaScreen
        player={player}
        puzzles={puzzles}
        onExit={exitToMenu}
        onPlayerUpdate={handlePlayerUpdate}
      />
    )
  }

  return (
    <main className="menu-screen">
      <section className="hero-panel">
        <div className="hero-copy">
          <span className="eyebrow">Fast tactics · Live races · Global ratings</span>
          <h1>Chess Puzzle <span>Rush Arena</span></h1>
          <p>Race the clock, survive three strikes, outscore a bot or rival, and chase the daily streak.</p>
          <div className="hero-stats">
            <div><strong>{puzzleCount || '120'}</strong><span>Puzzles</span></div>
            <div><strong>6</strong><span>Categories</span></div>
            <div><strong>1v1</strong><span>Arena</span></div>
          </div>
        </div>

        <div className="profile-card panel">
          <h2>{player ? 'Player profile' : 'Account'}</h2>
          {player ? (
            <>
              <div className="profile-summary">
                <div className="avatar">{player.name.slice(0, 1).toUpperCase()}</div>
                <div>
                  <strong>{player.name}{player.is_guest ? ' · Guest' : ''}</strong>
                  <span>Rating {player.rating || 1000} · Best streak {player.highest_streak || 0}</span>
                  <span>Puzzles {player.puzzles_solved || 0} · Accuracy {player.accuracy || 0}% · Daily streak {player.daily_streak || 0}</span>
                </div>
              </div>
              <button className="ghost-button" onClick={logout}>Sign out</button>
            </>
          ) : (
            <div className="auth-form">
              <div className="mode-options">
                <button className={authMode === 'login' ? 'selected' : ''} onClick={() => setAuthMode('login')}>Sign in</button>
                <button className={authMode === 'signup' ? 'selected' : ''} onClick={() => setAuthMode('signup')}>Sign up</button>
              </div>
              <label className="name-field">
                <span>Username</span>
                <input value={username} onChange={(e) => setUsername(e.target.value)} placeholder="NeonKnight" maxLength={16} autoComplete="username" />
              </label>
              <label className="name-field">
                <span>Password</span>
                <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" maxLength={72} autoComplete={authMode === 'signup' ? 'new-password' : 'current-password'} />
              </label>
              <button className="neon-button" onClick={handleAuth} disabled={loading}>{loading ? 'Please wait…' : authMode === 'signup' ? 'Create account' : 'Sign in'}</button>
              <button className="ghost-button" onClick={playAsGuest} disabled={loading}>Play as guest</button>
            </div>
          )}
          {error && <div className="feedback error">{error}</div>}
        </div>
      </section>

      {player && (
        <section className="mode-grid">
          <article className="panel mode-card featured">
            <span className="mode-tag">Solo rush</span>
            <h2>Blitz tactics</h2>
            <p>Three minutes or five minutes. Difficulty climbs as your streak grows.</p>
            <div className="mode-options">
              <button className={rushMode === 'rush3' ? 'selected' : ''} onClick={() => setRushMode('rush3')}>3:00</button>
              <button className={rushMode === 'rush5' ? 'selected' : ''} onClick={() => setRushMode('rush5')}>5:00</button>
            </div>
            <button className="neon-button" onClick={() => startRun(rushMode)} disabled={loading}>Start {rushMode === 'rush3' ? '3-minute' : '5-minute'} rush</button>
          </article>

          <article className="panel mode-card">
            <span className="mode-tag">Vs. bot</span>
            <h2>Solo race</h2>
            <p>Pick a bot and chase its score on the live opponent bar.</p>
            <div className="bot-options">
              {BOT_MODES.map((bot) => (
                <button key={bot.id} className={botMode === bot.id ? 'selected' : ''} onClick={() => setBotMode(bot.id)}>
                  <strong>{bot.label}</strong>
                  <span>{bot.detail}</span>
                </button>
              ))}
            </div>
            <button className="neon-button" onClick={() => startRun(botMode)} disabled={loading}>Race {BOT_MODES.find((bot) => bot.id === botMode)?.label}</button>
          </article>

          <article className="panel mode-card">
            <span className="mode-tag">Daily challenge</span>
            <h2>One puzzle per day</h2>
            <p>
              {dailyPuzzle ? `${dailyPuzzle.category} · ${dailyPuzzle.rating} rating · same puzzle for everyone today.` : 'Loading today’s puzzle…'}
            </p>
            {daily?.completed && <p className="positive">Completed · streak {daily.streak}</p>}
            <button className="neon-button" onClick={() => startRun('daily')} disabled={loading || dailyBlocked}>
              {dailyButtonLabel}
            </button>
          </article>

          <article className="panel mode-card">
            <span className="mode-tag">Multiplayer</span>
            <h2>1v1 Live Arena</h2>
            <p>Create a room, share a code, and race the same puzzle sequence against a rival.</p>
            <button className="neon-button" onClick={() => { initAudio(); sounds.select(); setScreen('arena') }}>Enter arena</button>
          </article>
        </section>
      )}

      <section className="leaderboard-panel panel">
        <div className="section-heading">
          <div>
            <span className="eyebrow">Global ladder</span>
            <h2>Top 20</h2>
          </div>
          <button className="ghost-button" onClick={refreshLeaderboard}>Refresh</button>
        </div>
        <div className="leaderboard-list">
          {leaderboard.length === 0 && <p className="muted">No rated players yet. Complete a run to appear here.</p>}
          {leaderboard.map((entry, index) => (
            <div key={entry.id} className={`leader-row ${entry.id === player?.id ? 'you' : ''}`}>
              <span className="rank">{index + 1}</span>
              <span className="name">{entry.name}</span>
              <span className="rating">{entry.rating}</span>
              <span className="streak">Streak {entry.highest_streak}</span>
              <span className="score">{entry.puzzles_solved} solved</span>
            </div>
          ))}
        </div>
      </section>
    </main>
  )
}
