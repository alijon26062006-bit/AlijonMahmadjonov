// Человек тестовой сцены: полная сетка, пальцы, записи движений и доводка рук и ног по месту (IK). Смотрит в −z, ноль — под ногами.
import * as THREE from 'three';
import { texture } from './nature.js';

const D = 'data/poly/', bytes = s => { const b = atob(s), u = new Uint8Array(b.length); for (let i = 0; i < b.length; i++) u[i] = b.charCodeAt(i); return u.buffer; };
const json = async n => { const r = await fetch(D + n); if (!r.ok) throw new Error(n + ' ' + r.status); return r.json(); };
const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
let clipsP = null; const clips = () => clipsP ??= json('clips.json').then(d => { const nb = d.bones.length, first = d.bones.indexOf('L Finger0'), firstR = d.bones.indexOf('R Finger0'), out = {};
  for (const [name, c] of Object.entries(d.clips)) { const q = new Int16Array(bytes(c.q)), p = new Float32Array(bytes(c.p)), times = Float32Array.from({ length: c.n }, (_, i) => i * c.dt), tracks = [];
    for (let b = 0; b < nb; b++) { if (b >= first && b < first + 15 || b >= firstR && b < firstR + 15) continue; const v = new Float32Array(c.n * 4); for (let i = 0; i < c.n * 4; i++) v[i] = q[((i >> 2) * nb + b) * 4 + (i & 3)] / 32767; tracks.push(new THREE.QuaternionKeyframeTrack(`b${b}.quaternion`, times, v)); }
    out[name] = { tracks, times, p, dur: (c.n - 1) * c.dt, leg: c.leg, speed: c.speed || 0 }; }
  return { out, hands: d.hands, bones: d.bones }; });

