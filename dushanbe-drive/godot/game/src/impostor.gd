extends SceneTree
## Снимает дальние виды деревьев: godot --script res://src/impostor.gd -- <папка>
func _initialize() -> void: go()
func go() -> void:
	var out := OS.get_cmdline_user_args()[0]; World.data = World.read("res://street/street.json"); var vp := SubViewport.new(); vp.size = Vector2i(1024, 1024); vp.transparent_bg = true; vp.own_world_3d = true; vp.msaa_3d = Viewport.MSAA_4X; vp.render_target_update_mode = SubViewport.UPDATE_ALWAYS; root.add_child(vp)
	var cam := Camera3D.new(); cam.projection = Camera3D.PROJECTION_ORTHOGONAL; vp.add_child(cam); var e := Environment.new(); e.background_mode = Environment.BG_COLOR; e.background_color = Color(0, 0, 0, 0); e.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR; e.ambient_light_color = Color.WHITE; e.ambient_light_energy = 0.75; cam.environment = e
	var l := DirectionalLight3D.new(); l.basis = Basis.looking_at(Vector3(-0.3, -1, -0.35)); l.light_energy = 0.55; l.shadow_enabled = true; vp.add_child(l)
	for k in World.KIND:
		if k == "bush": continue
		var h: float = World.KIND[k][0]; var b: String = World.KIND[k][1]; var g: Node3D = load("res://nature/%s.glb" % k).instantiate(); vp.add_child(g)
		for m: MeshInstance3D in g.find_children("*", "MeshInstance3D", true, false):
			if str(m.name).ends_with("1"): m.queue_free(); continue
			m.material_override = Mat.shader("bark", {tex = Mat.t("nature/bark_" + b), nrm = Mat.t("nature/bark_%s_n" % b), tall = h, wind = 0.0}) if str(m.name).begins_with("bark") else Mat.shader("leaf", {tex = Mat.t("nature/pine" if k == "pine" else "nature/leaves"), tall = h, wind = 0.0, tint = Vector3(0.92, 0.98, 0.85)})
		var c2 := Camera3D.new(); c2.projection = Camera3D.PROJECTION_ORTHOGONAL; c2.environment = e; vp.add_child(c2); c2.make_current(); cam.queue_free(); cam = c2; cam.size = h * 1.06; cam.position = Vector3(0, h * 0.53, 60); cam.far = 120
		for i in 8: await process_frame
		var im := vp.get_texture().get_image(); im.convert(Image.FORMAT_RGBA8); im.resize(512, 512, Image.INTERPOLATE_LANCZOS); im.save_png("%s/far_%s.png" % [out, k]); print(k, " ", im.get_size()); g.queue_free(); await process_frame
	quit()
