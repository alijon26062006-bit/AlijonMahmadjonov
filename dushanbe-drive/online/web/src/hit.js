// Столкновения: пересечение двух машин сверху и обмен импульсом.
const clamp = (v, a, b) => v < a ? a : v > b ? b : v;
export function obb(a, b) { // пересечение двух машин сверху: нормаль от b к a
  const A = [-Math.sin(a.yaw), -Math.cos(a.yaw)], B = [-Math.sin(b.yaw), -Math.cos(b.yaw)], dx = a.x - b.x, dz = a.z - b.z; let best = 1e9, nx = 0, nz = 0;
  for (const [ux, uz] of [A, [-A[1], A[0]], B, [-B[1], B[0]]]) { const p = c => { const f = c === a ? A : B; return Math.abs(f[0] * ux + f[1] * uz) * c.hl + Math.abs(-f[1] * ux + f[0] * uz) * c.hw; }; const d = dx * ux + dz * uz, o = p(a) + p(b) - Math.abs(d); if (o <= 0) return null; if (o < best) { best = o; const s = d < 0 ? -1 : 1; nx = ux * s; nz = uz * s; } }
  let cx = 0, cz = 0, n = 0; for (const [p, q, P, Q] of [[a, b, A, B], [b, a, B, A]]) for (const f of [1, -1]) for (const r of [1, -1]) { const x = p.x + P[0] * f * p.hl - P[1] * r * p.hw, z = p.z + P[1] * f * p.hl + P[0] * r * p.hw, ox = x - q.x, oz = z - q.z; if (Math.abs(ox * Q[0] + oz * Q[1]) <= q.hl + .02 && Math.abs(-ox * Q[1] + oz * Q[0]) <= q.hw + .02) { cx += x; cz += z; n++; } }
  return n ? { nx, nz, pen: best, x: cx / n, z: cz / n } : { nx, nz, pen: best, x: (a.x + b.x) / 2, z: (a.z + b.z) / 2 };
}
export function crash(a, b, c, e = .25, fr = .3) { // обмен импульсом; масса 1e9 — неподвижно
  const ia = 1 / a.mass, ib = 1 / b.mass, Ia = ia / 1.6, Ib = ib / 1.6, t = c.pen / (ia + ib); a.x += c.nx * t * ia; a.z += c.nz * t * ia; b.x -= c.nx * t * ib; b.z -= c.nz * t * ib;
  const ax = c.x - a.x, az = c.z - a.z, bx = c.x - b.x, bz = c.z - b.z, vx = a.vx + a.r * az - b.vx - b.r * bz, vz = a.vz - a.r * ax - b.vz + b.r * bx, vn = vx * c.nx + vz * c.nz; if (vn >= 0) return 0;
  const ra = az * c.nx - ax * c.nz, rb = bz * c.nx - bx * c.nz, j = -(1 + e) * vn / (ia + ib + ra * ra * Ia + rb * rb * Ib), tx = -c.nz, tz = c.nx, vt = vx * tx + vz * tz, sa = az * tx - ax * tz, sb = bz * tx - bx * tz, k = clamp(-vt / (ia + ib + sa * sa * Ia + sb * sb * Ib), -fr * j, fr * j), px = c.nx * j + tx * k, pz = c.nz * j + tz * k;
  a.vx += px * ia; a.vz += pz * ia; a.r = clamp(a.r + (ra * j + sa * k) * Ia, -4, 4); b.vx -= px * ib; b.vz -= pz * ib; b.r = clamp(b.r - (rb * j + sb * k) * Ib, -4, 4); return -vn;
}