const HANDS = { guard: 'fist', jab: 'fist', cross: 'fist', duck: 'fist', wrench: 'grip' };
export async function createPerson(id, { low = false } = {}) {
  const [d, lib, body, head, hair, bodyN, headN] = await Promise.all([json(id + '.json'), clips(), texture(id + '_body.webp', true), texture(id + '_head.webp', true), texture(id + '_opacity.webp', true), low ? null : texture(id + '_body_n.webp'), low ? null : texture(id + '_head_n.webp')]);
  const g = new THREE.BufferGeometry(), F = (a, k) => Float32Array.from(a, v => v * k);
  g.setAttribute('position', new THREE.BufferAttribute(F(new Int16Array(bytes(d.pos)), 1e-4), 3)); g.setAttribute('normal', new THREE.BufferAttribute(new Int8Array(bytes(d.nrm)), 3, true)); g.setAttribute('uv', new THREE.BufferAttribute(new Float32Array(bytes(d.uv)), 2)); g.setAttribute('skinIndex', new THREE.BufferAttribute(new Uint8Array(bytes(d.ji)), 4)); g.setAttribute('skinWeight', new THREE.BufferAttribute(new Uint8Array(bytes(d.jw)), 4, true)); g.setIndex(new THREE.BufferAttribute(new Uint16Array(bytes(d.idx)), 1));
  let at = 0; d.parts.forEach((n, i) => { if (n) g.addGroup(at, n, i); at += n; });
  const std = o => new THREE.MeshStandardMaterial({ envMapIntensity: 0.95, ...o }), skin = std({ map: head, normalMap: headN, roughness: 0.58 }); // кожа чуть пропускает свет
  skin.onBeforeCompile = sh => { sh.fragmentShader = sh.fragmentShader.replace('#include <lights_physical_pars_fragment>', THREE.ShaderChunk.lights_physical_pars_fragment.replace('vec3 irradiance = dotNL * directLight.color;', 'vec3 irradiance = (vec3(dotNL) * 0.86 + vec3(0.2, 0.075, 0.045) * saturate(dot(geometryNormal, directLight.direction) * 0.6 + 0.5)) * directLight.color;').replace('directSpecular += irradiance *', 'directSpecular += dotNL * directLight.color *')); };
  const mats = [std({ map: body, normalMap: bodyN, roughness: 0.84 }), skin, std({ map: hair, roughness: 0.6, alphaTest: 0.42, side: THREE.DoubleSide })];
  const bones = d.bones.map((n, i) => { const b = new THREE.Bone(); b.name = 'b' + i; b.position.fromArray(d.p[i]); b.quaternion.fromArray(d.q[i]); return b; }); d.parent.forEach((p, i) => { if (p >= 0) bones[p].add(bones[i]); });
  const mesh = new THREE.SkinnedMesh(g, mats), root = new THREE.Group(), pose = new THREE.Group(); mesh.add(bones[0]); mesh.updateMatrixWorld(true); mesh.bind(new THREE.Skeleton(bones)); mesh.castShadow = true; mesh.receiveShadow = !low; mesh.frustumCulled = false; pose.add(mesh); root.add(pose);
  const idx = n => d.bones.indexOf(n), B = n => bones[idx(n)], mixer = new THREE.AnimationMixer(mesh), acts = {}, k = {}; let now = null, snap = null;
  for (const [name, c] of Object.entries(lib.out)) { const s = d.leg / c.leg; k[name] = c.speed * s; const act = acts[name] = mixer.clipAction(new THREE.AnimationClip(name, c.dur, [...c.tracks, new THREE.VectorKeyframeTrack('b0.position', c.times, c.p.map(v => v * s))])); act.dur = c.dur; }
  const fing = ['L', 'R'].map(s => Array.from({ length: 15 }, (_, i) => bones[idx(s + ' Finger0') + i])), poses = Object.fromEntries(Object.entries(lib.hands).map(([n, q]) => [n, q.map(a => new THREE.Quaternion().fromArray(a))])), hand = { L: 'relax', R: 'relax' };
  // руки и ноги к точке: две кости и сустав
  const a = new THREE.Vector3(), b = new THREE.Vector3(), c = new THREE.Vector3(), t = new THREE.Vector3(), u = new THREE.Vector3(), v = new THREE.Vector3(), q = new THREE.Quaternion(), qw = new THREE.Quaternion(), qp = new THREE.Quaternion();
  const turnWorld = (bone, dq) => { bone.parent.getWorldQuaternion(qp); bone.quaternion.premultiply(q.copy(qp).invert().multiply(dq).multiply(qp)); bone.updateMatrixWorld(true); };
  function reach(A, J, E, target, weight, pole) {
    if (weight <= 0.001) return; A.getWorldPosition(a); J.getWorldPosition(b); E.getWorldPosition(c); t.copy(c).lerp(target, weight); const l1 = a.distanceTo(b), l2 = b.distanceTo(c), L = clamp(a.distanceTo(t), Math.abs(l1 - l2) + 0.01, l1 + l2 - 0.002);
    if (pole) { u.copy(pole).sub(a); v.copy(t).sub(a).normalize(); u.addScaledVector(v, -u.dot(v)).normalize(); const w = b.clone().sub(a); w.addScaledVector(v, -w.dot(v)); if (w.length() < 0.03 || weight > 0.5) { const cur = w.normalize(), ang = Math.atan2(u.clone().dot(v.clone().cross(cur)), u.dot(cur)); turnWorld(A, qw.setFromAxisAngle(v, ang * weight)); J.getWorldPosition(b); E.getWorldPosition(c); } }
    const want = Math.acos(clamp((l1 * l1 + l2 * l2 - L * L) / (2 * l1 * l2), -1, 1)); u.copy(a).sub(b).normalize(); v.copy(c).sub(b).normalize(); const have = u.angleTo(v), axis = u.clone().cross(v); if (axis.lengthSq() < 1e-6) axis.set(1, 0, 0); axis.normalize(); turnWorld(J, qw.setFromAxisAngle(axis, want - have)); E.getWorldPosition(c); turnWorld(A, qw.setFromUnitVectors(u.copy(c).sub(a).normalize(), v.copy(t).sub(a).normalize()));
  }
  // поворот кисти: куда смотрят пальцы и куда — ладонь (в позе покоя модели ладони смотрят вниз)
  const rest = {}; for (const s of ['L', 'R']) { const h = B(s + ' Hand'), wp = n => B(n).getWorldPosition(new THREE.Vector3()), o = wp(s + ' Hand'), d0 = wp(s + ' Finger2').sub(o).normalize(), side = wp(s + ' Finger1').sub(wp(s + ' Finger4')).normalize(), n0 = d0.clone().cross(side).normalize(); if (n0.y > 0) n0.negate(); rest[s] = { q: h.getWorldQuaternion(new THREE.Quaternion()), m: basis(d0, n0) }; }
  function basis(dir, nrm) { const x = dir.clone().normalize(), z = nrm.clone().addScaledVector(x, -nrm.dot(x)).normalize(), y = z.clone().cross(x); return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(x, y, z)); }
  const bend = (name, axis, ang) => { if (Math.abs(ang) < 1e-4) return; root.getWorldQuaternion(qp); turnWorld(B(name), new THREE.Quaternion().setFromAxisAngle(u.copy(axis).applyQuaternion(qp), ang)); };
  const X = new THREE.Vector3(1, 0, 0), Y = new THREE.Vector3(0, 1, 0), Z = new THREE.Vector3(0, 0, 1);
  const P = { id, root, pose, mesh, bones, B, mixer, acts, speeds: k, hand, handTurn: (s, dir, palm) => basis(dir, palm).multiply(rest[s].m.clone().invert()).multiply(rest[s].q), crouch: 0, crouchTo: 0, look: null, reachL: null, reachR: null, footL: null, footR: null, hitX: 0, hitZ: 0, hvx: 0, hvz: 0, breath: Math.random() * 9, tired: 0, lean: 0, nod: 0, reachBone: reach,
    get now() { return now; },
    play(name, { fade = 0.22, once = false, speed = 1, from = 0, sync = false } = {}) { const act = acts[name]; if (!act) throw new Error('нет движения ' + name); if (now === name && !once) { act.timeScale = speed; return act; } const old = now && acts[now]; act.reset(); act.setLoop(once ? THREE.LoopOnce : THREE.LoopRepeat); act.clampWhenFinished = once; act.timeScale = speed; act.time = sync && old ? old.time / old.dur * act.dur : speed < 0 && !from ? act.dur : from; act.setEffectiveWeight(1); act.fadeIn(fade).play(); if (old && old !== act) old.fadeOut(fade); now = name; hand.L = hand.R = HANDS[name] || 'relax'; return act; },
    // запись закончилась не там, где началась: переносим точку опоры под таз и плавно входим в новое движение
    settle(name, o = {}) {
      root.updateMatrixWorld(true); const hip = bones[0], hp = hip.getWorldPosition(new THREE.Vector3()), hq = hip.getWorldQuaternion(new THREE.Quaternion()), l = B('L Thigh').getWorldPosition(new THREE.Vector3()), r = B('R Thigh').getWorldPosition(new THREE.Vector3()); l.sub(r); const yaw = Math.atan2(l.z, -l.x); // лицо по линии бёдер
      snap = { q: bones.map(b => b.quaternion.clone()), p: null, k: 1, t: o.blend ?? 0.35 }; const par = root.parent; root.position.set(hp.x, o.y ?? root.position.y, hp.z); root.rotation.set(0, yaw, 0); if (par) par.worldToLocal(root.position); root.updateMatrixWorld(true);
      const inv = new THREE.Matrix4().copy(mesh.matrixWorld).invert(); snap.p = hp.applyMatrix4(inv); mesh.getWorldQuaternion(qp); snap.q[0] = qp.invert().multiply(hq); mixer.stopAllAction(); now = null; return P.play(name, { ...o, fade: 0 });
    },
    get time() { return now ? acts[now].time : 0; }, dur: n => acts[n].dur,
    bump(x, z, power) { P.hvx += x * power; P.hvz += z * power; }, // толчок: корпус откидывает и возвращает
    update(dt) {
      mixer.update(dt); if (snap) { snap.k -= dt / snap.t; if (snap.k <= 0) snap = null; else { const w = snap.k * snap.k * (3 - 2 * snap.k); bones.forEach((b, i) => b.quaternion.slerp(snap.q[i], w)); bones[0].position.lerp(snap.p, w); } }
      P.breath += dt * (1.4 + P.tired * 2.6); P.crouch += (P.crouchTo - P.crouch) * Math.min(1, dt * 9);
      for (const s of [0, 1]) { const want = poses[hand[s ? 'R' : 'L']]; for (let i = 0; i < 15; i++) fing[s][i].quaternion.slerp(want[s * 15 + i], Math.min(1, dt * 11)); }
      const feet = P.crouch > 0.01 || P.dip ? ['L', 'R'].map(s => (root.updateMatrixWorld(true), B(s + ' Foot').getWorldPosition(new THREE.Vector3()))) : null; if (feet) { bones[0].position.y -= P.crouch * 0.36 * d.leg / 0.8 + (P.dip || 0); bones[0].position.z += P.crouch * 0.1; }
      root.updateMatrixWorld(true); const br = Math.sin(P.breath * 2) * (0.008 + P.tired * 0.02); bend('Spine1', X, br - P.crouch * 0.32 - P.lean * 0.5); bend('Neck', X, -br * 0.6 + P.crouch * 0.3 + P.lean * 0.3 - P.nod * 0.6); if (P.nod) { bend('Spine1', X, -P.nod * 0.15); bend('Head', X, -P.nod * 0.35); } if (P.crouch) bend('Spine', X, -P.crouch * 0.3);
      if (feet) ['L', 'R'].forEach((s, i) => { u.set(s === 'L' ? -0.16 : 0.16, 0.5, -1.4); reach(B(s + ' Thigh'), B(s + ' Calf'), B(s + ' Foot'), feet[i], 1, root.localToWorld(u.clone())); });
      P.hvx += (-P.hitX * 95 - P.hvx * 11) * dt; P.hvz += (-P.hitZ * 95 - P.hvz * 11) * dt; P.hitX += P.hvx * dt; P.hitZ += P.hvz * dt; if (Math.abs(P.hitX) + Math.abs(P.hitZ) > 0.002) { bend('Spine1', Z, -P.hitX * 0.7); bend('Spine2', X, P.hitZ * 0.8); bend('Neck', X, P.hitZ * 0.9); bend('Head', Z, -P.hitX * 0.8); }
      if (P.look) { B('Head').getWorldPosition(a); u.copy(P.look).sub(a); root.getWorldQuaternion(qp); u.applyQuaternion(qp.invert()); const yaw = Math.atan2(-u.x, -u.z), ok = Math.abs(yaw) < 1.9; P.ly = (P.ly || 0) + ((ok ? clamp(yaw, -1.1, 1.1) : 0) - (P.ly || 0)) * Math.min(1, dt * 5); P.lp = (P.lp || 0) + ((ok ? clamp(Math.atan2(u.y, Math.hypot(u.x, u.z)), -0.5, 0.4) : 0) - (P.lp || 0)) * Math.min(1, dt * 5); } else { P.ly = (P.ly || 0) * Math.exp(-dt * 5); P.lp = (P.lp || 0) * Math.exp(-dt * 5); }
      if (Math.abs(P.ly) + Math.abs(P.lp) > 0.004) for (const [n, w] of [['Spine2', 0.12], ['Neck', 0.36], ['Head', 0.44]]) { bend(n, Y, P.ly * w); bend(n, X, P.lp * w); }
      for (const [s, R, pole] of [['L', P.reachL, [-0.75, 0.5, 0.35]], ['R', P.reachR, [0.75, 0.5, 0.35]]]) if (R && R.w > 0.001) { u.fromArray(R.pole || pole); reach(B(s + ' UpperArm'), B(s + ' Forearm'), B(s + ' Hand'), R.at, R.w, root.localToWorld(u.clone())); if (R.turn) { B(s + ' Hand').getWorldQuaternion(qw); const dq = R.turn.clone().multiply(qw.clone().invert()); turnWorld(B(s + ' Hand'), new THREE.Quaternion().slerp(dq, R.w)); } }
      for (const [s, R] of [['L', P.footL], ['R', P.footR]]) if (R && R.w > 0.001) { u.set(s === 'L' ? -0.2 : 0.2, 0.9, -0.9); reach(B(s + ' Thigh'), B(s + ' Calf'), B(s + ' Foot'), R.at, R.w, R.pole || root.localToWorld(u.clone())); }
    },
    tris: g.index.count / 3 };
  P.play('idle'); mixer.update(Math.random() * 6); return P;
}
