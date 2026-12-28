// Простые операции с пикселями. Своя короткая реализация вместо 9 МБ OpenCV.js:
// телефону важны размер загрузки и память.

export interface Img { data: Uint8ClampedArray; w: number; h: number }          // RGBA
export type Pt = [number, number]
export type Quad = [Pt, Pt, Pt, Pt]                                              // по часовой от левого верхнего
export interface Box { x: number; y: number; w: number; h: number }

export function toGray(im: Img): Uint8Array {
  const g = new Uint8Array(im.w * im.h), d = im.data
  for (let i = 0, j = 0; i < g.length; i++, j += 4) g[i] = (d[j] * 77 + d[j + 1] * 150 + d[j + 2] * 29) >> 8
  return g
}

/** Вырезать и изменить размер: усреднение при уменьшении, билинейно при увеличении. */
export function resample(im: Img, b: Box, W: number, H: number): Img {
  const out = new Uint8ClampedArray(W * H * 4), sx = b.w / W, sy = b.h / H
  const nx = Math.max(1, Math.min(6, Math.round(sx))), ny = Math.max(1, Math.min(6, Math.round(sy)))
  const p = [0, 0, 0]
  for (let y = 0, o = 0; y < H; y++) for (let x = 0; x < W; x++, o += 4) {
    let r = 0, g = 0, bl = 0
    for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
      bilinear(im, b.x + (x + (i + 0.5) / nx) * sx - 0.5, b.y + (y + (j + 0.5) / ny) * sy - 0.5, p)
      r += p[0]; g += p[1]; bl += p[2]
    }
    const n = nx * ny
    out[o] = r / n; out[o + 1] = g / n; out[o + 2] = bl / n; out[o + 3] = 255
  }
  return { data: out, w: W, h: H }
}

function bilinear(im: Img, x: number, y: number, p: number[]) {
  const { w, h, data: d } = im
  x = x < 0 ? 0 : x > w - 1 ? w - 1 : x; y = y < 0 ? 0 : y > h - 1 ? h - 1 : y
  const x0 = x | 0, y0 = y | 0, x1 = x0 < w - 1 ? x0 + 1 : x0, y1 = y0 < h - 1 ? y0 + 1 : y0, fx = x - x0, fy = y - y0
  const a = (y0 * w + x0) * 4, b = (y0 * w + x1) * 4, c = (y1 * w + x0) * 4, e = (y1 * w + x1) * 4
  for (let k = 0; k < 3; k++) p[k] = (d[a + k] * (1 - fx) + d[b + k] * fx) * (1 - fy) + (d[c + k] * (1 - fx) + d[e + k] * fx) * fy
}

const dist = (a: Pt, b: Pt) => Math.hypot(a[0] - b[0], a[1] - b[1])

/** Выпрямить четырёхугольник: исправляет наклон и перспективу строки. */
export function warpQuad(im: Img, q: Quad, H = 48, maxW = 1200): Img {
  const w = Math.max(dist(q[0], q[1]), dist(q[3], q[2])), h = Math.max(dist(q[0], q[3]), dist(q[1], q[2]), 1)
  const W = Math.min(maxW, Math.max(8, Math.round(w * H / h)))
  const m = homography([[0, 0], [W, 0], [W, H], [0, H]], q)
  const out = new Uint8ClampedArray(W * H * 4), p = [0, 0, 0]
  const n = Math.max(1, Math.min(4, Math.round(h / H)))                          // сглаживание при уменьшении
  for (let y = 0, o = 0; y < H; y++) for (let x = 0; x < W; x++, o += 4) {
    let r = 0, g = 0, b = 0
    for (let j = 0; j < n; j++) for (let i = 0; i < n; i++) {
      const u = x + (i + 0.5) / n, v = y + (j + 0.5) / n, z = m[6] * u + m[7] * v + 1
      bilinear(im, (m[0] * u + m[1] * v + m[2]) / z - 0.5, (m[3] * u + m[4] * v + m[5]) / z - 0.5, p)
      r += p[0]; g += p[1]; b += p[2]
    }
    out[o] = r / (n * n); out[o + 1] = g / (n * n); out[o + 2] = b / (n * n); out[o + 3] = 255
  }
  return { data: out, w: W, h: H }
}

function homography(s: Quad, d: Quad): number[] {
  const A: number[][] = []
  for (let i = 0; i < 4; i++) {
    const [x, y] = s[i], [u, v] = d[i]
    A.push([x, y, 1, 0, 0, 0, -u * x, -u * y, u], [0, 0, 0, x, y, 1, -v * x, -v * y, v])
  }
  for (let i = 0; i < 8; i++) {
    let p = i
    for (let r = i + 1; r < 8; r++) if (Math.abs(A[r][i]) > Math.abs(A[p][i])) p = r
    ;[A[i], A[p]] = [A[p], A[i]]
    const k = A[i][i] || 1e-9
    for (let c = i; c < 9; c++) A[i][c] /= k
    for (let r = 0; r < 8; r++) if (r !== i) { const f = A[r][i]; if (f) for (let c = i; c < 9; c++) A[r][c] -= f * A[i][c] }
  }
  return A.map(r => r[8])
}

