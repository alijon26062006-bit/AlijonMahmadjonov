class_name Mat
## Материалы по именам из файлов моделей
static var made := {}

static func t(path: String) -> Texture2D: return load("res://" + path + ".webp")
static func sh(n: String) -> Shader: return load("res://shaders/%s.gdshader" % n)
static func shader(n: String, p := {}) -> ShaderMaterial:
	var m := ShaderMaterial.new(); m.shader = sh(n)
	for k in p: m.set_shader_parameter(k, p[k])
	return m

static func ground(p: Dictionary) -> Dictionary:
	var d: Dictionary = World.data; p["aomap"] = load("res://street/ao.png"); p["aorect"] = Vector3(d.ao[0], d.ao[1], d.ao[2]); p["slope"] = Vector2(d.slope[0], d.slope[1]); return p
static func surface(tex: String, p := {}) -> ShaderMaterial:
	p["tex"] = t("tex/" + tex); p["nrm"] = t("tex/%s_n" % tex); return shader("surface", ground(p))
static func plain(c: Color, rough := 0.5, metal := 0.0, vertex := true) -> StandardMaterial3D:
	var m := StandardMaterial3D.new(); m.albedo_color = c; m.roughness = rough; m.metallic = metal; m.vertex_color_use_as_albedo = vertex; return m

static func by(n: String) -> Material:
	if n in made: return made[n]
	var m: Material
	match n:
		"asphalt": m = surface(n, {rough = 0.86, depth = 0.9, macro = 0.35})
		"paving": m = surface(n, {rough = 0.72, depth = 0.8, macro = 0.3})
		"tile": m = surface(n, {rough = 0.8, depth = 0.9, macro = 0.4, tint = Vector3(0.96, 0.94, 0.9)})
		"plaster": m = surface(n, {rough = 0.88, depth = 0.7, macro = 0.5})
		"stone": m = surface(n, {rough = 0.62, depth = 0.7, macro = 0.4, tint = Vector3(1.0, 0.98, 0.94)})
		"granite": m = surface(n, {rough = 0.45, depth = 0.3, macro = 0.3})
		"concrete": m = surface(n, {rough = 0.9, depth = 0.8, macro = 0.5})
		"roof": m = surface("concrete", {rough = 0.95, depth = 0.6, macro = 0.5, tint = Vector3(0.72, 0.7, 0.68)})
		"lawn": m = surface(n, {rough = 0.95, depth = 0.8, macro = 0.6, shine = 0.0})
		"marking": m = shader("marking", ground({tex = t("tex/marking")}))
		"glass": m = shader("window")
		"shop": m = shader("shop")
		"pane": m = StandardMaterial3D.new(); m.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA; m.albedo_color = Color(0.62, 0.72, 0.74, 0.2); m.roughness = 0.06; m.metallic_specular = 0.7; m.cull_mode = BaseMaterial3D.CULL_DISABLED
		"curtain": m = plain(Color.WHITE, 0.08, 0.82)
		"sign": m = plain(Color.WHITE, 0.5); m.albedo_texture = t("tex/signs"); m.emission_enabled = true; m.emission_texture = m.albedo_texture; m.emission_energy_multiplier = 0.25
		"frame": m = plain(Color.WHITE, 0.45)
		"iron", "black": m = plain(Color.WHITE, 0.5, 0.35)
		"metal", "white": m = plain(Color.WHITE, 0.4, 0.5)
		"gold": m = plain(Color(1.0, 0.72, 0.28), 0.24, 1.0, false)
		"bronze": m = plain(Color(0.42, 0.27, 0.13), 0.42, 0.85, false)
		"wood": m = plain(Color(0.36, 0.2, 0.1), 0.6, 0.0, false)
		"lampglass": m = plain(Color(0.95, 0.93, 0.86), 0.25, 0.0, false); m.emission_enabled = true; m.emission = Color(1, 0.93, 0.78); m.emission_energy_multiplier = 0.25
		"far": m = shader("far", {tex = t("tex/far")})
		"farroof": m = plain(Color.WHITE, 0.95)
		"farground":
			var r: Array = World.far.mask; m = shader("farground", {mask = load("res://street/far_mask.png"), asphalt = t("tex/asphalt"), lawn = t("tex/lawn"), stone = t("tex/concrete"), rect = Vector3(r[0], r[1], r[2])})
		"sig_r", "sig_y", "sig_g": m = plain({"sig_r": Color(0.9, 0.05, 0.03), "sig_y": Color(1, 0.55, 0.03), "sig_g": Color(0.05, 0.85, 0.35)}[n], 0.3, 0.0, false); m.emission_enabled = true; m.emission = m.albedo_color; m.albedo_color = m.albedo_color * 0.25
		_: push_warning("нет материала " + n); m = plain(Color.MAGENTA)
	m.resource_name = n; made[n] = m; return m

static func dress(root: Node, pick: Callable) -> void:
	for x in root.find_children("*", "MeshInstance3D", true, false):
		var mi: MeshInstance3D = x
		for i in mi.mesh.get_surface_count():
			var o := mi.mesh.surface_get_material(i); mi.set_surface_override_material(i, pick.call(o.resource_name if o else ""))
