class_name Car extends VehicleBody3D
## Машина: детали, двери, колёса, огни. Физику считает тот, кто за рулём; у остальных она едет по данным сети.
static var info: Dictionary
static var glass: Material
var net: Net
var num := 0
var kind := ""
var d: Dictionary
var spec: Dictionary
var parts := {}
var paint: ShaderMaterial
var wheels: Array[VehicleWheel3D] = []
var hubs: Array[Node3D] = []
var driven := false
var gas := 0.0
var brake_ := 0.0
var turn := 0.0
var hand := false
var lights := false
var horn := false
var roll := 0.0
var doors := {}
var lamp := PackedFloat32Array()
var engine: AudioStreamPlayer3D
var beep: AudioStreamPlayer3D
var skid: AudioStreamPlayer3D
var gear := 1
var rpm := 0.12
var bump := 0.0
var last_v := Vector3.ZERO

static func make(net_: Net, i: int) -> Car:
	if info.is_empty(): info = World.read("res://cars/cars.json"); glass = Mat.shader("carglass")
	var c := Car.new(); c.net = net_; c.num = i; c.d = net_.cars[i]; c.kind = c.d.kind; c.spec = info[c.kind]; return c

func _ready() -> void:
	freeze_mode = FREEZE_MODE_KINEMATIC; freeze = true; mass = 1050 if kind.begins_with("vaz") else 1550; collision_layer = 4; collision_mask = 1 | 2 | 4 | 8; continuous_cd = true; can_sleep = false; center_of_mass_mode = CENTER_OF_MASS_MODE_CUSTOM; center_of_mass = Vector3(0, 0.38, -0.08)
	var w: float = spec.w; var L: float = spec.L; var h: float = spec.h
	for q in [[Vector3(w * 0.96, h * 0.36, L * 1.96), Vector3(0, h * 0.4, 0)], [Vector3(w * 0.8, h * 0.4, L * 1.05), Vector3(0, h * 0.78, L * 0.08)]]:
		var s := CollisionShape3D.new(); var b := BoxShape3D.new(); b.size = q[0]; s.shape = b; s.position = q[1]; add_child(s)
	for i in 4:
		var f: Array = spec.wheels[i / 2]; var v := VehicleWheel3D.new(); v.position = Vector3(f[0] * (-1 if i % 2 == 0 else 1), spec.r + 0.1, f[1]); v.wheel_radius = spec.r; v.wheel_rest_length = 0.16; v.suspension_travel = 0.2; v.suspension_stiffness = 42; v.damping_compression = 2.6; v.damping_relaxation = 3.4; v.suspension_max_force = mass * 14; v.wheel_friction_slip = 2.4 if i < 2 else 2.3; v.wheel_roll_influence = 0.12; v.use_as_steering = i < 2; v.use_as_traction = i > 1; add_child(v); wheels.append(v)
	global_transform = Transform3D(Basis(d.rot), d.pos)
	if net.dedicated: return
	lamp.resize(16); paint = Mat.shader("car", {paint = d.paint, textured = 1.0 if kind == "vaz2106" else 0.0, lamp = lamp})
	if kind == "vaz2106": paint.set_shader_parameter("tex", Mat.t("cars/vaz2106_atlas"))
	var m: Node = load("res://cars/%s.glb" % kind).instantiate(); add_child(m); Mat.dress(m, func(n): return glass if n == "glass" else paint)
	for x: MeshInstance3D in m.find_children("*", "MeshInstance3D", true, false): parts[str(x.name)] = x; if str(x.name).begins_with("needle") or x.name == &"steer": x.visibility_range_end = 12
	for n in ["FL", "FR", "RL", "RR"]: hubs.append(parts["wheel" + n])
	for x: MeshInstance3D in parts.values(): x.lod_bias = 3.5 if kind == "vaz2106" else 2.5 # иначе упрощение мнёт кузов вблизи
	if kind == "vaz2106": # подробная вблизи, простая вдали
		for x: MeshInstance3D in parts.values(): if x.visibility_range_end == 0: x.visibility_range_end = 20
		var far: Node = load("res://cars/vaz2106_far.glb").instantiate(); add_child(far); Mat.dress(far, func(n): return glass if n == "glass" else paint)
		for x: MeshInstance3D in far.find_children("*", "MeshInstance3D", true, false): x.visibility_range_begin = 20; x.lod_bias = 1.5
	for n in ["doorFL", "doorFR", "doorRL", "doorRR"]: if n in parts: doors[n] = 0.0
	_plates(); engine = _sound("engine", 6.0, 60); beep = _sound("horn", 14.0, 120); skid = _sound("skid", 7.0, 60)

