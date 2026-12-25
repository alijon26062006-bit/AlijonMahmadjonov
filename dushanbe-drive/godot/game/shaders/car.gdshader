shader_type spatial;
render_mode cull_disabled;
uniform sampler2D tex : source_color, filter_linear_mipmap_anisotropic, hint_default_white;
uniform vec3 paint = vec3(0.8); uniform float textured = 1.0;
uniform float lamp[16];
varying vec4 m; varying flat int bulb; varying float ao; varying vec3 col;
void vertex() { m = CUSTOM0; bulb = clamp(int(CUSTOM0.w + 0.5), 0, 15); ao = COLOR.a; col = COLOR.rgb; }
void fragment() {
	vec3 c = col * mix(vec3(1.0), paint, m.z); if (textured > 0.5) c *= texture(tex, UV).rgb; ALBEDO = c; ROUGHNESS = m.x; METALLIC = m.y; AO = ao; AO_LIGHT_AFFECT = 0.45; CLEARCOAT = m.z * step(0.01, 1.0); CLEARCOAT_ROUGHNESS = 0.03; SPECULAR = 0.5;
	EMISSION = c * lamp[bulb] ; if (!FRONT_FACING) NORMAL = -NORMAL;
}
