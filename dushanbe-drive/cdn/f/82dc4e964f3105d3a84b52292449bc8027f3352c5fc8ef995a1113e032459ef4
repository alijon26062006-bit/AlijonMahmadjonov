// Столкновения машины игрока: дома по их настоящим контурам, столбы и деревья — кругами, машины потока — прямоугольниками.
const clamp = (v, a, b) => v < a ? a : v > b ? b : v;
const P = []; for (const z of [-1, -0.5, 0, 0.5, 1]) for (const x of [-1, 1]) P.push([x, z]); P.push([0, -1], [0, 1], [-0.5, -1], [0.5, -1], [-0.5, 1], [0.5, 1]); // точки по краю кузова
const inside = (r, x, z) => { let c = false; for (let i = 0, j = r.length - 1; i < r.length; j = i++) if ((r[i][1] > z) !== (r[j][1] > z) && x < (r[j][0] - r[i][0]) * (z - r[i][1]) / (r[j][1] - r[i][1]) + r[i][0]) c = !c; return c; };

export function createCollider({ V, houses, posts, cars, onHit, rails }) {
  const box = { x: 0, z: 0, fx: 0, fz: 0, rx: 0, rz: 0, hl: 2, hw: 0.8 }, hull = { shrink: 0.04 };
  function read() { const R = V.R, S = V.spec, u = V.st.cgU; const l = Math.hypot(R[2], R[8]) || 1; box.fx = -R[2] / l; box.fz = -R[8] / l; box.rx = -box.fz; box.rz = box.fx; box.x = V.p.x - box.fx * u; box.z = V.p.z - box.fz * u; box.hl = S.L / 2 - hull.shrink; box.hw = S.W / 2 - hull.shrink; }
  const loc = (x, z) => { const dx = x - box.x, dz = z - box.z; return [dx * box.rx + dz * box.rz, dx * box.fx + dz * box.fz]; };
  // ближайший выход точки, попавшей в прямоугольник машины: нормаль толкает машину от точки
  function pushOut(a, b, r) { const da = box.hw + r - Math.abs(a), db = box.hl + r - Math.abs(b); if (da <= 0 || db <= 0) return null; return da < db ? [-Math.sign(a || 1) * box.rx, -Math.sign(a || 1) * box.rz, da] : [-Math.sign(b || 1) * box.fx, -Math.sign(b || 1) * box.fz, db]; }
  function step() {
    read(); const near = box.hl + 1.5, low = V.p.y; let done = 0;
    for (const f of houses(box.x, box.z, near)) {
      if (box.x < f.minx - near || box.x > f.maxx + near || box.z < f.minz - near || box.z > f.maxz + near || f.top !== undefined && low > f.top) continue; const r = f.ring; let best = null;
      for (const [a, b] of P) { // край машины внутри дома
        const x = box.x + box.rx * a * box.hw + box.fx * b * box.hl, z = box.z + box.rz * a * box.hw + box.fz * b * box.hl; if (!inside(r, x, z)) continue; let d = 1e9, nx = 0, nz = 0;
        for (let i = 0, j = r.length - 1; i < r.length; j = i++) { const ex = r[i][0] - r[j][0], ez = r[i][1] - r[j][1], k = clamp(((x - r[j][0]) * ex + (z - r[j][1]) * ez) / (ex * ex + ez * ez || 1), 0, 1), qx = r[j][0] + ex * k - x, qz = r[j][1] + ez * k - z, q = Math.hypot(qx, qz); if (q < d) { d = q; const l = Math.hypot(ex, ez) || 1; nx = ez / l; nz = -ex / l; if (nx * qx + nz * qz < 0) { nx = -nx; nz = -nz; } } }
        if (!best || d > best[2]) best = [nx, nz, d, x, z];
      }
      if (!best) for (const q of r) { const [a, b] = loc(q[0], q[1]), n = pushOut(a, b, 0); if (n && (!best || n[2] > best[2])) best = [...n, q[0], q[1]]; } // угол дома внутри машины
      if (best) { const h = V.impact(best[3], V.p.y, best[4], best[0], best[1], Math.min(best[2], 0.5)); read(); done++; if (h > 0.4) onHit('house', h, best[3], best[4], best[0], best[1]); }
    }
    if (rails) for (const g of rails(box.x, box.z)) { // ограждение моста: изнутри не выехать
      const [ax, az, bx, bz, nx, nz, l, ya, yb] = g; let best = null;
      for (const [a, b] of P) { const x = box.x + box.rx * a * box.hw + box.fx * b * box.hl, z = box.z + box.rz * a * box.hw + box.fz * b * box.hl, k = ((x - ax) * (bx - ax) + (z - az) * (bz - az)) / (l * l); if (k < 0 || k > 1) continue; const d = -((x - ax) * nx + (z - az) * nz), y = V.p.y - (ya + (yb - ya) * k); if (d > 0 && d < 1.1 && y > -0.3 && y < 1.9 && (!best || d > best[0])) best = [d, x, z]; }
      if (!best || (box.x - ax) * nx + (box.z - az) * nz < 0) continue; const h = V.impact(best[1], V.p.y, best[2], nx, nz, Math.min(best[0], 0.4)); read(); done++; if (h > 0.4) onHit('rail', h, best[1], best[2], nx, nz);
    }
    for (const o of posts(box.x, box.z, near)) { // столбы, деревья, светофоры
      const [a, b] = loc(o[0], o[1]), n0 = Math.abs(a) < box.hw && Math.abs(b) < box.hl; let n = null, cx = o[0], cz = o[1];
      if (n0) n = pushOut(a, b, o[2]); else { const qa = clamp(a, -box.hw, box.hw), qb = clamp(b, -box.hl, box.hl), d = Math.hypot(a - qa, b - qb); if (d < o[2]) { const ux = (qa - a) / d, uz = (qb - b) / d; n = [ux * box.rx + uz * box.fx, ux * box.rz + uz * box.fz, o[2] - d]; } }
      if (!n) continue; const h = V.impact(cx, V.p.y, cz, n[0], n[1], Math.min(n[2], 0.4), null, o[3] || 0, 0.08, 0.2); read(); done++; if (h > 0.4) onHit('post', h, cx, cz, n[0], n[1], o);
    }
    for (const c of cars()) { // машины потока
      if (Math.abs(c.x - box.x) > near + c.hl || Math.abs(c.z - box.z) > near + c.hl || Math.abs(c.y - V.p.y) > 2.5) continue; const fx = -Math.sin(c.yaw), fz = -Math.cos(c.yaw), rx = -fz, rz = fx, dx = c.x - box.x, dz = c.z - box.z; let pen = 1e9, nx = 0, nz = 0, out = false;
      for (const [ax, az] of [[box.rx, box.rz], [box.fx, box.fz], [rx, rz], [fx, fz]]) { const d = dx * ax + dz * az, a = Math.abs(box.rx * ax + box.rz * az) * box.hw + Math.abs(box.fx * ax + box.fz * az) * box.hl, b = Math.abs(rx * ax + rz * az) * c.hw + Math.abs(fx * ax + fz * az) * c.hl, o = a + b - Math.abs(d); if (o <= 0) { out = true; break; } if (o < pen) { pen = o; const s = d > 0 ? -1 : 1; nx = ax * s; nz = az * s; } }
      if (out) continue; let sx = 0, sz = 0, m = 0; for (const [a, b] of P) { const x = box.x + box.rx * a * box.hw + box.fx * b * box.hl, z = box.z + box.rz * a * box.hw + box.fz * b * box.hl; if (Math.abs((x - c.x) * rx + (z - c.z) * rz) < c.hw + 0.05 && Math.abs((x - c.x) * fx + (z - c.z) * fz) < c.hl + 0.05) { sx += x; sz += z; m++; } const X = c.x + rx * a * c.hw + fx * b * c.hl, Z = c.z + rz * a * c.hw + fz * b * c.hl, q = loc(X, Z); if (Math.abs(q[0]) < box.hw + 0.05 && Math.abs(q[1]) < box.hl + 0.05) { sx += X; sz += Z; m++; } }
      const x = m ? sx / m : box.x + dx / 2, z = m ? sz / m : box.z + dz / 2, ov = { x: fx * c.v + (c.push?.x || 0), z: fz * c.v + (c.push?.z || 0) }, vx0 = ov.x, vz0 = ov.z, h = V.impact(x, V.p.y, z, nx, nz, Math.min(pen, 0.4) * 0.7, ov, 1 / c.mass, 0.14, 0.3); read(); done++;
      if (h > 0.2) c.onPush?.(ov.x - vx0, ov.z - vz0, h, ((x - c.x) * (ov.z - vz0) - (z - c.z) * (ov.x - vx0)) / 3); if (h > 0.4) onHit('car', h, x, z, nx, nz, c);
    }
    return done;
  }
  return { step, box, read };
}
