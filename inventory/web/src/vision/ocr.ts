// Разбор выходов моделей: ценники, строки текста, символы.
import { type Box, type Img, type Pt, type Quad, iou, minAreaRect, orderQuad, rectPoints } from './image'

export interface Det extends Box { score: number }

const inner = (a: Box, b: Box) => Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)) * Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y)) / Math.max(1, Math.min(a.w * a.h, b.w * b.h))

/** Выход детектора ценников [5, H/8, W/8] -> рамки в координатах кадра. */
export function decodeTags(out: Float32Array, gw: number, gh: number, scale: number, thr: number): Det[] {
  const n = gw * gh, r: Det[] = []
  for (let i = 0; i < n; i++) {
    const s = out[i]
    if (s < thr) continue
    const cx = (i % gw) * 8 + 4, cy = Math.floor(i / gw) * 8 + 4
    const x = cx - out[n + i], y = cy - out[2 * n + i]
    r.push({ x: x * scale, y: y * scale, w: (cx + out[3 * n + i] - x) * scale, h: (cy + out[4 * n + i] - y) * scale, score: s })
  }
  r.sort((a, b) => b.score - a.score)
  const keep: Det[] = []
  for (const d of r) if (keep.every(k => iou(k, d) < 0.45 && inner(k, d) < 0.7)) keep.push(d)      // и вложенные рамки одного ценника
  return keep
}

/** Карта вероятности текста -> четырёхугольники строк в координатах исходной картинки. */
export function decodeText(prob: Float32Array, w: number, h: number, sx: number, sy: number, thr = 0.2, boxThr = 0.4, unclip = 1.4): Quad[] {
  const seen = new Uint8Array(w * h), stack: number[] = [], out: Quad[] = []
  for (let s = 0; s < prob.length; s++) {
    if (seen[s] || prob[s] <= thr) continue
    stack.push(s); seen[s] = 1
    let sum = 0, n = 0
    const lo = new Map<number, number>(), hi = new Map<number, number>()          // крайние точки каждой строки пикселей
    while (stack.length) {
      const i = stack.pop()!, x = i % w, y = (i / w) | 0
      sum += prob[i]; n++
      if (x < (lo.get(y) ?? 1e9)) lo.set(y, x)
      if (x > (hi.get(y) ?? -1)) hi.set(y, x)
      for (let dy = -1; dy <= 1; dy++) for (let dx = -1; dx <= 1; dx++) {
        const nx = x + dx, ny = y + dy
        if (nx < 0 || ny < 0 || nx >= w || ny >= h) continue
        const j = ny * w + nx
        if (!seen[j] && prob[j] > thr) { seen[j] = 1; stack.push(j) }
      }
    }
    if (n < 12 || sum / n < boxThr) continue
    const pts: Pt[] = []
    for (const [y, x] of lo) { pts.push([x, y], [hi.get(y)!, y]) }
    const r = minAreaRect(pts)
    if (Math.min(r.w, r.h) < 3) continue
    out.push(orderQuad(rectPoints(r, r.w * r.h * unclip / (r.w + r.h)).map(([x, y]) => [x * sx, y * sy] as Pt)))
  }
  return out
}

/** CTC: самый вероятный символ в каждом столбце, повторы и пустые убираются. */
export function ctc(p: Float32Array, T: number, C: number, chars: string[]): { text: string; mean: number; min: number } {
  let text = '', prev = 0, sum = 0, n = 0, min = 1
  for (let t = 0; t < T; t++) {
    let k = 0, v = -Infinity
    for (let c = 0, o = t * C; c < C; c++) if (p[o + c] > v) { v = p[o + c]; k = c }
    if (k) { if (v < min) min = v; if (k !== prev) { text += chars[k] ?? ''; sum += v; n++ } }
    prev = k
  }
  return { text, mean: n ? sum / n : 0, min: n ? min : 0 }
}

export function rgbNorm(im: Img, W: number, H: number, mean: number[], std: number[]): Float32Array {
  // модели PP-OCR обучены на порядке каналов BGR
  const n = W * H, x = new Float32Array(n * 3), d = im.data
  for (let y = 0; y < im.h; y++) for (let i = 0; i < im.w; i++) {
    const s = (y * im.w + i) * 4, t = y * W + i
    x[t] = (d[s + 2] / 255 - mean[0]) / std[0]; x[n + t] = (d[s + 1] / 255 - mean[1]) / std[1]; x[2 * n + t] = (d[s] / 255 - mean[2]) / std[2]
  }
  return x
}

/** Вход модели цен: серое, растянутое по контрасту, ширина кратна 16. */
export function priceInput(im: Img): { x: Float32Array; W: number } {
  const g = new Uint8Array(im.w * 48), d = im.data
  for (let i = 0, j = 0; i < g.length; i++, j += 4) g[i] = Math.round(d[j] * 0.299 + d[j + 1] * 0.587 + d[j + 2] * 0.114)
  const s = Uint8Array.from(g).sort(), lo = s[Math.floor((s.length - 1) * 0.02)], hi = s[Math.floor((s.length - 1) * 0.98)], k = 1 / Math.max(hi - lo, 20)
  const W = Math.ceil(im.w / 16) * 16, x = new Float32Array(W * 48)
  for (let y = 0; y < 48; y++) for (let i = 0; i < im.w; i++) x[y * W + i] = Math.min(1, Math.max(0, (g[y * im.w + i] - lo) * k)) * 2 - 1
  return { x, W }
}
