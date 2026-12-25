uniform sampler2D aomap : repeat_disable, filter_linear_mipmap;
uniform vec3 aorect = vec3(-124.0, -300.0, 602.0);
uniform vec2 slope = vec2(0.0146, -0.0058);
// нормаль по карте без касательных в сетке: оси берутся из развёртки
vec3 bump(vec3 n, vec3 v, vec2 uv, vec2 m, float k) {
	vec3 dx = dFdx(v), dy = dFdy(v); vec2 a = dFdx(uv), b = dFdy(uv);
	vec3 p = cross(dy, n), q = cross(n, dx), t = p * a.x + q * b.x, s = p * a.y + q * b.y; float l = inversesqrt(max(max(dot(t, t), dot(s, s)), 1e-20));
	m = (m * 2.0 - 1.0) * k; return normalize(t * l * m.x - s * l * m.y + n * sqrt(max(1.0 - dot(m, m), 0.05)));
}
float sky_seen(vec3 w) { float h = w.y - dot(slope, w.xz), a = textureLod(aomap, (w.xz - aorect.xy) / aorect.z, 1.0).r; return mix(a, 1.0, clamp(h / 9.0, 0.0, 1.0)); }
