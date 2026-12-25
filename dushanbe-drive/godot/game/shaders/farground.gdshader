shader_type spatial;
uniform sampler2D mask : filter_linear_mipmap, repeat_disable; uniform sampler2D asphalt : source_color, filter_linear_mipmap, repeat_enable; uniform sampler2D lawn : source_color, filter_linear_mipmap, repeat_enable; uniform sampler2D stone : source_color, filter_linear_mipmap, repeat_enable; uniform vec3 rect; varying vec3 wp;
void vertex() { wp = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz; }
void fragment() { vec3 m = texture(mask, (wp.xz - rect.xy) / rect.z).rgb; vec3 c = mix(texture(stone, wp.xz / 4.0).rgb * vec3(0.72, 0.68, 0.6), texture(lawn, wp.xz / 3.0).rgb * 0.85, m.g); ALBEDO = mix(c, texture(asphalt, wp.xz / 6.0).rgb, smoothstep(0.4, 0.6, m.r)); ROUGHNESS = 0.9; }
