shader_type spatial;
// окно жилого дома: тёмная комната за стеклом, занавески, отражение неба
render_mode cull_back;
varying flat vec3 tone; varying flat float id;
float h1(vec2 p) { return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
void vertex() { tone = COLOR.rgb; vec3 w = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz; id = 0.0; }
void fragment() {
	vec2 u = UV; float fold = 0.86 + 0.14 * sin(u.x * 46.0), cur = step(0.3, tone.r); vec3 room = tone * (0.35 + 0.65 * smoothstep(1.0, 0.0, u.y)) * 0.5;
	vec3 cloth = tone * fold * (0.55 + 0.45 * (1.0 - abs(u.x - 0.5))); float open = cur * step(0.2, abs(u.x - 0.5)); ALBEDO = mix(room * 0.5, cloth * 0.62, open);
	ROUGHNESS = 0.06; SPECULAR = 0.85; METALLIC = 0.0; float f = pow(1.0 - clamp(dot(NORMAL, VIEW), 0.0, 1.0), 4.0); METALLIC = 0.18 + 0.5 * f; ALBEDO = mix(ALBEDO, vec3(0.75, 0.82, 0.86), METALLIC);
}
