// Где в рамке ценник: самое светлое и плотное пятно без цвета ближе к середине. Быстрая арифметика на картинке 48×48, без нейросетей.
export const B = 48
export interface Tag { x: number; y: number; w: number; h: number }          // в долях рамки
const lum = new Float32Array(B * B), mask = new Uint8Array(B * B), stack = new Int32Array(B * B)

export function findTag(d: Uint8ClampedArray): Tag | null {
  const n = B * B
  let sum = 0, sq = 0
  for (let j = 0; j < n; j++) {
    const r = d[j * 4], g = d[j * 4 + 1], b = d[j * 4 + 2], l = 0.299 * r + 0.587 * g + 0.114 * b, mx = Math.max(r, g, b), mn = Math.min(r, g, b)
    lum[j] = (mx - mn) / (mx || 1) < 0.3 || (r > 150 && g > 130 && b < g) ? l : 0       // белая бумага или жёлтый ценник
    sum += l; sq += l * l
  }
  const mean = sum / n, sd = Math.sqrt(Math.max(0, sq / n - mean * mean)), sorted = lum.slice().sort(), pct = (q: number) => sorted[Math.floor(n * q)]
  // белый стол или стена сливаются с бумагой: поднимаем порог, пока ценник не отделится
  for (const bar of [Math.max(110, mean + 0.45 * sd), pct(0.7), pct(0.8), pct(0.87)]) {
    if (bar < 110) continue
    const t = brightest(bar)
    if (t && t.w < 0.94 && t.h < 0.94) return t
  }
  return null
}

function brightest(bar: number): Tag | null {
  const n = B * B
  for (let j = 0; j < n; j++) mask[j] = lum[j] > bar ? 1 : 0
  let best: Tag | null = null, top = 0
  for (let start = 0; start < n; start++) {
    if (!mask[start]) continue
    let p = 0, area = 0, x0 = B, x1 = 0, y0 = B, y1 = 0
    stack[p++] = start; mask[start] = 0
    while (p) {
      const j = stack[--p], x = j % B, y = (j - x) / B
      area++; x0 = Math.min(x0, x); x1 = Math.max(x1, x); y0 = Math.min(y0, y); y1 = Math.max(y1, y)
      if (x > 0 && mask[j - 1]) { mask[j - 1] = 0; stack[p++] = j - 1 }
      if (x < B - 1 && mask[j + 1]) { mask[j + 1] = 0; stack[p++] = j + 1 }
      if (y > 0 && mask[j - B]) { mask[j - B] = 0; stack[p++] = j - B }
      if (y < B - 1 && mask[j + B]) { mask[j + B] = 0; stack[p++] = j + B }
    }
    const w = x1 - x0 + 1, h = y1 - y0 + 1
    if (area < n * 0.02 || area / (w * h) < 0.5) continue                    // крошка или рваное пятно
    const score = area * (1 - Math.min(0.9, Math.hypot((x0 + x1 + 1) / 2 / B - 0.5, (y0 + y1 + 1) / 2 / B - 0.5) * 1.4))
    if (score > top) { top = score; best = { x: x0 / B, y: y0 / B, w: w / B, h: h / B } }
  }
  return best
}
/** Ценник в рамке целиком: цену краем не обрезало. */
export const whole = (t: Tag | null) => !!t && t.x > 0.03 && t.y > 0.03 && t.x + t.w < 0.97 && t.y + t.h < 0.97 && t.w > 0.15
