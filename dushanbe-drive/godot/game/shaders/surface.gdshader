shader_type spatial;
render_mode cull_back, diffuse_burley, specular_schlick_ggx;
#include "lib.gdshaderinc"
uniform sampler2D tex : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D nrm : filter_linear_mipmap_anisotropic, repeat_enable;
uniform vec3 tint = vec3(1.0);
uniform float rough = 0.8; uniform float shine = 0.35; uniform float metal = 0.0; uniform float depth = 1.0; uniform float macro = 0.25;
varying vec3 wp;
void vertex() { wp = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz; }
void fragment() {
	vec3 c = texture(tex, UV).rgb; float big = texture(tex, UV * 0.137 + 0.31).g / max(textureLod(tex, UV, 12.0).g, 0.02), ao = sky_seen(wp);
	c *= mix(1.0, big, macro); ALBEDO = c * COLOR.rgb * tint; ROUGHNESS = clamp(rough + (0.5 - c.g) * shine * 0.4, 0.05, 1.0); METALLIC = metal; SPECULAR = 0.45;
	NORMAL = bump(NORMAL, VERTEX, UV, texture(nrm, UV).rg, depth); AO = ao; AO_LIGHT_AFFECT = 0.15;
}
