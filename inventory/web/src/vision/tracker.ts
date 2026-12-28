// Слежение за ценниками между кадрами: у каждого свой временный номер,
// движение камеры вычитается, ненадолго пропавший ценник узнаётся снова.
import { type Box, type Img, iou, resample, toGray } from './image'
import type { Det } from './ocr'

export interface Track<T = unknown> {
  id: number; box: Box; score: number; hits: number; missed: number; born: number; seen: number
  cut: boolean                      // на последнем кадре ценник упирался в край
  speed: number                     // смещение относительно высоты ценника за секунду
  data: T
}

/** Сдвиг камеры между двумя кадрами: сначала грубо на крошечной картинке, потом точнее. */
export class Motion {
  private prev: { w: number; h: number; fine: Uint8Array; coarse: Uint8Array } | null = null

  update(small: Img): { dx: number; dy: number; ok: boolean; first?: boolean } {
    const w = small.w, h = small.h, fine = toGray(small)
    const c = resample(small, { x: 0, y: 0, w, h }, w >> 2, h >> 2), cur = { w, h, fine, coarse: toGray(c) }, p = this.prev
    this.prev = cur
    if (!p || p.w !== w || p.h !== h) return { dx: 0, dy: 0, ok: false, first: true }
    const a = search(p.coarse, cur.coarse, w >> 2, h >> 2, 0, 0, Math.round(w / 12), 1, 9)                 // до трети кадра вбок: человек идёт вдоль полки
    // на грубой картинке похожих положений бывает несколько: точную проверку проходят лучшие
    const b = a.top.map(t => search(p.fine, fine, w, h, t.dx * 4, t.dy * 4, 3, 2)).sort((x, y) => x.cost - y.cost)[0]
    return { dx: b.dx / w, dy: b.dy / h, ok: b.cost < 0.75 * Math.max(a.zero, 4) || b.cost < 9 }
  }

  reset() { this.prev = null }
}

function search(a: Uint8Array, b: Uint8Array, w: number, h: number, x0: number, y0: number, r: number, step: number, ry = r) {
  let zero = Infinity
  const top: { dx: number; dy: number; cost: number }[] = []
  for (let sy = y0 - ry; sy <= y0 + ry; sy++) for (let sx = x0 - r; sx <= x0 + r; sx++) {
    let s = 0, n = 0
    for (let y = Math.max(0, -sy); y < Math.min(h, h - sy); y += step) for (let x = Math.max(0, -sx); x < Math.min(w, w - sx); x += step) {
      const d = a[y * w + x] - b[(y + sy) * w + x + sx]
      s += d < 0 ? -d : d; n++
    }
    if (n < (w * h) / (step * step * 4)) continue
    const c = s / n + 0.02 * (Math.abs(sx - x0) + Math.abs(sy - y0))
    if (!sx && !sy) zero = c
    if (top.length < 4 || c < top[top.length - 1].cost) { top.push({ dx: sx, dy: sy, cost: c }); top.sort((p, q) => p.cost - q.cost); top.length = Math.min(top.length, 4) }
  }
  return { ...(top[0] ?? { dx: 0, dy: 0, cost: Infinity }), zero, top }
}

export class Tracker<T> {
  tracks: Track<T>[] = []
  private next = 1
  constructor(private make: () => T, private maxLost = 2000) {}

  /** Под рамкой оказался другой ценник: дальше за ней следит новый номер, а прежний ценник дочитывается отдельно. */
  split(t: Track<T>): Track<T> {
    const n = { ...t, id: this.next++, box: { ...t.box }, born: t.seen, data: this.make() }
    this.tracks[this.tracks.indexOf(t)] = n
    return n
  }

  /** Подвинуть всё вслед за камерой (доли кадра). */
  shift(dx: number, dy: number, W: number, H: number) {
    for (const t of this.tracks) { t.box.x += dx * W; t.box.y += dy * H }
  }

  /** Камера сменила зум: рамки растягиваются от центра кадра. */
  rescale(k: number, W: number, H: number) {
    for (const t of this.tracks) {
      const b = t.box
      t.box = { x: (b.x - W / 2) * k + W / 2, y: (b.y - H / 2) * k + H / 2, w: b.w * k, h: b.h * k }
    }
  }

  update(dets: Det[], now: number, W: number, H: number): Track<T>[] {
    const pairs: [number, Track<T>, Det][] = []
    for (const t of this.tracks) for (const d of dets) {
      const v = iou(t.box, d)
      const cx = t.box.x + t.box.w / 2 - d.x - d.w / 2, cy = t.box.y + t.box.h / 2 - d.y - d.h / 2
      const near = Math.hypot(cx / (t.box.w + d.w), cy / (t.box.h + d.h)) * 2
      const size = Math.min(t.box.w * t.box.h, d.w * d.h) / Math.max(t.box.w * t.box.h, d.w * d.h, 1)
      if (v > 0.15 || (near < 0.55 && size > 0.35)) pairs.push([v + 0.5 * Math.max(0, 1 - near) + 0.2 * size, t, d])
    }
    pairs.sort((a, b) => b[0] - a[0])
    const ut = new Set<Track<T>>(), ud = new Set<Det>()
    for (const [, t, d] of pairs) {
      if (ut.has(t) || ud.has(d)) continue
      ut.add(t); ud.add(d)
      const dt = Math.max(0.03, (now - t.seen) / 1000)
      const mv = Math.hypot(d.x + d.w / 2 - t.box.x - t.box.w / 2, d.y + d.h / 2 - t.box.y - t.box.h / 2)
      t.speed = 0.5 * t.speed + 0.5 * (mv / Math.max(d.h, 1) / dt)
      const k = t.missed ? 1 : 0.65                                    // лёгкое сглаживание дрожания рамки
      t.box = { x: t.box.x + (d.x - t.box.x) * k, y: t.box.y + (d.y - t.box.y) * k, w: t.box.w + (d.w - t.box.w) * k, h: t.box.h + (d.h - t.box.h) * k }
      t.cut = edge(d, W, H); t.score = d.score; t.hits++; t.missed = 0; t.seen = now
    }
    for (const t of this.tracks) if (!ut.has(t)) t.missed++
    for (const d of dets) if (!ud.has(d)) this.tracks.push({ id: this.next++, box: { x: d.x, y: d.y, w: d.w, h: d.h }, score: d.score, hits: 1, missed: 0, born: now, seen: now, cut: edge(d, W, H), speed: 0, data: this.make() })
    const gone: Track<T>[] = []
    this.tracks = this.tracks.filter(t => {
      const b = t.box, out = b.x + b.w < -0.15 * W || b.y + b.h < -0.15 * H || b.x > 1.15 * W || b.y > 1.15 * H
      const dead = now - t.seen > (t.hits < 2 ? 350 : out ? 300 : this.maxLost)
      if (dead) gone.push(t)
      return !dead
    })
    return gone
  }
}

/** Рамка вплотную к краю кадра означает, что часть цены может быть отрезана. */
export function edge(b: Box, W: number, H: number): boolean {
  const m = 0.008
  return b.x < m * W || b.x + b.w > W * (1 - m) || b.y < m * H || b.y + b.h > H * (1 - m)
}
