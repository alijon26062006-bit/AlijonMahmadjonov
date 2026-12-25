shader_type spatial;
// дальнее дерево: один снимок, повёрнутый к камере
render_mode cull_disabled, diffuse_lambert_wrap, specular_disabled, alpha_to_coverage;
uniform sampler2D tex : source_color, filter_linear_mipmap; uniform vec2 size = vec2(12.0, 16.0); varying flat float shade;
void vertex() { vec3 o = MODEL_MATRIX[3].xyz; float s = length(MODEL_MATRIX[1].xyz); vec3 d = CAMERA_POSITION_WORLD - o; d.y = 0.0; d = normalize(d); vec3 r = vec3(d.z, 0.0, -d.x); VERTEX = o + (r * VERTEX.x * size.x + vec3(0.0, VERTEX.y * size.y, 0.0)) * s; shade = 0.84 + 0.3 * fract(o.x * 0.63 + o.z * 0.49); if (fract(o.x * 3.7) > 0.5) UV.x = 1.0 - UV.x; NORMAL = normalize(d + vec3(0.0, 0.9, 0.0) + r * (UV.x - 0.5) * 1.2); MODELVIEW_MATRIX = VIEW_MATRIX; }
void fragment() { vec4 c = texture(tex, UV); ALBEDO = c.rgb / max(c.a, 0.2) * shade; ALPHA = c.a; ALPHA_SCISSOR_THRESHOLD = 0.35; ALPHA_ANTIALIASING_EDGE = 0.3; ALPHA_TEXTURE_COORDINATE = UV * 512.0; BACKLIGHT = c.rgb * 0.5; ROUGHNESS = 0.9; if (!FRONT_FACING) NORMAL = -NORMAL; }
