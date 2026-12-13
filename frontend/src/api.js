const configuredApiUrl = import.meta.env.VITE_API_URL
const isLocalhost = ['localhost', '127.0.0.1'].includes(window.location.hostname)
const API_URL = (configuredApiUrl || (isLocalhost ? 'http://localhost:8000' : window.location.origin)).replace(/\/$/, '')
const TOKEN_KEY = 'chess-puzzle-rush-token'

export function getSessionToken() {
  try {
    return localStorage.getItem(TOKEN_KEY)
  } catch {
    return null
  }
}

export function setSessionToken(token) {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token)
    else localStorage.removeItem(TOKEN_KEY)
  } catch {
    // ignore storage failures
  }
}

export function clearSessionToken() {
  setSessionToken(null)
}

async function request(path, options = {}) {
  const token = getSessionToken()
  const response = await fetch(`${API_URL}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(options.headers || {}),
    },
    ...options,
  })
  if (!response.ok) {
    const text = await response.text()
    let message = text
    try {
      const data = JSON.parse(text)
      message = data.detail || data.message || text
    } catch {
      // keep raw text
    }
    throw new Error(message || `Request failed: ${response.status}`)
  }
  return response.json()
}

export const api = {
  signup: (username, password) => request('/api/auth/signup', { method: 'POST', body: JSON.stringify({ username, password }) }),
  login: (username, password) => request('/api/auth/login', { method: 'POST', body: JSON.stringify({ username, password }) }),
  guest: () => request('/api/auth/guest', { method: 'POST' }),
  logout: () => request('/api/auth/logout', { method: 'POST' }),
  me: () => request('/api/auth/me'),
  daily: () => request('/api/daily'),
  leaderboard: (limit = 20) => request(`/api/leaderboard?limit=${limit}`),
  puzzles: () => request('/api/puzzles'),
  puzzle: (id) => request(`/api/puzzles/${id}`),
  puzzleSolution: (id) => request(`/api/puzzles/${id}/solution`),
  startRun: (mode) => request('/api/runs/start', { method: 'POST', body: JSON.stringify({ mode }) }),
  submitMove: (runId, move) => request(`/api/runs/${runId}/move`, { method: 'POST', body: JSON.stringify({ move }) }),
  hint: (runId) => request(`/api/runs/${runId}/hint`, { method: 'POST', body: JSON.stringify({}) }),
  finishRun: (runId, reason = 'finished') => request(`/api/runs/${runId}/finish`, { method: 'POST', body: JSON.stringify({ reason }) }),
  botState: (runId) => request(`/api/runs/${runId}/bot`),
}

export function arenaSocketUrl() {
  const base = API_URL || window.location.origin
  return `${base.replace(/^http/, 'ws')}/ws/arena`
}

export function toUci(move) {
  return `${move.from}${move.to}${move.promotion || ''}`
}
