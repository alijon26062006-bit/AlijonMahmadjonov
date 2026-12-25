shader_type spatial;
uniform sampler2D tex : source_color, filter_linear_mipmap_anisotropic, repeat_enable;
void fragment() { vec3 c = texture(tex, UV / 16.0).rgb; ALBEDO = c * COLOR.rgb; ROUGHNESS = 0.85; }
