import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type Op } from '../lib/api'
import { digits, fmt, SIGN, tagsWord, toMinor, toStr } from '../lib/money'
import { useStore } from '../lib/store'
import { haptic, keepOpen } from '../lib/telegram'
import { AmountPad } from '../screens/Amount'
import { fit, Price } from '../ui/kit'
import { uuid } from '../vision/engine'
import type { Hint, StepResult, TagEvent, TagState, TagView } from '../vision/types'
import { Camera, type CameraError } from './camera'
import { sound, unlock } from './sound'
import { type Snap, snapper } from './snap'
import { base64, toJpeg, vision, type Vision } from './vision'

const HINT: Record<Exclude<Hint, null>, string> = {
  dark: 'Темно, цифры плохо видно', glare: 'Блик на ценнике. Чуть наклоните телефон', blur: 'Размыто. Задержите телефон на секунду', far: 'Мелко. Подойдите ближе', cut: 'Ценник не помещается в кадр', fast: 'Слишком быстро. Двигайтесь медленнее' }
const COLOR: Record<TagState, string> = { seen: '#ffffff', reading: '#ffffff', counted: '#35d39a', ask: '#ff9d3c', known: '#a8b8c2', skipped: '#a8b8c2', unreadable: '#ff9d3c' }
interface Ask { ev: TagEvent; url: string }
interface Last { key: string; value: number; undone?: boolean; refused?: boolean }
const saved = (k: string, d: boolean) => { try { const v = localStorage.getItem(k); return v === null ? d : v === '1' } catch { return d } }
const save = (k: string, v: boolean) => { try { localStorage.setItem(k, v ? '1' : '0') } catch { /* не страшно */ } }

export function Scanner({ onClose }: { onClose: () => void }) {
  const { dash } = useStore(), [local, setLocal] = useState(() => saved('sia-local', false))
  return <Screen key={local ? 'l' : 's'} onClose={onClose} fast={dash.snap && !local} setLocal={dash.snap ? v => { save('sia-local', v); setLocal(v) } : null} />
}

