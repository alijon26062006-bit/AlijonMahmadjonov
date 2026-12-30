// Короткие сигналы: слышно, что цена учтена, и смотреть на экран не нужно.
let ctx: AudioContext | null = null
export function unlock() { try { ctx ??= new AudioContext(); void ctx.resume() } catch { /* без звука */ } }
function tone(f: number, at: number, dur: number, vol: number, type: OscillatorType = 'sine') {
  if (!ctx) return
  const o = ctx.createOscillator(), g = ctx.createGain(), t = ctx.currentTime + at
  o.type = type; o.frequency.value = f
  g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(vol, t + 0.008); g.gain.exponentialRampToValueAtTime(0.0008, t + dur)
  o.connect(g).connect(ctx.destination); o.start(t); o.stop(t + dur + 0.02)
}
export const sound = {
  shot: () => tone(1900, 0, 0.03, 0.12, 'square'),
  added: () => { tone(880, 0, 0.09, 0.2); tone(1320, 0.07, 0.13, 0.2) },
  ask: () => { tone(520, 0, 0.12, 0.16, 'triangle'); tone(520, 0.17, 0.12, 0.16, 'triangle') },
  known: () => tone(330, 0, 0.07, 0.07),
  error: () => tone(200, 0, 0.25, 0.15, 'square'),
}
