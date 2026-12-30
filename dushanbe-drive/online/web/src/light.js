// Мокрая дорога-зеркало и лучи света в воздухе: настоящий второй кадр из-под дороги и конусы от фонарей и фар.
import * as T from 'three';
import { U } from './world.js';
export const FLAT = 1; // слой земли и разметки: в отражение не попадает
const _p = new T.Vector3(), _n = new T.Vector3(), _v = new T.Vector3(), _l = new T.Vector3(), _t = new T.Vector3(), _u = new T.Vector3(), _r = new T.Matrix4(), _m = new T.Matrix4(), _q = new T.Quaternion(), _s = new T.Vector3(), _d = new T.Vector3(), DOWN = new T.Vector3(0, -1, 0), BIAS = new T.Matrix4().set(.5, 0, 0, .5, 0, .5, 0, .5, 0, 0, .5, .5, 0, 0, 0, 1);

export class Mirror { // отражение в дороге: камера, зеркальная относительно плоскости дороги под машиной
  constructor(r, q) { this.r = r; this.q = q; this.cam = new T.PerspectiveCamera(); this.n = 0; this.on = 0; }
  size(w, h) {
    U.uRef.value = null;
    this.fresh = 0;
    if (!this.q) return;
    this.k = [0, .34, .5, .7][this.q];
    const width = Math.max(64, w * this.k | 0), height = Math.max(64, h * this.k | 0);
    if (this.rt?.width === width && this.rt.height === height) return;
    this.rt?.dispose();
    this.rt = new T.WebGLRenderTarget(width, height, {
      type: T.HalfFloatType, generateMipmaps: true, minFilter: T.LinearMipmapLinearFilter, magFilter: T.LinearFilter
    });
  }
  draw(scene, cam, world, x, z, every) { // every: 0 — не рисовать, 1 — каждый кадр, 2 — через кадр
    const w = this.rt && every ? U.uWet.value : 0; if (w < .05 || U.uSnow.value > .6) { U.uRefK.value = 0; return; } if (this.fresh && ++this.n % every) return;
    const r = this.r, c = this.cam; world.normal(x, z, _n); _p.set(x, world.ground(x, z), z); _v.subVectors(_p, cam.position); if (_v.dot(_n) > -.05) { U.uRefK.value = 0; this.fresh = 0; return; }
    _v.reflect(_n).negate().add(_p); _r.extractRotation(cam.matrixWorld); _l.set(0, 0, -1).applyMatrix4(_r).add(cam.position); _t.subVectors(_p, _l).reflect(_n).negate().add(_p); c.position.copy(_v); c.up.set(0, 1, 0).applyMatrix4(_r).reflect(_n); c.lookAt(_t); c.updateMatrixWorld(); c.matrixWorldInverse.copy(c.matrixWorld).invert();
    const f = [0, 150, 260, 420][this.q], n = .2, e = c.projectionMatrix.copy(cam.projectionMatrix).elements; e[10] = -(f + n) / (f - n); e[14] = -2 * f * n / (f - n); c.projectionMatrixInverse.copy(c.projectionMatrix).invert(); c.near = n; c.far = f;
    U.uRefM.value.copy(BIAS).multiply(c.projectionMatrix).multiply(c.matrixWorldInverse); U.uRefP.value.set(_n.x, _n.y, _n.z, -_n.dot(_p));
    const sh = r.shadowMap.autoUpdate, nu = r.shadowMap.needsUpdate, tm = r.toneMapping, g = world.glowMat.uniforms.k, gk = g.value, ra = world.rain.visible, fl = world.flakes.visible, sky = world.sky.dome.position; r.shadowMap.autoUpdate = false; r.shadowMap.needsUpdate = false; r.toneMapping = T.NoToneMapping; g.value = gk * this.k; world.rain.visible = world.flakes.visible = false; U.uRef.value = null; const old = sky.clone(); sky.copy(c.position);
    r.setRenderTarget(this.rt); r.clear(); r.render(scene, c); r.setRenderTarget(null); sky.copy(old); r.shadowMap.autoUpdate = sh; r.shadowMap.needsUpdate = nu; r.toneMapping = tm; g.value = gk; world.rain.visible = ra; world.flakes.visible = fl; U.uRef.value = this.rt.texture; U.uRefK.value = 1; this.fresh = 1; }
}

function cone(n) { // вершина в нуле, раскрывается вниз
  const P = [], N = [], I = []; for (let i = 0; i <= n; i++) { const a = i / n * Math.PI * 2, c = Math.cos(a), s = Math.sin(a); for (const y of [.02, .35, 1]) { P.push(c * y, -y, s * y); N.push(c, 1, s); } if (i < n) for (let k = 0; k < 2; k++) { const o = i * 3 + k; I.push(o, o + 3, o + 1, o + 1, o + 3, o + 4); } }
  const g = new T.BufferGeometry(); g.setAttribute('position', new T.Float32BufferAttribute(P, 3)); g.setAttribute('normal', new T.Float32BufferAttribute(N, 3)); g.setIndex(I); return g; }