function Screen({ onClose, fast, setLocal }: { onClose: () => void; fast: boolean; setLocal: ((v: boolean) => void) | null }) {
  const s = useStore(), { dash, cur, queue, q, totals, say } = s, rev = dash.revision!
  const video = useRef<HTMLVideoElement>(null), stage = useRef<HTMLDivElement>(null), cam = useRef(new Camera()), vis = useRef<Vision | Snap | null>(null)
  const [phase, setPhase] = useState<'loading' | 'on' | 'paused' | 'error'>('loading'), [error, setError] = useState(''), [cause, setCause] = useState(''), [progress, setProgress] = useState(0)
  const [tags, setTags] = useState<TagView[]>([]), [hint, setHint] = useState<Hint>(null), [note, setNote] = useState(''), [asks, setAsks] = useState<Ask[]>([]), [last, setLast] = useState<Last | null>(null)
  const [left, setLeft] = useState(0), [helping, setHelping] = useState(0), [drained, setDrained] = useState(false), [closing, setClosing] = useState(false)
  const [pad, setPad] = useState<{ ask?: Ask; tag?: TagView } | null>(null), [again, setAgain] = useState<TagView | null>(null), [menu, setMenu] = useState(false)
  const [torch, setTorch] = useState(false), [mute, setMute] = useState(() => saved('sia-mute', false)), [rescan, setRescan] = useState(false), [strict, setStrict] = useState(() => saved('sia-strict', false))
  const [debug] = useState(() => new URLSearchParams(location.search).has('debug')), [ms, setMs] = useState('')
  const hold = useRef(false)                                          // паузу поставил человек: сама она не снимается
  const running = useRef(false), muted = useRef(mute); muted.current = mute
  const [photo, setPhoto] = useState<{ key: string; url: string; at: number; price?: string; sec?: string } | null>(null)      // крупное фото только что снятого
  const events = useRef(new Map<string, TagEvent>()), ids = useRef(new Map<string, number>()), tries = useRef(new Map<string, number>()), live = useRef(s); live.current = s
  const sharp = useRef(false), lastSeen = useRef(0)
  const beep = (k: keyof typeof sound) => { if (!muted.current) sound[k]() }

  /** Учесть ценник: сразу на экран, в память телефона и в очередь на сервер. */
  const count = useCallback(async (ev: TagEvent, value: number, method: 'auto' | 'confirmed' | 'edited', key = ev.key) => {
    setLast({ key, value }); beep('added'); haptic('success')
    const jpg = fast ? null : await toJpeg(ev.crop).catch(() => null)            // через Claude снимок нигде не хранится
    await live.current.queue.add(live.current.dash.store.id, {
      client_key: key, revision_id: rev.id, type: 'SCAN', value: toStr(value), currency: cur, method, confidence: Math.min(1, Math.max(0, ev.confidence)),
      ai_value: ev.value !== null ? toStr(ev.value) : undefined, ai_text: ev.text.slice(0, 300) || undefined, fingerprint: ev.look || undefined, photo: jpg ? await base64(jpg) : undefined })
  }, [cur, rev.id])

  const ask = useCallback(async (ev: TagEvent) => {
    const jpg = await toJpeg(ev.crop, 0.9).catch(() => null)
    setAsks(a => (a.some(x => x.ev.key === ev.key) ? a : [...a, { ev, url: jpg ? URL.createObjectURL(jpg) : '' }]))
    beep('ask'); haptic('warning')
  }, [])

  /** Телефон не уверен: спрашиваем сервер, и только потом человека. */
  const help = useCallback(async (ev: TagEvent): Promise<boolean> => {          // true: ответ придёт из потока зрения отдельно
    const { dash: d, queue: qu } = live.current
    let value = ev.value, currency = ev.currency, reasons = ev.reasons, alts = ev.alternatives
    if (qu.online) try {
      const jpg = await toJpeg(ev.crop, 0.92)
      if (jpg) {
        const r = await api<{ value: string | null; level: string; confidence: number; currency: string | null; alternatives: string[]; reasons: string[] }>('POST', `/stores/${d.store.id}/recognize`, jpg, 12000)
        const v = r.value ? toMinor(r.value) : null
        const fits = v !== null && v <= toMinor(d.store.max_price) && (!r.currency || r.currency === d.store.currency) && !ev.reasons.some(x => x.startsWith('На ценнике рубли') || x.startsWith('На ценнике тенге') || (x.startsWith('Рядом ценники') && r.currency !== d.store.currency))
        if (v !== null && r.level === 'high' && fits && (value === null || v === value)) { vis.current?.send({ t: 'resolve', key: ev.key, value: v, confidence: r.confidence }); return true }
        if (r.currency) currency = r.currency as TagEvent['currency']
        if (v !== null) { alts = [...new Set([...(value !== null && value !== v ? [value] : []), ...alts, ...r.alternatives.map(toMinor)])].filter(x => x !== v).slice(0, 3); value = v; reasons = [...new Set([...ev.reasons, ...r.reasons])] }
      }
    } catch { /* сервер не помог, решит сотрудник */ }
    if (value === null) {                                             // цену не видно: сумма не добавляется, пробуем ещё раз
      const n = (tries.current.get(ev.key) ?? 0) + 1
      tries.current.set(ev.key, n)
      if (n < 3) { vis.current?.send({ t: 'decide', id: ev.id, key: ev.key, value: null, state: 'retry' }); return true }
    }
    if (currency && currency !== d.store.currency) reasons = [currency === 'RUB' ? 'На ценнике рубли, а магазин считает в тенге' : 'На ценнике тенге, а магазин считает в рублях', ...reasons.filter(x => !x.startsWith('На ценнике'))]
    const full = { ...ev, value, currency, alternatives: alts, reasons }
    events.current.set(ev.key, full)
    void ask(full)
    return false
  }, [ask])

  const next = useRef<() => void>(() => {})
  const padNow = useRef(pad); padNow.current = pad
  const take = useCallback((ev: TagEvent) => {
    const p = padNow.current
    if (p?.tag && p.tag.id === ev.id && (ev.kind === 'add' || ev.kind === 'known')) { setPad(null); say(ev.kind === 'add' ? 'Сканер успел прочитать эту цену сам' : 'Этот ценник уже учтён') }
    if (events.current.size > 80) events.current.delete(events.current.keys().next().value!)
    events.current.set(ev.key, ev)
    const old = [...events.current.values()]                             // снимки держим только у последних: память телефона не бесконечна
    if (old.length > 25) { const e = old[old.length - 26]; if (e.crop) events.current.set(e.key, { ...e, crop: null }) }
    if (ev.kind === 'add') void count(ev, ev.value!, 'auto')
    else if (ev.kind === 'manual') void count(ev, ev.value!, 'edited')
    else if (ev.kind === 'ask') void ask(ev)
    else if (ev.kind === 'help') { setHelping(n => n + 1); void help(ev).then(later => { if (!later) setHelping(n => n - 1) }) }
    else beep('known')
  }, [ask, count, help, say])
  const onStep = useCallback((r: StepResult) => {
    setTags(r.tags); setHint(r.hint); setNote(r.text ?? ''); setLeft(r.backlog)
    if (debug) setMs(`${vis.current?.backend} | поиск ${r.ms.detect.toFixed(0)} чтение ${r.ms.read.toFixed(0)} всего ${r.ms.total.toFixed(0)} | зум ${cam.current.zoom.toFixed(1)}→${r.zoom.toFixed(1)} | ${cam.current.info.width}×${cam.current.info.height}`)
    for (const ev of r.events) { take(ev); setPhoto(f => (f?.key !== ev.key ? f : ev.kind === 'ask' ? null : { ...f, price: ev.value === null ? '' : fmt(ev.value, cur) + (ev.kind === 'known' ? ', уже учтён' : ''), sec: ((performance.now() - f.at) / 1000).toFixed(1).replace('.', ',') })) }
    if (r.tags.length) lastSeen.current = performance.now()
    void cam.current.follow(r.zoom, performance.now())
    if (r.hint === 'far' && !cam.current.info.zoom && !sharp.current) { sharp.current = true; void cam.current.sharper() }
    if (running.current) next.current()
    else if (r.idle) { if (r.backlog > 0) vis.current?.send({ t: 'idle' }); else setDrained(true) }       // камера стоит, дочитываем снятое
  }, [take, debug])

  useEffect(() => {
    const opts = { currency: cur, maxPrice: toMinor(dash.store.max_price), rescan: false, strict }
    const v = (vis.current = fast ? snapper(`${dash.store.id}/${rev.id}`, opts, dash.store.id) : vision(`${dash.store.id}/${rev.id}`, opts)), camera = cam.current
    v.onStep = onStep; v.onEvent = ev => { setHelping(n => Math.max(0, n - 1)); if (ev) take(ev) }
    let stop = false, timer = 0, lock: any = null
    const loop = async () => {
      if (stop || !running.current || !video.current) return
      if (!(await v.frame(video.current, camera.zoom).catch(() => false))) timer = window.setTimeout(loop, 80)
    }
    next.current = () => { clearTimeout(timer); timer = window.setTimeout(loop, performance.now() - lastSeen.current > 3000 ? 110 : 8) }     // пустая полка: реже, экономим батарею
    const begin = async () => {
      setPhase('loading')
      try {
        setTorch(false)
        if (!(await camera.start(video.current!)) || stop) return
        if ('zooms' in v) {
          v.zooms(!!camera.info.zoom)
          v.logic.onShot = (key, sh) => { beep('shot'); const url = URL.createObjectURL(sh.jpeg); setPhoto(f => { if (f) URL.revokeObjectURL(f.url); return { key, url, at: performance.now() } }) }
        }
        const go = () => { if (stop) return; if (v.error) { setCause(v.error); setError(running.current || hold.current ? 'Распознавание остановилось. Всё учтённое сохранено. Откройте сканер снова' : 'Распознавание не запустилось. Закройте сканер и откройте снова. Если не поможет, пришлите снимок этого экрана'); running.current = false; return setPhase('error') } if (running.current) return; if (v.ready) { if (hold.current || live.current.dash.revision?.status !== 'active') return setPhase('paused'); running.current = true; setPhase('on'); next.current() } else setProgress(v.progress) }
        v.onState = go; go()
        try { lock = await (navigator as any).wakeLock?.request('screen') } catch { /* экран может погаснуть */ }
      } catch (e) { setCause(''); setError((e as CameraError).message); setPhase('error') }
    }
    camera.onEnded = () => { running.current = false; void begin() }
    const vis2 = () => { if (document.hidden) { running.current = false; void camera.stop() } else void begin() }
    document.addEventListener('visibilitychange', vis2)
    void begin(); keepOpen(true)
    const learn = () => { if (queue.online) v.learn(dash.store.id, rev.id).catch(() => {}) }
    learn()
    const poll = window.setInterval(learn, 20000)
    return () => { stop = true; running.current = false; clearTimeout(timer); clearInterval(poll); document.removeEventListener('visibilitychange', vis2); void camera.stop(); void lock?.release?.(); keepOpen(false); v.onState = () => {}; v.onStep = () => {}; v.onEvent = () => {} }
  }, [])

  useEffect(() => { vis.current?.send({ t: 'options', options: { rescan, strict } }) }, [rescan, strict])
  useEffect(() => { const done = queue.onDone; queue.onDone = (op: Op, i) => { ids.current.set(op.client_key, op.id); done(op, i) }; return () => { queue.onDone = done } }, [queue])
  useEffect(() => { if (rev.status !== 'active' && running.current) pause() }, [rev.status])

  useEffect(() => { const no = queue.onRejected; queue.onRejected = i => { setLast(l => (l?.key === i.op.client_key ? { ...l, refused: true } : l)); no(i) }; return () => { queue.onRejected = no } }, [queue])

  const pause = () => { hold.current = true; running.current = false; setDrained(false); setPhase('paused'); setTags([]); vis.current?.send({ t: 'idle' }) }
  /** Закрываемся, только когда снятое дочитано, а на все вопросы ответили. */
  const finish = () => { if (phase === 'error' || phase === 'loading' || !vis.current?.ready) return onClose(); setClosing(true); if (running.current) pause() }
  useEffect(() => { if (closing && drained && !helping && !asks.length) onClose() }, [closing, drained, helping, asks.length])
  const resume = () => { unlock(); setClosing(false); if (rev.status !== 'active') return say('Ревизию поставили на паузу', true); hold.current = false; running.current = true; setPhase('on'); next.current() }
  const drop = (a: Ask) => { setAsks(x => x.filter(y => y !== a)); if (a.url) URL.revokeObjectURL(a.url) }
  const tooBig = (v: number) => { const big = v > toMinor(dash.store.max_price); if (big) say(`Цена больше предела магазина: ${fmt(dash.store.max_price, cur)}`, true); return big }
  const decide = (a: Ask, value: number, edited: boolean) => {
    if (tooBig(value)) return
    drop(a); setPad(null)
    vis.current?.send({ t: 'decide', id: a.ev.id, key: a.ev.key, value, state: 'counted' })
    void count(a.ev, value, edited ? 'edited' : 'confirmed')
  }
  const skip = (a: Ask) => {
    drop(a); haptic('light')
    vis.current?.send({ t: 'decide', id: a.ev.id, key: a.ev.key, value: a.ev.value, state: 'skipped' })
    void queue.add(dash.store.id, { client_key: a.ev.key, revision_id: rev.id, type: 'SKIP', currency: cur, ai_value: a.ev.value !== null ? toStr(a.ev.value) : undefined, ai_text: a.ev.text.slice(0, 300) })
  }
  const undo = async () => {
    if (!last) return
    const id = ids.current.get(last.key)
    if (await queue.cancel(last.key)) { /* ещё не уходила на сервер */ } else if (id) await queue.add(dash.store.id, { client_key: uuid(), revision_id: rev.id, type: 'VOID', target_id: id, currency: cur, reason: 'Отмена в сканере' })
    else return say('Сначала запись должна дойти до сервера', true)
    vis.current?.send({ t: 'forget', key: last.key })
    setLast({ ...last, undone: true }); haptic('light')
  }
  /** Нажали на рамку: ввести цену руками или учесть ещё раз. */
  const tap = (t: TagView) => { if (t.state === 'known' || t.state === 'counted') setAgain(t); else if (t.state !== 'ask') { vis.current?.send({ t: 'hold', id: t.id }); setPad({ tag: t }) } }
  const closePad = () => { if (pad?.tag) vis.current?.send({ t: 'release', id: pad.tag.id }); setPad(null) }
  const manual = (value: number) => {
    const p = pad!
    if (p.ask) return decide(p.ask, value, value !== p.ask.ev.value)
    if (tooBig(value)) return
    setPad(null); setHelping(n => n + 1)
    vis.current?.send({ t: 'manual', id: p.tag!.id, value })              // запись придёт обратно вместе со снимком и обликом ценника
  }
  const recount = () => {
    const t = again!; setAgain(null)
    const ev = [...events.current.values()].reverse().find(e => e.id === t.id)
    if (t.value === null) return
    void count(ev ?? { kind: 'manual', id: t.id, key: '', value: t.value, confidence: 0, currency: null, alternatives: [], reasons: [], text: '', look: '', crop: null }, t.value, 'confirmed', uuid())
  }

  useEffect(() => { if (!photo) return; const t = setTimeout(() => setPhoto(f => { if (f !== photo) return f; URL.revokeObjectURL(f.url); return null }), photo.sec ? 1200 : 6000); return () => clearTimeout(t) }, [photo])
  const top = asks[0], wrong = top?.ev.reasons.some(r => r.startsWith('На ценнике рубли') || r.startsWith('На ценнике тенге'))
  const status = phase === 'loading' ? (progress > 0 && progress < 0.95 ? `Загружаю распознавание: ${Math.round(progress * 100)}%` : 'Готовлю камеру…') : phase === 'paused' ? (left ? `Дочитываю ценники: ${left}` : 'Пауза') : hint ? HINT[hint] : note ? note : tags.some(t => t.state === 'reading' || t.state === 'seen') ? 'Читаю цену…' : 'Ведите телефон вдоль ценников'
  return (
    <div className="fixed inset-0 z-40 flex flex-col bg-black text-white">
      <div ref={stage} className="relative min-h-0 flex-1 overflow-hidden">
        <video ref={video} playsInline muted autoPlay className={`absolute inset-0 size-full object-cover ${phase === 'on' ? '' : 'opacity-50'}`} />
        <Frames tags={phase === 'on' ? tags : []} video={video} stage={stage} onTap={tap} />
        <div className="safe-top absolute inset-x-0 top-0 bg-gradient-to-b from-black/75 to-transparent px-3 pb-6">
          <div className="mt-2 flex items-start gap-2">
            <div className={`plate plate-${cur} min-w-0 px-3 pt-2 pb-1.5`}>
              <div style={{ fontSize: fit(totals.store ?? totals.mine, 46) }}><Price v={totals.store ?? totals.mine} c={cur} /></div>
              <div className="text-[13px] font-medium">{totals.store !== null ? 'весь магазин' : 'моя сумма'}, {tagsWord(totals.storeTags ?? totals.myTags)}</div>
            </div>
            <div className="flex-1" />
            {cam.current.info.torch && <Round label={torch ? 'Выключить фонарик' : 'Включить фонарик'} on={torch} alert={hint === 'dark' && !torch} onClick={async () => { if (await cam.current.torch(!torch)) setTorch(!torch) }}><path d="M9 2h6v4l-2 3v11a1 1 0 01-2 0V9L9 6z" /></Round>}
            <Round label="Настройки сканера" onClick={() => setMenu(!menu)} on={menu}><path d="M4 7h10M18 7h2M4 17h2M10 17h10M16 4.5v5M8 14.5v5" /></Round>
          </div>
          {(!q.online || totals.waiting > 0) && <p className="mt-2 inline-block rounded bg-black/70 px-2 py-1 text-sm">{q.online ? `Отправляю: ${totals.waiting}` : `Нет связи. Ждут отправки: ${totals.waiting}`}</p>}
          {!q.durable && <p className="mt-2 rounded bg-[#ff9d3c] px-2 py-1 text-sm font-medium text-black">Телефон не даёт сохранять данные. Не закрывайте приложение, пока записи не отправятся</p>}
          {menu && <div className="mt-2 rounded-lg bg-black/85 px-3 py-1">
            <Switch on={!mute} set={v => { setMute(!v); save('sia-mute', !v); unlock() }}>Звук</Switch>
            {setLocal && <Switch on={!fast} set={v => { if (phase === 'on' && (left || helping || asks.length)) return say('Сначала дочитайте ценники', true); setLocal(v) }}>Читать на самом телефоне: без интернета, но медленнее</Switch>}
            <Switch on={rescan} set={setRescan}>Повторное сканирование: считать и те ценники, что уже учтены</Switch>
            <Switch on={strict} set={v => { setStrict(v); save('sia-strict', v) }}>Строгая проверка: {fast ? 'каждую цену читать дважды' : 'цена должна совпасть на трёх кадрах'}, медленнее</Switch>
          </div>}
          {debug && <p className="mt-1 text-[11px] break-all opacity-80">{ms}</p>}
        </div>
        {phase === 'error' && <div className="absolute inset-0 grid place-items-center bg-black/80 p-6 text-center"><div><p className="text-lg">{error}</p>{cause && <p className="mt-3 break-words text-sm text-white/70">{cause}</p>}<button type="button" onClick={onClose} className="mt-5 min-h-12 rounded-lg bg-white px-6 font-semibold text-black">Вернуться</button></div></div>}
        {photo && phase === 'on' && !top && <div className="pointer-events-none absolute inset-x-0 bottom-14 grid place-items-center"><div key={photo.key} className="stamp relative overflow-hidden rounded-xl border-2 border-white bg-black shadow-2xl">
          <img src={photo.url} alt="Снятый ценник" className="block max-h-[24vh] max-w-[72vw]" />
          <span className={`absolute inset-x-0 bottom-0 px-2 py-1 text-center text-lg font-bold ${photo.sec ? 'bg-[#35d39a] text-black' : 'bg-black/70'}`}>{photo.sec ? `${photo.price} за ${photo.sec} с` : 'Читаю…'}</span>
        </div></div>}
        {!fast && !setLocal && phase !== 'error' && !top && <p className="absolute inset-x-4 bottom-14 mx-auto w-fit rounded bg-black/70 px-3 py-1.5 text-center text-sm">На сервере нет ключа Anthropic. Читает сам телефон, это медленнее</p>}
        {phase !== 'error' && !top && <p aria-live="polite" className={`absolute inset-x-4 bottom-3 mx-auto w-fit max-w-full rounded px-3 py-1.5 text-center text-[15px] font-medium ${hint && phase === 'on' ? 'bg-[#ff9d3c] text-black' : 'bg-black/65'}`}>{status}</p>}
      </div>

      {top ? (
        <div className="sheet bg-shelf px-3 pt-3 pb-1 text-ink">
          <div className="flex items-center gap-3">
            {top.url && <img src={top.url} alt="Снимок ценника" className="h-20 w-28 shrink-0 rounded bg-black object-contain" />}
            <div className="min-w-0 flex-1">
              {top.ev.value !== null ? <><p className="text-[15px]">Проверьте цену</p><div style={{ fontSize: fit(top.ev.value, 44) }}>{wrong ? <span className="price">{digits(top.ev.value)}</span> : <Price v={top.ev.value} c={cur} />}</div></> : <p className="text-lg font-semibold">Не могу прочитать цену</p>}
              <p className="text-sm text-warn">{top.ev.reasons[0]}{asks.length > 1 ? `${top.ev.reasons[0] ? '. ' : ''}Ещё на проверку: ${asks.length - 1}` : ''}</p>
            </div>
          </div>
          {!wrong && top.ev.alternatives.length > 0 && <div className="mt-2 flex flex-wrap gap-2">{top.ev.alternatives.map(a => <button key={a} type="button" onClick={() => decide(top, a, true)} className="price min-h-11 rounded-lg border border-line bg-card px-4 text-2xl active:bg-tint">{fmt(a, cur)}</button>)}</div>}
          <div className="mt-3 grid grid-cols-[1fr_1fr_1.4fr] gap-2">
            <Big cls="bg-card" onClick={() => skip(top)}>Пропустить</Big>
            <Big cls={top.ev.value === null || wrong ? 'col-span-2 bg-act text-on-act' : 'bg-card'} onClick={() => setPad({ ask: top })}>{top.ev.value === null || wrong ? `Ввести в ${SIGN[cur]}` : 'Изменить'}</Big>
            {top.ev.value !== null && !wrong && <Big cls="bg-act text-on-act" onClick={() => decide(top, top.ev.value!, false)}>Подтвердить</Big>}
          </div>
        </div>
      ) : (
        <div className="flex min-h-[76px] items-center gap-3 bg-black px-3 pt-3">
          {last ? <>
            <div key={last.key} className={`stamp plate plate-${cur} px-3 pt-2 pb-1 ${last.undone || last.refused ? 'opacity-40 line-through' : ''}`} style={{ fontSize: fit(last.value, 40) }}><Price v={last.value} c={cur} /></div>
            <span className="flex-1 text-[15px] opacity-85">{last.refused ? 'Сервер не принял' : last.undone ? 'Отменено' : 'Добавлено'}</span>
            {!last.undone && !last.refused && <button type="button" onClick={() => void undo()} className="min-h-11 rounded-lg border border-white/40 px-4 font-medium active:bg-white/20">Отменить</button>}
          </> : <span className="text-[15px] opacity-85">Кнопок нажимать не нужно: цены добавятся сами. На рамку можно нажать, чтобы ввести цену вручную.</span>}
        </div>
      )}
      <div className={`safe-bottom grid grid-cols-2 gap-2 px-3 pt-3 ${top ? 'bg-shelf text-ink' : 'bg-black'}`}>
        <Big cls={top ? 'bg-tint' : 'bg-white/15'} onClick={finish}>{!closing ? 'Завершить' : asks.length ? `Ответьте на вопросы: ${asks.length}` : 'Дочитываю…'}</Big>
        {phase === 'paused' ? <Big cls="bg-act text-on-act" onClick={resume}>Продолжить</Big> : <Big cls={top ? 'bg-tint' : 'bg-white/15'} disabled={phase !== 'on'} onClick={pause}>Пауза</Big>}
      </div>
      <div className={`h-3 ${top ? 'bg-shelf' : 'bg-black'}`} />

      {pad && <AmountPad title="Цена с ценника" cur={cur} initial={pad.ask && !wrong ? pad.ask.ev.value : pad.tag?.value ?? null} action="Добавить" onClose={closePad} onDone={manual} />}
      {again && <div className="absolute inset-0 z-50 flex items-end bg-black/60" onClick={() => setAgain(null)}><div className="sheet safe-bottom w-full rounded-t-2xl bg-shelf p-4 text-ink" onClick={e => e.stopPropagation()}>
        <p className="text-lg font-bold">Этот ценник уже учтён{again.value !== null ? `: ${fmt(again.value, cur)}` : ''}</p><p className="mt-1 text-soft">Если это другой такой же товар, учтите цену ещё раз.</p>
        <div className="mt-4 grid grid-cols-2 gap-2 pb-2"><Big cls="bg-card" onClick={() => setAgain(null)}>Не учитывать</Big><Big cls="bg-act text-on-act" onClick={recount}>Учесть ещё раз</Big></div></div></div>}
    </div>
  )
}