func _sound(n: String, unit: float, far: float) -> AudioStreamPlayer3D:
	var p := AudioStreamPlayer3D.new(); p.stream = load("res://sound/%s.wav" % n); p.unit_size = unit; p.max_distance = far; p.volume_db = -80 if n != "horn" else 0.0; p.position = Vector3(0, 0.6, -1.2); add_child(p); return p

func _plates() -> void:
	for i in 2:
		var l := Label3D.new(); l.text = d.plate; l.font_size = 64; l.pixel_size = 0.00115; l.modulate = Color(0.05, 0.05, 0.06); l.outline_size = 0; l.shaded = true; l.double_sided = false; l.visibility_range_end = 30; var p: Array = spec.plates[i]
		var back := MeshInstance3D.new(); var q := QuadMesh.new(); q.size = Vector2(0.5, 0.112); back.mesh = q; back.material_override = Mat.plain(Color(0.86, 0.87, 0.86), 0.45, 0.0, false); back.visibility_range_end = 60; add_child(back); add_child(l)
		var z: float = (-1 if i == 0 else 1) * (absf(p[1]) + 0.012); back.position = Vector3(0, p[0], z); l.position = Vector3(0, p[0], z + (-0.004 if i == 0 else 0.004)); if i == 0: back.rotation.y = PI; l.rotation.y = PI

func seat_at(i: int) -> Vector3: ## где таз сидящего
	var s: Array = spec.get("seat", [-0.4, 0.75, -0.6]); return Vector3(s[0] if i % 2 == 0 else -s[0], s[1], s[2] + (0.86 if i > 1 else 0.0))
func open_door(i: int) -> void: var n: String = ["doorFL", "doorFR", "doorRL", "doorRR"][i]; if n in doors: doors[n] = 0.9

func drive(yes: bool) -> void:
	if driven == yes: return
	driven = yes
	if yes: freeze = false; linear_velocity = Vector3.ZERO; angular_velocity = Vector3.ZERO
	else: engine_force = 0; brake = 0; gas = 0; d.vel = Vector3.ZERO; d.buf.clear(); freeze = true

func speed() -> float: return linear_velocity.dot(-global_basis.z) if driven else (d.vel as Vector3).dot(-global_basis.z)
func kmh() -> int: return int(absf(speed()) * 3.6 + 0.3)

func _physics_process(dt: float) -> void:
	if driven: _force(dt); d.pos = global_position; d.rot = global_basis.get_rotation_quaternion(); d.vel = linear_velocity; d.steer = steering / 0.6; d.flags = (Net.CAR_LIGHT if lights else 0) | (Net.CAR_BRAKE if brake_ > 0.05 else 0) | (Net.CAR_HORN if horn else 0)
	elif net.dedicated:
		if not global_position.is_equal_approx(d.pos): global_transform = Transform3D(Basis(d.rot), d.pos)
	else:
		var v := net.view(d.buf)
		if v.is_empty(): return
		var t := Transform3D(Basis(v[2] as Quaternion), v[1]); d.vel = v[3]; d.steer = v[4]; d.flags = v[5]; var jump := global_position.distance_to(t.origin) > 6.0
		if not global_transform.is_equal_approx(t): global_transform = t
		if jump: reset_physics_interpolation()

func _force(dt: float) -> void:
	var v := speed(); var top := 41.0 if kind.begins_with("vaz") else 55.0; var power := 58000.0 if kind.begins_with("vaz") else 125000.0; var a := absf(v)
	# мощность: тяга падает с ростом скорости, плюс сопротивление воздуха и качения
	var pull := minf(power / maxf(a, 4.0), mass * 5.2) * clampf((top - a) / 5.0, 0, 1); var f := 0.0; brake = 0.0
	if gas > 0: f = pull * gas
	if brake_ > 0:
		if v > 0.6: brake = brake_ * mass * 0.028
		elif v > -9.0: f = -mass * 2.8 * brake_
	if gas > 0 and v < -0.6: f = 0; brake = gas * mass * 0.028
	if gas == 0 and brake_ == 0 and a < 0.5: brake = mass * 0.01
	engine_force = -f / 2.0 # проверено в test/phys.gd: у движка «+» толкает в сторону +z, а машина смотрит в −z
	for i in range(2, 4): wheels[i].brake = mass * 0.03 if hand else brake; wheels[i].wheel_friction_slip = 1.1 if hand else 2.3
	apply_central_force(-linear_velocity * (18.0 + 0.42 * linear_velocity.length()))
	var lim := lerpf(0.6, 0.075, clampf(a / 34.0, 0, 1) ** 0.6); steering = move_toward(steering, turn * lim, dt * (1.5 if turn != 0 else 2.6) * lerpf(1.0, 0.45, clampf(a / 30, 0, 1)))
	if global_position.y < World.ground_at(global_position.x, global_position.z) - 6 or global_basis.y.y < 0.1 and a < 1: global_position.y = World.ground_at(global_position.x, global_position.z) + 1.0; rotation = Vector3(0, rotation.y, 0); linear_velocity = Vector3.ZERO; angular_velocity = Vector3.ZERO
	var hit := (linear_velocity - last_v).length(); bump = maxf(bump - dt * 3, hit * 0.12 if hit > 2.2 else 0.0); last_v = linear_velocity

