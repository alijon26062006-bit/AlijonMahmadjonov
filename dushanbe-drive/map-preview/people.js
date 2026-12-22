// Люди: модели и движения из data/people (библиотека Microsoft Rocketbox, готовит tools/build_people.py).
// Человек смотрит в -z, как и машина; начало координат — под ногами.
import * as THREE from 'three';

const bytes = s => { const b = atob(s), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u.buffer; };
const json = async u => { const r = await fetch(u); if (!r.ok) throw new Error(u + ': ' + r.status); return r.json(); };
const image = (u, srgb) => new Promise((ok, bad) => {
  const im = new Image(); im.onerror = () => bad(new Error(u));
  im.onload = () => { const t = new THREE.Texture(im); if (srgb) t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 4; t.needsUpdate = true; ok(t); };
  im.src = u;
});

let clipData = null;
const clipsReady = () => clipData ??= json('data/people/clips.json').then(d => {
  const out = {};
  for (const [name, c] of Object.entries(d.clips)) {
    const q = new Int16Array(bytes(c.q)), p = new Float32Array(bytes(c.p)), nb = d.bones.length;
    const times = Float32Array.from({ length: c.n }, (_, i) => i * c.dt);
    const tracks = d.bones.map((_, b) => {
      const v = new Float32Array(c.n * 4);
      for (let i = 0; i < c.n; i++) for (let k = 0; k < 4; k++) v[i * 4 + k] = q[(i * nb + b) * 4 + k] / 32767;
      return new THREE.QuaternionKeyframeTrack(`b${b}.quaternion`, times, v);
    });
    out[name] = { tracks, times, p, speed: c.speed, leg: c.leg, dur: (c.n - 1) * c.dt };
  }
  return out;
});

const kinds = new Map();
function loadKind(id) { // общие для всех копий геометрия, материал и движения
  if (!kinds.has(id)) kinds.set(id, (async () => {
    const hero = id === 'hero';
    const [d, map, normalMap, clips] = await Promise.all([json(`data/people/${id}.json`), image(`data/people/${id}.webp`, true), hero ? image(`data/people/${id}_n.webp`) : null, clipsReady()]);
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(Float32Array.from(new Int16Array(bytes(d.pos)), v => v / 10000), 3));
    g.setAttribute('normal', new THREE.BufferAttribute(new Int8Array(bytes(d.nrm)), 3, true));
    g.setAttribute('uv', new THREE.BufferAttribute(new Uint16Array(bytes(d.uv)), 2, true));
    g.setAttribute('skinIndex', new THREE.BufferAttribute(new Uint8Array(bytes(d.ji)), 4));
    g.setAttribute('skinWeight', new THREE.BufferAttribute(new Uint8Array(bytes(d.jw)), 4, true));
    g.setIndex(new THREE.BufferAttribute(new Uint16Array(bytes(d.idx)), 1));
    const material = new THREE.MeshStandardMaterial({ map, normalMap, roughness: 0.82, alphaTest: 0.45, emissive: '#ffffff', emissiveMap: map, emissiveIntensity: 0.12 });
    const sex = id[0] === 'f' ? 'f' : 'm', anims = {};
    for (const [name, c] of Object.entries(clips)) if (name[0] === sex) {
      const k = d.leg / c.leg;
      anims[name.slice(2)] = { speed: c.speed * k, clip: new THREE.AnimationClip(name, c.dur, [...c.tracks, new THREE.VectorKeyframeTrack('b0.position', c.times, c.p.map(v => v * k))]) };
    }
    return { d, g, material, anims };
  })());
  return kinds.get(id);
}