export function orderQuad(p: Pt[]): Quad {
  const s = [...p].sort((a, b) => a[0] - b[0])
  const l = s.slice(0, 2).sort((a, b) => a[1] - b[1]), r = s.slice(2).sort((a, b) => a[1] - b[1])
  return [l[0], r[0], r[1], l[1]]
}

export interface Rect { cx: number; cy: number; w: number; h: number; a: number }

/** Наименьший повёрнутый прямоугольник вокруг точек. */
export function minAreaRect(pts: Pt[]): Rect {
  const s = [...pts].sort((a, b) => a[0] - b[0] || a[1] - b[1])
  const cross = (o: Pt, a: Pt, b: Pt) => (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
  const half = (v: Pt[]) => { const h: Pt[] = []; for (const p of v) { while (h.length > 1 && cross(h[h.length - 2], h[h.length - 1], p) <= 0) h.pop(); h.push(p) } h.pop(); return h }
  const hull = [...half(s), ...half([...s].reverse())]
  if (hull.length < 3) { const a = s[0], b = s[s.length - 1]; return { cx: (a[0] + b[0]) / 2, cy: (a[1] + b[1]) / 2, w: dist(a, b), h: 0, a: Math.atan2(b[1] - a[1], b[0] - a[0]) } }
  let best: Rect | null = null, ba = Infinity
  for (let i = 0; i < hull.length; i++) {
    const p = hull[i], q = hull[(i + 1) % hull.length], a = Math.atan2(q[1] - p[1], q[0] - p[0]), c = Math.cos(a), t = Math.sin(a)
    let x0 = Infinity, x1 = -Infinity, y0 = Infinity, y1 = -Infinity
    for (const [x, y] of hull) { const u = x * c + y * t, v = -x * t + y * c; if (u < x0) x0 = u; if (u > x1) x1 = u; if (v < y0) y0 = v; if (v > y1) y1 = v }
    if ((x1 - x0) * (y1 - y0) < ba) {
      ba = (x1 - x0) * (y1 - y0)
      const u = (x0 + x1) / 2, v = (y0 + y1) / 2
      best = { cx: u * c - v * t, cy: u * t + v * c, w: x1 - x0, h: y1 - y0, a }
    }
  }
  return best!
}

export function rectPoints(r: Rect, grow = 0): Pt[] {
  const c = Math.cos(r.a), s = Math.sin(r.a), w = (r.w + grow) / 2, h = (r.h + grow) / 2
  return ([[-w, -h], [w, -h], [w, h], [-w, h]] as Pt[]).map(([x, y]) => [r.cx + x * c - y * s, r.cy + x * s + y * c])
}

export function iou(a: Box, b: Box): number {
  const iw = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x), ih = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y)
  if (iw <= 0 || ih <= 0) return 0
  const i = iw * ih
  return i / (a.w * a.h + b.w * b.h - i)
}

export interface Quality { sharp: number; mean: number; contrast: number; glare: number }

/** Резкость, свет, контраст и доля бликов на вырезанном ценнике. */
export function quality(im: Img): Quality {
  const g = toGray(im), { w, h } = im
  let sum = 0, white = 0, e = 0, n = 0
  const hist = new Uint32Array(256)
  for (let i = 0; i < g.length; i++) { sum += g[i]; hist[g[i]]++; if (g[i] >= 253) white++ }
  const pc = (q: number) => { let a = 0; for (let v = 0; v < 256; v++) { a += hist[v]; if (a >= g.length * q) return v } return 255 }
  const contrast = pc(0.97) - pc(0.03)
  for (let y = 1; y < h - 1; y++) for (let x = 1; x < w - 1; x++) {
    const i = y * w + x, l = 4 * g[i] - g[i - 1] - g[i + 1] - g[i - w] - g[i + w]
    e += l * l; n++
  }
  // резкость считается относительно контраста: бледный, но чёткий ценник не считается размытым
  return { sharp: Math.sqrt(e / Math.max(n, 1)) / Math.max(contrast, 25), mean: sum / g.length, contrast, glare: white / g.length }
}

/** Растянуть бледное изображение и ослабить неравномерный свет. */
export function enhance(im: Img): Img {
  const q = quality(im)
  if (q.contrast > 110 && q.mean > 70) return im
  const g = toGray(im), s = [...g.filter((_, i) => i % 7 === 0)].sort((a, b) => a - b)
  const lo = s[Math.floor(s.length * 0.02)], hi = s[Math.floor(s.length * 0.98)], k = 235 / Math.max(hi - lo, 20)
  const out = new Uint8ClampedArray(im.data.length)
  for (let i = 0; i < out.length; i += 4) { for (let c = 0; c < 3; c++) out[i + c] = (im.data[i + c] - lo) * k + 10; out[i + 3] = 255 }
  return { data: out, w: im.w, h: im.h }
}