func _process(dt: float) -> void:
	if net.dedicated: return
	var v := speed(); roll = fposmod(roll - v * dt / spec.r, TAU); var st: float = d.steer * 0.6; var b := get_global_transform_interpolated().basis
	for i in 4:
		var y: float = spec.r
		if driven: y = clampf(to_local(wheels[i].global_position).y, spec.r - 0.12, spec.r + 0.1)
		hubs[i].basis = Basis(Vector3.UP, st if i < 2 else 0.0) * Basis(Vector3.RIGHT, roll); hubs[i].position = Vector3(hubs[i].position.x, y, hubs[i].position.z)
	for n in doors:
		if doors[n] > 0 or parts[n].quaternion != Quaternion.IDENTITY: doors[n] -= dt; var o: Array = spec.open[n]; parts[n].quaternion = parts[n].quaternion.slerp(Quaternion(o[0], o[1], o[2], o[3]) if doors[n] > 0 else Quaternion.IDENTITY, minf(1, dt * 9))
	if "steer" in parts and "axis" in spec: var ax: Array = spec.axis.steer; parts.steer.basis = Basis(Vector3(ax[0], ax[1], ax[2]).normalized(), st * 9.0)
	if "needleSpeed" in parts: var ax: Array = spec.axis.needleSpeed; parts.needleSpeed.basis = Basis(Vector3(ax[0], ax[1], ax[2]).normalized(), deg_to_rad(-minf(absf(v) * 3.6, 180) * 1.5))
	var busy: bool = d.seats[0] != 0; var fl: int = d.flags; var on := bool(fl & Net.CAR_LIGHT); var want := [0.0, 2.6 if on else 0.0, 3.0 if fl & Net.CAR_BRAKE else (0.7 if on else 0.0), 0, 0, 0, 0, 0, 1.0 if on else 0.0, 1.5 if v < -0.5 and busy else 0.0, 1.0 if on else 0.0, 0, 0, 0, 0, 0]
	var fresh := PackedFloat32Array(want)
	if fresh != lamp: lamp = fresh; paint.set_shader_parameter("lamp", lamp)
	# звук: обороты по скорости и передаче
	var ratio := [0.0, 7.5, 14.0, 22.0, 31.0, 60.0]; var a := absf(v); gear = 1
	while gear < 5 and a > ratio[gear]: gear += 1
	var want_r: float = 0.18 + 0.82 * (a - ratio[gear - 1] * 0.55) / (ratio[gear] - ratio[gear - 1] * 0.55); rpm = lerpf(rpm, clampf(want_r, 0.16, 1.0) if busy else 0.0, minf(1, dt * 6))
	if busy and not engine.playing: engine.play()
	elif not busy and engine.playing and rpm < 0.03: engine.stop()
	engine.pitch_scale = 0.55 + rpm * 1.75; engine.volume_db = linear_to_db(0.18 + 0.42 * rpm + (0.25 * gas if driven else 0.1)) if busy else -60.0
	if bool(fl & Net.CAR_HORN) != beep.playing: beep.playing = bool(fl & Net.CAR_HORN)
	var slip := 0.0
	if driven: for w in wheels: if w.is_in_contact(): slip = maxf(slip, 1.0 - w.get_skidinfo())
	slip = slip if absf(v) > 3 else 0.0; if slip > 0.25 and not skid.playing: skid.play()
	skid.volume_db = linear_to_db(clampf(slip - 0.2, 0.0001, 0.7)); if slip < 0.05 and skid.playing: skid.stop()
