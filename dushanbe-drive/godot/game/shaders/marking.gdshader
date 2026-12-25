shader_type spatial;
render_mode cull_back, depth_draw_never;
#include "lib.gdshaderinc"
uniform sampler2D tex : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
varying vec3 wp;
void vertex() { wp = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz; }
void fragment() { vec4 c = texture(tex, UV); ALBEDO = c.rgb * 0.82; ALPHA = c.a * 0.92; ROUGHNESS = 0.62; AO = sky_seen(wp); }
