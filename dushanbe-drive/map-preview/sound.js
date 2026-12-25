// Звук без файлов: мотор, шум улицы, гудок, шаги. Включается после первого касания (так требуют телефоны).
export function createSound() {
  let ctx = null, out, engine, engGain, filter, city, cityGain, on = true, stepIn = 0, noise, skid, skidGain, skidF, breath, breathF, throb;
  try { on = localStorage.getItem('dd-sound') !== '0'; } catch { /* хранилище закрыто */ }
  function start() {
    if (ctx) { ctx.resume?.(); return; }
    const A = window.AudioContext || window.webkitAudioContext; if (!A) return;
    ctx = new A(); out = ctx.createGain(); out.gain.value = on ? 0.55 : 0; out.connect(ctx.destination);
    engGain = ctx.createGain(); engGain.gain.value = 0; filter = ctx.createBiquadFilter(); filter.type = 'lowpass'; filter.frequency.value = 260; engGain.connect(filter).connect(out);
    // мотор: вспышки цилиндров (основной тон), их половина и обертоны — неровная работа слышна через биение
    engine = [[1, 'sawtooth', 0.5], [0.5, 'triangle', 0.75], [1.5, 'sawtooth', 0.16], [2.02, 'square', 0.07]].map(([k, type, v]) => { const o = ctx.createOscillator(), g = ctx.createGain(); o.type = type; g.gain.value = v; o.connect(g).connect(engGain); o.start(); return [o, k]; });
    const n = ctx.createBuffer(1, ctx.sampleRate * 3, ctx.sampleRate), d = n.getChannelData(0); let b = 0; for (let i = 0; i < d.length; i++) { b = b * 0.97 + (Math.random() * 2 - 1) * 0.03; d[i] = b * 6; }
    city = ctx.createBufferSource(); city.buffer = n; city.loop = true; cityGain = ctx.createGain(); cityGain.gain.value = 0; city.connect(cityGain).connect(out); city.start();
    const w = ctx.createBuffer(1, ctx.sampleRate * 2, ctx.sampleRate), e = w.getChannelData(0); for (let i = 0; i < e.length; i++) e[i] = Math.random() * 2 - 1; noise = w; const loop = () => { const q = ctx.createBufferSource(); q.buffer = w; q.loop = true; q.start(); return q; };
    skidF = ctx.createBiquadFilter(); skidF.type = 'bandpass'; skidF.frequency.value = 900; skidF.Q.value = 5; skidGain = ctx.createGain(); skidGain.gain.value = 0; loop().connect(skidF).connect(skidGain).connect(out); // визг шин
    breathF = ctx.createBiquadFilter(); breathF.type = 'bandpass'; breathF.frequency.value = 300; breathF.Q.value = 0.8; breath = ctx.createGain(); breath.gain.value = 0; loop().connect(breathF).connect(breath).connect(out); // впуск и выпуск
  }
  let car = { on: false };
  const burst = (t, v, f, q, at = 0) => { const b = ctx.createBufferSource(), l = ctx.createBiquadFilter(), g = ctx.createGain(), s = ctx.currentTime + at; b.buffer = noise; l.type = 'bandpass'; l.frequency.value = f; l.Q.value = q; g.gain.setValueAtTime(v, s); g.gain.exponentialRampToValueAtTime(0.001, s + t); b.connect(l).connect(g).connect(out); b.start(s, Math.random()); b.stop(s + t); };
  const tone = (f, t, v, type = 'square', at = 0) => { const o = ctx.createOscillator(), g = ctx.createGain(), s = ctx.currentTime + at; o.type = type; o.frequency.value = f; g.gain.setValueAtTime(0, s); g.gain.linearRampToValueAtTime(v, s + 0.02); g.gain.setValueAtTime(v, s + t - 0.05); g.gain.linearRampToValueAtTime(0, s + t); o.connect(g).connect(out); o.start(s); o.stop(s + t); };
  return {
    start, get on() { return on; }, stop() { ctx?.close?.(); ctx = null; },
    toggle() { on = !on; try { localStorage.setItem('dd-sound', on ? '1' : '0'); } catch { /* хранилище закрыто */ } start(); out?.gain.setTargetAtTime(on ? 0.55 : 0, ctx.currentTime, 0.05); },
    horn(d) { if (ctx && on && d < 90) for (const f of [392, 494]) tone(f, 0.35, 0.09 * (1 - d / 100)); },
    ring() { if (ctx && on) [880, 1175, 880, 1175].forEach((f, i) => tone(f, 0.11, 0.07, 'sine', i * 0.13)); },
    crash(h = 8) { if (!ctx || !on) return; const k = Math.min(1, 0.25 + h / 14); burst(0.35 * k + 0.1, 0.7 * k, 420, 0.6); burst(0.5 * k, 0.28 * k, 2600, 1.2, 0.03); tone(62, 0.28, 0.45 * k, 'sine'); },
    // короткие звуки машины: стартёр, передача, хруст, поворотник, кочка
    car(e, x) { if (!ctx || !on) return; if (e === 'crank') { for (let i = 0; i < 7; i++) tone(92 + (i % 2) * 16, 0.1, 0.13, 'sawtooth', i * 0.1); burst(0.7, 0.06, 900, 1); } else if (e === 'shift' || e === 'lever') { burst(0.05, 0.22, 700, 2); tone(120, 0.06, 0.16, 'triangle', 0.01); } else if (e === 'grind') burst(0.4, 0.3, 1500, 7); else if (e === 'tick') burst(0.02, x ? 0.1 : 0.06, x ? 2400 : 1700, 6); else if (e === 'bump') { tone(58, 0.12, Math.min(0.4, x * 0.12), 'sine'); burst(0.08, 0.12, 300, 1); } else if (e === 'door') { if (x) { burst(0.05, 0.16, 1300, 4); burst(0.2, 0.03, 500, 2); } else { tone(74, 0.14, 0.34, 'sine'); burst(0.07, 0.24, 420, 1); burst(0.03, 0.12, 1800, 5); } } else if (e === 'wipe') burst(0.34, 0.035, 520, 1.5); else if (e === 'stall') tone(48, 0.25, 0.3, 'sawtooth'); },
    engine(s) { car = s; },
    update(dt, drive, v, gas, foot, busy) {
      if (!ctx) return; const t = ctx.currentTime, c = car, run = drive && c.on ? 1 : 0, f = Math.max(9, (c.rpm || 0) / 60 * (c.cyl || 4) / 2), k = Math.min(1, (c.rpm || 0) / 6000), load = Math.max(0, c.load || 0), wall = c.inside ? 0.6 : 1;
      engGain.gain.setTargetAtTime(run * (0.055 + 0.07 * k + 0.12 * load) * (0.94 + Math.random() * 0.12), t, 0.04); filter.frequency.setTargetAtTime((180 + 900 * k + 1300 * load * (0.3 + k)) * wall, t, 0.05);
      for (const [o, q] of engine) o.frequency.setTargetAtTime(f * q * (1 + (Math.random() - 0.5) * 0.02 * (1.4 - k)), t, 0.03);
      breath.gain.setTargetAtTime(run * (0.01 + load * 0.05 + k * 0.03) + (drive ? Math.min(0.09, v * v * 0.00009) : 0), t, 0.08); breathF.frequency.setTargetAtTime(220 + 900 * k + v * 12, t, 0.1);
      skidGain.gain.setTargetAtTime(drive ? Math.min(0.32, (c.skid || 0) * 0.34) * Math.min(1, v / 3 + (load > 0.4 ? 0.5 : 0)) + (c.scrape ? 0.12 : 0) : 0, t, 0.05); skidF.frequency.setTargetAtTime(c.scrape ? 1800 : 720 + (c.skid || 0) * 420, t, 0.08);
      cityGain.gain.setTargetAtTime(0.05 + busy * 0.16 + (drive ? v * 0.006 : 0), t, 0.5);
      if (foot > 0.5 && (stepIn -= dt * foot) < 0) { stepIn = foot > 2.6 ? 1.35 : 0.78; if (on) tone(75 + Math.random() * 20, 0.07, 0.16, 'triangle'); }
    },
  };
}
