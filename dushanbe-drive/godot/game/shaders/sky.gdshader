shader_type sky;
uniform sampler2D pic : filter_linear, repeat_enable;
void sky() { vec3 c = textureLod(pic, SKY_COORDS, 0.0).rgb; COLOR = c * c * 1.5; }
