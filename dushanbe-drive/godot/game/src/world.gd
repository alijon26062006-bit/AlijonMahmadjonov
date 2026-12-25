class_name World extends Node3D
## Улица: всё, что стоит на месте. Сервер строит только препятствия.
static var data: Dictionary
static var far: Dictionary
const KIND := {chinar = [16.0, "chinar", 5.77], chinar2 = [11.0, "chinar", 4.14], poplar = [21.0, "poplar", 2.09], ash = [10.0, "ash", 3.55], pine = [12.0, "pine", 4.43], bush = [1.25, "ash", 0.72]}
var sun: DirectionalLight3D
var env: Environment
var lawn: MultiMeshInstance3D

static func read(path: String) -> Dictionary: return JSON.parse_string(FileAccess.get_file_as_string(path))
static func ground_at(x: float, z: float) -> float: return data.slope[0] * x + data.slope[1] * z

func _init(picture := true) -> void:
	data = read("res://street/street.json"); far = read("res://street/far.json"); solids()
	if not picture: return
	light(); street(); greenery(); furniture(); grass()

func solids() -> void:
	var f := FileAccess.open("res://street/solid.bin", FileAccess.READ)
	while f.get_position() < f.get_length():
		var n := f.get_buffer(8).get_string_from_ascii(); var c := f.get_32(); var raw := f.get_buffer(c * 12).to_float32_array(); var v := PackedVector3Array(); v.resize(c)
		for i in c: v[i] = Vector3(raw[i * 3], raw[i * 3 + 1], raw[i * 3 + 2])
		var s := ConcavePolygonShape3D.new(); s.backface_collision = n != "ground"; s.set_faces(v); var b := StaticBody3D.new(); b.name = "solid_" + n; b.collision_layer = 1 if n == "ground" else 2; var cs := CollisionShape3D.new(); cs.shape = s; b.add_child(cs); add_child(b)
	for k in data.trees:
		if k == "bush": continue
		for t in data.trees[k]: post(Vector3(t[0], t[1], t[2]), 0.26 * t[4], 3.0)
	for p in data.props.lamp: post(Vector3(p[0], p[1], p[2]), 0.14, 6.0)
	for p in data.props.signal: post(Vector3(p[0], p[1], p[2]), 0.12, 3.5)

var posts: StaticBody3D
func post(at: Vector3, r: float, h: float) -> void:
	if not posts: posts = StaticBody3D.new(); posts.name = "posts"; posts.collision_layer = 2; add_child(posts)
	var c := CylinderShape3D.new(); c.radius = r; c.height = h; var s := CollisionShape3D.new(); s.shape = c; s.position = at + Vector3(0, h / 2, 0); posts.add_child(s)

func light() -> void:
	sun = DirectionalLight3D.new(); sun.basis = Basis.looking_at(-Vector3(0.5763, 0.682, 0.4503)); sun.light_color = Color(1.0, 0.95, 0.87); sun.light_energy = 1.75; sun.shadow_enabled = true; sun.directional_shadow_mode = DirectionalLight3D.SHADOW_PARALLEL_4_SPLITS; sun.directional_shadow_max_distance = 130; sun.directional_shadow_split_1 = 0.07; sun.directional_shadow_split_2 = 0.2; sun.directional_shadow_split_3 = 0.45; sun.directional_shadow_blend_splits = true; sun.shadow_bias = 0.04; sun.shadow_normal_bias = 1.2; sun.light_angular_distance = 0.5; add_child(sun)
	var pm := ShaderMaterial.new(); pm.shader = load("res://shaders/sky.gdshader"); pm.set_shader_parameter("pic", load("res://sky/sky.webp")); var sky := Sky.new(); sky.sky_material = pm; sky.radiance_size = Sky.RADIANCE_SIZE_256; sky.process_mode = Sky.PROCESS_MODE_QUALITY
	for q in ["sig_r", "sig_g"]: (Mat.by(q) as StandardMaterial3D).emission_energy_multiplier = 0.0
	var blink := Timer.new(); blink.wait_time = 0.55; blink.autostart = true; add_child(blink); blink.timeout.connect(func(): var y: StandardMaterial3D = Mat.by("sig_y"); y.emission_energy_multiplier = 0.0 if y.emission_energy_multiplier > 0 else 2.5) # светофоры пока не регулируют: мигающий жёлтый
	env = Environment.new(); env.background_mode = Environment.BG_SKY; env.sky = sky; env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY; env.ambient_light_energy = 1.7; env.tonemap_mode = Environment.TONE_MAPPER_AGX; env.tonemap_exposure = 1.08; env.tonemap_white = 6.0
	env.fog_enabled = true; env.fog_mode = Environment.FOG_MODE_EXPONENTIAL; env.fog_light_color = Color(0.6, 0.7, 0.82); env.fog_density = 0.0007; env.fog_aerial_perspective = 0.55; env.fog_sky_affect = 0.0; env.fog_sun_scatter = 0.12
	env.glow_enabled = true; env.glow_intensity = 0.35; env.glow_bloom = 0.02; env.glow_hdr_threshold = 1.1; env.adjustment_enabled = true; env.adjustment_contrast = 1.06; env.adjustment_saturation = 1.12
	var we := WorldEnvironment.new(); we.environment = env; add_child(we)

