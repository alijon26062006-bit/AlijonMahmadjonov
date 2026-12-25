shader_type spatial;
#include "lib.gdshaderinc"
uniform sampler2D tex : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
uniform sampler2D nrm : filter_linear_mipmap, repeat_enable;
uniform float tall = 12.0; uniform float wind = 1.0; varying vec3 wp; varying float low;
void vertex() { vec3 root = MODEL_MATRIX[3].xyz; float ph = root.x * 0.37 + root.z * 0.29, h = VERTEX.y / tall, gust = 0.55 + 0.45 * sin(TIME * 0.7 + ph * 0.6) * sin(TIME * 0.31 + ph); VERTEX.x += wind * pow(max(h, 0.0), 1.8) * tall * 0.014 * (gust + 0.5 * sin(TIME * 1.7 + ph)); low = VERTEX.y; wp = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz; }
void fragment() { vec3 c = texture(tex, UV).rgb * COLOR.rgb; float w = smoothstep(1.32, 1.24, low + c.g * 0.12); ALBEDO = mix(c, vec3(0.78, 0.77, 0.73) * (0.8 + c.g * 0.4), w * 0.85); ROUGHNESS = 0.9; NORMAL = bump(NORMAL, VERTEX, UV, texture(nrm, UV).rg, 1.0); AO = sky_seen(wp) * 0.8; }
