shader_type spatial;
render_mode cull_disabled, diffuse_lambert_wrap, specular_disabled, alpha_to_coverage;
uniform sampler2D tex : source_color, filter_linear_mipmap_anisotropic;
uniform float tall = 12.0; uniform float wind = 1.0; uniform vec3 tint = vec3(1.0);
varying float shade;
void vertex() {
	vec3 root = MODEL_MATRIX[3].xyz; float ph = root.x * 0.37 + root.z * 0.29, h = VERTEX.y / tall, gust = 0.55 + 0.45 * sin(TIME * 0.7 + ph * 0.6) * sin(TIME * 0.31 + ph);
	VERTEX.x += wind * (pow(max(h, 0.0), 1.8) * tall * 0.014 * (gust + 0.5 * sin(TIME * 1.7 + ph)) + sin(TIME * 2.3 + VERTEX.z * 0.9 + VERTEX.y * 0.6 + ph) * 0.022 * h * gust * length(VERTEX.xz));
	VERTEX += NORMAL * wind * sin(TIME * (5.0 + fract(VERTEX.x * 7.3) * 4.0) + VERTEX.y * 9.0 + VERTEX.x * 5.0) * 0.028 * (0.35 + gust);
	shade = 0.82 + 0.3 * fract(ph * 1.7);
}
void fragment() {
	vec4 c = texture(tex, UV); vec2 px = fwidth(UV) * 1024.0; ALPHA = c.a * (1.0 + 0.35 * clamp(log2(max(px.x, px.y)), 0.0, 4.0)); ALPHA_SCISSOR_THRESHOLD = 0.4; ALPHA_ANTIALIASING_EDGE = 0.3; ALPHA_TEXTURE_COORDINATE = UV * 2048.0;
	ALBEDO = c.rgb * COLOR.rgb * tint * shade; BACKLIGHT = ALBEDO * vec3(0.85, 1.0, 0.35); ROUGHNESS = 0.75; NORMAL = FRONT_FACING ? NORMAL : -NORMAL; NORMAL = normalize(mix(NORMAL, (VIEW_MATRIX * vec4(0.0, 1.0, 0.0, 0.0)).xyz, 0.25));
}