// Рабочая одежда поверх текстуры: скрабы у медиков, фартук в кафе. Маска — по костям: лицо, кисти и обувь остаются.
function dressed(g, base, wear, color) {
  if (!g.attributes.dress) {
    const n = g.attributes.position.count, a = new Float32Array(n * 2), p = g.attributes.position, nr = g.attributes.normal, si = g.attributes.skinIndex, sw = g.attributes.skinWeight;
    const bare = i => i === 4 || i === 5 || i >= 9 && i <= 13 || i >= 17 && i <= 21 || i === 24 || i === 25 || i === 28 || i === 29;
    for (let i = 0; i < n; i++) {
      let w = 0, torso = 0; for (let k = 0; k < 4; k++) { const b = si.getComponent(i, k), v = sw.getComponent(i, k); if (!bare(b)) w += v; if (b < 4 || b === 22 || b === 26) torso += v; }
      a[i * 2] = w; const y = p.getY(i); a[i * 2 + 1] = torso > 0.6 && nr.getZ(i) < 0.05 && y > 0.62 && y < 1.34 && Math.abs(p.getX(i)) < (y > 1.1 ? 0.13 : 0.24) ? 1 : 0;
    }
    g.setAttribute('dress', new THREE.BufferAttribute(a, 2));
  }
  const m = base.clone(), c = new THREE.Color(color), pick = wear === 'apron' ? 'y' : 'x';
  m.onBeforeCompile = sh => {
    sh.vertexShader = 'attribute vec2 dress; varying float vDress;\n' + sh.vertexShader.replace('#include <begin_vertex>', `#include <begin_vertex>\n vDress = dress.${pick};`);
    sh.fragmentShader = 'varying float vDress;\n' + sh.fragmentShader.replace('#include <map_fragment>', `#include <map_fragment>\n { float lum = dot(diffuseColor.rgb, vec3(0.3, 0.6, 0.1)); diffuseColor.rgb = mix(diffuseColor.rgb, vec3(${c.r.toFixed(3)}, ${c.g.toFixed(3)}, ${c.b.toFixed(3)}) * (0.72 + 0.6 * lum), smoothstep(0.45, 0.75, vDress)); }`);
  };
  m.customProgramCacheKey = () => 'dress' + wear + color;
  return m;
}

// Позы, которых нет среди записанных движений: повороты костей поверх «стоит» (кость, угол вперёд)
const POSES = { sit: [[1, -0.05], [22, 1.5], [23, -1.5], [26, 1.5], [27, -1.5], [7, 0.45], [8, 0.75], [15, 0.45], [16, 0.75]], carry: [[7, 0.35], [8, 1.05], [15, 0.35], [16, 1.05]], eat: [[1, 0.06], [22, 1.5], [23, -1.5], [26, 1.5], [27, -1.5], [7, 0.45], [8, 0.8], [15, 0.55], [16, 1.0]] };

export async function createPerson(id, wear = null, color = '#fff') {
  const { d, g, material: base, anims } = await loadKind(id), material = wear ? dressed(g, base, wear, color) : base;
  const bones = d.parent.map((_, i) => { const b = new THREE.Bone(); b.name = 'b' + i; b.quaternion.fromArray(d.q[i]); b.position.fromArray(d.p[i]); return b; });
  d.parent.forEach((p, i) => { if (p >= 0) bones[p].add(bones[i]); });
  const mesh = new THREE.SkinnedMesh(g, material);
  mesh.add(bones[0]); mesh.updateMatrixWorld(true); mesh.bind(new THREE.Skeleton(bones));
  mesh.boundingSphere = new THREE.Sphere(new THREE.Vector3(0, 0.95, 0), 1.4);
  mesh.castShadow = true; mesh.receiveShadow = true;
  const mixer = new THREE.AnimationMixer(mesh), acts = {}, sideways = new THREE.Vector3(1, 0, 0);
  let cur = null, kept = null, keptY = 0, beat = 0;
  const person = {
    mesh, id, name: '',
    // ход анимации подстраивается под скорость, чтобы ноги не скользили
    play(name, speed = 0, fade = 0.25) {
      if (!anims[name]) name = name === 'phone' ? 'idle' : 'walk';
      const a = acts[name] ??= mixer.clipAction(anims[name].clip);
      a.timeScale = anims[name].speed > 0 ? speed / anims[name].speed : 1;
      if (a === cur) return;
      a.reset().setEffectiveWeight(1).play(); if (cur) a.crossFadeFrom(cur, fade, false);
      cur = a; person.name = name;
    },
    seek(t) { if (cur) cur.time = t % cur.getClip().duration; },
    pose: null, // sit | eat | carry
    update(dt) {
      if (kept) { for (const [b, q] of kept) b.quaternion.copy(q); bones[0].position.y = keptY; kept = null; }
      mixer.update(dt); beat += dt;
      const P = POSES[person.pose]; if (!P) return;
      kept = P.map(([i]) => [bones[i], bones[i].quaternion.clone()]); keptY = bones[0].position.y;
      for (const [i, a] of P) { // поворот вокруг поперечной оси человека
        const up = new THREE.Quaternion(); for (let b = bones[i].parent; b && b !== mesh; b = b.parent) up.premultiply(b.quaternion);
        const bite = person.pose === 'eat' && i === 16 ? Math.max(0, Math.sin(beat * 2.6)) * 0.85 : 0;
        bones[i].quaternion.premultiply(up).premultiply(new THREE.Quaternion().setFromAxisAngle(sideways, a + bite)).premultiply(up.invert());
      }
      if (person.pose !== 'carry') bones[0].position.y -= d.leg * 0.44;
    },
    dispose() { mixer.stopAllAction(); mixer.uncacheRoot(mesh); mesh.skeleton.dispose(); mesh.removeFromParent(); if (wear) material.dispose(); },
  };
  return person;
}
export const CROWD = ['m1', 'f2', 'm3', 'f1', 'm2', 'f4', 'm4', 'f3', 'm5', 'f5'];