func street() -> void:
	var s: Node3D = load("res://street/street.glb").instantiate(); add_child(s); Mat.dress(s, Mat.by)
	for m: MeshInstance3D in s.find_children("*", "MeshInstance3D", true, false):
		var n := m.name
		if n.begins_with("near_"): m.visibility_range_end = 75; m.visibility_range_end_margin = 6; m.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF if n.begins_with("near_frame") else GeometryInstance3D.SHADOW_CASTING_SETTING_ON
		for k in ["asphalt", "paving", "tile", "lawn", "marking", "glass", "shop"]:
			if n.begins_with(k): m.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var f: Node3D = load("res://street/far.glb").instantiate(); add_child(f); Mat.dress(f, Mat.by)
	for m in f.find_children("*", "MeshInstance3D", true, false): m.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF

func many(mesh: Mesh, at: Array, mats: Array[Material], from := 0.0, to := 0.0, shadow := true) -> void:
	if at.is_empty(): return
	var mid := Vector3.ZERO
	for t: Transform3D in at: mid += t.origin / at.size()
	var mm := MultiMesh.new(); mm.transform_format = MultiMesh.TRANSFORM_3D; mm.mesh = mesh; mm.instance_count = at.size()
	for i in at.size(): mm.set_instance_transform(i, at[i].translated(-mid))
	var n := MultiMeshInstance3D.new(); n.multimesh = mm; n.position = mid; n.visibility_range_begin = from; n.visibility_range_end = to; n.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON if shadow else GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	if mats.size() == 1: n.material_override = mats[0]
	add_child(n)

func greenery() -> void:
	var L := Mat.t("nature/leaves"); var cards := {}
	for k in KIND:
		var g: Node = load("res://nature/%s.glb" % k).instantiate(); var h: float = KIND[k][0]; var b: String = KIND[k][1]; var part := {}
		for m: MeshInstance3D in g.find_children("*", "MeshInstance3D", true, false): part[str(m.name)] = m.mesh
		var bark := Mat.shader("bark", Mat.ground({tex = Mat.t("nature/bark_" + b), nrm = Mat.t("nature/bark_%s_n" % b), tall = h})); var leaf := Mat.shader("leaf", {tex = Mat.t("nature/pine") if k == "pine" else L, tall = h, tint = Vector3(0.92, 0.98, 0.85)})
		var cells := {}; var small: bool = k == "bush"; var near := 16.0 if small else 26.0; var mid := 60.0 if small else 85.0
		for t in data.trees[k]:
			var key := Vector2i(floori(t[0] / 22.0), floori(t[2] / 22.0)); if not key in cells: cells[key] = []
			cells[key].append(Transform3D(Basis(Vector3.UP, t[3]).scaled(Vector3.ONE * t[4]), Vector3(t[0], t[1] - 0.03, t[2])))
		for c in cells.values():
			many(part.bark0, c, [bark], 0, near); many(part.leaf0, c, [leaf], 0, near); many(part.bark1, c, [bark], near, mid); many(part.leaf1, c, [leaf], near, mid)
			if not small: many(card(), c, [picture(k)], mid, 0, false)
		if not small: cards[k] = 1
		g.free()
	var far_at := {}; var names := ["chinar", "ash", "chinar2", "poplar", "pine", "ash"]
	for t in far.trees: var key := [names[int(t[4])], floori(t[0] / 220.0), floori(t[2] / 220.0)]; if not key in far_at: far_at[key] = []
	for t in far.trees: far_at[[names[int(t[4])], floori(t[0] / 220.0), floori(t[2] / 220.0)]].append(Transform3D(Basis().scaled(Vector3.ONE * t[3]), Vector3(t[0], t[1], t[2])))
	for k in far_at: many(card(), far_at[k], [picture(k[0])], 0, 0, false)

