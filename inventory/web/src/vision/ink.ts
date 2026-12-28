// Геометрия цифр без нейросетей: ловит мелкие копейки («129⁹⁰») и цифры, которые модели не заметили.
// Те же правила, что в server/app/vision/ink.py.
import { type Img, type Pt, type Quad, toGray, warpQuad } from './image'

interface Comp { x: number; y: number; w: number; h: number; n: number }
export interface Ink { level: number; dark: boolean }

/** Порог «чернила / бумага» и что темнее. Чернил всегда меньше, чем бумаги. */
export function inkOf(im: Img): Ink {
  const g = toGray(im), hist = new Float64Array(256)
  for (const v of g) hist[v]++
  let sum = 0, sb = 0, wb = 0, best = -1, level = 128
  for (let i = 0; i < 256; i++) sum += i * hist[i]
  for (let i = 0; i < 256; i++) {
    wb += hist[i]; sb += i * hist[i]
    const wf = g.length - wb
    if (!wb || !wf) continue
    const d = sb / wb - (sum - sb) / wf, v = wb * wf * d * d
    if (v > best) { best = v; level = i }
  }
  let low = 0
  for (let i = 0; i <= level; i++) low += hist[i]
  return { level, dark: low < g.length / 2 }
}

export function comps(im: Img, ink: Ink): Comp[] {
  const { w, h } = im, g = toGray(im), on = new Uint8Array(g.length), st: number[] = [], out: Comp[] = []
  for (let i = 0; i < g.length; i++) on[i] = (g[i] <= ink.level) === ink.dark ? 1 : 0
  for (let s = 0; s < on.length; s++) {
    if (!on[s]) continue
    let x0 = w, x1 = 0, y0 = h, y1 = 0, n = 0
    st.push(s); on[s] = 0
    while (st.length) {
      const i = st.pop()!, x = i % w, y = (i / w) | 0
      n++; if (x < x0) x0 = x; if (x > x1) x1 = x; if (y < y0) y0 = y; if (y > y1) y1 = y
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
        const nx = x + dx, ny = y + dy
        if (nx >= 0 && ny >= 0 && nx < w && ny < h && on[ny * w + nx]) { on[ny * w + nx] = 0; st.push(ny * w + nx) }
      }
    }
    out.push({ x: x0, y: y0, w: x1 - x0 + 1, h: y1 - y0 + 1, n })
  }
  return out
}

/** Знаки слева направо. Части одного знака друг над другом (₸) собираются вместе. */
function glyphs(crop: Img): Comp[] {
  const m: Comp[] = []
  for (const k of comps(crop, inkOf(crop)).filter(k => k.h >= 9 && k.n >= 14 && k.w < 60).sort((a, b) => a.x - b.x)) {
    const p = m[m.length - 1]
    if (p && Math.min(p.x + p.w, k.x + k.w) - Math.max(p.x, k.x) > 0.6 * Math.min(p.w, k.w)) { const y = Math.min(p.y, k.y); p.h = Math.max(p.y + p.h, k.y + k.h) - y; p.y = y; p.w = Math.max(p.x + p.w, k.x + k.w) - Math.min(p.x, k.x); p.x = Math.min(p.x, k.x) } else m.push({ ...k })
  }
  return m
}

/** Число написано цифрами разной высоты: последние две мелкие, это копейки. digits: сколько цифр прочитано подряд. */
export function smallTail(crop: Img, digits: number): boolean {
  if (digits < 3) return false
  const m = glyphs(crop)
  if (m.length < digits) return false                                   // цифры слиплись, судить нельзя
  const top = Math.max(...m.slice(0, digits).map(k => k.h)), d = m.slice(0, digits), tail = d.slice(-2), head = d.slice(0, -2)
  return tail.every(k => k.h < 0.78 * top) && head.every(k => k.h > 0.85 * top)
}

/** Знаков на снимке больше, чем прочитано: обе модели могли пропустить тонкую «1» или запятую. text: что прочитал OCR. */
export function unread(crop: Img, text: string): boolean {
  const digits = text.replace(/\D/g, '').length, other = text.replace(/[\d\s.,]/g, '').length
  const g = glyphs(crop).filter(k => k.h < crop.h - 2 && k.x > 0 && k.x + k.w < crop.w), top = Math.max(0, ...g.map(k => k.h)), big = g.filter(k => k.h >= 0.6 * top)
  if (!digits || top < 16) return false
  if (big.length > digits + other) return true
  if (/\d\s*[.,]+\s*$/.test(text)) return true                          // «39..»: после точки что-то было
  const row = g.filter(k => k.h >= 0.4 * top)
  if (digits > 2 && !/[.,]/.test(text) && row.length >= digits && row.slice(digits - 2, digits).some(k => k.h < 0.72 * top)) return true      // последние цифры мельче: это могут быть копейки
  if (/[.,]/.test(text) || big.length < digits) return false
  const base = Math.max(...big.map(k => k.y + k.h)), a = big[0], z = big[digits - 1]
  return comps(crop, inkOf(crop)).some(k => k.n >= 8 && k.h >= 3 && k.h < 0.42 * top && k.w < 0.4 * top && k.y > base - 0.35 * top && k.x > a.x + 0.6 * a.w && k.x + k.w < z.x + 0.4 * z.w)
}