// ---------- прохожие ----------

const turn = (a, b, k) => { let d = (b - a) % (Math.PI * 2); if (d > Math.PI) d -= Math.PI * 2; if (d < -Math.PI) d += Math.PI * 2; return a + d * k; };
export { turn };

// Тротуар — ломаная w.p и отступ w.off от её оси; side = ±1 — какая сторона улицы.
function walkPoint(w, i, side) {
  const p = w.p, a = p[Math.max(0, i - 1)], b = p[Math.min(p.length - 1, i + 1)], dx = b[0] - a[0], dz = b[1] - a[1], l = Math.hypot(dx, dz) || 1;
  return [p[i][0] - dz / l * w.off * side, p[i][1] + dx / l * w.off * side];
}

export function createCrowd({ scene, H, blocked, walksNear, max, radius, events = {} }) {
  const pool = [], v = new THREE.Vector3(); let spots = [], seen = { x: 0, z: 0 }, tick = 0, frame = 0, age = 0, filled = false;

  (async () => { // модели подгружаются по одной, чтобы не дёргать кадры
    for (let i = 0; i < max; i++) {
      const m = await createPerson(CROWD[i % CROWD.length]); m.mesh.visible = false; scene.add(m.mesh);
      pool.push({ m, on: false, x: 0, z: 0, yaw: 0, s: 'walk', t: 0, pace: 1.15 + Math.random() * 0.45 });
    }
  })().catch(e => console.warn('прохожие', e));

  const place = (o, x, z, yaw) => { Object.assign(o, { on: true, x, z, yaw, t: 0, buddy: null, cz: null, kind: false }); o.m.mesh.visible = true; };
  const hide = o => { o.on = false; o.m.mesh.visible = false; if (o.buddy) { o.buddy.buddy = null; o.buddy.t = 0; o.buddy = null; } };
  const pause = (o, name, t) => { o.s = 'stand'; o.t = t; o.m.play(name); o.m.seek(Math.random() * 9); };
  const go = o => { o.s = 'walk'; o.buddy = null; o.m.play('walk', o.pace); };

  function spawn(o, me, cam) {
    for (let k = 0; k < 14 && spots.length; k++) {
      const [w, i] = spots[(Math.random() * spots.length) | 0], side = w.off ? (Math.random() < 0.5 ? 1 : -1) : 1, [x, z] = walkPoint(w, i, side);
      const d = Math.hypot(x - me.x, z - me.z); if (d > radius || d < 6) continue;
      v.set(x, H(x, z) + 1, z).project(cam);
      if (filled && d < radius * 0.65 && v.z < 1 && Math.abs(v.x) < 1.1 && Math.abs(v.y) < 1.1) continue; // не появляться на глазах
      if (blocked(x, z) || pool.some(q => q.on && Math.hypot(q.x - x, q.z - z) < 1.5)) continue;
      o.w = w; o.side = side; o.dir = Math.random() < 0.5 ? 1 : -1; o.i = i;
      place(o, x, z, Math.random() * 6.3);
      const r = Math.random(), free = r < 0.14 && pool.find(q => !q.on);
      if (free) { // двое разговаривают
        const a = Math.random() * 6.3, x2 = x - Math.sin(a) * 1.05, z2 = z - Math.cos(a) * 1.05;
        if (!blocked(x2, z2)) {
          Object.assign(free, { w, side, dir: -o.dir, i }); place(free, x2, z2, a + Math.PI); o.yaw = a; const t = 25 + Math.random() * 40;
          pause(o, 'talk', t); pause(free, Math.random() < 0.5 ? 'talk' : 'idle', t); o.buddy = free; free.buddy = o; return;
        }
      }
      if (r > 0.86) pause(o, o.m.id[0] === 'm' ? 'phone' : 'idle', 12 + Math.random() * 25); else go(o);
      return;
    }
  }

  function settle(o) { // после перехода — на ближайший тротуар
    let best = 22, at = null; o.cz = null;
    for (const [w, i] of spots) for (const s of w.off ? [1, -1] : [1]) { const q = walkPoint(w, i, s), d = Math.hypot(q[0] - o.x, q[1] - o.z); if (d < best) { best = d; at = { w, i, side: s, dir: Math.random() < 0.5 ? 1 : -1 }; } }
    if (at) { Object.assign(o, at); go(o); } else hide(o);
  }

  function step(o, dt, me, car) {
    if (o.s === 'wait') { o.t += dt; if (o.ready()) { o.s = 'cross'; o.m.play('walk', 1.5); } else if (o.t > 25) { settle(o); return; } }
    // машина едет на человека — отбегает в сторону
    const rx = o.x - car.x, rz = o.z - car.z, fx = -Math.sin(car.yaw), fz = -Math.cos(car.yaw), sgn = car.v < 0 ? -1 : 1;
    const ahead = (rx * fx + rz * fz) * sgn, lat = -rx * fz + rz * fx, sp = Math.abs(car.v);
    const near = o.s === 'cross' ? 3.5 + sp * sp / 20 : 4 + sp * 1.3; // на переходе ждёт, что водитель затормозит
    if (car.on && sp > 2 && ahead > -1 && ahead < near && Math.abs(lat) < 2.4 && o.s !== 'flee') {
      if (o.cz) events.scare?.(o);
      const s = lat >= 0 ? 1 : -1; if (o.buddy) { o.buddy.buddy = null; o.buddy.t = Math.min(o.buddy.t, 0.4); o.buddy = null; }
      o.s = 'flee'; o.t = 1.3; o.fl = Math.atan2(fz * s, -fx * s); o.m.play('run', 4.2, 0.12);
    }
    let sx = 0, sz = 0, want = o.yaw;
    if (o.s === 'flee') {
      want = o.fl; sx = -Math.sin(o.fl) * 4.2; sz = -Math.cos(o.fl) * 4.2; o.t -= dt; if (o.t <= 0) { if (o.cz) settle(o); else go(o); }
    } else if (o.s === 'wait') {
      want = Math.atan2(o.x - o.cx, o.z - o.cy);
    } else if (o.s === 'cross') {
      const dx = o.cx - o.x, dz = o.cy - o.z; want = Math.atan2(-dx, -dz); sx = -Math.sin(o.yaw) * 1.5; sz = -Math.cos(o.yaw) * 1.5;
      if (Math.hypot(dx, dz) < 0.7) { events.crossed?.(o); settle(o); return; }
    } else if (o.s === 'stand') {
      o.t -= dt; if (o.t <= 0) go(o);
    } else {
      let [tx, tz] = walkPoint(o.w, o.i, o.side), dx = tx - o.x, dz = tz - o.z, d = Math.hypot(dx, dz);
      if (d < 0.7) {
        const n = o.i + o.dir;
        if (Math.random() < 0.05) pause(o, o.m.id[0] === 'm' && Math.random() < 0.6 ? 'phone' : 'idle', 8 + Math.random() * 20); // иногда останавливается
        if (n >= 0 && n < o.w.p.length) o.i = n;
        else { // конец улицы: свернуть на соседний тротуар или пойти обратно
          const near = []; for (const [w, i] of spots) if (w !== o.w) for (const s of w.off ? [1, -1] : [1]) { const q = walkPoint(w, i, s), l = Math.hypot(q[0] - o.x, q[1] - o.z); if (l < 9) near.push([w, i, s]); }
          if (near.length) { const [w, i, s] = near[(Math.random() * near.length) | 0]; Object.assign(o, { w, i, side: s, dir: i === 0 ? 1 : i === w.p.length - 1 ? -1 : Math.random() < 0.5 ? 1 : -1 }); }
          else { o.dir *= -1; o.i = Math.max(0, Math.min(o.w.p.length - 1, o.i + o.dir)); }
        }
      } else { want = Math.atan2(-dx, -dz); const f = Math.min(1, dt * 60); sx = -Math.sin(o.yaw) * o.pace * f; sz = -Math.cos(o.yaw) * o.pace * f; }
    }
    o.yaw = turn(o.yaw, want, Math.min(1, dt * (o.s === 'flee' ? 14 : 5)));
    let nx = o.x + sx * dt, nz = o.z + sz * dt;
    // не проходить сквозь героя, друг друга и машину
    const push = (x, z, r) => { const dx = nx - x, dz = nz - z, d = Math.hypot(dx, dz); if (d < r && d > 1e-3) { nx = x + dx / d * r; nz = z + dz / d * r; } };
    if (me.foot) push(me.x, me.z, 0.6);
    if (o.s === 'walk') for (const q of pool) if (q !== o && q.on && Math.abs(q.x - nx) < 0.6 && Math.abs(q.z - nz) < 0.6) push(q.x, q.z, 0.55);
    if (car.on) {
      const dx = nx - car.x, dz = nz - car.z, a = dx * fx + dz * fz, b = -dx * fz + dz * fx;
      if (Math.abs(a) < 2.4 && Math.abs(b) < 1 && sp > 4) events.hit?.(o);
      if (Math.abs(a) < 2.6 && Math.abs(b) < 1.3) { const nb = b >= 0 ? 1.3 : -1.3; nx = car.x + fx * a - fz * nb; nz = car.z + fz * a + fx * nb; }
    }
    if (blocked(nx, nz)) { if (o.s === 'walk') { if ((o.stuck = (o.stuck || 0) + dt) > 0.5) { o.stuck = 0; o.dir *= -1; o.i = Math.max(0, Math.min(o.w.p.length - 1, o.i + o.dir)); } } }
    else { o.x = nx; o.z = nz; o.stuck = 0; }
  }

  return {
    pool,
    cross(q, ready) { // поставить человека у «зебры»; ready() решает, когда ему идти
      const far = o => Math.hypot(o.x - seen.x, o.z - seen.z), o = pool.find(p => !p.on) || pool.filter(p => p.s === 'walk' && !p.cz).sort((a, b) => far(b) - far(a))[0]; if (!o) return null;
      const s = Math.random() < 0.5 ? 1 : -1, r = q.len / 2 + 1.4, x = q.x - q.dx * r * s, z = q.z - q.dz * r * s; if (blocked(x, z)) return null;
      place(o, x, z, Math.atan2(-q.dx * s, -q.dz * s)); Object.assign(o, { s: 'wait', cz: q, cx: q.x + q.dx * r * s, cy: q.z + q.dz * r * s, ready }); o.m.play('idle');
      return o;
    },
    walkSpot(x, z, r) { // ближайшая точка тротуара — где ждёт пассажир
      let best = r, at = null;
      for (const w of walksNear(x, z, r)) for (let i = 0; i < w.p.length; i++) if (Math.abs(w.p[i][0] - x) < r + 12 && Math.abs(w.p[i][1] - z) < r + 12) for (const s of w.off ? [1, -1] : [1]) {
        const [a, b] = walkPoint(w, i, s), d = Math.hypot(a - x, b - z); if (d < best && !blocked(a, b)) { best = d; at = [a, b]; }
      }
      return at;
    },
    update(dt, me, car, cam, share = 1) {
      frame++; tick -= dt; seen = me;
      if (tick <= 0) {
        tick = 1.2; spots = [];
        for (const w of walksNear(me.x, me.z, radius)) for (let i = 0; i < w.p.length; i++) if (Math.hypot(w.p[i][0] - me.x, w.p[i][1] - me.z) < radius + 15) spots.push([w, i]);
      }
      const want = Math.ceil(max * share); let n = 0, live = 0; for (const o of pool) live += o.on;
      for (let k = 0; k < pool.length; k++) {
        const o = pool[k];
        if (!o.on) { if (live < want && n++ < 2) spawn(o, me, cam); continue; }
        const d = Math.hypot(o.x - me.x, o.z - me.z);
        if (d > radius + 25 || live > want + 2 && d > radius * 0.7) { live--; hide(o); continue; }
        step(o, dt, me, car);
        o.m.mesh.position.set(o.x, H(o.x, o.z) + 0.02, o.z); o.m.mesh.rotation.y = o.yaw;
        o.acc = (o.acc || 0) + dt; // дальних анимируем через кадр
        if (d < 30 || (frame + k) % 2) { o.m.update(o.acc); o.acc = 0; }
      }
      if (pool.length === max && (!n || (age += dt) > 4)) filled = true;
    },
    clear() { for (const o of pool) if (o.on) hide(o); filled = false; tick = age = 0; },
  };
}