function Big({ cls, ...p }: { cls: string; onClick: () => void; disabled?: boolean; children: React.ReactNode }) { return <button type="button" {...p} className={`min-h-14 rounded-lg px-2 font-semibold active:opacity-70 disabled:opacity-40 ${cls}`} /> }
function Round({ label, on, alert, onClick, children }: { label: string; on?: boolean; alert?: boolean; onClick: () => void; children: React.ReactNode }) {
  return <button type="button" aria-label={label} aria-pressed={on} onClick={onClick} className={`grid size-12 shrink-0 place-items-center rounded-full ${on ? 'bg-white text-black' : alert ? 'bg-[#ff9d3c] text-black' : 'bg-black/55'}`}><svg width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">{children}</svg></button>
}
function Switch({ on, set, children }: { on: boolean; set: (v: boolean) => void; children: React.ReactNode }) {
  return <button type="button" role="switch" aria-checked={on} onClick={() => set(!on)} className="flex w-full items-center gap-3 py-2.5 text-left text-[15px]"><span className="flex-1">{children}</span><span className={`relative h-7 w-12 shrink-0 rounded-full ${on ? 'bg-[#35c08e]' : 'bg-white/30'}`}><span className={`absolute top-1 size-5 rounded-full bg-white transition-[left] ${on ? 'left-6' : 'left-1'}`} /></span></button>
}