export class Beams { // лучи видно в воздухе: пыль, дождь и туман подсвечены фонарями и фарами
  constructor(scene, q) { this.q = q; this.nl = [6, 18, 36, 60][q]; this.R = [45, 80, 120, 170][q]; const cap = this.cap = this.nl + [4, 24, 40, 60][q], g = cone(q ? 28 : 14); this.tint = new T.InstancedBufferAttribute(new Float32Array(cap * 4), 4); g.setAttribute('tint', this.tint);
    this.u = { uTime: U.uTime, uNoise: U.uNoise, k: { value: 0 }, wet: { value: 0 } };
    const m = new T.ShaderMaterial({ transparent: true, depthWrite: false, blending: T.AdditiveBlending, side: T.DoubleSide, uniforms: this.u,
      vertexShader: 'attribute vec4 tint; varying vec4 c; varying vec3 p, n; varying float h; void main() { vec3 s = vec3(dot(instanceMatrix[0].xyz, instanceMatrix[0].xyz), dot(instanceMatrix[1].xyz, instanceMatrix[1].xyz), dot(instanceMatrix[2].xyz, instanceMatrix[2].xyz)); n = mat3(instanceMatrix) * (normal / s); vec4 w = instanceMatrix * vec4(position, 1.); p = w.xyz; c = tint; h = -position.y; gl_Position = projectionMatrix * viewMatrix * w; }',
      fragmentShader: 'varying vec4 c; varying vec3 p, n; varying float h; uniform sampler2D uNoise; uniform float uTime, k, wet; void main() { vec3 v = p - cameraPosition; float d = length(v), e = abs(dot(normalize(n), v / d)); float a = e * e * (1. - smoothstep(.25, 1., h)) / (.35 + h * 2.6); vec2 q = vec2(p.x + p.z * .6, p.y) / 4.; a *= .7 + .6 * texture2D(uNoise, q + uTime * vec2(.012, .02)).r + wet * .7 * smoothstep(.55, .8, texture2D(uNoise, vec2(q.x * 3., q.y * .35 + uTime * .8)).g); a *= smoothstep(1., 6., d) * smoothstep(190., 60., d); gl_FragColor = vec4(c.rgb * a * c.a * k, 1.); }' });
    const o = this.o = new T.InstancedMesh(g, m, cap); o.frustumCulled = false; o.renderOrder = 6; o.count = 0; o.visible = false; scene.add(o); this.at = null; this.lamps = 0; }
  one(i, c, a) { this.o.setMatrixAt(i, _m); this.tint.setXYZW(i, c[0], c[1], c[2], a); }
  near(world, x, z) { const L = []; for (const c of world.built.values()) { if (Math.abs(c.x - x) > 200 + this.R || Math.abs(c.z - z) > 200 + this.R) continue; const l = c.lights; for (let i = 0; i < l.length; i += 6) { if (l[i + 2] < 20) continue; const d = Math.hypot(l[i] - x, l[i + 1] - z); if (d < this.R) L.push([d, l[i], l[i + 1], l[i + 2] > 30 ? 1 : .8]); } } L.sort((a, b) => a[0] - b[0]); L.length = Math.min(L.length, this.nl); L.forEach(([, a, b, s], i) => { _m.makeScale(3.5 * s, 8.3 * s, 3.5 * s).setPosition(a, world.h(a, b) + world.up + 8.2 * s, b); this.one(i, [1, .74, .44], .5); }); this.lamps = L.length; }
  draw(world, cam, heads) { // heads: x, y, z, куда (3), сила — фары машин рядом
    const n = U.uNight.value, e = world.env || {}, o = this.o; o.visible = n > .12; if (!o.visible) { this.at = null; return; } const fog = e.vis < 900 ? 1 : 0; this.u.k.value = n * (.2 + .32 * (e.rain || 0) + .45 * fog); this.u.wet.value = e.rain || 0; const x = cam.position.x, z = cam.position.z, b = world.built.size; if (!this.at || this.b !== b || Math.hypot(x - this.at[0], z - this.at[1]) > 6) { this.at = [x, z]; this.b = b; this.near(world, x, z); }
    let i = this.lamps; for (let j = 0; j < heads.length && i < this.cap; j += 7) { _q.setFromUnitVectors(DOWN, _d.set(heads[j + 3], heads[j + 4], heads[j + 5]).normalize()); _m.compose(_t.set(heads[j], heads[j + 1], heads[j + 2]), _q, _s.set(1.5, 9.5, 1.5)); this.one(i++, [1, .93, .78], heads[j + 6]); } o.count = i; o.instanceMatrix.needsUpdate = this.tint.needsUpdate = true; }
}
