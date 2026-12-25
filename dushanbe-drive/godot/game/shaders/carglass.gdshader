shader_type spatial;
render_mode cull_disabled, depth_draw_never;
void fragment() { float f = pow(1.0 - clamp(abs(dot(NORMAL, VIEW)), 0.0, 1.0), 4.0); ALBEDO = vec3(0.03, 0.045, 0.045); METALLIC = 0.0; ROUGHNESS = 0.03; SPECULAR = 0.9; ALPHA = mix(0.32, 0.92, f); if (!FRONT_FACING) NORMAL = -NORMAL; }
