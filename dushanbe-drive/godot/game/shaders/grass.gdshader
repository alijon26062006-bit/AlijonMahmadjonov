shader_type spatial;
// трава вокруг камеры: одна и та же сетка кустиков ходит за игроком, растёт только на газоне
render_mode cull_disabled, diffuse_lambert_wrap, specular_disabled;
#include "lib.gdshaderinc"
uniform float side = 30.0; varying vec3 tone;
float h1(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
void vertex() {
	vec2 cam = CAMERA_POSITION_WORLD.xz, o = MODEL_MATRIX[3].xz, p = o + side * floor((cam - o) / side + 0.5); vec2 id = floor(p * 7.0); float r = h1(id), far = length(p - cam) / (side * 0.5);
	vec4 m = textureLod(aomap, (p - aorect.xy) / aorect.z, 0.0); float grow = step(0.6, m.g) * smoothstep(1.0, 0.62, far) * (0.55 + 0.75 * r); vec3 v = VERTEX; float a = r * 6.283; v.xz = mat2(vec2(cos(a), sin(a)), vec2(-sin(a), cos(a))) * v.xz;
	v *= grow; float t = VERTEX.y / 0.16; v.x += t * t * 0.035 * grow * sin(TIME * 2.1 + p.x * 0.9 + p.y * 0.6); VERTEX = vec3(p.x + v.x, dot(slope, p) + 0.165 + v.y, p.y + v.z);
	tone = mix(vec3(0.075, 0.13, 0.03), mix(vec3(0.2, 0.31, 0.085), vec3(0.33, 0.36, 0.13), h1(id + 5.0) * 0.6), t) * (0.75 + 0.35 * m.r); NORMAL = normalize(vec3(0.0, 1.0, 0.0) + NORMAL * 0.35);
	MODELVIEW_MATRIX = VIEW_MATRIX; 
}
void fragment() { ALBEDO = tone; ROUGHNESS = 0.8; BACKLIGHT = tone * 0.8; if (!FRONT_FACING) NORMAL = -NORMAL; }
