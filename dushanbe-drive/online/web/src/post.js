// Последний проход: тени в щелях, свечение, лучи солнца, смаз на скорости, киношный цвет, виньетка.
import * as T from 'three';
const V = 'varying vec2 v; void main() { v = uv; gl_Position = vec4(position.xy, 0., 1.); }';
// цвет как в кино: холодные тени, тёплый свет, плотный контраст; c — уже для экрана, 0..1
const GRADE = 'vec3 grade(vec3 c, float n) { float l = dot(c, vec3(.3, .59, .11)); c = mix(c, c * c * (3. - 2. * c), .26 + .1 * n); c += mix(vec3(-.016, .004, .026), vec3(-.02, .006, .042), n) * smoothstep(0., .14, l) * (1. - smoothstep(.2, .62, l)) + vec3(.032, .012, -.026) * smoothstep(.42, .95, l); l = dot(c, vec3(.3, .59, .11)); float s = max(c.r, max(c.g, c.b)) - min(c.r, min(c.g, c.b)); return clamp(mix(vec3(l), c, 1.16 - .14 * s), 0., 1.); }\n';
// лёгкая картинка идёт сразу на экран: тот же цвет считаем вместо обычной тональной кривой
T.ShaderChunk.tonemapping_pars_fragment = T.ShaderChunk.tonemapping_pars_fragment.replace('vec3 CustomToneMapping( vec3 color ) { return color; }', GRADE + 'vec3 CustomToneMapping( vec3 color ) { vec3 c = grade(sqrt(ACESFilmicToneMapping(color)), .4); return c * c; }');
// восстановление точки мира по глубине и ровный шум по экрану
const DEP = 'highp float; uniform highp sampler2D d; float ign(vec2 p) { return fract(52.9829189 * fract(dot(p, vec2(.06711056, .00583715)))); } ', _a = new T.Matrix4(), _i = new T.Matrix4();
export class Post {
  constructor(r, q) { this.r = r; this.q = q; this.on = q > 0; this.cam = new T.OrthographicCamera(-1, 1, 1, -1, 0, 1); this.quad = new T.Mesh(new T.PlaneGeometry(2, 2)); this.quad.frustumCulled = false; this.sc = new T.Scene(); this.sc.add(this.quad); const m = (f, u, o) => new T.ShaderMaterial({ vertexShader: V, fragmentShader: f, uniforms: u, depthTest: false, depthWrite: false, toneMapped: false, ...o }), tp = () => ({ t: { value: null }, p: { value: new T.Vector2() } });
    // яркое место каждой точки взвешено: одиночная искра не мигает
    this.br = m('varying vec2 v; uniform sampler2D t; uniform vec2 p; uniform float th; void main() { vec3 c = vec3(0.); float n = 0.; for (int i = 0; i < 4; i++) { vec2 o = vec2(i & 1, i >> 1) * 2. - 1.; vec3 s = min(texture2D(t, v + o * p).rgb, vec3(14.)); float l = max(s.r, max(s.g, s.b)), k = clamp(l - th + .35, 0., .7); k = max(k * k / 1.4, l - th) / max(l, .001); float w = 1. / (1. + l * k); c += s * k * w; n += w; } gl_FragColor = vec4(c / n, 1.); }', { ...tp(), th: { value: 1 } });
    this.dn = m('varying vec2 v; uniform sampler2D t; uniform vec2 p; void main() { vec3 c = texture2D(t, v).rgb * 4.; c += texture2D(t, v + p).rgb + texture2D(t, v - p).rgb + texture2D(t, v + vec2(p.x, -p.y)).rgb + texture2D(t, v - vec2(p.x, -p.y)).rgb; gl_FragColor = vec4(c / 8., 1.); }', tp());
    this.up = m('varying vec2 v; uniform sampler2D t; uniform vec2 p; uniform float k; void main() { vec3 c = texture2D(t, v + vec2(p.x * 2., 0.)).rgb + texture2D(t, v - vec2(p.x * 2., 0.)).rgb + texture2D(t, v + vec2(0., p.y * 2.)).rgb + texture2D(t, v - vec2(0., p.y * 2.)).rgb; c += 2. * (texture2D(t, v + p).rgb + texture2D(t, v - p).rgb + texture2D(t, v + vec2(p.x, -p.y)).rgb + texture2D(t, v - vec2(p.x, -p.y)).rgb); gl_FragColor = vec4(c / 12. * k, 1.); }', { ...tp(), k: { value: .8 } }, { blending: T.CustomBlending, blendSrc: T.OneFactor, blendDst: T.OneFactor, transparent: true });
    this.ry = m('varying vec2 v; uniform sampler2D t; uniform vec2 s; uniform float as; void main() { vec2 d = (s - v) / 28.; vec3 c = vec3(0.); vec2 q = v; for (int i = 0; i < 28; i++) { vec2 e = (q - s) * vec2(as, 1.); vec3 x = texture2D(t, q).rgb; c += x * smoothstep(1.5, 6., max(x.r, x.g)) * smoothstep(.3, .02, length(e)); q += d; } gl_FragColor = vec4(min(c / 28., vec3(1.2)), 1.); }', { t: { value: null }, s: { value: new T.Vector2() }, as: { value: 2 } });
    // тени в щелях: вокруг точки смотрим, что её загораживает (под машиной, у стен, в листве)
    this.ao = m('precision ' + DEP + `varying vec2 v; uniform mat4 iP; uniform vec2 p; uniform float pr, as; vec3 P(vec2 u) { vec4 q = iP * vec4(u * 2. - 1., texture2D(d, u).x * 2. - 1., 1.); return q.xyz / q.w; }
      void main() { if (texture2D(d, v).x > .999999) { gl_FragColor = vec4(1., 500., 0., 1.); return; } vec3 c = P(v); float z = -c.z; if (z > 70.) { gl_FragColor = vec4(1., z, 0., 1.); return; } vec3 l = c - P(v - vec2(p.x, 0.)), r = P(v + vec2(p.x, 0.)) - c, b = c - P(v - vec2(0., p.y)), t = P(v + vec2(0., p.y)) - c; vec3 n = normalize(cross(abs(l.z) < abs(r.z) ? l : r, abs(b.z) < abs(t.z) ? b : t));
        float R = 1.1, sr = min(R * pr / z, .13), a = ign(gl_FragCoord.xy) * 6.2832, o = 0.; for (int i = 0; i < SM; i++) { float k = (float(i) + .5) / float(SM), g = a + float(i) * 2.39996; vec3 e = P(v + vec2(cos(g) / as, sin(g)) * sr * k) - c; float e2 = dot(e, e); o += max(0., dot(e, n) - .015 - z * .0025) / (e2 + .06) * max(0., 1. - e2 / (R * R)); }
        gl_FragColor = vec4(mix(clamp(1. - o * 1.5 / float(SM), .25, 1.), 1., smoothstep(35., 70., z)), z, 0., 1.); }`, { d: { value: null }, iP: { value: new T.Matrix4() }, p: { value: new T.Vector2() }, pr: { value: 1 }, as: { value: 2 } }, { defines: { SM: q > 1 ? 10 : 7 } });
    this.sf = m('varying vec2 v; uniform sampler2D t; uniform vec2 p; void main() { vec2 c = texture2D(t, v).rg; float s = 0., w = 0.; for (int x = -2; x < 2; x++) for (int y = -2; y < 2; y++) { vec2 q = texture2D(t, v + (vec2(x, y) + .5) * p).rg; float k = max(.001, 1. - abs(q.g - c.g) * 4. / (1. + c.g * .15)); s += q.r * k; w += k; } gl_FragColor = vec4(s / w, c.g, 0., 1.); }', tp());
    this.fin = m(/* glsl */`varying vec2 v; uniform sampler2D t, a, ra; uniform float k, ex, bl, time, dim, n, rk;
#ifdef FX
uniform highp sampler2D dp; uniform sampler2D ao; uniform highp mat4 rp, cb; uniform vec3 hb; uniform float mv, ak; float ign(vec2 p) { return fract(52.9829189 * fract(dot(p, vec2(.06711056, .00583715)))); } bool own(vec2 u, float z) { highp vec4 q = cb * vec4(u * 2. - 1., z * 2. - 1., 1.); return all(lessThan(abs(q.xyz / q.w - vec3(0., hb.y, 0.)), hb)); }
#endif
${GRADE} vec3 aces(vec3 x) { x *= .62; return clamp((x * (2.51 * x + .03)) / (x * (2.43 * x + .59) + .14), 0., 1.); }
      void main() { vec2 d = v - vec2(.5, .52); float r = length(d); vec3 c = texture2D(t, v).rgb;
#ifdef FX
        if (mv > 0.) { float dz = texture2D(dp, v).x; if (!own(v, dz)) { // смаз: где эта точка была кадр назад; своя машина остаётся чёткой
          highp vec4 o = rp * vec4(v * 2. - 1., dz * 2. - 1., 1.); vec2 s = (v - (o.xy / o.w * .5 + .5)) * mv; float m = length(s); s *= min(1., .045 / max(m, 1e-5)); if (m > .0006) { float j = ign(gl_FragCoord.xy + time * 60.), w = 1.; for (int i = 0; i < MS; i++) { vec2 u = clamp(v + s * ((float(i) + j) / float(MS) - .5), .001, .999); if (own(u, texture2D(dp, u).x)) continue; c += texture2D(t, u).rgb; w += 1.; } c /= w; } } }
        c *= mix(1., texture2D(ao, v).r, ak * (1. - smoothstep(.8, 2.4, max(c.r, c.g))));
#else
        if (k > .01) { float w = k * smoothstep(.16, .75, r) * .06; for (int i = 1; i < 6; i++) c += texture2D(t, v - d * w * float(i)).rgb; c /= 6.; }
#endif
        c += texture2D(a, v).rgb * bl; if (rk > 0.) c += texture2D(ra, v).rgb * rk; c = aces(c * ex); c = grade(pow(c, vec3(1. / 2.2)), n); c *= 1. - (.12 + .22 * n) * smoothstep(.34, .95, r); c *= dim; c += (fract(sin(dot(v * 911. + time, vec2(12.99, 78.23))) * 43758.5) - .5) * .012; gl_FragColor = vec4(c, 1.); }`, { dp: { value: null }, ao: { value: null }, rp: { value: new T.Matrix4() }, cb: { value: new T.Matrix4() }, hb: { value: new T.Vector3() }, mv: { value: 0 }, ak: { value: 1 }, t: { value: null }, a: { value: null }, ra: { value: null }, rk: { value: 0 }, n: { value: 0 }, k: { value: 0 }, ex: { value: 1 }, bl: { value: .7 }, time: { value: 0 }, dim: { value: 1 } }, { defines: { MS: q > 1 ? 9 : 6 } }); this.fx = false; this.pv = new T.Matrix4(); this.pp = new T.Vector3(1e9, 0, 0); }
  rich(on) { this.fx = !!on && this.on; if (this.fx) this.fin.defines.FX = 1; else delete this.fin.defines.FX; this.fin.needsUpdate = true; } // тени в щелях и настоящий смаз; после вызова нужен size()
  size(w, h) {
    if (!this.on) return;
    this.pp.x = 1e9;
    const same = this.rt?.width === w && this.rt.height === h;
    if (same && !!this.at === this.fx) return;
    this.rt?.dispose();
    for (const m of this.at || []) m.dispose();
    this.at = null;
    const options = { type: T.HalfFloatType, depthBuffer: false };
    const target = (k, format = T.RGBAFormat) => new T.WebGLRenderTarget(
      Math.max(2, w >> k), Math.max(2, h >> k), { ...options, format }
    );
    this.rt = new T.WebGLRenderTarget(w, h, {
      type: T.HalfFloatType, samples: this.q > 1 ? 4 : 2, resolveDepthBuffer: this.fx
    });
    // Bloom and sun shafts are independent of the depth effects.
    if (!same) {
      this.ray?.dispose();
      for (const m of this.mp || []) m.dispose();
      const first = this.q > 1 ? 1 : 2;
      this.mp = Array.from({ length: this.q > 1 ? 6 : 5 }, (_, i) => target(first + i));
      this.ray = this.q > 1 ? target(2) : null;
    }
    if (this.fx) {
      this.rt.depthTexture = new T.DepthTexture(w, h, T.UnsignedIntType);
      // The filter reads AO and depth (RG). The composite only reads AO (R).
      // Retain half-float precision and use RGBA on half-float-only devices.
      const compact = this.r.extensions?.has('EXT_color_buffer_float');
      this.at = compact ? [target(1, T.RGFormat), target(1, T.RedFormat)] : [target(1), target(1)];
    }
  }
  pass(m, to) { this.quad.material = m; this.r.setRenderTarget(to); this.r.render(this.sc, this.cam); }
  render(scene, cam, { blur = 0, exposure = 1, night = 0, dim = 1, sun = null, car = null, dt = .016 } = {}) { const r = this.r; if (!this.on) { r.toneMapping = T.CustomToneMapping; r.toneMappingExposure = exposure * 1.06; r.setRenderTarget(null); r.render(scene, cam); return; } r.toneMapping = T.NoToneMapping; r.setRenderTarget(this.rt); r.render(scene, cam);
    const M = this.mp, step = (m, from, to) => { m.uniforms.t.value = from.texture; m.uniforms.p.value.set((m === this.br ? 1 : .5) / from.width, (m === this.br ? 1 : .5) / from.height); this.pass(m, to); }; this.br.uniforms.th.value = night ? .9 : 1.5; step(this.br, this.rt, M[0]); const f = this.fin.uniforms; f.rk.value = 0;
    for (let i = 1; i < M.length; i++) step(this.dn, M[i - 1], M[i]); if (this.ray && sun) { const u = this.ry.uniforms; u.t.value = M[2].texture; u.s.value.set(sun[0], sun[1]); u.as.value = this.rt.width / this.rt.height; this.pass(this.ry, this.ray); f.ra.value = this.ray.texture; f.rk.value = sun[2]; } const ac = r.autoClear; r.autoClear = false; for (let i = M.length - 1; i > 0; i--) step(this.up, M[i], M[i - 1]); r.autoClear = ac;
    if (this.fx) this.extra(cam, f, car, dt, blur); f.t.value = this.rt.texture; f.a.value = M[0].texture; f.k.value = blur; f.ex.value = exposure; f.bl.value = night ? .34 : .14; f.n.value = night ? 1 : 0; f.time.value = performance.now() % 1000 / 1000; f.dim.value = dim; this.pass(this.fin, null); }
  extra(cam, f, car, dt, blur) { const [A, B] = this.at, u = this.ao.uniforms, z = this.rt.depthTexture; u.d.value = z; u.iP.value.copy(cam.projectionMatrixInverse); u.p.value.set(1 / A.width, 1 / A.height); u.pr.value = cam.projectionMatrix.elements[5] * .5; u.as.value = A.width / A.height; this.pass(this.ao, A); const s = this.sf.uniforms; s.t.value = A.texture; s.p.value.set(1 / A.width, 1 / A.height); this.pass(this.sf, B); f.ao.value = B.texture; f.dp.value = z;
    _a.multiplyMatrices(cam.projectionMatrix, cam.matrixWorldInverse); _i.copy(_a).invert(); const jump = this.pp.distanceTo(cam.position) > 4; f.rp.value.multiplyMatrices(this.pv, _i); this.pv.copy(_a); this.pp.copy(cam.position); f.mv.value = blur > 0 && !jump ? blur * Math.min(1.4, .016 / Math.max(.004, dt)) : 0; if (car) { f.cb.value.copy(car.m).invert().multiply(_i); f.hb.value.set(car.w * .62, car.h * .56, car.l * .54); } else f.hb.value.set(0, 0, 0); }
  // снимок экрана в маленькую картинку: уменьшает видеокарта, забираем, когда готово, — кадр не ждёт
  async snap(w, h) { const r = this.r, z = r.getDrawingBufferSize(new T.Vector2()), f = new T.FramebufferTexture(z.x, z.y), t = new T.WebGLRenderTarget(w, h, { depthBuffer: false }), k = Math.max(w / z.x, h / z.y), m = new T.ShaderMaterial({ vertexShader: V, fragmentShader: 'varying vec2 v; uniform sampler2D t; uniform vec2 s; void main() { vec2 p = (vec2(v.x, 1. - v.y) - .5) * s + .5, q = s * vec2(.25 / 480., .25 / 270.); gl_FragColor = vec4((texture2D(t, p + q).rgb + texture2D(t, p - q).rgb + texture2D(t, p + vec2(q.x, -q.y)).rgb + texture2D(t, p + vec2(-q.x, q.y)).rgb) * .25, 1.); }', uniforms: { t: { value: f }, s: { value: new T.Vector2(w / z.x / k, h / z.y / k) } }, depthTest: false, depthWrite: false, toneMapped: false });
    try { r.setRenderTarget(null); r.copyFramebufferToTexture(f); this.pass(m, t); r.setRenderTarget(null); const b = new Uint8ClampedArray(w * h * 4), u = new Uint8Array(b.buffer); await r.readRenderTargetPixelsAsync(t, 0, 0, w, h, u); const c = document.createElement('canvas'); c.width = w; c.height = h; c.getContext('2d').putImageData(new ImageData(b, w, h), 0, 0); return c; } finally { f.dispose(); t.dispose(); m.dispose(); } }
}
