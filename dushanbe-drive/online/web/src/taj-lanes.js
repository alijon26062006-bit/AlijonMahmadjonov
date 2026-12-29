// Короткие отрезки национальной карты. Связываем только совпадающие концы
// одного уровня, не считаем пересечение в проекции развязкой.
import { clamp, dist } from './taj-data.js';

function lane(path, reverse, walk) {
  const {p, width, kind, flags} = path;
  const gap = walk ? (kind < 12 ? width / 2 + .84 : .25) :
    flags & 1 ? Math.max(0, width / 2 - 1.85) : width / 4;
  const pts = [];
  for (let i = 0; i < p.length; i += 2) {
    const k = reverse ? p.length - 2 - i : i, x = p[k], z = p[k+1];
    const last = pts.at(-1);
    if (last && last.x === x && last.z === z) continue;
    pts.push({x,z});
  }
  if (pts.length < 2) return null;
  const start = pts[0].x + ',' + pts[0].z, end = pts.at(-1).x + ',' + pts.at(-1).z;
  let length = 0;
  for (let i = 0; i < pts.length; i++) {
    const a = pts[i], b = pts[i+1], c = pts[i-1];
    if (b) {
      const d = dist(a,b);
      a.dx = (b.x-a.x)/d; a.dz = (b.z-a.z)/d;
    } else { a.dx = c.dx; a.dz = c.dz; }
    const prev = c || a;
    const m = gap/Math.max(.8, 1 + a.dx*prev.dx + a.dz*prev.dz);
    a.x -= (a.dz + prev.dz)*m; a.z += (a.dx + prev.dx)*m;
    if (c) length += dist(a,c);
    a.s = length;
  }
  return length > 1 ? {start,end,pts,length,kind,path,walk} : null;
}

export function lanes(path) {
  const {kind,flags,width} = path, out = [];
  if (flags & 12) return out; // private, tunnel
  if (kind <= 7 && !(flags & 16) && width >= (flags & 1 ? 3 : 5.4)) {
    out.push(lane(path,false,false));
    if (!(flags & 1)) out.push(lane(path,true,false));
  }
  if (kind === 12 || kind === 14 || kind >= 3 && kind <= 7 && !(flags & 22)) {
    out.push(lane(path,false,true), lane(path,true,true));
  }
  return out.filter(Boolean);
}

export function connect(routes) {
  const starts = new Map();
  for (const r of routes) {
    if (!starts.has(r.start)) starts.set(r.start, []);
    starts.get(r.start).push(r);
  }
  for (const r of routes) {
    r.next = null; r.turn = 0;
    const a = r.pts.at(-1);
    let best = 0;
    for (const q of starts.get(r.end) || []) {
      if (q.path === r.path || q.walk !== r.walk) continue;
      const b = q.pts[0], dot = a.dx*b.dx + a.dz*b.dz;
      if (dot < .18 || dist(a,b) > (r.walk ? 2.1 : 3.1)) continue;
      const score = dot + (q.kind === r.kind ? .3 : 0);
      if (score <= best) continue;
      best = score; r.next = q;
      r.turn = dot < .925 ? Math.sign(a.dx*b.dz - a.dz*b.dx) : 0;
    }
  }
}

export function locate(r,s,out) {
  const pts = r.pts;
  let i = 1;
  while (i < pts.length-1 && pts[i].s < s) i++;
  const a = pts[i-1], b = pts[i], t = clamp((s-a.s)/(b.s-a.s || 1),0,1);
  out.x = a.x + (b.x-a.x)*t;
  out.z = a.z + (b.z-a.z)*t;
  out.dx = a.dx; out.dz = a.dz;
  // Плавно соединяем полосы разной ширины у стыка соседних частей.
  if (r.next && r.length-s < 6) {
    const k = clamp(1-(r.length-s)/Math.min(6,r.length),0,1);
    out.x += (r.next.pts[0].x - pts.at(-1).x)*k;
    out.z += (r.next.pts[0].z - pts.at(-1).z)*k;
  }
  return out;
}

// Дистанция до препятствия по курсу. Машина пропускает пешехода,
// идущего к полосе, и не ускоряется сквозь стоящего игрока.
export function safeSpeed(c,other,speed) {
  const x = other.x-c.x, z = other.z-c.z, d = x*c.dx + z*c.dz;
  if (d <= 0 || d > 38) return speed;
  const cross = z*c.dx - x*c.dz, gap = other.walk ? 1.55 : 2.14;
  const ahead = (other.dx || 0)*c.dx + (other.dz || 0)*c.dz;
  const side = (other.dz || 0)*c.dx - (other.dx || 0)*c.dz;
  if (Math.abs(cross) > gap) {
    if (Math.abs(side) < .1 || cross*side >= 0) return speed;
    const t = -cross/(side * Math.max(.1,other.v));
    if (t > 3 || Math.abs(d-c.v*t) > 5) return speed;
    if (!other.walk && d / Math.max(c.v,1) + .3 < t) return speed;
  }
  const free = Math.max(0,d-(other.walk ? 3.7 : 6.5));
  return Math.min(speed, Math.sqrt(8*free), free*.85 + Math.max(0,ahead*other.v)*.55);
}
