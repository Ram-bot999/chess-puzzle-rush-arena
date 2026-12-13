let audioContext = null

function getContext() {
  if (!audioContext) {
    const AudioContextClass = window.AudioContext || window.webkitAudioContext
    if (!AudioContextClass) return null
    audioContext = new AudioContextClass()
  }
  if (audioContext.state === 'suspended') audioContext.resume()
  return audioContext
}

function tone(freq, duration = 0.08, type = 'square', volume = 0.04, delay = 0) {
  const ctx = getContext()
  if (!ctx) return
  const oscillator = ctx.createOscillator()
  const gain = ctx.createGain()
  oscillator.type = type
  oscillator.frequency.value = freq
  gain.gain.setValueAtTime(volume, ctx.currentTime + delay)
  gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + delay + duration)
  oscillator.connect(gain)
  gain.connect(ctx.destination)
  oscillator.start(ctx.currentTime + delay)
  oscillator.stop(ctx.currentTime + delay + duration)
}

export function initAudio() {
  getContext()
}

export const sounds = {
  select: () => tone(520, 0.04, 'sine', 0.025),
  move: () => tone(340, 0.07, 'triangle', 0.05),
  capture: () => {
    tone(220, 0.08, 'sawtooth', 0.045)
    tone(140, 0.1, 'triangle', 0.05, 0.04)
  },
  correct: () => {
    tone(523, 0.08, 'sine', 0.05)
    tone(784, 0.12, 'sine', 0.05, 0.07)
  },
  wrong: () => {
    tone(180, 0.18, 'sawtooth', 0.06)
    tone(120, 0.22, 'square', 0.045, 0.05)
  },
  hint: () => tone(880, 0.08, 'sine', 0.04),
  win: () => [523, 659, 784, 1047].forEach((freq, i) => tone(freq, 0.14, 'sine', 0.05, i * 0.09)),
  lose: () => [392, 330, 262, 196].forEach((freq, i) => tone(freq, 0.16, 'triangle', 0.05, i * 0.1)),
  tick: () => tone(980, 0.04, 'square', 0.025),
}