/** Кусок картинки в осях строки: u вдоль строки, v вниз, в долях высоты строки. */
export function beside(im: Img, q: Quad, u0: number, u1: number, v0: number, v1: number, px = 32): Img {
  const len = Math.hypot(q[1][0] - q[0][0], q[1][1] - q[0][1]) || 1, h = Math.hypot(q[3][0] - q[0][0], q[3][1] - q[0][1]) || 1
  const ux = (q[1][0] - q[0][0]) / len * h, uy = (q[1][1] - q[0][1]) / len * h, vx = q[3][0] - q[0][0], vy = q[3][1] - q[0][1]
  const p = (u: number, v: number): Pt => [q[0][0] + ux * u + vx * v, q[0][1] + uy * u + vy * v]
  return warpQuad(im, [p(u0, v0), p(u1, v0), p(u1, v1), p(u0, v1)], Math.round((v1 - v0) * px), 400)
}

/** Точка внутри четырёхугольника. */
function within([x, y]: Pt, q: Quad): boolean {
  let pos = 0
  for (let i = 0; i < 4; i++) { const a = q[i], b = q[(i + 1) % 4]; pos += (b[0] - a[0]) * (y - a[1]) - (b[1] - a[1]) * (x - a[0]) > 0 ? 1 : -1 }
  return Math.abs(pos) === 4
}

/** Слева от цены стоит крупный знак вне прочитанных строк. Возвращает вырезку: модель цен решит, цифра ли это. */
export function leftOf(im: Img, q: Quad, ink: Ink, read: Quad[]): (Img & { big?: boolean }) | null {
  const X = 3.6, L = 2.2, P = 32, s = beside(im, q, -X, 0.04, -L, L), h = Math.hypot(q[3][0] - q[0][0], q[3][1] - q[0][1]) || 1, len = Math.hypot(q[1][0] - q[0][0], q[1][1] - q[0][1]) || 1
  const ux = (q[1][0] - q[0][0]) / len * h, uy = (q[1][1] - q[0][1]) / len * h, vx = q[3][0] - q[0][0], vy = q[3][1] - q[0][1]
  const c = comps(s, ink).filter(c => c.x > 1 && c.y > 1 && c.y + c.h < s.h - 1 && c.h >= 26 && c.h < 115 && c.w >= 4 && c.w < 1.6 * c.h && c.n > 0.12 * c.w * c.h
    && s.w - c.x - c.w < Math.max(13, 0.45 * c.h) && c.y + c.h > (L + 0.4) * P && c.y < (L + 0.7) * P).filter(c => {
    const u = (c.x + c.w / 2) / P - X, v = (c.y + c.h / 2) / P - L, at: Pt = [q[0][0] + ux * u + vx * v, q[0][1] + uy * u + vy * v]
    return !read.some(r => within(at, r))
  }).sort((a, b) => b.h - a.h)[0]
  if (!c) return null
  const x0 = Math.max(0, c.x - 4), x1 = Math.min(s.w, c.x + c.w + 4), y0 = Math.max(0, c.y - 4), y1 = Math.min(s.h, c.y + c.h + 4)
  return { ...warpQuad(s, [[x0, y0], [x1, y0], [x1, y1], [x0, y1]]), big: c.h >= 44 }
}

/** Справа вплотную к цене есть знаки. Возвращает вырезку, чтобы её прочитала модель цен. */
export function rightOf(im: Img, q: Quad, ink: Ink): Img | null {
  const h = Math.hypot(q[3][0] - q[0][0], q[3][1] - q[0][1]) || 1, w = Math.hypot(q[1][0] - q[0][0], q[1][1] - q[0][1]) / h
  const s = beside(im, q, w - 0.04, w + 1.5, -0.35, 1.1), c = comps(s, ink).filter(k => k.y > 1 && k.y + k.h < s.h - 1 && k.h >= 9 && k.h < 38 && k.w >= 3 && k.w < 40 && k.n > 0.12 * k.w * k.h)
  if (!c.length || Math.min(...c.map(k => k.x)) > 0.6 * 32) return null
  const y0 = Math.max(0, Math.min(...c.map(k => k.y)) - 4), y1 = Math.min(s.h, Math.max(...c.map(k => k.y + k.h)) + 4), x1 = Math.min(s.w, Math.max(...c.map(k => k.x + k.w)) + 4)
  return warpQuad(s, [[0, y0], [x1, y0], [x1, y1], [0, y1]])
}