static var _card: ArrayMesh
static func card() -> ArrayMesh:
	if _card: return _card
	var a := []; a.resize(Mesh.ARRAY_MAX); a[Mesh.ARRAY_VERTEX] = PackedVector3Array([Vector3(-0.5, 0, 0), Vector3(0.5, 0, 0), Vector3(0.5, 1, 0), Vector3(-0.5, 1, 0)]); a[Mesh.ARRAY_NORMAL] = PackedVector3Array([Vector3.BACK, Vector3.BACK, Vector3.BACK, Vector3.BACK]); a[Mesh.ARRAY_TEX_UV] = PackedVector2Array([Vector2(0, 1), Vector2(1, 1), Vector2(1, 0), Vector2(0, 0)]); a[Mesh.ARRAY_INDEX] = PackedInt32Array([0, 2, 1, 0, 3, 2])
	_card = ArrayMesh.new(); _card.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES, a); _card.custom_aabb = AABB(Vector3(-8, 0, -8), Vector3(16, 24, 16)); return _card
static var pics := {}
static func picture(k: String) -> Material:
	if not k in pics: var h: float = KIND[k][0]; pics[k] = Mat.shader("impostor", {tex = load("res://nature/far_%s.webp" % k), size = Vector2(h * 1.06, h * 1.06)})
	return pics[k]

func furniture() -> void:
	var g: Node = load("res://street/props.glb").instantiate()
	for m: MeshInstance3D in g.find_children("*", "MeshInstance3D", true, false):
		var mesh := m.mesh; var cells := {}
		for i in mesh.get_surface_count(): mesh.surface_set_material(i, Mat.by(mesh.surface_get_material(i).resource_name))
		for p in data.props.get(str(m.name), []):
			var key := Vector2i(floori(p[0] / 40.0), floori(p[2] / 40.0)); if not key in cells: cells[key] = []
			cells[key].append(Transform3D(Basis(Vector3.UP, p[3]), Vector3(p[0], p[1], p[2])))
		for c in cells.values(): many(mesh, c, [], 0, 160 if m.name == &"lamp" else 90)
	g.free()

func grass() -> void:
	var st := SurfaceTool.new(); st.begin(Mesh.PRIMITIVE_TRIANGLES); var r := RandomNumberGenerator.new(); r.seed = 4
	for i in 7:
		var a := r.randf() * TAU; var d := Vector3(cos(a), 0, sin(a)); var o := Vector3(r.randf_range(-0.07, 0.07), 0, r.randf_range(-0.07, 0.07)); var h := r.randf_range(0.09, 0.17); var lean := Vector3(r.randf_range(-0.04, 0.04), 0, r.randf_range(-0.04, 0.04)); var w := d * 0.006; var n := Vector3(-d.z, 0, d.x)
		var p := [o - w, o + w, o + lean * 0.35 + w * 0.8 + Vector3(0, h * 0.55, 0), o + lean * 0.35 - w * 0.8 + Vector3(0, h * 0.55, 0), o + lean + Vector3(0, h, 0)]
		for k in [0, 1, 2, 0, 2, 3, 3, 2, 4]: st.set_normal(n); st.add_vertex(p[k])
	st.index(); var side := 26.0; var mm := MultiMesh.new(); mm.transform_format = MultiMesh.TRANSFORM_3D; mm.mesh = st.commit(); mm.instance_count = 9000
	for i in mm.instance_count: mm.set_instance_transform(i, Transform3D(Basis(), Vector3(r.randf() * side, 0, r.randf() * side)))
	mm.custom_aabb = AABB(Vector3(-1000, -200, -1000), Vector3(2000, 400, 2000)); var n := MultiMeshInstance3D.new(); n.multimesh = mm; n.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF; n.material_override = Mat.shader("grass", Mat.ground({side = side})); add_child(n); lawn = n
