shader_type spatial;
// витрина: за стеклом настоящая глубина комнаты — луч пересекает стены, полки, потолок с лампами
render_mode cull_back;
varying vec3 wp; varying vec3 wn;
float h1(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
void vertex() { wp = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz; wn = normalize(mat3(MODEL_MATRIX) * NORMAL); }
void fragment() {
	vec3 rd = normalize(wp - CAMERA_POSITION_WORLD), n = normalize(wn), t = vec3(n.z, 0.0, -n.x); vec3 d = vec3(dot(rd, t), rd.y, -dot(rd, n)); vec2 cell = floor(vec2(dot(wp, t), wp.x + wp.z) / 9.0);
	vec3 size = vec3(4.2, 3.2, 3.6), p = vec3(UV.x * size.x, (1.0 - UV.y) * size.y, 0.0), dd = max(abs(d), 1e-4) * sign(d + 1e-6), far = (step(0.0, dd) * size - p) / dd; float k = min(far.x, min(far.y, far.z)); vec3 q = p + dd * k; float s = h1(cell); vec3 wall = mix(vec3(0.62, 0.56, 0.47), vec3(0.45, 0.5, 0.52), s), c;
	if (k == far.y) { c = dd.y > 0.0 ? vec3(0.7) : vec3(0.32, 0.27, 0.22); if (dd.y > 0.0) { vec2 g = abs(fract(q.xz / vec2(1.4, 1.2)) - 0.5); c += 2.6 * step(g.x, 0.3) * step(g.y, 0.06); } }
	else { vec2 w = k == far.z ? q.xy : q.zy; vec2 g = vec2(w.x / 0.34, w.y / 0.46), f = fract(g), i = floor(g); float item = step(0.1, f.x) * step(f.x, 0.55 + 0.4 * h1(i + 3.0)) * step(0.1, f.y) * step(f.y, 0.35 + 0.55 * h1(i + 7.0)) * step(w.y, 2.3) * step(0.45, w.y);
		vec3 pal = 0.5 + 0.42 * cos(6.283 * (h1(i + s) + vec3(0.0, 0.18, 0.42))); c = wall * (0.55 + 0.45 * w.y / size.y); c *= 1.0 - 0.45 * step(f.y, 0.08) * step(w.y, 2.4); c = mix(c, pal * 0.6, item * 0.85); }
	c *= mix(1.0, 0.55, clamp(k / 7.0, 0.0, 1.0)); float fr = pow(1.0 - clamp(dot(NORMAL, VIEW), 0.0, 1.0), 4.0); ALBEDO = vec3(0.7, 0.78, 0.8); METALLIC = 0.16 + 0.6 * fr; ROUGHNESS = 0.05; EMISSION = c * COLOR.rgb * 1.5 * (1.0 - METALLIC); ALBEDO *= METALLIC; SPECULAR = 0.7;
}
