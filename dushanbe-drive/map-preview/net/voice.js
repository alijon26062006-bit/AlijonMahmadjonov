// Голос между игроками: WebRTC, телефон с телефоном (или через TURN). С кем соединяться, решает сервер; здесь — громкость, стены машины, рация и телефон.
import { server } from './server.js';
export const CH = { near: 1, car: 2, call: 4, group: 8, radio: 16 };
const KEY = 'dd-voice-1', clamp = (v, a, b) => Math.max(a, Math.min(b, v)), DEF = { on: false, mode: 'ptt', loud: 1, mic: 1, vol: 1, ch: 1, gate: 0.02, muted: [] };

export function createVoice({ N, toast, me, look, changed }) { // me() → {x, z, car, win}; look() → куда смотрит камера
  let S = { ...DEF }; try { S = { ...DEF, ...JSON.parse(localStorage.getItem(KEY)) }; } catch { /* первый запуск */ } const save = () => { try { localStorage.setItem(KEY, JSON.stringify(S)); } catch { /* хранилище закрыто */ } };
  let ctx = null, stream = null, micGain, meter, sendTrack = null, out, level = 0, held = false, open = false, quiet = 0, talk = 0, busy = false, state = 'off', why = ''; const peers = new Map(), muted = new Set(S.muted), buf = new Float32Array(512);
  const V = { get S() { return S; }, get state() { return state; }, get why() { return why; }, get level() { return level; }, get talking() { return talk; }, peers, muted };
  const tell = () => { for (const [id, p] of peers) p.loud = talkOf(p) > 0; changed(); };

  // ---------- микрофон ----------
  const secure = () => isSecureContext && !!navigator.mediaDevices?.getUserMedia;
  async function start() {
    if (busy || state === 'on') return state === 'on'; busy = true; state = 'asking'; why = ''; changed();
    try {
      if (!N.voice.on) throw Error(N.voice.why || 'Голос сейчас недоступен'); if (!secure()) throw Error('Голос работает только по защищённому адресу (https)');
      const ask = await server.app?.askMic?.(); if (ask === 'forever') throw Error('Микрофон запрещён. Разрешите его в настройках телефона');
      stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
      const A = window.AudioContext || window.webkitAudioContext; ctx = new A(); await ctx.resume?.(); out = ctx.createGain(); out.gain.value = S.vol; const lim = ctx.createDynamicsCompressor(); out.connect(lim).connect(ctx.destination);
      const src = ctx.createMediaStreamSource(stream), dest = ctx.createMediaStreamDestination(); micGain = ctx.createGain(); micGain.gain.value = S.mic; meter = ctx.createAnalyser(); meter.fftSize = 512; src.connect(micGain); micGain.connect(meter); micGain.connect(dest); sendTrack = dest.stream.getAudioTracks()[0]; sendTrack.enabled = true;
      stream.getAudioTracks()[0].onended = () => { stop(); why = 'Микрофон отключился'; toast(why, true); }; state = 'on'; S.on = true; save(); N.tx({ t: 'voice', on: 1, loud: S.loud, mute: 0 });
    } catch (e) { stream?.getTracks().forEach(t => t.stop()); stream = null; state = 'error'; why = { NotAllowedError: 'Доступ к микрофону не разрешён', NotFoundError: 'Микрофон не найден', NotReadableError: 'Микрофон занят другой программой' }[e.name] || e.message; toast(why, true); }
    busy = false; changed(); return state === 'on';
  }
  function stop(keep) { N.tx({ t: 'voice', on: 0 }); for (const id of [...peers.keys()]) drop(id); stream?.getTracks().forEach(t => t.stop()); stream = null; ctx?.close(); ctx = null; sendTrack = null; talk = 0; held = open = false; state = 'off'; if (!keep) { S.on = false; save(); } changed(); }

  // ---------- соединение с одним игроком ----------
  function peer(id, m) {
    const pc = new RTCPeerConnection({ iceServers: N.voice.ice || [], iceTransportPolicy: N.voice.relay ? 'relay' : 'all', bundlePolicy: 'max-bundle' }), p = { id, pc, name: m.name, ch: m.ch, talk: m.talk || 0, hearing: m.loud ?? 1, start: !!m.start, ice: [], ready: false, making: false, track: sendTrack.clone(), at: performance.now() }; p.track.enabled = false; peers.set(id, p);
    const sender = pc.addTrack(p.track, new MediaStream([p.track])); const send = d => N.tx({ t: 'sig', to: id, d });
    pc.onicecandidate = e => { if (e.candidate) send({ ice: e.candidate.toJSON() }); };
    pc.onnegotiationneeded = async () => { if (!p.start && !pc.remoteDescription) return; try { p.making = true; const o = await pc.createOffer(); if (pc.signalingState !== 'stable') return; await pc.setLocalDescription({ type: o.type, sdp: thrifty(o.sdp) }); send({ sdp: pc.localDescription }); } catch (e) { console.warn('голос', e); } finally { p.making = false; } };
    pc.ontrack = e => listen(p, e.streams[0] || new MediaStream([e.track]));
    pc.onconnectionstatechange = () => { p.state = pc.connectionState; if (pc.connectionState === 'connected') { const q = sender.getParameters(); if (q.encodings?.[0]) { q.encodings[0].maxBitrate = 24000; sender.setParameters(q).catch(() => {}); } } if (pc.connectionState === 'failed' && p.start) { if ((p.fails = (p.fails || 0) + 1) < 6) pc.restartIce(); } tell(); };
    return p;
  }
  const thrifty = sdp => sdp.replace(/(a=fmtp:\d+ [^\r\n]*useinbandfec=1)(?![^\r\n]*usedtx)/g, '$1;usedtx=1'); // в тишине почти ничего не передаём; потерянное восстанавливаем
  async function signal(m) {
    const p = peers.get(m.from), d = m.d; if (!p || !ctx) return; const pc = p.pc;
    try {
      if (d.sdp) { const clash = d.sdp.type === 'offer' && (p.making || pc.signalingState !== 'stable'); if (clash && p.start) return; await pc.setRemoteDescription(d.sdp); p.ready = true; for (const c of p.ice.splice(0)) await pc.addIceCandidate(c).catch(() => {}); if (d.sdp.type === 'offer') { const a = await pc.createAnswer(); await pc.setLocalDescription({ type: a.type, sdp: thrifty(a.sdp) }); N.tx({ t: 'sig', to: p.id, d: { sdp: pc.localDescription } }); } }
      else if (d.ice) { if (p.ready) await pc.addIceCandidate(d.ice); else if (p.ice.length < 60) p.ice.push(d.ice); }
    } catch (e) { console.warn('голос, договор', e); }
  }
  function listen(p, stream) { // звук собеседника: приглушение стенами → рация/телефон → сторона → громкость
    p.el = new Audio(); p.el.srcObject = stream; p.el.muted = true; p.el.play().catch(() => {}); // без этого Chrome не отдаёт звук в обработку
    p.src = ctx.createMediaStreamSource(stream); p.low = ctx.createBiquadFilter(); p.low.type = 'lowpass'; p.low.frequency.value = 18000; p.high = ctx.createBiquadFilter(); p.high.type = 'highpass'; p.high.frequency.value = 40; p.pan = ctx.createStereoPanner(); p.gain = ctx.createGain(); p.gain.gain.value = 0; p.an = ctx.createAnalyser(); p.an.fftSize = 512; p.src.connect(p.low).connect(p.high).connect(p.pan).connect(p.gain).connect(out); p.src.connect(p.an);
  }
  function drop(id) { const p = peers.get(id); if (!p) return; peers.delete(id); p.pc.onnegotiationneeded = p.pc.onconnectionstatechange = p.pc.onicecandidate = null; p.track.stop(); p.pc.close(); if (p.el) { p.el.srcObject = null; } for (const n of [p.src, p.low, p.high, p.pan, p.gain]) n?.disconnect(); changed(); }

  // ---------- что говорит сервер ----------
  const on = {
    state(s) { if (s === 'on' && S.on && state !== 'on') { if (N.voice.on) start(); } else if (s === 'on' && state === 'on') { for (const id of [...peers.keys()]) drop(id); talk = 0; N.tx({ t: 'voice', on: 1, loud: S.loud, mute: 0 }); } },
    lost() { for (const id of [...peers.keys()]) drop(id); talk = 0; },
    voice(m) { if (!m.on && state === 'on') { stop(true); toast(m.why || 'Голос выключен', true); } },
    peer(m) { if (!m.ch) return drop(m.id); if (state !== 'on') return; const p = peers.get(m.id); if (p && !m.start) { p.ch = m.ch; gates(); return tell(); } if (p) drop(m.id); peer(m.id, m); gates(); tell(); },
    sig: signal, talk(m) { const p = peers.get(m.id); if (p) { p.talk = m.ch; p.hearing = m.loud; tell(); } }, talkoff() { talk = 0; held = false; tell(); }, call() { gates(); },
  };
  // мой голос уходит только тем, кому сейчас говорю: по выбранному каналу и собеседнику по телефону
  function gates() { for (const p of peers.values()) p.track.enabled = !muted.has(p.id) && (p.ch & CH.call ? true : talk === 1 ? !!(p.ch & 3) : talk ? !!(p.ch & talk) : false); }
  function setTalk() { const want = state !== 'on' ? 0 : held || open ? S.ch : 0; if (want === talk) return; talk = want; N.tx({ t: 'talk', ch: want }); gates(); tell(); }
  const talkOf = p => p.ch & CH.call ? CH.call : p.talk === 1 && p.ch & 3 ? 1 : p.talk && p.ch & p.talk ? p.talk : 0;

  // ---------- громкость: 10 раз в секунду ----------
  let next = 0;
  function update(now) {
    if (state !== 'on' || now < next) return; next = now + 100; meter.getFloatTimeDomainData(buf); let s = 0; for (const v of buf) s += v * v; level = Math.sqrt(s / buf.length);
    if (S.mode === 'open' && !held) { if (level > S.gate) { open = true; quiet = now + 700; } else if (now > quiet) open = false; } else if (S.mode !== 'open') open = false; setTalk();
    const m = me(), t = ctx.currentTime; let heard = false;
    for (const p of peers.values()) { if (!p.gain) continue; const ch = talkOf(p); let g = 0, low = 18000, high = 40, side = 0;
      if (muted.has(p.id)) g = 0; else if (ch === 4) { g = 1; low = 3400; high = 300; } else if (ch === 8) { g = 0.95; low = 6000; high = 150; } else if (ch === 16) { g = 0.9; low = 2700; high = 450; }
      else if (ch === 1) { const o = N.others.get(p.id), same = p.ch & 2; if (same) { g = 1; } else if (o) { const R = (N.voice.hear || [3, 15, 30])[p.hearing] || 15, cab = o.m === 'd' || o.seat, cx = o.m === 'd' ? o.solid?.x ?? o.x : o.x, cz = o.m === 'd' ? o.solid?.z ?? o.z : o.z, dx = cx - m.x, dz = cz - m.z, d = Math.hypot(dx, dz); g = d <= 2 ? 1 : clamp(1 - (d - 2) / Math.max(1, R - 2), 0, 1) ** 1.6;
          const carOf = o.seat ? N.others.get(o.seat) || (o.seat === N.id ? null : o) : o; if (cab && !(carOf?.info?.w)) { g *= 0.25; low = 650; } else if (cab) { g *= 0.85; low = 6000; } if (m.car && !m.win) { g *= 0.25; low = Math.min(low, 650); } else if (m.car) low = Math.min(low, 6000); // закрытые стёкла: вчетверо тише и глухо
          const a = look(); side = d > 1 ? clamp((dx * a.z - dz * a.x) / d * -0.8, -0.8, 0.8) : 0; } else if (N.room) { g = 0.9; } }
      p.vol = g; p.gain.gain.setTargetAtTime(g, t, 0.06); p.low.frequency.setTargetAtTime(low, t, 0.05); p.high.frequency.setTargetAtTime(high, t, 0.05); p.pan.pan.setTargetAtTime(side, t, 0.08); p.an.getFloatTimeDomainData(buf); let e = 0; for (const v of buf) e += v * v; p.level = Math.sqrt(e / buf.length); const loud = ch > 0 && g > 0.02 && p.level > 0.008; heard ||= loud; const o = N.others.get(p.id); if (o) o.loud = loud; if (loud !== p.was) { p.was = loud; changed(); } }
    V.heard = heard;
  }
  return Object.assign(V, { start, stop, update, on, press(v) { if (state !== 'on') return v && start(); held = v; setTalk(); }, set(k, v) { S[k] = v; if (k === 'vol' && out) out.gain.value = v; if (k === 'mic' && micGain) micGain.gain.value = v; if (k === 'loud') N.tx({ t: 'voice', loud: v }); if (k === 'ch') setTalk(); save(); changed(); }, mute(id, v = !muted.has(id)) { v ? muted.add(id) : muted.delete(id); S.muted = [...muted]; save(); gates(); changed(); return v; } });
}
