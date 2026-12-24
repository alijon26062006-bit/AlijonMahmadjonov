// Звук без файлов: мотор, шум улицы, гудок, шаги. Включается после первого касания (так требуют телефоны).
export function createSound() {
  let ctx = null, out, engine, engGain, filter, city, cityGain, on = true, stepIn = 0;
  try { on = localStorage.getItem('dd-sound') !== '0'; } catch { /* хранилище закрыто */ }
  function start() {
    if (ctx) { ctx.resume?.(); return; }
    const A = window.AudioContext || window.webkitAudioContext; if (!A) return;
    ctx = new A(); out = ctx.createGain(); out.gain.value = on ? 0.55 : 0; out.connect(ctx.destination);
    engGain = ctx.createGain(); engGain.gain.value = 0; filter = ctx.createBiquadFilter(); filter.type = 'lowpass'; filter.frequency.value = 260; engGain.connect(filter).connect(out);
    engine = [1, 0.5, 1.51].map((k, i) => { const o = ctx.createOscillator(), g = ctx.createGain(); o.type = i === 1 ? 'triangle' : 'sawtooth'; g.gain.value = [0.5, 0.7, 0.18][i]; o.connect(g).connect(engGain); o.start(); return [o, k]; });
    const n = ctx.createBuffer(1, ctx.sampleRate * 3, ctx.sampleRate), d = n.getChannelData(0); let b = 0; for (let i = 0; i < d.length; i++) { b = b * 0.97 + (Math.random() * 2 - 1) * 0.03; d[i] = b * 6; }
    city = ctx.createBufferSource(); city.buffer = n; city.loop = true; cityGain = ctx.createGain(); cityGain.gain.value = 0; city.connect(cityGain).connect(out); city.start();
  }
  const tone = (f, t, v, type = 'square', at = 0) => { const o = ctx.createOscillator(), g = ctx.createGain(), s = ctx.currentTime + at; o.type = type; o.frequency.value = f; g.gain.setValueAtTime(0, s); g.gain.linearRampToValueAtTime(v, s + 0.02); g.gain.setValueAtTime(v, s + t - 0.05); g.gain.linearRampToValueAtTime(0, s + t); o.connect(g).connect(out); o.start(s); o.stop(s + t); };
  return {
    start, get on() { return on; }, stop() { ctx?.close?.(); ctx = null; },
    toggle() { on = !on; try { localStorage.setItem('dd-sound', on ? '1' : '0'); } catch { /* хранилище закрыто */ } start(); out?.gain.setTargetAtTime(on ? 0.55 : 0, ctx.currentTime, 0.05); },
    horn(d) { if (ctx && on && d < 90) for (const f of [392, 494]) tone(f, 0.35, 0.09 * (1 - d / 100)); },
    ring() { if (ctx && on) [880, 1175, 880, 1175].forEach((f, i) => tone(f, 0.11, 0.07, 'sine', i * 0.13)); },
    crash() { if (ctx && on) { tone(70, 0.3, 0.5, 'sawtooth'); tone(180, 0.14, 0.25, 'square'); } },
    update(dt, drive, v, gas, foot, busy) {
      if (!ctx) return; const t = ctx.currentTime, gear = Math.min(4, Math.floor(v / 8)), rpm = 34 + (v - gear * 8) * 5.5 + gear * 9 + (gas ? 8 : 0);
      engGain.gain.setTargetAtTime(drive ? 0.11 + (gas ? 0.07 : 0) : 0, t, 0.12); filter.frequency.setTargetAtTime(220 + v * 14 + (gas ? 160 : 0), t, 0.1);
      for (const [o, k] of engine) o.frequency.setTargetAtTime(rpm * k * 1.6, t, 0.08);
      cityGain.gain.setTargetAtTime(0.05 + busy * 0.16 + (drive ? v * 0.006 : 0), t, 0.5);
      if (foot > 0.5 && (stepIn -= dt * foot) < 0) { stepIn = foot > 2.6 ? 1.35 : 0.78; if (on) tone(75 + Math.random() * 20, 0.07, 0.16, 'triangle'); }
    },
  };
}