/** Рамки поверх видео. Видео заполняет экран с обрезкой, поэтому координаты пересчитываются. */
function Frames({ tags, video, stage, onTap }: { tags: TagView[]; video: React.RefObject<HTMLVideoElement | null>; stage: React.RefObject<HTMLDivElement | null>; onTap: (t: TagView) => void }) {
  const v = video.current, st = stage.current
  if (!v?.videoWidth || !st) return null
  const k = Math.max(st.clientWidth / v.videoWidth, st.clientHeight / v.videoHeight), W = v.videoWidth * k, H = v.videoHeight * k, ox = (st.clientWidth - W) / 2, oy = (st.clientHeight - H) / 2
  return <>{tags.map(t => {
    const w = t.box.w * W, h = t.box.h * H, c = COLOR[t.state], a = Math.min(18, w / 3, h / 2)
    return (
      <button key={t.id} type="button" onClick={() => onTap(t)} aria-label={t.state === 'counted' ? 'Учтённый ценник' : 'Ценник'} className="absolute top-0 left-0 transition-transform duration-100 ease-linear" style={{ width: w, height: h, transform: `translate(${ox + t.box.x * W}px, ${oy + t.box.y * H}px)` }}>
        <svg width={w} height={h} className="overflow-visible" fill="none" stroke={c} strokeWidth={t.state === 'counted' ? 4 : 3} strokeLinecap="round" style={{ filter: 'drop-shadow(0 0 2px rgb(0 0 0 / .8))' }}>
          {t.state === 'counted' ? <rect width={w} height={h} rx="3" /> : <path d={`M0 ${a}V0H${a}M${w - a} 0H${w}V${a}M${w} ${h - a}V${h}H${w - a}M${a} ${h}H0V${h - a}`} />}
        </svg>
        {(t.state === 'counted' || t.state === 'known') && <span className="absolute -top-7 left-0 rounded px-1.5 py-0.5 text-sm font-semibold whitespace-nowrap text-black" style={{ background: c }}>{t.state === 'counted' ? `+${t.value !== null ? digits(t.value) : ''}` : 'уже учтён'}</span>}
      </button>)
  })}</>
}
